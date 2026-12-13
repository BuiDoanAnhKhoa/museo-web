import json
import tempfile
import unittest
from pathlib import Path

from app.services.rag.ingestion import (
    build_catalog_chunks,
    build_chunks,
    estimate_tokens,
    load_documents,
    load_rag_env,
    ocr_search_text,
    split_text,
    split_text_by_tokens,
)
from app.services.rag.retrieval import bm25_search_chunks, fold_vietnamese, search_chunks
from scripts.import_reviewed import validate
from scripts.ocr_dataset import parse_tsv


def document(**changes):
    row = {
        "document_id": "D",
        "topic_id": "T1",
        "topic_ids": ["T1", "T2"],
        "exhibit_id": None,
        "title": "Title",
        "language": "vi",
        "text": "Văn bản thứ nhất.\n\nVăn bản thứ hai.",
        "source_asset_ids": ["A"],
        "source_filenames": ["A.JPG"],
        "version": 1,
        "review_status": "verified",
        "review_notes": "Checked against source.",
    }
    row.update(changes)
    return row


class PipelineTests(unittest.TestCase):
    def test_all_topics_catalog_is_searchable_without_promoting_review_status(self):
        root = Path(__file__).resolve().parents[3] / "Dataset/metadata"
        topics = json.loads((root / "topics.json").read_text())
        assets = json.loads((root / "assets.json").read_text())
        links = json.loads((root / "topic_assets.json").read_text())
        chunks = build_catalog_chunks(topics, assets, links)
        self.assertEqual({c["topic_id"] for c in chunks}, {t["id"] for t in topics})
        self.assertTrue(all(c["review_status"] == "needs_review" for c in chunks))
        for topic in topics:
            self.assertTrue(search_chunks(topic["title"], chunks, topic_id=topic["id"]))

    def test_verified_boundary_and_review_flag(self):
        docs = [document(), document(document_id="D2", review_status="needs_review")]
        self.assertEqual(len(build_chunks(docs)), 2)
        self.assertEqual(len(build_chunks(docs, include_drafts=True)), 4)
        self.assertEqual(build_chunks(docs)[0]["source_asset_ids"], ["A"])

    def test_ocr_noise_grouping_preserves_raw_and_verified(self):
        raw = "x\n\n---\n\nNam Thổ Sơn\n\nthuộc văn hóa Chăm."
        self.assertEqual(ocr_search_text(raw), "Nam Thổ Sơn thuộc văn hóa Chăm.")
        doc = document(text=raw, ocr_status="text_detected", review_status="needs_review")
        self.assertEqual(len(build_chunks([doc], True)), 1)
        self.assertEqual(doc["text"], raw)
        self.assertEqual(len(build_chunks([document(text=raw, ocr_status="text_detected")])), 4)

    def test_shared_topic_search(self):
        chunks = build_chunks([document()])
        self.assertEqual(len(search_chunks("văn bản", chunks, topic_id="T2")), 2)
        self.assertEqual(search_chunks("văn bản", chunks, topic_id="T3"), [])
        self.assertEqual(search_chunks("văn bản", chunks, top_k=0), [])

    def test_unassigned_not_indexed(self):
        self.assertEqual(build_chunks([document(topic_id=None, topic_ids=[])], True), [])

    def test_split_long_text_without_loss(self):
        text = " ".join(["kiến thức"] * 500)
        pieces = list(split_text(text, 100))
        self.assertTrue(all(len(p) <= 100 for p in pieces))
        self.assertEqual(" ".join(pieces), text)

    def test_token_chunking_heading_and_overlap(self):
        sentences = [
            f"Đây là câu lịch sử số {i} về Bảo tàng Đà Nẵng và Thành Điện Hải năm 1858."
            for i in range(1, 35)
        ]
        text = "Kháng chiến chống liên quân Pháp - Tây Ban Nha\n\n" + " ".join(sentences)
        pieces = split_text_by_tokens(text, chunk_size_tokens=150, chunk_overlap_tokens=40)
        self.assertGreaterEqual(len(pieces), 2)
        self.assertTrue(all(estimate_tokens(p) <= 150 for p in pieces))
        self.assertIn("Kháng chiến chống liên quân Pháp", pieces[0])
        # Adjacent chunk should overlap with trailing sentence from previous chunk.
        prev_last_sentence = pieces[0].split(". ")[-1].strip()
        self.assertIn(prev_last_sentence, pieces[1])

    def test_build_chunks_with_token_size_and_metadata(self):
        docs = [document(text=" ".join(["Lịch sử Đà Nẵng thời kỳ kháng chiến."] * 60))]
        topic_meta = {"T1": {"id": "T1", "title": "Chủ đề thử nghiệm", "group_id": "G1"}}
        group_meta = {"G1": {"id": "G1", "title": "Nhóm thử nghiệm"}}
        chunks = build_chunks(
            docs,
            chunk_size_tokens=120,
            chunk_overlap_tokens=25,
            topic_meta=topic_meta,
            group_meta=group_meta,
        )
        self.assertGreaterEqual(len(chunks), 2)
        self.assertEqual(chunks[0]["topic_title"], "Chủ đề thử nghiệm")
        self.assertEqual(chunks[0]["group_title"], "Nhóm thử nghiệm")
        self.assertTrue(all(c["token_count"] <= 120 for c in chunks))

    def test_load_rag_env_reads_chunk_size(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            env.write_text("RAG_CHUNK_SIZE_TOKENS=500\nRAG_CHUNK_OVERLAP_TOKENS=80\n", encoding="utf-8")
            cfg = load_rag_env(env)
            self.assertEqual(cfg["RAG_CHUNK_SIZE_TOKENS"], "500")
            self.assertEqual(cfg["RAG_CHUNK_OVERLAP_TOKENS"], "80")

    def test_bm25_supports_accented_and_unaccented_queries(self):
        self.assertEqual(fold_vietnamese("Đà Nẵng — Thành Điện Hải"), "da nang — thanh dien hai")
        chunks = [
            {"chunk_id": "C1", "topic_id": "T1", "title": "Thành Điện Hải", "text": "Súng thần công thời Nguyễn tại Đà Nẵng."},
            {"chunk_id": "C2", "topic_id": "T2", "title": "Văn hóa Sa Huỳnh", "text": "Mộ chum di chỉ Tam Mỹ."},
        ]
        res = bm25_search_chunks("sung than cong thanh dien hai", chunks, top_k=2)
        self.assertEqual(res[0]["chunk"]["chunk_id"], "C1")

    def test_existing_paragraph_ids(self):
        self.assertEqual([c["chunk_id"] for c in build_chunks([document()])], ["D_v1_001", "D_v1_002"])

    def test_duplicate_documents_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "documents.json"
            p.write_text(json.dumps([document(), document()]))
            with self.assertRaises(ValueError):
                load_documents(p)

    def test_ocr_preserves_quoted_words(self):
        tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        tsv += '5\t1\t1\t1\t1\t1\t0\t0\t10\t10\t90\t"Sa\n'
        tsv += '5\t1\t1\t1\t1\t2\t10\t0\t10\t10\t80\tHuỳnh"\n'
        text, words = parse_tsv(tsv)
        self.assertEqual(text, '"Sa Huỳnh"')
        self.assertEqual(len(words), 2)

    def test_review_validation(self):
        assets = {"A": {"original_filename": "A.JPG"}}
        topics = {"T1", "T2"}
        links = {("T1", "A"), ("T2", "A")}
        self.assertEqual(validate(document(), assets, topics, links)["document_id"], "D")
        for changes in [
            {"review_status": "needs_review"},
            {"language": "und"},
            {"source_filenames": ["other.JPG"]},
            {"topic_id": "unknown"},
        ]:
            with self.assertRaises(ValueError):
                validate(document(**changes), assets, topics, links)


if __name__ == "__main__":
    unittest.main()
