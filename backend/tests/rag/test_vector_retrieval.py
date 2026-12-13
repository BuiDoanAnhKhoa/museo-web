import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from app.services.rag.dut_client import DUTClient, normalize
from app.services.rag.vector_retrieval import (
    EMBEDDED_FIELD_CONTEXTUAL,
    VectorRetriever,
    build_embedding_text,
)
from scripts.build_embeddings import build_index
from scripts.evaluate_vector_retrieval import evaluate


class FakeClient:
    def embed(self, texts):
        return [[1.0] + [0.0] * 1023 for _ in texts]

    def rerank(self, question, texts):
        return [{"index": i, "score": float(i)} for i in reversed(range(len(texts)))]


class VectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / "chunks.json"
        self.output = Path(self.temp.name) / "index.json"
        self.rows = [
            {
                "chunk_id": "A",
                "title": "Alpha Title",
                "topic_title": "Topic 1",
                "group_title": "Group 1",
                "text": "alpha",
                "review_status": "verified",
                "topic_id": "T1",
            },
            {
                "chunk_id": "B",
                "title": "Beta Title",
                "topic_title": "Topic 2",
                "group_title": "Group 1",
                "text": "beta",
                "review_status": "verified",
                "topic_id": "T2",
            },
            {
                "chunk_id": "C",
                "title": "Draft Title",
                "text": "draft",
                "review_status": "needs_review",
                "topic_id": "T1",
            },
        ]
        self.source.write_text(json.dumps(self.rows))
        self.client = FakeClient()
        build_index(self.source, self.output, self.client)

    def retriever(self):
        return VectorRetriever(self.source, self.output, self.client)

    def test_contextual_embedding_text_and_index_metadata(self):
        formatted = build_embedding_text(self.rows[0], include_context=True)
        self.assertIn("Chủ đề: Topic 1 (T1)", formatted)
        self.assertIn("Nhóm: Group 1", formatted)
        self.assertIn("Tiêu đề: Alpha Title", formatted)
        self.assertIn("Nội dung: alpha", formatted)
        index_data = json.loads(self.output.read_text())
        self.assertEqual(index_data["embedded_field"], EMBEDDED_FIELD_CONTEXTUAL)

    def test_verified_only_topic_filter_and_mapping(self):
        r = self.retriever()
        candidates = r.retrieve("question")
        self.assertEqual([x["chunk"]["chunk_id"] for x in candidates], ["A", "B"])
        reranked = r.rerank("question", candidates)
        self.assertEqual(reranked[0]["chunk"]["chunk_id"], "B")
        self.assertEqual(r.retrieve("question", "T1")[0]["chunk"]["chunk_id"], "A")
        with patch.object(self.client, "embed", side_effect=AssertionError("unexpected API")):
            self.assertEqual(r.retrieve("question", "unknown"), [])

    def test_hybrid_rrf_boosts_keyword_match_and_caches_query(self):
        r = self.retriever()
        with patch.object(self.client, "embed", wraps=self.client.embed) as embed_spy:
            candidates = r.retrieve("beta", hybrid_alpha=0.5)
            self.assertEqual(candidates[0]["chunk"]["chunk_id"], "B")
            self.assertGreater(candidates[0]["bm25"], 0.0)
            # Second identical query should hit in-memory LRU cache without calling embed again.
            r.retrieve("beta", hybrid_alpha=0.5)
            self.assertEqual(embed_spy.call_count, 1)

    def test_rerank_includes_title_in_text(self):
        r = self.retriever()
        candidates = r.retrieve("alpha")
        captured = []
        with patch.object(self.client, "rerank", side_effect=lambda q, texts: captured.extend(texts) or [{"index": 0, "score": 0.9}, {"index": 1, "score": 0.1}]):
            r.rerank("alpha", candidates, top_k=2)
        self.assertTrue(captured[0].startswith("Alpha Title\n"))

    def test_review_index_requires_explicit_opt_in(self):
        output = Path(self.temp.name) / "review.json"
        build_index(self.source, output, self.client, review=True)
        with self.assertRaises(ValueError):
            VectorRetriever(self.source, output, self.client)
        r = VectorRetriever(self.source, output, self.client, review=True)
        self.assertEqual(len(r.chunks), 3)
        self.assertEqual(len(self.retriever().chunks), 2)

    def test_resume_after_partial_failure_and_context_cache_isolation(self):
        output = Path(self.temp.name) / "resume.json"
        calls = []

        def interrupted(texts):
            calls.extend(texts)
            if any("beta" in t for t in texts):
                raise RuntimeError("offline")
            return FakeClient().embed(texts)

        with patch.object(self.client, "embed", side_effect=interrupted):
            with self.assertRaises(RuntimeError):
                build_index(self.source, output, self.client, batch_size=1)
        self.assertFalse(output.exists())
        calls.clear()

        def resumed(texts):
            calls.extend(texts)
            return FakeClient().embed(texts)

        with patch.object(self.client, "embed", side_effect=resumed):
            build_index(self.source, output, self.client, batch_size=1)
        self.assertEqual(len(calls), 1)
        self.assertIn("beta", calls[0])

        # Switching include_context=False must NOT reuse contextual_v1 cache.
        calls.clear()
        with patch.object(self.client, "embed", side_effect=resumed):
            build_index(self.source, output, self.client, batch_size=8, force=True, include_context=False)
        self.assertEqual(calls, ["alpha", "beta"])

    def test_cached_vectors_reused(self):
        with patch.object(self.client, "embed", side_effect=AssertionError("network")):
            build_index(self.source, self.output, self.client, force=True)

    def test_stale_source_rejected(self):
        self.source.write_text(self.source.read_text() + " ")
        with self.assertRaises(ValueError):
            self.retriever()

    def test_duplicate_or_missing_record_rejected(self):
        data = json.loads(self.output.read_text())
        data["records"][1] = data["records"][0]
        self.output.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.retriever()

    def test_build_refuses_overwrite_and_failure_preserves_index(self):
        original = self.output.read_bytes()
        with self.assertRaises(ValueError):
            build_index(self.source, self.output, self.client)
        self.output.with_suffix(".cache.json").unlink()
        with patch.object(self.client, "embed", side_effect=RuntimeError("offline")):
            with self.assertRaises(RuntimeError):
                build_index(self.source, self.output, self.client, force=True)
        self.assertEqual(self.output.read_bytes(), original)

    def test_invalid_vectors(self):
        for vector in ([0] * 1024, [1] * 3, [float("nan")] * 1024):
            with self.assertRaises(ValueError):
                normalize(vector)

    def test_client_response_validation_and_retry(self):
        client = DUTClient("test", max_retries=3)
        with patch.object(client, "_post", return_value=[]):
            with self.assertRaises(ValueError):
                client.embed(["text"])
        for response in (
            [{"index": 0, "score": 1}, {"index": 0, "score": 2}],
            [{"index": 3, "score": 1}],
            [{"index": 0, "score": float("nan")}],
        ):
            with patch.object(client, "_post", return_value=response):
                with self.assertRaises(ValueError):
                    client.rerank("q", ["a", "b"])

        # Test retry backoff on transient URLError followed by success
        class FakeResp:
            def __init__(self, payload):
                self.payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(self.payload).encode("utf-8")

        attempts = {"n": 0}

        def fake_open(req, timeout=120):
            attempts["n"] += 1
            if attempts["n"] < 2:
                raise URLError("temporary")
            return FakeResp([[1.0] + [0.0] * 1023])

        class FakeOpener:
            def open(self, req, timeout=120):
                return fake_open(req, timeout)

        with patch("app.services.rag.dut_client.build_opener", return_value=FakeOpener()), patch(
            "app.services.rag.dut_client.time.sleep"
        ):
            vecs = client.embed(["hello"])
            self.assertEqual(len(vecs), 1)
            self.assertEqual(attempts["n"], 2)

    def test_evaluation_denominator_excludes_unanswerable(self):
        questions = [
            {"id": "Q1", "question": "alpha", "answerable": True, "expected_chunk_ids": ["B"]},
            {"id": "Q2", "question": "unknown", "answerable": False, "expected_chunk_ids": []},
        ]
        report = evaluate(self.retriever(), questions)
        self.assertEqual(report["answerable_count"], 1)
        self.assertEqual(report["stats"]["reranking"]["hit_at_1"], 1)
        self.assertEqual(report["stats"]["embedding"]["hit_at_1"], 0)
        self.assertIn("hybrid", report["stats"])

    def test_native_endpoints_accept_openai_base_url(self):
        for base in (
            "https://textembedding.dutai.io.vn",
            "https://textembedding.dutai.io.vn/",
            "https://textembedding.dutai.io.vn/v1",
            "https://textembedding.dutai.io.vn/v1/",
        ):
            client = DUTClient("test", base)
            self.assertEqual(client.base_url + "/embed", "https://textembedding.dutai.io.vn/embed")
            self.assertEqual(client.base_url + "/rerank", "https://textembedding.dutai.io.vn/rerank")

    def test_environment_overrides_file(self):
        env = Path(self.temp.name) / ".env"
        env.write_text('DUT_AI_API_KEY="file-key" # comment\n')
        with patch.dict("os.environ", {"DUT_AI_API_KEY": "env-key"}):
            self.assertEqual(DUTClient.from_env(env).api_key, "env-key")


if __name__ == "__main__":
    unittest.main()
