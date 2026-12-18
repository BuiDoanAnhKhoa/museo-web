"""Public question answering API; supports optional fast external RAG microservice with local fallback."""
from collections import defaultdict
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rate_limit import SlidingWindowRateLimiter, enforce_rate_limit
from app.db.session import get_session
from app.models.catalog import Asset, Topic, TopicAsset
from app.services.rag.answer import answer_question
from app.services.rag.dut_client import DUTClient
from app.services.rag_client import RAGClientError, ask_rag

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Chat"])
DB = Annotated[Session, Depends(get_session)]
MAX_IMAGES_PER_TOPIC = 4


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    topic_id: str | None = Field(default=None, pattern=r"^TOPIC[0-9]{3}$")


class ChatSource(BaseModel):
    chunk_id: str
    topic_id: str
    title: str
    image_urls: list[str]
    image_names: list[str]


class ChatResponse(BaseModel):
    answer: str
    answered: bool
    sources: list[ChatSource]


def _get_rate_limiter(request: Request) -> SlidingWindowRateLimiter:
    limiter = getattr(request.app.state, "chat_rate_limiter", None)
    if limiter is None:
        rpm = getattr(request.app.state.settings, "chat_rate_limit_per_minute", 15)
        limiter = SlidingWindowRateLimiter(max_requests=rpm, window_seconds=60)
        request.app.state.chat_rate_limiter = limiter
    return limiter


def _enrich_external_sources(db: Session, rag_sources: list[dict[str, Any]]) -> list[ChatSource]:
    """Map external RAG topic hits to local catalog titles and HD image URLs."""
    deduped: list[dict[str, Any]] = []
    seen_topics: set[str] = set()
    for src in rag_sources:
        if not isinstance(src, dict):
            continue
        topic_id = str(src.get("topic_id") or "").strip()
        if not topic_id or topic_id in seen_topics:
            continue
        seen_topics.add(topic_id)
        deduped.append(src)

    if not deduped:
        return []

    topic_ids = [str(s["topic_id"]) for s in deduped]
    topics_by_id = {
        topic.id: topic
        for topic in db.scalars(select(Topic).where(Topic.id.in_(topic_ids))).all()
    }

    asset_rows = db.execute(
        select(TopicAsset.topic_id, Asset)
        .join(Asset, Asset.id == TopicAsset.asset_id)
        .where(TopicAsset.topic_id.in_(topic_ids))
        .order_by(TopicAsset.topic_id, TopicAsset.sort_order, Asset.id)
    ).all()

    assets_by_topic: dict[str, list[Asset]] = defaultdict(list)
    for topic_id, asset in asset_rows:
        if len(assets_by_topic[topic_id]) < MAX_IMAGES_PER_TOPIC:
            assets_by_topic[topic_id].append(asset)

    out: list[ChatSource] = []
    for src in deduped:
        topic_id = str(src["topic_id"])
        topic = topics_by_id.get(topic_id)
        if topic is None:
            # Skip non-catalog overview documents (e.g., general.md / GENERAL) so visitors never get a dead topic link
            continue
        topic_assets = assets_by_topic.get(topic_id, [])
        out.append(
            ChatSource(
                chunk_id=str(src.get("chunk_id") or topic_id),
                topic_id=topic_id,
                title=topic.title,
                image_urls=[f"/api/v1/assets/{asset.id}/file" for asset in topic_assets],
                image_names=[asset.original_filename for asset in topic_assets],
            )
        )
    return out


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, request: Request, db: DB):
    enforce_rate_limit(_get_rate_limiter(request), request)
    settings = request.app.state.settings
    question = payload.question.strip()

    # 1) Fast path: forward to standalone Qdrant RAG microservice when RAG_SERVICE_URL is configured
    rag_service_url = (getattr(settings, "rag_service_url", "") or "").strip()
    if rag_service_url:
        rag_payload: dict[str, Any] = {"question": question}
        if payload.topic_id:
            rag_payload["topic_id"] = payload.topic_id
        rag_asker = getattr(request.app.state, "rag_asker", ask_rag)
        rag_timeout = max(5, int(getattr(settings, "rag_timeout_seconds", 35)))
        try:
            raw = rag_asker(rag_service_url, rag_payload, timeout=rag_timeout)
            answered = bool(raw.get("answered", False))
            answer = str(raw.get("answer") or "").strip()
            sources = _enrich_external_sources(db, raw.get("sources") or []) if answered else []
            return ChatResponse(answer=answer, answered=answered, sources=sources)
        except RAGClientError as exc:
            if exc.status_code == 422:
                raise HTTPException(422, exc.detail) from None
            if settings.gemini_api_key and settings.dut_ai_api_key:
                logger.warning(
                    "External RAG service unavailable (%s); falling back to embedded RAG",
                    exc.detail,
                )
            else:
                raise HTTPException(exc.status_code, exc.detail) from None

    # 2) Standalone / fallback path: embedded hybrid RAG inside museo-web
    if not settings.gemini_api_key:
        raise HTTPException(503, "Trợ lý chưa được cấu hình GEMINI_API_KEY trên server.")
    if not settings.dut_ai_api_key:
        raise HTTPException(503, "Trợ lý chưa được cấu hình DUT_AI_API_KEY trên server.")
    try:
        timeout = max(5, int(getattr(settings, "ai_timeout_seconds", 20)))
        dut_client = DUTClient(settings.dut_ai_api_key, settings.dut_ai_base_url, timeout=timeout, max_retries=2)
        return answer_question(
            question,
            payload.topic_id,
            settings.dataset_dir,
            settings.gemini_api_key,
            settings.gemini_model,
            dut_client=dut_client,
            hybrid_alpha=settings.rag_hybrid_alpha,
            min_rerank_score=settings.rag_min_rerank_score,
            enable_rerank=getattr(settings, "rag_enable_rerank", True),
            rerank_candidates=getattr(settings, "rag_rerank_candidates", 5),
            rerank_max_chars=getattr(settings, "rag_rerank_max_chars", 900),
            cache_ttl_seconds=getattr(settings, "rag_answer_cache_ttl_seconds", 1800),
        )
    except TimeoutError:
        logger.warning("External AI service timed out during chat request")
        raise HTTPException(504, "Dịch vụ AI phản hồi chậm. Bạn vui lòng thử lại sau vài giây.")
    except Exception as exc:
        msg = str(exc).lower()
        if "429" in msg or "quota" in msg or "resource_exhausted" in msg:
            logger.warning("External AI quota/rate limit reached")
            raise HTTPException(429, "Hệ thống AI đang tạm đạt giới hạn lượt gọi. Vui lòng thử lại sau ít phút.")
        logger.exception("Chat request failed")
        raise HTTPException(502, "Trợ lý chưa thể trả lời lúc này. Bạn có thể xem trực tiếp nội dung và ảnh tại từng chủ đề.")
