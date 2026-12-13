"""RAG corpus & vector index integrity verification (Section 3.8)."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from app.services.rag.dut_client import DIMENSIONS, MODEL
from app.services.rag.vector_retrieval import SUPPORTED_EMBEDDED_FIELDS


def check_rag_index_integrity(dataset_dir: Path) -> dict:
    """Verify verified chunks.json and verified_embeddings.json match hash, scope, and record count."""
    chunks_path = Path(dataset_dir) / "processed" / "chunks.json"
    index_path = Path(dataset_dir) / "processed" / "verified_embeddings.json"
    if not chunks_path.is_file() or not index_path.is_file():
        return {
            "status": "missing",
            "hash_match": False,
            "chunks": 0,
            "vectors": 0,
            "detail": "Thiếu chunks.json hoặc verified_embeddings.json",
        }
    try:
        raw_chunks = chunks_path.read_bytes()
        chunks_sha256 = hashlib.sha256(raw_chunks).hexdigest()
        chunks = json.loads(raw_chunks)
        verified_chunks = [c for c in chunks if isinstance(c, dict) and c.get("review_status") == "verified"]
        index = json.loads(index_path.read_text(encoding="utf-8"))
        records = index.get("records") if isinstance(index, dict) else None
        if not isinstance(records, list):
            return {
                "status": "invalid",
                "hash_match": False,
                "chunks": len(verified_chunks),
                "vectors": 0,
                "detail": "Định dạng verified_embeddings.json không hợp lệ",
            }
        hash_match = index.get("source_sha256") == chunks_sha256
        count_match = len(records) == len(verified_chunks) and len(verified_chunks) > 0
        schema_ok = (
            index.get("scope", "verified") == "verified"
            and index.get("model") == MODEL
            and index.get("dimensions") == DIMENSIONS
            and index.get("embedded_field") in SUPPORTED_EMBEDDED_FIELDS
        )
        ok = hash_match and count_match and schema_ok
        return {
            "status": "ok" if ok else "mismatch",
            "hash_match": hash_match,
            "chunks": len(verified_chunks),
            "vectors": len(records),
            "model": index.get("model"),
            "scope": index.get("scope", "verified"),
            "source_sha256_prefix": chunks_sha256[:12],
        }
    except Exception as exc:
        return {
            "status": "error",
            "hash_match": False,
            "chunks": 0,
            "vectors": 0,
            "detail": str(exc),
        }


@lru_cache(maxsize=4)
def cached_rag_index_integrity(dataset_dir_str: str) -> dict:
    return check_rag_index_integrity(Path(dataset_dir_str))
