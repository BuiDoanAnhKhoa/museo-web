"""Build verified vectors. Existing indices require explicit --force."""
import argparse
import json
import os
import tempfile
from pathlib import Path

from app.services.rag.dut_client import DIMENSIONS, MODEL, ROOT, DUTClient, normalize
from app.services.rag.ingestion import load_rag_env
from app.services.rag.vector_retrieval import (
    EMBEDDED_FIELD_CONTEXTUAL,
    EMBEDDED_FIELD_TEXT,
    build_embedding_text,
    digest,
    verified_documents,
)


def build_index(source, output, client, batch_size=8, force=False, review=False, include_context=True):
    source, output = Path(source), Path(output)
    if not 1 <= batch_size <= 32:
        raise ValueError("batch_size phải từ 1 đến 32.")
    if output.exists() and not force:
        raise ValueError("Chỉ mục đã tồn tại. Chỉ dùng --force khi muốn tạo lại.")
    raw = source.read_bytes()
    chunks = verified_documents(raw, include_drafts=review)
    if not chunks:
        raise ValueError("Không có đoạn đã xác minh.")

    embedded_field = EMBEDDED_FIELD_CONTEXTUAL if include_context else EMBEDDED_FIELD_TEXT

    # Resume completed batches after an interrupted API call; isolate cache by (model, embedded_field).
    cache_path = output.with_suffix(".cache.json")
    cache = {}
    if cache_path.exists():
        saved = json.loads(cache_path.read_text(encoding="utf-8"))
        if saved.get("model") == MODEL and saved.get("embedded_field", EMBEDDED_FIELD_TEXT) == embedded_field:
            cache = saved.get("vectors", {})

    records = []
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        texts = [build_embedding_text(c, include_context=include_context) for c in batch]
        hashes = [digest(text.encode("utf-8")) for text in texts]
        missing = list(dict.fromkeys(h for h in hashes if h not in cache))
        if missing:
            text_by_hash = dict(zip(hashes, texts))
            fresh = client.embed([text_by_hash[h] for h in missing])
            if len(fresh) != len(missing):
                raise ValueError("Số vector không khớp batch.")
            cache.update(zip(missing, fresh))
            cache_tmp = cache_path.with_suffix(".tmp")
            cache_tmp.write_text(
                json.dumps(
                    {"model": MODEL, "embedded_field": embedded_field, "vectors": cache},
                    allow_nan=False,
                ),
                encoding="utf-8",
            )
            cache_tmp.replace(cache_path)
        vectors = [normalize(cache[h]) for h in hashes]
        print(f"Embedding: {min(start + batch_size, len(chunks))}/{len(chunks)}", flush=True)
        for chunk, text, vector in zip(batch, texts, vectors):
            records.append(
                {
                    "chunk_id": chunk["chunk_id"],
                    "text_sha256": digest(text.encode("utf-8")),
                    "embedding": vector,
                }
            )
    if source.read_bytes() != raw:
        raise ValueError("Nguồn đã thay đổi trong lúc tạo embedding.")

    rag_env = load_rag_env()
    index = {
        "model": MODEL,
        "dimensions": DIMENSIONS,
        "normalized": True,
        "embedded_field": embedded_field,
        "include_context": include_context,
        "chunk_size_tokens": int(rag_env["RAG_CHUNK_SIZE_TOKENS"]),
        "chunk_overlap_tokens": int(rag_env["RAG_CHUNK_OVERLAP_TOKENS"]),
        "source_file": str(source.name),
        "scope": "review" if review else "verified",
        "source_sha256": digest(raw),
        "records": records,
    }
    serialized = json.dumps(index, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    # Same-directory temporary file: failed writes never replace a valid index.
    fd, temporary = tempfile.mkstemp(dir=output.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(serialized)
        if force:
            os.replace(temporary, output)
        else:
            os.link(temporary, output)  # Atomic create, fails if destination exists.
    finally:
        Path(temporary).unlink(missing_ok=True)
    return len(records)


def main():
    rag_env = load_rag_env()
    default_context = rag_env["RAG_EMBEDDING_INCLUDE_CONTEXT"].lower() in {"1", "true", "yes", "on"}

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", action="store_true", help="Tạo chỉ mục OCR toàn bộ, tách khỏi kho đã duyệt")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument(
        "--no-context",
        action="store_true",
        help="Chỉ embed text.strip(), tắt gắn Chủ đề/Nhóm/Tiêu đề",
    )
    args = parser.parse_args()
    include_context = False if args.no_context else default_context
    try:
        source = "review_chunks.json" if args.review else "chunks.json"
        target = "review_embeddings.json" if args.review else "verified_embeddings.json"
        count = build_index(
            ROOT / "Dataset/processed" / source,
            ROOT / "Dataset/processed" / target,
            DUTClient.from_env(),
            args.batch_size,
            args.force,
            args.review,
            include_context=include_context,
        )
        print(
            f"Đã lưu {count} vector ({DIMENSIONS} chiều, "
            f"embedded_field={'contextual_v1' if include_context else 'text.strip()'})."
        )
    except (ValueError, RuntimeError, OSError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
