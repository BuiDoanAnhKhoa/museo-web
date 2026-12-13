# Museo Web — Giao diện Web cho khách tham quan Bảo tàng Đà Nẵng

Bản Web nhẹ (HTML/CSS/ES Modules, không cần Node.js hay bước build) dành cho khách tham quan bảo tàng 1 lần: quét mã QR mở thẳng trình duyệt (iPhone Safari / Android Chrome / Desktop) để xem 38 chủ đề, ảnh gốc và hỏi đáp trợ lý AI RAG, kèm banner cài ứng dụng Flutter tùy chọn.

## Cách chạy cùng Backend FastAPI (1 cổng duy nhất — khuyên dùng)

Backend tự động phục vụ giao diện Web tại `/` và deep-link `/topics/TOPIC005` khi thư mục `web/` tồn tại:

```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8002 --reload
```

- Máy tính Linux: `http://localhost:8002`
- iPhone cùng mạng Wi-Fi: `http://<IP_LAN_CUA_MAY>:8002`
- Thử link QR trực tiếp: `http://localhost:8002/topics/TOPIC005`

## Chạy tách riêng (nếu triển khai Web độc lập trên CDN / Nginx / Vercel)

1. Điền domain Web vào `CORS_ORIGINS` trong `.env` của backend.
2. Đặt `window.MUSEO_API_BASE = "https://api.example.com"` (hoặc chạy cục bộ bằng `python3 -m http.server 8080` trong thư mục `web/`, mặc định tự trỏ về cổng `8002` cùng hostname).
