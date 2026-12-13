"""Public question answering API; Gemini & DUT AI credentials stay on the server."""
import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.rate_limit import SlidingWindowRateLimiter, enforce_rate_limit
from app.services.rag.answer import answer_question
from app.services.rag.dut_client import DUTClient

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Chat"])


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


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, request: Request):
    enforce_rate_limit(_get_rate_limiter(request), request)
    settings = request.app.state.settings
    if not settings.gemini_api_key:
        raise HTTPException(503, "Trợ lý chưa được cấu hình GEMINI_API_KEY trên server.")
    if not settings.dut_ai_api_key:
        raise HTTPException(503, "Trợ lý chưa được cấu hình DUT_AI_API_KEY trên server.")
    try:
        timeout = max(5, int(getattr(settings, "ai_timeout_seconds", 20)))
        dut_client = DUTClient(settings.dut_ai_api_key, settings.dut_ai_base_url, timeout=timeout, max_retries=2)
        return answer_question(
            payload.question.strip(),
            payload.topic_id,
            settings.dataset_dir,
            settings.gemini_api_key,
            settings.gemini_model,
            dut_client=dut_client,
            hybrid_alpha=settings.rag_hybrid_alpha,
            min_rerank_score=settings.rag_min_rerank_score,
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
