---
title: Museo — Bảo tàng Đà Nẵng
emoji: 🏛️
colorFrom: yellow
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Museo Web — Hướng Dẫn Thông Minh Bảo Tàng Đà Nẵng

Phiên bản Web chính thức (kèm Backend FastAPI + Hybrid RAG) của hệ thống **Museo — Bảo tàng Đà Nẵng**, tối ưu dung lượng (~45 MB cho toàn bộ 236 ảnh HD, 38 chủ đề và chỉ mục vector) để triển khai nhanh lên Cloud (Hugging Face Spaces / Render / Docker).

## Tính năng chính
- **Khám phá 5 nhóm / 38 chủ đề trưng bày** kèm bài thuyết minh lịch sử chi tiết và thư viện 236 ảnh tối ưu HD (phóng to toàn màn hình).
- **Trợ lý thuyết minh AI (Hybrid RAG):** kết hợp `BAAI/bge-m3` + BM25 tiếng Việt (có dấu và không dấu) + Cross-Encoder Reranking (DUT AI) + Google Gemini, hiển thị nguồn trích dẫn và ảnh minh chứng ngay trong khung chat.
- **Mở nhanh bằng mã QR:** hỗ trợ cả đường dẫn Web (`https://<domain>/topics/TOPIC005`) lẫn mã của ứng dụng Flutter (`museum://topic/TOPIC005`), kèm tùy chọn thêm vào màn hình chính (PWA) hoặc mở sang ứng dụng di động.

---

## Cách Deploy Cloud miễn phí (24/7, có HTTPS)

### Cách 1: Hugging Face Spaces (Khuyên dùng — Miễn phí 100%, 16 GB RAM, không cần thẻ)
1. Tạo tài khoản tại `https://huggingface.co` → bấm **New Space** → đặt tên (ví dụ `museo-danang`) → chọn **SDK: Docker (Blank)** → **Public**.
2. Push thư mục repo này lên GitHub (hoặc push thẳng lên Space):
   ```bash
   git init
   git add .
   git commit -m "Initial Museo Web cloud deployment"
   git branch -M main
   git remote add origin https://github.com/<USERNAME>/<TEN-REPO>.git
   git push -u origin main
   ```
   *(Để đẩy thẳng sang Hugging Face Space: thêm remote `https://huggingface.co/spaces/<HF_USER>/museo-danang` rồi `git push`.)*
3. Trên trang Space → vào tab **Settings → Variables and secrets → New secret**, thêm 2 khóa:
   - `GEMINI_API_KEY`
   - `DUT_AI_API_KEY`
   *(Tùy chọn thêm `ADMIN_API_KEY` nếu dùng API quản trị hiện vật.)*
4. Space tự build `Dockerfile` trong khoảng 2–3 phút → truy cập link **`https://<HF_USER>-museo-danang.hf.space`** trên bất kỳ máy tính hay điện thoại 4G nào!

### Cách 2: Render.com (Web Service — Docker)
1. Push thư mục này lên repo GitHub của bạn.
2. Vào `https://render.com` → **New → Blueprint** (hoặc **Web Service**) → chọn repo GitHub (đã có sẵn `render.yaml` và `Dockerfile`).
3. Điền `GEMINI_API_KEY` và `DUT_AI_API_KEY` trong mục **Environment Variables** → bấm **Deploy**.

---

## Chạy thử cục bộ (không cần Docker)
```bash
cp .env.example .env   # điền GEMINI_API_KEY và DUT_AI_API_KEY nếu muốn test Chat AI
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL="sqlite:///./museum.db"
alembic upgrade head
python -m scripts.import_dataset
uvicorn app.main:app --host 0.0.0.0 --port 8002 --reload
```
Mở `http://localhost:8002` trên trình duyệt.
