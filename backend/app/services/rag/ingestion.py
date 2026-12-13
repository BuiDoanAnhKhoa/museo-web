"""Build verified chunks by default, and an explicitly separate review index."""
import argparse
import json
import os
import re
import shlex
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]

_RAG_ENV_KEYS = {
    "RAG_CHUNK_SIZE_TOKENS",
    "RAG_CHUNK_OVERLAP_TOKENS",
    "RAG_EMBEDDING_INCLUDE_CONTEXT",
    "RAG_HYBRID_ALPHA",
    "RAG_MIN_RERANK_SCORE",
}

_TIKTOKEN_ENC = None
_TIKTOKEN_CHECKED = False


def load_rag_env(env_file: Path | None = None) -> dict[str, str]:
    """Load RAG configuration from .env files, with process env taking precedence."""
    values = {
        "RAG_CHUNK_SIZE_TOKENS": "500",
        "RAG_CHUNK_OVERLAP_TOKENS": "80",
        "RAG_EMBEDDING_INCLUDE_CONTEXT": "true",
        "RAG_HYBRID_ALPHA": "0.7",
        "RAG_MIN_RERANK_SCORE": "0.05",
    }
    candidates = [Path(env_file)] if env_file else [ROOT / ".env", Path.cwd() / ".env"]
    seen_paths: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen_paths or not path.exists():
            continue
        seen_paths.add(resolved)
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            key = name.strip()
            if key not in _RAG_ENV_KEYS:
                continue
            parts = shlex.split(value, comments=True)
            values[key] = " ".join(parts)
    for key in _RAG_ENV_KEYS:
        if key in os.environ and os.environ[key].strip():
            values[key] = os.environ[key].strip()
    return values


def estimate_tokens(text: str) -> int:
    """Estimate token count using tiktoken when available or a calibrated Vietnamese heuristic."""
    global _TIKTOKEN_ENC, _TIKTOKEN_CHECKED
    stripped = (text or "").strip()
    if not stripped:
        return 0
    if not _TIKTOKEN_CHECKED:
        _TIKTOKEN_CHECKED = True
        try:
            import tiktoken  # type: ignore

            _TIKTOKEN_ENC = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _TIKTOKEN_ENC = None
    if _TIKTOKEN_ENC is not None:
        return len(_TIKTOKEN_ENC.encode(stripped))

    total = 0
    for tok in re.findall(r"\w+|[^\w\s]", stripped, flags=re.UNICODE):
        if not tok[0].isalnum():
            total += 1
        elif tok.isascii() and len(tok) <= 5:
            total += 1
        else:
            total += max(1, round(len(tok) / 3.5))
    return total


def load_documents(path: Path) -> list[dict]:
    documents = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(documents, list):
        raise ValueError("Documents must be a JSON list")
    seen = set()
    for doc in documents:
        key = doc["document_id"]
        if key in seen:
            raise ValueError(f"Duplicate document_id: {key}")
        seen.add(key)
        if not doc["title"].strip() or not doc["text"].strip():
            raise ValueError(f"{key}: missing title/text")
        if not doc["source_asset_ids"]:
            raise ValueError(f"{key}: missing source assets")
        if doc.get("review_status") not in {"verified", "needs_review"}:
            raise ValueError(f"{key}: invalid review_status")
    return documents


def split_text(text, max_chars=1600):
    """Keep original paragraph boundaries and split long blocks at whitespace."""
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        paragraph = paragraph.strip()
        while len(paragraph) > max_chars:
            cut = paragraph.rfind(" ", 0, max_chars + 1)
            if cut < 1:
                cut = max_chars
            yield paragraph[:cut].strip()
            paragraph = paragraph[cut:].strip()
        if paragraph:
            yield paragraph


