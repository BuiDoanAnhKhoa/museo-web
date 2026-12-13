import argparse
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path


STOP_WORDS = {
    "là", "gì", "của", "và", "có", "ở", "được",
    "những", "các", "một", "nào", "cho", "về",
}


def fold_vietnamese(text: str) -> str:
    """Normalize Vietnamese text to lowercase ASCII-folded form for diacritic-insensitive matching."""
    normalized = unicodedata.normalize("NFD", text.lower())
    without_marks = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    return without_marks.replace("đ", "d")


_FOLDED_STOP_WORDS = {fold_vietnamese(w) for w in STOP_WORDS}


def _tokenize_terms(text: str, folded: bool = False) -> list[str]:
    cleaned = fold_vietnamese(text) if folded else unicodedata.normalize("NFC", text.lower())
    words = re.findall(r"\w+", cleaned, flags=re.UNICODE)
    stops = _FOLDED_STOP_WORDS if folded else STOP_WORDS
    return [word for word in words if word not in stops]


def tokenize(text: str) -> set[str]:
    """Chuyển văn bản thành tập từ để so khớp."""
    return set(_tokenize_terms(text, folded=False))


def search_chunks(
    question: str,
    chunks: list[dict],
    topic_id: str | None = None,
    top_k: int = 3,
) -> list[dict]:
    """Xếp hạng đoạn theo số từ trùng với câu hỏi."""
    query_words = tokenize(question)

    if not query_words or top_k <= 0:
        return []

    results = []

    for chunk in chunks:
        # Nếu chọn chủ đề, chỉ tìm trong chủ đề đó.
        if topic_id and topic_id not in (chunk.get("topic_ids") or [chunk.get("topic_id")]):
            continue

        content_words = tokenize(chunk["text"])

        matched_content = query_words & content_words
        # Metadata danh mục ngắn: cho phép tìm theo tên chủ đề.
        # Giữ nguyên baseline kho tài liệu đã duyệt để so sánh đánh giá cũ.
        matched_title = (
            query_words & tokenize(chunk["title"])
            if chunk.get("source_type") == "catalog_metadata"
            else set()
        )
        score = len(matched_content) + len(matched_title)
        matched_words = matched_content | matched_title

        if score == 0:
            continue

        results.append(
            {
                "chunk": chunk,
                "score": score,
                "matched_words": sorted(matched_words),
            }
        )

    results.sort(
        key=lambda item: (
            -item["score"],
            item["chunk"]["chunk_id"],
        )
    )

    return results[:top_k]


def _bm25_scores(query_terms: list[str], doc_term_lists: list[list[str]], k1: float, b: float) -> list[float]:
    if not query_terms or not doc_term_lists:
        return [0.0] * len(doc_term_lists)
    n_docs = len(doc_term_lists)
    lengths = [len(terms) for terms in doc_term_lists]
    avgdl = sum(lengths) / n_docs if n_docs else 0.0
    if avgdl <= 0:
        return [0.0] * n_docs

    term_freqs = [Counter(terms) for terms in doc_term_lists]
    doc_freq: Counter[str] = Counter()
    for tf in term_freqs:
        for term in tf:
            doc_freq[term] += 1

    unique_q = list(dict.fromkeys(query_terms))
    scores = [0.0] * n_docs
    for q in unique_q:
        df = doc_freq.get(q, 0)
        if df == 0:
            continue
        idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
        for idx, tf in enumerate(term_freqs):
            freq = tf.get(q, 0)
            if freq == 0:
                continue
            dl = lengths[idx]
            denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
            scores[idx] += idf * (freq * (k1 + 1.0) / denom)
    return scores


