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