def _split_long_unit_by_tokens(unit: str, chunk_size_tokens: int) -> list[str]:
    """Split a paragraph that exceeds chunk_size_tokens by sentences, then words."""
    if estimate_tokens(unit) <= chunk_size_tokens:
        return [unit]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", unit) if s.strip()]
    pieces: list[str] = []
    for sent in sentences:
        if estimate_tokens(sent) <= chunk_size_tokens:
            pieces.append(sent)
            continue
        words = sent.split()
        buf: list[str] = []
        for w in words:
            candidate = " ".join(buf + [w])
            if buf and estimate_tokens(candidate) > chunk_size_tokens:
                pieces.append(" ".join(buf))
                buf = [w]
            else:
                buf.append(w)
        if buf:
            pieces.append(" ".join(buf))
    return pieces


def _tail_overlap_sentences(chunk_text: str, overlap_tokens: int, chunk_size_tokens: int) -> list[str]:
    """Select trailing sentences from the previous chunk up to overlap_tokens."""
    if overlap_tokens <= 0:
        return []
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", chunk_text.strip()) if s.strip()]
    if len(sentences) <= 1:
        return []
    selected: list[str] = []
    # Leave room for new content so overlap never consumes the whole chunk.
    budget = min(overlap_tokens, max(1, chunk_size_tokens // 2))
    for sent in reversed(sentences[1:]):
        candidate = " ".join([sent] + selected)
        if estimate_tokens(candidate) <= budget:
            selected.insert(0, sent)
        else:
            break
    return selected


def split_text_by_tokens(
    text: str,
    chunk_size_tokens: int = 500,
    chunk_overlap_tokens: int = 80,
) -> list[str]:
    """Split text into token-bounded chunks preserving headings, paragraphs, and sentence overlap."""
    if chunk_size_tokens < 1:
        raise ValueError("chunk_size_tokens phải >= 1.")
    if chunk_overlap_tokens < 0 or chunk_overlap_tokens >= chunk_size_tokens:
        raise ValueError("chunk_overlap_tokens phải trong khoảng [0, chunk_size_tokens).")

    raw_paragraphs = [p.strip() for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    if not raw_paragraphs:
        return []

    # Merge short standalone heading lines with the following paragraph.
    paragraphs: list[str] = []
    i = 0
    while i < len(raw_paragraphs):
        para = raw_paragraphs[i]
        is_short_heading = (
            "\n" not in para
            and len(para) < 100
            and not para.endswith((".", "?", "!", "…", ":"))
        )
        if is_short_heading and i + 1 < len(raw_paragraphs):
            paragraphs.append(f"{para}\n{raw_paragraphs[i + 1]}")
            i += 2
        else:
            paragraphs.append(para)
            i += 1

    # Flatten into units <= chunk_size_tokens, keeping paragraph boundaries via tuples (text, is_para_start)
    units: list[tuple[str, bool]] = []
    for para in paragraphs:
        sub_units = _split_long_unit_by_tokens(para, chunk_size_tokens)
        for idx, sub in enumerate(sub_units):
            units.append((sub, idx == 0))

    chunks: list[str] = []
    current_parts: list[tuple[str, bool]] = []

    def join_parts(parts: list[tuple[str, bool]]) -> str:
        out = []
        for idx, (part_text, is_para) in enumerate(parts):
            if idx == 0:
                out.append(part_text)
            elif is_para:
                out.append("\n\n" + part_text)
            else:
                out.append(" " + part_text)
        return "".join(out).strip()

    for unit_text, is_para in units:
        if not current_parts:
            current_parts.append((unit_text, True))
            continue
        candidate = join_parts(current_parts + [(unit_text, is_para)])
        if estimate_tokens(candidate) <= chunk_size_tokens:
            current_parts.append((unit_text, is_para))
        else:
            prev_text = join_parts(current_parts)
            chunks.append(prev_text)
            overlap_sents = _tail_overlap_sentences(prev_text, chunk_overlap_tokens, chunk_size_tokens)
            overlap_parts = [(s, False) for s in overlap_sents]
            if overlap_parts and estimate_tokens(join_parts(overlap_parts + [(unit_text, is_para)])) <= chunk_size_tokens:
                current_parts = overlap_parts + [(unit_text, is_para)]
            else:
                current_parts = [(unit_text, True)]

    if current_parts:
        chunks.append(join_parts(current_parts))
    return chunks


def ocr_search_text(text):
    """Remove very short OCR noise and group sparse lines for review search only.

    Raw text remains in the source document. This does not fix column order.
    """
    groups = []
    current = []
    size = 0
    for block in re.split(r"\n\s*\n", text.strip()):
        block = " ".join(block.split())
        if sum(c.isalpha() for c in block) < 6 or len(block.split()) < 2:
            continue
        if current and size + len(block) > 1100:
            groups.append(" ".join(current))
            current, size = [], 0
        current.append(block)
        size += len(block) + 1
    if current:
        groups.append(" ".join(current))
    return "\n\n".join(groups)


def _load_catalog_metadata(metadata_dir: Path) -> tuple[dict[str, dict], dict[str, dict]]:
    topics_path = metadata_dir / "topics.json"
    groups_path = metadata_dir / "groups.json"
    if not topics_path.exists() or not groups_path.exists():
        return {}, {}
    topics = {t["id"]: t for t in json.loads(topics_path.read_text(encoding="utf-8"))}
    groups = {g["id"]: g for g in json.loads(groups_path.read_text(encoding="utf-8"))}
    return topics, groups


def build_chunks(
    documents: list[dict],
    include_drafts: bool = False,
    chunk_size_tokens: int | None = None,
    chunk_overlap_tokens: int | None = None,
    topic_meta: dict[str, dict] | None = None,
    group_meta: dict[str, dict] | None = None,
) -> list[dict]:
    chunks = []
    for doc in documents:
        if doc.get("review_status") != "verified" and not include_drafts:
            continue
        tids = doc.get("topic_ids") or ([doc["topic_id"]] if doc.get("topic_id") else [])
        # Unassigned photos stay in the review queue, not in retrieval.
        if not tids:
            continue
        is_unverified_ocr = doc.get("review_status") != "verified" and bool(doc.get("ocr_status"))
        text = ocr_search_text(doc["text"]) if is_unverified_ocr else doc["text"]
        primary_topic = doc.get("topic_id") or tids[0]
        t_info = (topic_meta or {}).get(primary_topic, {})
        g_info = (group_meta or {}).get(t_info.get("group_id", ""), {})

        if chunk_size_tokens is not None:
            overlap = 80 if chunk_overlap_tokens is None else chunk_overlap_tokens
            pieces = split_text_by_tokens(text, chunk_size_tokens=chunk_size_tokens, chunk_overlap_tokens=overlap)
        else:
            pieces = list(split_text(text))

        for index, paragraph in enumerate(pieces, 1):
            row = {
                "chunk_id": f"{doc['document_id']}_v{doc['version']}_{index:03d}",
                "document_id": doc["document_id"],
                "topic_id": primary_topic,
                "topic_ids": tids,
                "exhibit_id": doc.get("exhibit_id"),
                "title": doc["title"],
                "language": doc["language"],
                "text": paragraph,
                "token_count": estimate_tokens(paragraph),
                "source_asset_ids": doc["source_asset_ids"],
                "source_filenames": doc["source_filenames"],
                "version": doc["version"],
                "review_status": doc.get("review_status", "needs_review"),
                "ocr_status": doc.get("ocr_status"),
            }
            if t_info.get("title"):
                row["topic_title"] = t_info["title"]
            if g_info.get("title"):
                row["group_title"] = g_info["title"]
            chunks.append(row)
    return chunks


def build_catalog_chunks(topics: list[dict], assets: list[dict], links: list[dict]) -> list[dict]:
    """Index every topic's catalog text without changing its review status."""
    asset_by_id = {asset["id"]: asset for asset in assets}
    links_by_topic: dict[str, list[dict]] = {}
    for link in links:
        links_by_topic.setdefault(link["topic_id"], []).append(link)
    chunks = []
    for topic in topics:
        topic_id = topic["id"]
        related = sorted(
            links_by_topic.get(topic_id, []),
            key=lambda link: (link["sort_order"], link["asset_id"]),
        )
        if not related:
            raise ValueError(f"{topic_id}: missing source assets")
        asset_ids = [link["asset_id"] for link in related]
        if len(asset_ids) != len(set(asset_ids)) or any(asset_id not in asset_by_id for asset_id in asset_ids):
            raise ValueError(f"{topic_id}: invalid source assets")
        title = topic["title"].strip()
        summary = topic["summary"].strip()
        notes = topic["materials_notes"].strip()
        if not title or not summary:
            raise ValueError(f"{topic_id}: missing catalog title or summary")
        text = "\n\n".join(part for part in [summary, notes] if part)
        chunks.append({
            "chunk_id": f"CATALOG_{topic_id}_v1_001",
            "document_id": f"CATALOG_{topic_id}",
            "topic_id": topic_id,
            "topic_ids": [topic_id],
            "exhibit_id": None,
            "title": title,
            "language": "vi",
            "text": text,
            "token_count": estimate_tokens(text),
            "source_asset_ids": asset_ids,
            "source_filenames": [asset_by_id[asset_id]["original_filename"] for asset_id in asset_ids],
            "source_reference": topic["source_reference"],
            "source_type": "catalog_metadata",
            "version": 1,
            "review_status": topic["review_status"],
            "ocr_status": None,
        })
    return chunks


def main():
    env = load_rag_env()
    default_chunk_size = int(env["RAG_CHUNK_SIZE_TOKENS"])
    default_overlap = int(env["RAG_CHUNK_OVERLAP_TOKENS"])

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review", action="store_true", help="Build a separate unverified OCR review index")
    mode.add_argument("--catalog", action="store_true", help="Build all topic metadata as a separate review-only index")
    parser.add_argument("--chunk-size", type=int, default=default_chunk_size, help="Target chunk size in tokens")
    parser.add_argument("--chunk-overlap", type=int, default=default_overlap, help="Overlap between adjacent chunks in tokens")
    args = parser.parse_args()

    metadata = ROOT / "Dataset/metadata"
    if args.catalog:
        topics = json.loads((metadata / "topics.json").read_text(encoding="utf-8"))
        assets = json.loads((metadata / "assets.json").read_text(encoding="utf-8"))
        links = json.loads((metadata / "topic_assets.json").read_text(encoding="utf-8"))
        chunks = build_catalog_chunks(topics, assets, links)
        filename = "catalog_chunks.json"
    else:
        documents = load_documents(ROOT / "Dataset/curated/documents.json")
        if args.review:
            drafts = load_documents(ROOT / "Dataset/ocr/draft_documents.json")
            ids = {d["document_id"] for d in documents}
            covered = {a for d in documents if d.get("review_status") == "verified" for a in d["source_asset_ids"]}
            documents += [d for d in drafts if d["document_id"] not in ids and not covered.intersection(d["source_asset_ids"])]
        topic_meta, group_meta = _load_catalog_metadata(metadata)
        chunks = build_chunks(
            documents,
            include_drafts=args.review,
            chunk_size_tokens=args.chunk_size,
            chunk_overlap_tokens=args.chunk_overlap,
            topic_meta=topic_meta,
            group_meta=group_meta,
        )
        filename = "review_chunks.json" if args.review else "chunks.json"
    output = ROOT / "Dataset/processed" / filename
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(".tmp")
    temp.write_text(json.dumps(chunks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(output)
    print(f"Chunks: {len(chunks)}; topics: {len({t for c in chunks for t in c['topic_ids']})}; chunk_size_tokens={args.chunk_size}; overlap={args.chunk_overlap}")
    print("CATALOG REVIEW ONLY" if args.catalog else "REVIEW INDEX: OCR corpus, check each chunk review_status" if args.review else "VERIFIED DOCUMENTS ONLY")
    print(output)


if __name__ == "__main__":
    main()
