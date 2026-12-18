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


def test_chat_proxies_to_external_rag_service_and_enriches_images(context):
    client = context["client"]
    settings = context["settings"]
    settings.rag_service_url = "http://rag:8003"

    calls = []

    def fake_ask_rag(base_url, payload, timeout=35.0):
        calls.append((base_url, payload, timeout))
        return {
            "answer": "Người cổ Bàu Dũ sinh sống bằng săn bắt và hái lượm.",
            "answered": True,
            "sources": [
                {"chunk_id": "c1", "topic_id": "TOPIC001", "topic_title": "Fallback title"},
                {"chunk_id": "c2", "topic_id": "TOPIC001", "topic_title": "Duplicate topic"},
            ],
        }

    client.app.state.rag_asker = fake_ask_rag
    resp = client.post("/api/v1/chat", json={"question": "Người cổ Bàu Dũ sống ra sao?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["answered"] is True
    assert len(calls) == 1
    assert calls[0][0] == "http://rag:8003"
    assert len(body["sources"]) == 1
    assert body["sources"][0]["topic_id"] == "TOPIC001"
    assert len(body["sources"][0]["image_urls"]) >= 1


def test_chat_falls_back_to_embedded_rag_when_external_service_unavailable(context, monkeypatch):
    from app.services.rag_client import RAGClientError

    client = context["client"]
    settings = context["settings"]
    settings.rag_service_url = "http://rag:8003"

    def broken_ask_rag(*args, **kwargs):
        raise RAGClientError(503, "Không kết nối được tới dịch vụ RAG ngoài.")

    client.app.state.rag_asker = broken_ask_rag

    # Without local keys -> returns 503 cleanly
    resp_err = client.post("/api/v1/chat", json={"question": "Bảo tàng có mấy tầng?"})
    assert resp_err.status_code == 503

    # With local keys -> seamlessly falls back to embedded RAG
    settings.gemini_api_key = "local-gemini"
    settings.dut_ai_api_key = "local-dut"
    monkeypatch.setattr(
        "app.api.chat.answer_question",
        lambda *args, **kwargs: {
            "answer": "Trả lời từ bộ RAG dự phòng.",
            "answered": True,
            "sources": [],
        },
    )
    resp_ok = client.post("/api/v1/chat", json={"question": "Bảo tàng có mấy tầng?"})
    assert resp_ok.status_code == 200
    assert resp_ok.json()["answer"] == "Trả lời từ bộ RAG dự phòng."


def test_mode_b_rerank_trims_rerank_input_only_and_supports_toggle(tmp_path):
    processed = tmp_path / "processed"
    processed.mkdir()
    chunks_path = processed / "chunks.json"
    index_path = processed / "verified_embeddings.json"
    long_text = "Bảo tàng Đà Nẵng lưu giữ nhiều hiện vật quý. " * 40 + "ĐỊA CHỈ CUỐI ĐOẠN 42 BẠCH ĐẰNG."
    chunks_path.write_text(
        json.dumps(
            [
                {
                    "chunk_id": "DOC_LONG_001",
                    "topic_id": "TOPIC001",
                    "topic_ids": ["TOPIC001"],
                    "title": "Tổng quan",
                    "text": long_text,
                    "source_asset_ids": ["asset-1"],
                    "source_filenames": ["IMG_001.JPG"],
                    "review_status": "verified",
                }
            ]
        ),
        encoding="utf-8",
    )

    rerank_inputs = []

    class SpyDUTClient(FakeDUTClient):
        def rerank(self, question, texts):
            rerank_inputs.extend(texts)
            return super().rerank(question, texts)

    spy_dut = SpyDUTClient(rerank_score=0.9)
    build_index(chunks_path, index_path, spy_dut)

    prompts = []
    result = answer_question(
        "Bảo tàng ở đâu?",
        "TOPIC001",
        tmp_path,
        "test-key",
        "test-model",
        generator=lambda p: prompts.append(p) or "Ở 42 Bạch Đằng [DOC_LONG_001].",
        dut_client=spy_dut,
        enable_rerank=True,
        rerank_candidates=5,
        rerank_max_chars=200,
    )
    assert result["answered"] is True
    assert len(rerank_inputs) == 1
    assert len(rerank_inputs[0]) <= 200
    # Full chunk text must still be passed to Gemini without losing end details
    assert "ĐỊA CHỈ CUỐI ĐOẠN 42 BẠCH ĐẰNG." in prompts[0]

    # When enable_rerank=False, DUT /rerank is skipped cleanly
    rerank_inputs.clear()
    result_fast = answer_question(
        "Bảo tàng ở đâu?",
        "TOPIC001",
        tmp_path,
        "test-key",
        "test-model",
        generator=lambda p: "Ở 42 Bạch Đằng [DOC_LONG_001].",
        dut_client=spy_dut,
        enable_rerank=False,
    )
    assert result_fast["answered"] is True
    assert rerank_inputs == []
