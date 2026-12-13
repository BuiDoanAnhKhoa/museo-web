# Museo — Web hướng dẫn tham quan Bảo tàng Đà Nẵng

**Trải nghiệm trực tiếp:** https://museo-danang.onrender.com

Museo là phiên bản web giúp khách tham quan Bảo tàng Đà Nẵng tra cứu thông tin trưng bày, xem ảnh hiện vật và đặt câu hỏi với trợ lý thuyết minh AI ngay trên trình duyệt điện thoại — không cần tải ứng dụng. Nếu muốn trải nghiệm đầy đủ hơn trên di động, người dùng vẫn có thể chuyển sang ứng dụng Museo bất cứ lúc nào.

## Tính năng chính

- **Trưng bày theo chuyên đề:** 5 nhóm và 38 chủ đề xuyên suốt từ thiên nhiên, khảo cổ Sa Huỳnh – Champa đến lịch sử đấu tranh và đời sống văn hóa xứ Quảng, kèm 236 ảnh hiện vật đã tối ưu dung lượng cho mạng di động.
- **Trợ lý thuyết minh AI:** Hỏi đáp tiếng Việt dựa trên tư liệu đã rà soát của bảo tàng (tìm kiếm kết hợp từ khóa + ngữ nghĩa, chấm điểm lại và tổng hợp câu trả lời), kèm gợi ý chủ đề và hình ảnh liên quan.
- **Tra cứu nhanh bằng mã QR:** Quét hoặc chia sẻ mã QR để mở thẳng trang của từng chủ đề trưng bày trên web, hỗ trợ song song định dạng liên kết của ứng dụng di động.

## Công nghệ sử dụng

- **Giao diện Web:** HTML, CSS, JavaScript thuần (nhẹ, tương thích tốt trên trình duyệt máy tính và điện thoại).
- **Backend & API:** Python 3.12, FastAPI, SQLAlchemy, Alembic, SQLite.
- **Hỏi đáp tư liệu (RAG):** BM25 + Vector Embedding + Reranking + Google Gemini.
- **Đóng gói:** Docker.

## Chạy thử trên máy cá nhân

```bash
cp .env.example .env   # điền GEMINI_API_KEY và DUT_AI_API_KEY để bật phần hỏi đáp AI
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL="sqlite:///./museum.db"
alembic upgrade head
python -m scripts.import_dataset
uvicorn app.main:app --host 0.0.0.0 --port 8002 --reload
```

Sau khi chạy xong, mở trình duyệt tại `http://localhost:8002`.
