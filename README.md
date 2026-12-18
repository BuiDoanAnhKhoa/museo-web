# Museo — Web hướng dẫn tham quan Bảo tàng Đà Nẵng

- **Server chính (Self-hosted Ubuntu 24.04 PC + Docker Compose + Tailscale Funnel HTTPS):** https://khoa-pc.taild12349.ts.net
- **Bản dự phòng Cloud (Render Free Docker — chạy 24/7 khi PC tắt):** https://museo-danang.onrender.com

Museo là phiên bản web giúp khách tham quan Bảo tàng Đà Nẵng tra cứu thông tin trưng bày, xem ảnh hiện vật, tìm đường theo điểm mốc và đặt câu hỏi với trợ lý thuyết minh AI ngay trên trình duyệt điện thoại — không cần tải ứng dụng. Nếu muốn trải nghiệm ứng dụng di động, người dùng vẫn có thể chuyển sang ứng dụng Flutter Museo bất cứ lúc nào.

## Tính năng chính

- **Trưng bày theo chuyên đề:** 5 nhóm và 38 chủ đề xuyên suốt từ thiên nhiên, khảo cổ Sa Huỳnh – Champa đến lịch sử đấu tranh và đời sống văn hóa xứ Quảng, kèm 236 ảnh hiện vật đã tối ưu dung lượng cho mạng di động.
- **Trợ lý thuyết minh AI (RAG):** Hỏi đáp tiếng Việt dựa trên tư liệu đã rà soát của bảo tàng (BM25 + Vector Embedding + Reranking + Google Gemini), chống spam theo IP (`15 req/phút/IP`) và tự động kiểm tra toàn vẹn SHA-256 chỉ mục tại `/health/ready`.
- **Chỉ đường theo điểm mốc (`/navigate`):** Hệ thống dẫn đường theo đồ thị điểm mốc (`CP01`–`CP08`) bám sát sơ đồ 3 tầng Bảo tàng Đà Nẵng (phạm vi điểm mốc trong nhà, không dùng GPS).
- **Quản trị nội dung & Nhật ký kiểm toán (`/admin`):** Trang quản trị ẩn bảo vệ bằng `X-Admin-Key`, lưu lịch sử chỉnh sửa trong bảng `admin_audit_logs` (Alembic migration `0002`).
- **Tra cứu nhanh bằng mã QR:** Quét hoặc chia sẻ mã QR để mở thẳng trang của từng chủ đề trưng bày trên web, hỗ trợ song song định dạng liên kết của ứng dụng di động.

## Công nghệ & Kiến trúc triển khai

- **Giao diện Web:** HTML, CSS, JavaScript thuần (nhẹ, tương thích tốt trên trình duyệt máy tính và điện thoại).
- **Backend & API:** Python 3.12, FastAPI, SQLAlchemy, Alembic, SQLite.
- **Hỏi đáp tư liệu (RAG):** BM25 + Vector Embedding (`BAAI/bge-m3` qua DUT AI) + Reranking + Google Gemini.
- **Đóng gói & Vận hành:** Docker, Docker Compose (`docker-compose.yml`), healthcheck tự động (`/health/ready`), `restart: unless-stopped`.
- **Triển khai kép (Primary + Backup):**
  - **Primary (Self-hosted Linux PC):** Chạy bằng Docker Compose trên máy chủ Ubuntu 24.04 LTS, công khai HTTPS cố định qua **Tailscale Funnel** (không ngủ sau 15 phút như cloud miễn phí, khách dùng 4G truy cập trực tiếp không cần cài Tailscale).
  - **Backup (Cloud Render):** Triển khai tự động từ `Dockerfile` & `render.yaml` để dự phòng khi máy chủ cá nhân tắt.

## Chạy bằng Docker Compose (Khuyến nghị)

```bash
cp .env.example .env   # điền GEMINI_API_KEY, DUT_AI_API_KEY và ADMIN_API_KEY (không commit .env lên Git)
# Tùy chọn: nếu muốn Web gọi sang dịch vụ RAG Qdrant tốc độ cao (cổng 8003 trên máy chủ App/RAG),
# đặt RAG_SERVICE_URL=<URL_máy_chủ_RAG> trong .env (tự động dự phòng về RAG tích hợp nếu mất kết nối)
docker compose up -d --build
```

Kiểm tra trạng thái dịch vụ:

```bash
docker compose ps
curl -s http://localhost:7860/health/ready
```

Sau khi chạy xong, mở trình duyệt tại `http://localhost:7860`.

## Chạy thủ công bằng Python (không dùng Docker)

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
