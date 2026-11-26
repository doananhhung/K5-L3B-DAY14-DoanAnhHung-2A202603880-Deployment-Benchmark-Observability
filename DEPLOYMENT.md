# Deployment Information — Day 14

## Public URL

https://k5-l3b-day14-doananhhung-2a202603880.onrender.com

## Platform

- **Nền tảng:** Render (Web Service runtime `Docker`, `Root Directory: 06-lab-complete`, region `Singapore`, plan `Free`)
- **Redis:** Render Key Value (region `Singapore`, plan `Free`), kết nối nội bộ qua `REDIS_URL`
- **Tệp cấu hình IaC:** [06-lab-complete/render.yaml](./06-lab-complete/render.yaml) và [06-lab-complete/Dockerfile](./06-lab-complete/Dockerfile)

## Test Commands

Đặt biến môi trường trước khi chạy (thay `<YOUR_API_KEY>` bằng key đã cấu hình trên Render Dashboard):

```bash
BASE="https://k5-l3b-day14-doananhhung-2a202603880.onrender.com"
AGENT_API_KEY="<YOUR_API_KEY>"
```

### 1. Kiểm tra nhanh 4 mã HTTP (CP6)

```bash
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"     # Expected: 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"      # Expected: 200
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'   # Expected: 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'   # Expected: 200
```

### 2. Health & Readiness Check chi tiết

```bash
curl -sS "$BASE/health"
# Expected: {"status":"ok","environment":"production","uptime_seconds":...}

curl -sS "$BASE/ready"
# Expected: {"status":"ready"}
```

### 3. API Test (có xác thực `X-API-Key`)

```bash
curl -sS -X POST "$BASE/ask" \
  -H "X-API-Key: $AGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
```

## Environment Variables Set (trên Render Dashboard)

Các biến cấu hình và secret đều được thiết lập trực tiếp trên Render Dashboard (không commit vào mã nguồn hay Git):

- `PORT` (Render tự inject động, container lắng nghe qua `${PORT:-8000}`)
- `ENVIRONMENT` (`production`)
- `LOG_LEVEL` (`INFO`)
- `RATE_LIMIT_PER_MINUTE` (`10`)
- `DAILY_BUDGET_USD` (`1.0`)
- `REDIS_URL` (Internal Key Value URL của Render Key Value cùng region `Singapore`)
- `AGENT_API_KEY` (secret đặt trên Render Dashboard)

## Screenshots

- [Deployment dashboard](./screenshots/dashboard.png)
- [Service running](./screenshots/running.png)
- [Test results](./screenshots/test.png)
