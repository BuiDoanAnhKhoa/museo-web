"""Generate grounded answers using verified DUT AI hybrid retrieval and Gemini."""
from collections import OrderedDict
import copy
import re
import threading
import time
from pathlib import Path

from app.services.rag.dut_client import DUTClient
from app.services.rag.vector_retrieval import VectorRetriever

NO_EVIDENCE = "Chưa có đủ tư liệu đã xác minh để trả lời câu hỏi này."

SYSTEM_INSTRUCTION = (
    "Bạn là trợ lý Bảo tàng Đà Nẵng. Trả lời bằng tiếng Việt, rõ ràng và súc tích. "
    "Chỉ sử dụng thông tin có trong các đoạn tư liệu đã xác minh được cung cấp; "
    "tuyệt đối không dùng kiến thức bên ngoài và không suy diễn thêm chi tiết không có trong nguồn. "
    f"Nếu tư liệu không nêu rõ câu trả lời, hãy trả lời đúng nguyên văn câu: {NO_EVIDENCE}\n"
    "Ghi mã đoạn nguồn trong ngoặc vuông khi trích dẫn, ví dụ [DOC001_v1_001]."
)

_RETRIEVER_LOCK = threading.Lock()
_RETRIEVER_CACHE: dict[tuple[str, str], tuple[tuple[int, int, int, int], VectorRetriever]] = {}
_GENAI_LOCK = threading.Lock()
_GENAI_CLIENTS: dict[str, object] = {}
_ANSWER_CACHE_LOCK = threading.Lock()
_ANSWER_CACHE: OrderedDict[tuple, tuple[float, dict]] = OrderedDict()
_ANSWER_CACHE_MAX_SIZE = 128


def _get_genai_client(api_key: str):
    with _GENAI_LOCK:
        client = _GENAI_CLIENTS.get(api_key)
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
            _GENAI_CLIENTS[api_key] = client
        return client


def _normalize_cache_question(question: str) -> str:
    return re.sub(r"\s+", " ", question.strip().lower()).rstrip("?.! ")


def clear_answer_cache() -> None:
    with _ANSWER_CACHE_LOCK:
        _ANSWER_CACHE.clear()


def _get_retriever(chunks_path: Path, index_path: Path, client: DUTClient) -> tuple[VectorRetriever, tuple[int, int, int, int]]:
    key = (str(chunks_path.resolve()), str(index_path.resolve()))
    c_stat = chunks_path.stat()
    i_stat = index_path.stat()
    sig = (c_stat.st_mtime_ns, c_stat.st_size, i_stat.st_mtime_ns, i_stat.st_size)
    with _RETRIEVER_LOCK:
        cached = _RETRIEVER_CACHE.get(key)
        if cached is not None and cached[0] == sig:
            cached_client = cached[1].client
            if cached_client is client:
                return cached[1], sig
            if (
                isinstance(client, DUTClient)
                and isinstance(cached_client, DUTClient)
                and (client.api_key, client.base_url) == (cached_client.api_key, cached_client.base_url)
            ):
                return cached[1], sig
        retriever = VectorRetriever(chunks_path, index_path, client)
        _RETRIEVER_CACHE[key] = (sig, retriever)
        return retriever, sig


def _is_no_evidence(answer: str) -> bool:
    normalized = re.sub(r"\s+", " ", answer.strip()).rstrip(".")
    expected = NO_EVIDENCE.rstrip(".")
    if not normalized or normalized == expected:
        return True
    if normalized.startswith(expected) and len(normalized) <= len(expected) + 40:
        return True
    return False