def bm25_search_chunks(
    question: str,
    chunks: list[dict],
    topic_id: str | None = None,
    top_k: int = 20,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[dict]:
    """BM25 ranking combining accented and diacritic-folded Vietnamese terms across body and title."""
    if top_k <= 0 or not question.strip():
        return []

    eligible = [
        chunk
        for chunk in chunks
        if not topic_id or topic_id in (chunk.get("topic_ids") or [chunk.get("topic_id")])
    ]
    if not eligible:
        return []

    q_accented = _tokenize_terms(question, folded=False)
    q_folded = _tokenize_terms(question, folded=True)
    if not q_accented and not q_folded:
        return []

    body_accented = [_tokenize_terms(c.get("text", ""), folded=False) for c in eligible]
    body_folded = [_tokenize_terms(c.get("text", ""), folded=True) for c in eligible]
    meta_texts = [
        " ".join(p for p in (c.get("title", ""), c.get("topic_title", "")) if p)
        for c in eligible
    ]
    meta_accented = [_tokenize_terms(m, folded=False) for m in meta_texts]
    meta_folded = [_tokenize_terms(m, folded=True) for m in meta_texts]

    s_body_acc = _bm25_scores(q_accented, body_accented, k1=k1, b=b)
    s_body_fld = _bm25_scores(q_folded, body_folded, k1=k1, b=b)
    s_meta_acc = _bm25_scores(q_accented, meta_accented, k1=k1, b=b)
    s_meta_fld = _bm25_scores(q_folded, meta_folded, k1=k1, b=b)

    results = []
    for idx, chunk in enumerate(eligible):
        score = (
            1.0 * s_body_acc[idx]
            + 0.65 * s_body_fld[idx]
            + 1.5 * s_meta_acc[idx]
            + 0.9 * s_meta_fld[idx]
        )
        if score > 0:
            results.append({"chunk": chunk, "score": score})

    results.sort(key=lambda item: (-item["score"], item["chunk"]["chunk_id"]))
    return results[:top_k]


def main() -> None:
    parser = argparse.ArgumentParser(description="Tìm tư liệu trên mọi chủ đề hoặc lọc theo topic.")
    parser.add_argument("--topic", help="Ví dụ TOPIC005; bỏ trống để tìm toàn bộ")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review", action="store_true", help="Tìm trong bản nháp OCR CHƯA XÁC MINH")
    mode.add_argument("--catalog", action="store_true", help="Tìm trong metadata 38 chủ đề CHƯA XÁC MINH")
    parser.add_argument("--query", help="Hỏi một câu rồi thoát")
    parser.add_argument("--top-k", type=int, default=3)
    args = parser.parse_args()
    if args.top_k < 1:
        parser.error("--top-k phải >= 1")
    root = Path(__file__).resolve().parents[4]
    filename = "catalog_chunks.json" if args.catalog else "review_chunks.json" if args.review else "chunks.json"
    path = root / "Dataset/processed" / filename
    if not path.exists():
        raise SystemExit("Chạy ingestion trước với cùng chế độ --catalog hoặc --review.")
    chunks = json.loads(path.read_text(encoding="utf-8"))
    if args.topic and not any(args.topic in (c.get("topic_ids") or [c["topic_id"]]) for c in chunks):
        raise SystemExit(f"Kho đang chọn chưa có đoạn nào cho {args.topic}.")
    print(f"Đã tải {len(chunks)} đoạn. Phạm vi: {args.topic or 'tất cả chủ đề'}.")
    if args.review or args.catalog:
        print("CHẾ ĐỘ ĐỐI CHIẾU: nội dung chưa xác minh; không dùng làm câu trả lời chính thức.")
    while True:
        try:
            question = args.query if args.query is not None else input("\nCâu hỏi (exit để thoát): ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() == "exit":
            break
        if not question.strip():
            if args.query is not None:
                break
            continue
        results = search_chunks(question, chunks, topic_id=args.topic, top_k=args.top_k)
        if not results:
            print("Không tìm thấy từ khóa trùng; điều này không khẳng định kho không có đáp án.")
        for rank, result in enumerate(results, 1):
            chunk = result["chunk"]
            print(f"\n--- Kết quả {rank} ---")
            print("Mã đoạn:", chunk["chunk_id"])
            print("Chủ đề:", ", ".join(chunk.get("topic_ids") or [chunk["topic_id"]]))
            print("Tiêu đề:", chunk["title"])
            print("Trạng thái:", chunk.get("review_status", "unknown"), chunk.get("ocr_status") or "")
            print("Điểm từ khóa:", result["score"])
            print("Nội dung:", chunk["text"])
            print("Ảnh nguồn:", ", ".join(chunk["source_filenames"]))
        if args.query is not None:
            break


if __name__ == "__main__":
    main()
