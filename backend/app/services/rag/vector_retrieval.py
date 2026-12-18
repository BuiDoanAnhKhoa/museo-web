"""Verified-only hybrid vector retrieval, compatible with contextual and text-only indices."""
import argparse
import hashlib
import json
from collections import OrderedDict
from pathlib import Path

from app.services.rag.dut_client import DIMENSIONS, MODEL, ROOT, DUTClient, normalize
from app.services.rag.retrieval import BM25Index

EMBEDDED_FIELD_CONTEXTUAL = "contextual_v1"
EMBEDDED_FIELD_TEXT = "text.strip()"
SUPPORTED_EMBEDDED_FIELDS = {EMBEDDED_FIELD_CONTEXTUAL, EMBEDDED_FIELD_TEXT}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build_embedding_text(chunk: dict, include_context: bool = True) -> str:
    """Format chunk text for embedding, optionally prepending topic, group, and title context."""
    body = chunk["text"].strip()
    if not include_context:
        return body
    lines = []
    topic_title = (chunk.get("topic_title") or "").strip()
    topic_id = (chunk.get("topic_id") or "").strip()
    if topic_title and topic_id:
        lines.append(f"Chủ đề: {topic_title} ({topic_id})")
    elif topic_title:
        lines.append(f"Chủ đề: {topic_title}")
    elif topic_id:
        lines.append(f"Chủ đề: {topic_id}")
    group_title = (chunk.get("group_title") or "").strip()
    if group_title:
        lines.append(f"Nhóm: {group_title}")
    title = (chunk.get("title") or "").strip()
    if title:
        lines.append(f"Tiêu đề: {title}")
    lines.append(f"Nội dung: {body}")
    return "\n".join(lines)


def verified_documents(raw, include_drafts=False):
    rows = json.loads(raw)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Kho tư liệu phải là danh sách các object.")
    chunks = [row for row in rows if row.get("review_status") == "verified" or include_drafts]
    ids = set()
    for row in chunks:
        cid, text = row.get("chunk_id"), row.get("text")
        if not isinstance(cid, str) or not cid or cid in ids or not isinstance(text, str) or not text.strip():
            raise ValueError("Đoạn thiếu mã/nội dung hoặc trùng mã.")
        ids.add(cid)
    return chunks