def answer_question(
    question: str,
    topic_id: str | None,
    dataset_dir: Path,
    api_key: str,
    model: str,
    generator=None,
    dut_client=None,
    hybrid_alpha: float = 0.7,
    min_rerank_score: float = 0.05,
    enable_rerank: bool = True,
    rerank_candidates: int = 5,
    rerank_max_chars: int = 900,
    min_cosine_score: float = 0.42,
    cache_ttl_seconds: int = 1800,
) -> dict:
    """Retrieve only verified chunks via hybrid search, optionally rerank them, then generate with Gemini.

    Inject generator and dut_client in tests to avoid external API calls.
    """
    client = dut_client or DUTClient.from_env()
    chunks_path = dataset_dir / "processed" / "chunks.json"
    index_path = dataset_dir / "processed" / "verified_embeddings.json"
    retriever, sig = _get_retriever(chunks_path, index_path, client)
    candidate_k = max(3, int(rerank_candidates))

    use_cache = generator is None and cache_ttl_seconds > 0
    cache_key = None
    if use_cache:
        cache_key = (
            _normalize_cache_question(question),
            topic_id or "",
            model,
            bool(enable_rerank),
            candidate_k,
            int(rerank_max_chars or 0),
            sig,
        )
        now = time.monotonic()
        with _ANSWER_CACHE_LOCK:
            cached_entry = _ANSWER_CACHE.get(cache_key)
            if cached_entry is not None:
                expires_at, cached_result = cached_entry
                if expires_at > now:
                    _ANSWER_CACHE.move_to_end(cache_key)
                    return copy.deepcopy(cached_result)
                _ANSWER_CACHE.pop(cache_key, None)

    candidates = retriever.retrieve(
        question,
        topic_id=topic_id,
        candidate_k=candidate_k,
        hybrid_alpha=hybrid_alpha,
    )
    if not candidates:
        return {"answer": NO_EVIDENCE, "answered": False, "sources": []}

    if enable_rerank:
        matches = retriever.rerank(
            question,
            candidates,
            top_k=min(3, len(candidates)),
            max_chars=rerank_max_chars if rerank_max_chars and rerank_max_chars > 0 else None,
        )
        matches = [m for m in matches if m["score"] >= min_rerank_score]
    else:
        matches = [
            m
            for m in candidates[: min(3, len(candidates))]
            if m.get("cosine", 0.0) >= min_cosine_score or m.get("bm25", 0.0) >= 3.0
        ]

    if not matches:
        return {"answer": NO_EVIDENCE, "answered": False, "sources": []}

    sources = []
    passages = []
    for match in matches:
        chunk = match["chunk"]
        sources.append(
            {
                "chunk_id": chunk["chunk_id"],
                "topic_id": chunk["topic_id"],
                "title": chunk["title"],
                "image_urls": [
                    f"/api/v1/assets/{asset_id}/file"
                    for asset_id in chunk.get("source_asset_ids", [])
                ],
                "image_names": chunk.get("source_filenames", []),
                "review_status": chunk.get("review_status", "unknown"),
            }
        )
        passages.append(f"[{chunk['chunk_id']}] {chunk['title']}\n{chunk['text']}")

    prompt = (
        f"Câu hỏi: {question}\n\nTư liệu đã xác minh:\n" + "\n\n".join(passages)
    )
    if generator is None:
        if not api_key:
            raise ValueError("Thiếu GEMINI_API_KEY trên backend.")
        from google.genai import types

        genai_client = _get_genai_client(api_key)
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
            max_output_tokens=700,
        )
        answer = (
            genai_client.models.generate_content(
                model=model, contents=prompt, config=config
            ).text
            or ""
        ).strip()
    else:
        answer = (generator(f"{SYSTEM_INSTRUCTION}\n\n{prompt}") or "").strip()

    if _is_no_evidence(answer):
        result = {"answer": NO_EVIDENCE, "answered": False, "sources": []}
    else:
        result = {"answer": answer, "answered": True, "sources": sources}

    if use_cache and cache_key is not None:
        with _ANSWER_CACHE_LOCK:
            _ANSWER_CACHE[cache_key] = (time.monotonic() + float(cache_ttl_seconds), copy.deepcopy(result))
            _ANSWER_CACHE.move_to_end(cache_key)
            while len(_ANSWER_CACHE) > _ANSWER_CACHE_MAX_SIZE:
                _ANSWER_CACHE.popitem(last=False)

    return result
