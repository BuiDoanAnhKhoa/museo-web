import json

from app.services.rag.answer import NO_EVIDENCE, answer_question
from scripts.build_embeddings import build_index


class FakeDUTClient:
    def __init__(self, rerank_score=0.9):
        self.rerank_score = rerank_score

    def embed(self, texts):
        return [[1.0] + [0.0] * 1023 for _ in texts]

    def rerank(self, question, texts):
        return [{"index": i, "score": self.rerank_score - i * 0.1} for i in range(len(texts))]


def test_chat_requires_server_keys_and_rejects_bad_request(context, monkeypatch):
    client = context["client"]
    assert client.post("/api/v1/chat", json={"question": "Bàu Dũ là gì?"}).status_code == 503
    context["settings"].gemini_api_key = "test-key"
    # Missing DUT_AI_API_KEY should also return 503 clearly
    assert client.post("/api/v1/chat", json={"question": "Bàu Dũ là gì?"}).status_code == 503
    context["settings"].dut_ai_api_key = "test-dut-key"

    assert client.post("/api/v1/chat", json={"question": "a"}).status_code == 422
    assert client.post("/api/v1/chat", json={"question": "Bàu Dũ là gì?", "topic_id": "bad"}).status_code == 422

    monkeypatch.setattr(
        "app.api.chat.answer_question",
        lambda *args, **kwargs: {"answer": NO_EVIDENCE, "answered": False, "sources": []},
    )
    response = client.post("/api/v1/chat", json={"question": "Bàu Dũ là gì?", "topic_id": "TOPIC001"})
    assert response.status_code == 200
    assert response.json() == {"answer": NO_EVIDENCE, "answered": False, "sources": []}


def test_answer_uses_only_verified_chunks_and_returns_backend_sources(tmp_path):
    processed = tmp_path / "processed"
    processed.mkdir()
    chunks_path = processed / "chunks.json"
    index_path = processed / "verified_embeddings.json"
    chunks_path.write_text(
        json.dumps(
            [
                {
                    "chunk_id": "DOC1_v1_001",
                    "topic_id": "TOPIC005",
                    "topic_ids": ["TOPIC005"],
                    "title": "Bàu Dũ",
                    "text": "Người cổ sống bằng săn bắt và hái lượm.",
                    "source_asset_ids": ["asset-1"],
                    "source_filenames": ["IMG_8798.JPG"],
                    "review_status": "verified",
                },
                {
                    "chunk_id": "DRAFT_v1_001",
                    "topic_id": "TOPIC005",
                    "topic_ids": ["TOPIC005"],
                    "title": "Bản nháp",
                    "text": "Thông tin chưa xác minh.",
                    "source_asset_ids": ["asset-2"],
                    "source_filenames": ["DRAFT.JPG"],
                    "review_status": "needs_review",
                },
            ]
        ),
        encoding="utf-8",
    )
    fake_dut = FakeDUTClient(rerank_score=0.85)
    build_index(chunks_path, index_path, fake_dut)

    prompts = []

    def fake_generate(prompt):
        prompts.append(prompt)
        return "Người cổ sống bằng săn bắt và hái lượm [DOC1_v1_001]."

    result = answer_question(
        "Người cổ sống bằng gì?",
        "TOPIC005",
        tmp_path,
        "test-key",
        "test-model",
        generator=fake_generate,
        dut_client=fake_dut,
    )
    assert result["answered"] is True
    assert result["sources"][0]["chunk_id"] == "DOC1_v1_001"
    assert result["sources"][0]["image_urls"] == ["/api/v1/assets/asset-1/file"]
    assert "Thông tin chưa xác minh" not in prompts[0]

    # Topic without chunks -> NO_EVIDENCE without calling LLM
    assert (
        answer_question(
            "Người cổ sống bằng gì?",
            "TOPIC006",
            tmp_path,
            "test-key",
            "test-model",
            generator=fake_generate,
            dut_client=fake_dut,
        )["answered"]
        is False
    )
    assert len(prompts) == 1

    # Low rerank score below threshold -> NO_EVIDENCE without calling LLM
    low_dut = FakeDUTClient(rerank_score=0.01)
    assert (
        answer_question(
            "Giá vé vào cửa?",
            "TOPIC005",
            tmp_path,
            "test-key",
            "test-model",
            generator=fake_generate,
            dut_client=low_dut,
            min_rerank_score=0.05,
        )["answered"]
        is False
    )
    assert len(prompts) == 1