class VectorRetriever:
    def __init__(self, chunks_path, index_path, client, review=False, max_query_cache=256):
        raw = Path(chunks_path).read_bytes()
        self.chunks = verified_documents(raw, include_drafts=review)
        self.index = json.loads(Path(index_path).read_text(encoding="utf-8"))
        embedded_field = self.index.get("embedded_field")
        if (
            self.index.get("scope", "verified") != ("review" if review else "verified")
            or self.index.get("model") != MODEL
            or self.index.get("dimensions") != DIMENSIONS
            or self.index.get("source_sha256") != digest(raw)
            or embedded_field not in SUPPORTED_EMBEDDED_FIELDS
        ):
            raise ValueError("Chỉ mục cũ hoặc không tương thích; hãy tạo lại embedding.")
        include_context = embedded_field == EMBEDDED_FIELD_CONTEXTUAL
        by_id = {c["chunk_id"]: c for c in self.chunks}
        self.vectors = {}
        for row in self.index["records"]:
            cid = row["chunk_id"]
            if cid not in by_id or cid in self.vectors:
                raise ValueError("Mã đoạn trong chỉ mục không hợp lệ.")
            expected_text = build_embedding_text(by_id[cid], include_context=include_context)
            if row["text_sha256"] != digest(expected_text.encode("utf-8")):
                raise ValueError("Nội dung không khớp vector.")
            self.vectors[cid] = normalize(row["embedding"])
        if set(self.vectors) != set(by_id) or not by_id:
            raise ValueError("Chỉ mục thiếu đoạn hoặc kho đã duyệt trống.")
        self.client = client
        self.max_query_cache = max(0, int(max_query_cache))
        self._query_cache: OrderedDict[str, list[float]] = OrderedDict()
        self._bm25_index = BM25Index(self.chunks)

    def _embed_query(self, query_text: str) -> list[float]:
        if self.max_query_cache > 0 and query_text in self._query_cache:
            self._query_cache.move_to_end(query_text)
            return self._query_cache[query_text]
        vector = self.client.embed([query_text])[0]
        if self.max_query_cache > 0:
            self._query_cache[query_text] = vector
            if len(self._query_cache) > self.max_query_cache:
                self._query_cache.popitem(last=False)
        return vector

    def retrieve(self, question, topic_id=None, candidate_k=20, hybrid_alpha=0.7):
        if candidate_k < 1:
            raise ValueError("candidate_k phải >= 1.")
        if not 0.0 <= hybrid_alpha <= 1.0:
            raise ValueError("hybrid_alpha phải trong khoảng [0, 1].")
        eligible = [
            c
            for c in self.chunks
            if not topic_id or topic_id in (c.get("topic_ids") or [c.get("topic_id")])
        ]
        cleaned = question.strip()
        if not cleaned or not eligible:
            return []

        query_vec = self._embed_query(cleaned)
        dense_rows = [
            {
                "chunk": c,
                "cosine": sum(a * b for a, b in zip(query_vec, self.vectors[c["chunk_id"]])),
            }
            for c in eligible
        ]
        dense_rows.sort(key=lambda r: (-r["cosine"], r["chunk"]["chunk_id"]))

        if hybrid_alpha >= 1.0:
            return [
                {"chunk": r["chunk"], "score": r["cosine"], "cosine": r["cosine"], "bm25": 0.0}
                for r in dense_rows[:candidate_k]
            ]

        bm25_rows = self._bm25_index.search(
            cleaned,
            topic_id=topic_id,
            top_k=max(candidate_k * 2, 40),
        )
        bm25_rank = {row["chunk"]["chunk_id"]: rank for rank, row in enumerate(bm25_rows, 1)}
        bm25_score_map = {row["chunk"]["chunk_id"]: row["score"] for row in bm25_rows}

        k_rrf = 60.0
        fused = []
        for dense_rank, row in enumerate(dense_rows, 1):
            cid = row["chunk"]["chunk_id"]
            cos = row["cosine"]
            rrf = hybrid_alpha / (k_rrf + dense_rank)
            if cid in bm25_rank:
                rrf += (1.0 - hybrid_alpha) / (k_rrf + bm25_rank[cid])
            fused.append(
                {
                    "chunk": row["chunk"],
                    "score": rrf,
                    "cosine": cos,
                    "bm25": bm25_score_map.get(cid, 0.0),
                }
            )
        fused.sort(key=lambda r: (-r["score"], -r["cosine"], r["chunk"]["chunk_id"]))
        return fused[:candidate_k]

    @staticmethod
    def _compact_rerank_text(chunk: dict, max_chars: int | None) -> str:
        title = (chunk.get("title") or "").strip()
        body = chunk["text"].strip()
        full = f"{title}\n{body}" if title else body
        if not max_chars or max_chars <= 0 or len(full) <= max_chars:
            return full
        cut = full[:max_chars].rsplit(" ", 1)[0].strip()
        return cut if cut else full[:max_chars]

    def rerank(self, question, candidates, top_k=3, max_chars: int | None = None):
        if top_k < 1:
            raise ValueError("top_k phải >= 1.")
        if not candidates:
            return []
        texts = [self._compact_rerank_text(c["chunk"], max_chars) for c in candidates]
        rows = self.client.rerank(question, texts)
        return [
            {
                "chunk": candidates[r["index"]]["chunk"],
                "score": r["score"],
                "cosine": candidates[r["index"]].get("cosine", candidates[r["index"]]["score"]),
                "retrieval_score": candidates[r["index"]]["score"],
            }
            for r in rows[:top_k]
        ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", action="store_true", help="Tìm toàn bộ OCR chưa duyệt, chỉ để thử nghiệm")
    parser.add_argument("--query", required=True)
    parser.add_argument("--topic")
    parser.add_argument("--candidate-k", type=int, default=20)
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--no-rerank", action="store_true")
    parser.add_argument("--dense-only", action="store_true", help="Chỉ dùng dense cosine, tắt BM25 hybrid")
    parser.add_argument("--hybrid-alpha", type=float, default=0.7)
    args = parser.parse_args()
    if args.top_k < 1 or args.candidate_k < args.top_k:
        parser.error("Cần candidate-k >= top-k >= 1.")
    try:
        source = "review_chunks.json" if args.review else "chunks.json"
        target = "review_embeddings.json" if args.review else "verified_embeddings.json"
        retriever = VectorRetriever(
            ROOT / "Dataset/processed" / source,
            ROOT / "Dataset/processed" / target,
            DUTClient.from_env(),
            review=args.review,
        )
        if args.review:
            print("THỬ NGHIỆM: chứa OCR chưa xác minh, không dùng làm câu trả lời chính thức.")
        alpha = 1.0 if args.dense_only else args.hybrid_alpha
        candidates = retriever.retrieve(args.query, args.topic, args.candidate_k, hybrid_alpha=alpha)
        results = (
            candidates[: args.top_k]
            if args.no_rerank
            else retriever.rerank(args.query, candidates, args.top_k)
        )
        for rank, result in enumerate(results, 1):
            c = result["chunk"]
            print(f"\n{rank}. {c['chunk_id']} | điểm: {result['score']:.6f}")
            print("Chủ đề:", ", ".join(c.get("topic_ids") or [c.get("topic_id", "")]))
            print("Tiêu đề:", c.get("title", ""))
            print("Trạng thái:", c.get("review_status"), c.get("ocr_status"))
            print(c["text"])
            print("Ảnh nguồn:", ", ".join(c.get("source_filenames", [])))
        print("Đây là kết quả truy xuất, không xác nhận câu hỏi có đủ đáp án.")
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
