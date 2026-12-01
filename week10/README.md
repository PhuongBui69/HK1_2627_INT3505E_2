# Buổi 10 · Service Operation

## Bài 1 · Dockerfile và GitHub Actions

[Dockerfile](Dockerfile) cài dependency trong stage build, rồi chạy Gunicorn dưới UID 65532 ở stage runtime. [Workflow](../.github/workflows/week10-service-operation.yml) chạy pytest khi có pull request hoặc thay đổi liên quan trên `main`. Khi chạy trên `main`, job tiếp theo build image, kiểm tra `GET /readyz`, rồi push lên GHCR với tag là toàn bộ Git SHA của commit. Ví dụ định dạng tag là `ghcr.io/<owner>/<repo>:<40-ky-tu-git-sha>`. Workflow dùng `GITHUB_TOKEN` với quyền `packages: write` ở job publish.

Chạy lại smoke test từ thư mục gốc repo.

```bash
docker build -t soa-week10-api:local week10
export JWT_SECRET="$(openssl rand -hex 32)"
docker run --rm -d --name soa-week10-smoke -e JWT_SECRET \
  -p 127.0.0.1:18000:8000 soa-week10-api:local
curl --fail --retry 15 --retry-delay 1 --retry-all-errors http://127.0.0.1:18000/readyz
docker stop soa-week10-smoke
```

Xem [kết quả kiểm tra Docker và workflow](evidence/ci-local.txt). Lượt chạy trên GitHub và bước push GHCR diễn ra khi workflow được đưa lên `main` của repo GitHub.

## Bài 2 · Bảo vệ API có xác thực và CRUD

| Lớp bảo vệ | Bằng chứng từ curl |
| --- | --- |
| Talisman | HTTP trả `301` sang HTTPS. HTTPS có HSTS, CSP, `nosniff`, `DENY` và `Cache-Control: no-store` trên phản hồi đăng nhập. |
| JWT | Token thiếu, sai hoặc hết hạn trả `401`. Token hợp lệ được dùng để tạo bài viết với `201`. |
| Flask-Limiter | POST thứ 11 trong một phút của cùng người dùng trả `429` và `Retry-After`. Người dùng khác vẫn tạo được bài. Lần đăng nhập thứ sáu trong một phút từ cùng IP trả `429`. |
| Kiểm tra JSON | Sai kiểu hoặc có trường ngoài schema trả `400`. JSON đúng schema tạo được bài viết. |

Ứng dụng yêu cầu `JWT_SECRET` từ môi trường, xác minh chữ ký HS256 và các claim JWT, xoay refresh token, dùng SQL có tham số và kiểm quyền trên từng bài viết. Bản ghi curl còn kiểm tra người khác nhận `404` khi đọc bài riêng tư, chủ bài có thể sửa và xóa.

```bash
cd week10
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m pytest -q
bash security-check.sh
```

[Script curl](security-check.sh) tự tạo DB, tài khoản, JWT secret và chứng chỉ TLS thử nghiệm trong thư mục tạm, rồi dọn sau khi chạy. Curl kiểm tra chứng chỉ qua `--cacert`. [Bản ghi curl](evidence/security-curl.txt) chỉ chứa mã HTTP và các header liên quan.

## Bài 3 · Prometheus, Grafana và alert

[Compose](compose.yml) chạy Flask, Redis, Prometheus và Grafana. Prometheus scrape `/metrics` mỗi 5 giây qua mạng Compose. Cổng Flask thuộc mạng Compose. Cổng Prometheus và Grafana chỉ được công bố trên loopback của máy chạy demo. Flask dùng một Gunicorn worker và bốn thread cho exporter trong tiến trình. HTTPS được bật ở Bài 2 và tắt trên mạng Docker của bản demo monitoring.

| Panel | Cách đo |
| --- | --- |
| Request rate | Tốc độ tăng của tổng bộ đếm HTTP trong 1 phút, tính theo request/giây. |
| HTTP 5xx rate | Phần trăm request trả về 5xx trong 1 phút. Với traffic và không có 5xx, giá trị là 0%. |
| Request duration p95 | Phân vị 95 của độ trễ HTTP, ước tính từ histogram trong 1 phút. |
| Request duration p99 | Phân vị 99 của cùng histogram. |

[Rule FlaskHigh5xxRate](monitoring/alerts.yml) phát cảnh báo nếu tỉ lệ 5xx vượt 1% liên tục 5 phút và có ít nhất 30 request trong cửa sổ 5 phút. [Kiểm thử promtool](monitoring/alerts.test.yml) kiểm tra trường hợp kích hoạt, thời gian chờ, 4xx và lưu lượng thấp.

```bash
cd week10
export JWT_SECRET="$(openssl rand -hex 32)"
docker compose up -d --build --wait
docker compose exec api flask --app 'app:create_app()' add-user demo@example.com Demo
docker compose exec api python /demo/generate_traffic.py demo@example.com
docker compose exec prometheus promtool check config /etc/prometheus/prometheus.yml
docker run --rm -v "$PWD/monitoring:/rules:ro" -w /rules \
  --entrypoint /bin/promtool prom/prometheus:v3.5.0 test rules alerts.test.yml
```

Sau khi chạy tải mẫu, mở [Grafana RED](http://127.0.0.1:13000/d/soa-flask-red/flask-api-c2b7-red) và chọn khoảng thời gian có traffic. Kiểm tra target `flask-api` tại [Prometheus Targets](http://127.0.0.1:19090/targets) và rule tại [Prometheus Rules](http://127.0.0.1:19090/rules). Dừng stack bằng `docker compose down`.

- [Ảnh PNG xuất từ Grafana](evidence/grafana-red.png)
- [Cấu hình dashboard Grafana](monitoring/grafana/dashboards/flask-red.json)
- [Kết quả scrape, truy vấn và kiểm thử rule](evidence/monitoring.txt)
