# Buổi 10 · Service Operation

## Bài 1 · Dockerfile và GitHub Actions

[Dockerfile](Dockerfile) cài dependency trong stage build, rồi chạy Gunicorn dưới UID 65532 ở stage runtime. [Workflow](../.github/workflows/week10-service-operation.yml) chạy pytest khi có pull request hoặc thay đổi liên quan trên `main`. Khi chạy trên `main`, job tiếp theo build image, kiểm tra `GET /readyz`, rồi push lên GHCR với tag là toàn bộ Git SHA của commit. Ví dụ định dạng tag là `ghcr.io/<owner>/<repo>:<40-ky-tu-git-sha>`. Workflow dùng `GITHUB_TOKEN` với quyền `packages: write` ở job publish.

Chạy lại smoke test từ thư mục gốc repo.

```bash
docker build -t soa-week10-api:local week10
docker run --rm -d --name soa-week10-smoke \
  -p 127.0.0.1:18000:8000 soa-week10-api:local
curl --fail --retry 15 --retry-delay 1 --retry-all-errors http://127.0.0.1:18000/readyz
docker stop soa-week10-smoke
```

Xem [kết quả kiểm tra Docker và workflow](evidence/ci-local.txt). Lượt chạy trên GitHub và bước push GHCR diễn ra khi workflow được đưa lên `main` của repo GitHub.
