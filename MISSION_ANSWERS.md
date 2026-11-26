# Day 14 Lab — Mission Answers

> Tài liệu ghi nhận kết quả thực nghiệm thực tế, phân tích kỹ thuật và nhật ký sử dụng AI cho bài lab Day 14 (`Deployment, Benchmark & Observability`).

---

## Part 1: Localhost vs Production

### Exercise 1.1: Phát hiện anti-patterns trong bản `develop`

Phân tích mã nguồn [01-localhost-vs-production/develop/app.py](./01-localhost-vs-production/develop/app.py) cho thấy 7 anti-patterns chính khiến ứng dụng không thể đưa lên production:

1. **Hardcode secrets trong mã nguồn** ([develop/app.py (dòng 17–18)](./01-localhost-vs-production/develop/app.py#L17-L18)): Gán trực tiếp `OPENAI_API_KEY` và chuỗi kết nối `DATABASE_URL` chứa mật khẩu vào code. Nếu push lên Git, thông tin bí mật bị lộ vĩnh viễn trong lịch sử commit.
2. **Không quản lý cấu hình theo môi trường** ([develop/app.py (dòng 21–22)](./01-localhost-vs-production/develop/app.py#L21-L22)): Cố định `DEBUG = True` và `MAX_TOKENS = 500` trong code, không tách cấu hình theo chuẩn 12-Factor (dev/staging/prod).
3. **Dùng `print()` và làm rò rỉ secret ra log** ([develop/app.py (dòng 33–38)](./01-localhost-vs-production/develop/app.py#L33-L38)): Ghi log bằng `print()` dạng văn bản tự do (khó lọc/phân tích trên hệ thống tập trung) và đặc biệt in thẳng `OPENAI_API_KEY` tại [dòng 34](./01-localhost-vs-production/develop/app.py#L34).
4. **Thiếu endpoint health check và readiness check**: Toàn bộ file không có `/health` hay `/ready`, nên nền tảng cloud hoặc load balancer không thể phát hiện process bị treo để tự restart hay ngừng đẩy traffic khi app chưa sẵn sàng.
5. **Bind cứng `host="localhost"` và `port=8000`** ([develop/app.py (dòng 51–52)](./01-localhost-vs-production/develop/app.py#L51-L52)): Nghe trên `localhost` khiến container Docker không nhận được kết nối từ bên ngoài; cố định cổng `8000` không tương thích với biến `PORT` do các nền tảng như Railway/Render cấp động.
6. **Bật `reload=True` khi chạy server** ([develop/app.py (dòng 53)](./01-localhost-vs-production/develop/app.py#L53)): Auto-reloader chỉ phù hợp cho phát triển cục bộ; trong production nó tiêu tốn tài nguyên theo dõi file, chỉ chạy 1 process và gây gián đoạn khi file thay đổi.
7. **Không xử lý graceful shutdown và thiếu kiểm soát API**: Không bắt tín hiệu `SIGTERM` hay vòng đời `lifespan` để hoàn tất các request đang xử lý trước khi tắt; endpoint `/ask` ([dòng 30–31](./01-localhost-vs-production/develop/app.py#L30-L31)) nhận `question` qua query param (dễ lộ nội dung trên access log/URL) và không có CORS/validation.

---

### Exercise 1.2: Kết quả chạy thực tế bản `develop`

Chạy bằng Python `3.11.15` (`os.name=posix`) trong WSL2 Ubuntu:

```bash
cd 01-localhost-vs-production/develop
python app.py
```

Kết quả gọi thử bằng `curl -sS -i`:

```http
$ curl -sS -i http://localhost:8000/
HTTP/1.1 200 OK
content-type: application/json

{"message":"Hello! Agent is running on my machine :)"}

$ curl -sS -i -X POST "http://localhost:8000/ask?question=Hello"
HTTP/1.1 200 OK
content-type: application/json

{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

Quan sát log server của bản `develop` xác nhận secret bị in thẳng ra stdout:

```text
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this
[DEBUG] Response: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.
```

---

### Exercise 1.3: So sánh bản `develop` và bản `production`

Chạy kiểm chứng thực tế bản [01-localhost-vs-production/production/app.py](./01-localhost-vs-production/production/app.py) (`ENVIRONMENT=development PORT=8000`):

```http
$ curl -sS -i http://localhost:8000/health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":0.4,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:04:12.361023+00:00"}

$ curl -sS -i http://localhost:8000/ready
HTTP/1.1 200 OK
{"ready":true}

$ curl -sS -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","model":"gpt-4o-mini"}
```

Bảng so sánh chi tiết:

| Feature | Develop (`develop/app.py`) | Production (`production/app.py` & `config.py`) | Tại sao quan trọng? |
| :--- | :--- | :--- | :--- |
| **Config & Secrets** | Hardcode `OPENAI_API_KEY`, `DATABASE_URL`, `DEBUG`, `MAX_TOKENS` ([dòng 17–22](./01-localhost-vs-production/develop/app.py#L17-L22)) | Đọc tập trung từ biến môi trường qua `Settings` (`os.getenv`), fail-fast bằng `validate()` khi thiếu `AGENT_API_KEY` ở production ([config.py dòng 14–50](./01-localhost-vs-production/production/config.py#L14-L50)) | Tránh lộ secret trên Git, thay đổi cấu hình giữa dev/staging/prod mà không cần sửa code hay rebuild image. |
| **Network Binding & Port** | Cố định `host="localhost"`, `port=8000`, `reload=True` ([dòng 51–53](./01-localhost-vs-production/develop/app.py#L51-L53)) | Đọc `HOST` (mặc định `0.0.0.0`), `PORT` từ env; `reload` chỉ bật khi `DEBUG=true` ([app.py dòng 194–199](./01-localhost-vs-production/production/app.py#L194-L199)) | Container/cloud yêu cầu bind `0.0.0.0` và lắng nghe đúng cổng `PORT` nền tảng cấp; tắt reload giúp ổn định và tiết kiệm tài nguyên. |
| **Health & Readiness** | Không có | Có `GET /health` (liveness), `GET /ready` (readiness trả `503` khi chưa sẵn sàng), và `GET /metrics` ([app.py dòng 135–173](./01-localhost-vs-production/production/app.py#L135-L173)) | Orchestrator dùng `/health` để restart container hỏng; load balancer dùng `/ready` để chỉ gửi traffic khi app sẵn sàng. |
| **Logging** | `print()` tự do, in thẳng `OPENAI_API_KEY` ([dòng 33–38](./01-localhost-vs-production/develop/app.py#L33-L38)) | `logging` xuất JSON có cấu trúc (`time`, `level`, `msg`), chỉ ghi metadata như `question_length`, `client_ip`, không log secret ([app.py dòng 28–32, 111–122](./01-localhost-vs-production/production/app.py#L28-L32)) | Log JSON dễ ingest, tìm kiếm và tạo cảnh báo trên Loki/Datadog/ELK; không làm rò rỉ dữ liệu nhạy cảm. |
| **Shutdown** | Tắt đột ngột, không có handler | Quản lý vòng đời qua FastAPI `lifespan` (đặt `is_ready = False`, chờ hoàn thành request) kết hợp xử lý `SIGTERM` ([app.py dòng 39–68, 180–189](./01-localhost-vs-production/production/app.py#L39-L68)) | Đảm bảo zero-downtime deploy: không cắt ngang request đang chạy và đóng kết nối sạch trước khi container dừng. |
| **Input & CORS** | Nhận `question` qua query string ([dòng 31](./01-localhost-vs-production/develop/app.py#L31)), không CORS | Nhận JSON body, kiểm tra thiếu `question` trả `422` ([dòng 102–108](./01-localhost-vs-production/production/app.py#L102-L108)), cấu hình `CORSMiddleware` theo `ALLOWED_ORIGINS` ([dòng 77–82](./01-localhost-vs-production/production/app.py#L77-L82)) | Tránh lộ câu hỏi qua URL/proxy log, validate input sớm và giới hạn nguồn gọi trình duyệt hợp lệ. |

**Ví dụ đối chiếu 1 anti-pattern đã sửa kèm dòng code:**

- Ở [develop/app.py (dòng 17 và 34)](./01-localhost-vs-production/develop/app.py#L17), `OPENAI_API_KEY` bị hardcode và in trực tiếp bằng `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")`.
- Ở [production/config.py (dòng 27)](./01-localhost-vs-production/production/config.py#L27), biến này được chuyển sang `os.getenv("OPENAI_API_KEY", "")`, và tại [production/app.py (dòng 111–115)](./01-localhost-vs-production/production/app.py#L111-L115), log request chỉ ghi `event`, `question_length`, `client_ip` ở định dạng JSON, hoàn toàn không xuất secret.

---

## Part 2: Docker Containerization

### Exercise 2.1: Phân tích Dockerfile cơ bản

Đọc [02-docker/develop/Dockerfile](./02-docker/develop/Dockerfile):

1. **Base image là gì?** `python:3.11` ([dòng 8](./02-docker/develop/Dockerfile#L8)) — bản full image gồm hệ điều hành Debian đầy đủ, Python 3.11 và nhiều công cụ biên dịch (gcc, headers...) nên kích thước gốc đã khoảng 1 GB.
2. **Working directory là gì?** `/app` ([dòng 11](./02-docker/develop/Dockerfile#L11)) — đặt bằng `WORKDIR /app`; toàn bộ các lệnh `COPY`, `RUN`, `CMD` phía sau thực thi tương đối trong thư mục này.
3. **Tại sao `COPY requirements.txt` đứng trước `COPY app.py`?** Để tận dụng **Docker build layer cache** ([dòng 14–20](./02-docker/develop/Dockerfile#L14-L20)). Mã nguồn (`app.py`) thay đổi thường xuyên hơn danh sách thư viện (`requirements.txt`). Khi đặt `COPY requirements.txt` và `RUN pip install` lên trước, các lần sửa code sau chỉ cần chạy lại từ layer `COPY app.py` mà không phải tải và cài lại toàn bộ dependencies.
4. **`CMD` vs `ENTRYPOINT` khác nhau thế nào?**
   - `CMD` khai báo lệnh (hoặc tham số) mặc định khi container khởi chạy và **dễ dàng bị ghi đè** bằng tham số truyền ở cuối lệnh `docker run <image> <override-cmd>`.
   - `ENTRYPOINT` cố định tiến trình chính của container; các tham số truyền ở cuối `docker run` được **nối thêm làm đối số** cho `ENTRYPOINT` (chỉ ghi đè khi dùng tường minh cờ `--entrypoint`).

---

### Exercise 2.2: Build và chạy container bản `develop`

Build từ gốc repo và chạy container cổng `8000`:

```bash
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker run -d --rm --name p2-dev-test -p 8000:8000 my-agent:develop
curl -sS -i -X POST "http://localhost:8000/ask?question=What%20is%20Docker%3F"
```

Kết quả thực tế trả về từ container:

```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 08:11:14 GMT
server: uvicorn
content-length: 103
content-type: application/json

{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

---

### Exercise 2.3: Multi-stage build và so sánh kích thước image

Phân tích [02-docker/production/Dockerfile](./02-docker/production/Dockerfile):

- **Stage 1 (`builder`, `FROM python:3.11-slim AS builder`):** Cài các công cụ biên dịch tạm thời (`gcc`, `libpq-dev`) để build thư viện native, sau đó cài đặt dependencies vào `/root/.local` bằng `pip install --no-cache-dir --user -r requirements.txt` ([dòng 16–29](./02-docker/production/Dockerfile#L16-L29)).
- **Stage 2 (`runtime`, `FROM python:3.11-slim AS runtime`):** Tạo user non-root `appuser`, chỉ `COPY --from=builder /root/.local /home/appuser/.local`, copy `main.py` cùng `utils/mock_llm.py`, đặt `USER appuser`, thêm `HEALTHCHECK` và khởi chạy `uvicorn` với 2 worker ([dòng 36–72](./02-docker/production/Dockerfile#L36-L72)).
- **Vì sao image nhỏ hơn đáng kể?** Kết hợp hai yếu tố: (1) dùng base image `python:3.11-slim` thay vì full `python:3.11`, và (2) bỏ lại toàn bộ `gcc`, `libpq-dev`, apt cache và các layer cài đặt trung gian ở stage `builder`, image cuối chỉ chứa runtime Python + các package đã cài + mã nguồn.

Kết quả đo thực tế bằng `docker images my-agent` và `docker image inspect` trên máy:

| Image | Base / Kiểu build | Kích thước (`docker images`) | Kích thước chính xác (bytes) |
| :--- | :--- | ---: | ---: |
| `my-agent:develop` | `python:3.11` (single-stage) | `1.67GB` | `1,667,796,271` |
| `my-agent:advanced` | `python:3.11-slim` (multi-stage) | `240MB` | `239,815,491` |

- **Mức giảm dung lượng:** giảm `1,427,980,780` bytes, tương đương **85.6%** (image production nhỏ hơn khoảng **6.95 lần** và thấp hơn nhiều so với ngưỡng `< 500 MB`).

---

### Exercise 2.4: Docker Compose stack và kiểm thử qua Nginx

Phân tích [02-docker/production/docker-compose.yml](./02-docker/production/docker-compose.yml) và [02-docker/production/nginx/nginx.conf](./02-docker/production/nginx/nginx.conf): stack khởi chạy 4 service cùng nằm trong bridge network `internal` (chỉ `nginx` mở cổng `80`/`443` ra host; `agent`, `redis`, `qdrant` được cách ly bên trong):

```mermaid
%%{init: {"flowchart": {"defaultRenderer": "elk"}}}%%
flowchart LR
    Client["Client (Host :80)"] --> Nginx["nginx:alpine (:80 / :443)<br/>Reverse Proxy + Rate Limit 10r/s"]
    Nginx -->|"proxy_pass agent:8000"| Agent["agent (FastAPI + uvicorn, :8000)"]
    Agent -->|"REDIS_URL=redis://redis:6379/0"| Redis["redis:7-alpine (:6379)<br/>Volume: redis_data"]
    Agent -->|"QDRANT_URL=http://qdrant:6333"| Qdrant["qdrant/qdrant:v1.9.0 (:6333)<br/>Volume: qdrant_data"]
```

- **Thứ tự khởi động & giao tiếp:** `agent` khai báo `depends_on` với `condition: service_healthy` cho cả `redis` (`redis-cli ping`) và `qdrant` (`/dev/tcp/localhost/6333`), giao tiếp qua Docker DNS nội bộ (`redis:6379`, `qdrant:6333`). `nginx` đứng ngoài nhận traffic cổng `80`, gắn security headers (`X-Frame-Options`, `X-Content-Type-Options`, `X-XSS-Protection`), áp dụng `limit_req` 10 req/s (miễn trừ cho `/health`) và chuyển tiếp tới `agent:8000`.

Chạy kiểm chứng thực tế bằng `docker compose -p k5-day14-docker up -d --build` (tạo tạm `.env.local` rỗng rồi xóa sau khi `down -v`):

```text
NAME                       IMAGE                   SERVICE   STATUS                            PORTS
k5-day14-docker-agent-1    k5-day14-docker-agent   agent     Up 3 seconds (health: starting)   8000/tcp
k5-day14-docker-nginx-1    nginx:alpine            nginx     Up 2 seconds                      0.0.0.0:80->80/tcp, 0.0.0.0:443->443/tcp
k5-day14-docker-qdrant-1   qdrant/qdrant:v1.9.0    qdrant    Up 14 seconds (healthy)           6333-6334/tcp
k5-day14-docker-redis-1    redis:7-alpine          redis     Up 13 seconds (healthy)           6379/tcp
```

Output kiểm thử thực tế qua Nginx (`http://localhost`):

```http
$ curl -sS -i http://localhost/health
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"status":"ok","uptime_seconds":0.7,"version":"2.0.0","timestamp":"2026-11-26T08:12:03.094774"}

$ curl -sS -i -X POST http://localhost/ask -H "Content-Type: application/json" -d '{"question": "Explain microservices"}'
HTTP/1.1 200 OK
Server: nginx
Content-Type: application/json
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block

{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."}
```

---

## Part 3: Cloud Deployment

### Exercise 3.1 / 3.2: Deploy Agent Part 6 lên Render

Triển khai trực tiếp Production Agent trong [06-lab-complete](./06-lab-complete) lên **Render** (Web Service `Docker`, `Root Directory: 06-lab-complete`, region `Singapore`) kèm dịch vụ **Render Key Value (Redis)** cùng region, thiết lập toàn bộ biến cấu hình và `AGENT_API_KEY` trên Render Dashboard.

- **Public URL:** https://k5-l3b-day14-doananhhung-2a202603880.onrender.com
- **Chi tiết triển khai & lệnh test:** [DEPLOYMENT.md](./DEPLOYMENT.md)
- **Ảnh minh chứng:** [dashboard.png](./screenshots/dashboard.png) · [running.png](./screenshots/running.png) · [test.png](./screenshots/test.png)

Kết quả kiểm chứng thực tế trên Public URL:

```http
$ curl -sS -i https://k5-l3b-day14-doananhhung-2a202603880.onrender.com/health
HTTP/1.1 200 OK
{"status":"ok","environment":"production","uptime_seconds":110.6}

$ curl -sS -i https://k5-l3b-day14-doananhhung-2a202603880.onrender.com/ready
HTTP/1.1 200 OK
{"status":"ready"}

$ curl -sS -i -X POST https://k5-l3b-day14-doananhhung-2a202603880.onrender.com/ask \
    -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 401 Unauthorized
{"detail":"Invalid or missing API key"}

$ curl -sS -i -X POST https://k5-l3b-day14-doananhhung-2a202603880.onrender.com/ask \
    -H "Content-Type: application/json" -H "X-API-Key: <MASKED>" -d '{"user_id":"test","question":"Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","usage":{"input_tokens":2,"output_tokens":34,"cost_usd":2.07e-05}}
```

---

### So sánh `railway.toml` và `render.yaml`

Đối chiếu [03-cloud-deployment/railway/railway.toml](./03-cloud-deployment/railway/railway.toml) với [06-lab-complete/render.yaml](./06-lab-complete/render.yaml):

| Tiêu chí | `railway.toml` (Railway) | `render.yaml` (Render Blueprint) | Ý nghĩa / Lý do khác biệt |
| :--- | :--- | :--- | :--- |
| **Định dạng & phạm vi** | TOML, khai báo cấu hình cho **1 service** duy nhất (`[build]`, `[deploy]`). | YAML, chuẩn Infrastructure-as-Code mô tả **cả stack nhiều service** (`services:` gồm cả `web` và `redis`/database). | Render Blueprint cho phép version-control cả ứng dụng lẫn Redis cùng lúc; Railway thường tạo thêm plugin Redis qua UI/CLI. |
| **Cơ chế build** | Chọn `builder = "DOCKERFILE"` hoặc `"NIXPACKS"` trong `[build]`. | Khai báo `runtime: docker` (kèm `rootDir`, `dockerfilePath`) hoặc `runtime: python` (`buildCommand`, `startCommand`). | `render.yaml` kiểm soát rõ `rootDir` và đường dẫn Dockerfile trong monorepo có nhiều thư mục con. |
| **Health check & Restart** | `healthcheckPath = "/health"`, `healthcheckTimeout = 30`, `restartPolicyType = "ON_FAILURE"`, `restartPolicyMaxRetries = 3`. | `healthCheckPath: /health`, kết hợp `autoDeploy: true`, `plan`, `region`. | Cả hai đều dùng `/health` làm zero-downtime healthcheck trước khi chuyển traffic sang bản mới; Railway cho chỉnh chi tiết retry policy ngay trong file. |
| **Quản lý biến môi trường & Secret** | Không khai báo danh sách env/secret trong `railway.toml`; đặt qua `railway variables set` hoặc Dashboard. | Khai báo trực tiếp `envVars:` với `value`, `sync: false` (nhập tay trên dashboard), `generateValue: true` (tự sinh random), hoặc `fromService` để nối tự động `REDIS_URL`. | `render.yaml` giúp tài liệu hóa đầy đủ schema biến môi trường và tự động liên kết connection string giữa Web Service và Redis mà không lộ secret trong Git. |

---

### Exercise 3.3: Phân tích CI/CD Pipeline trên GCP Cloud Run

Đọc [03-cloud-deployment/production-cloud-run/cloudbuild.yaml](./03-cloud-deployment/production-cloud-run/cloudbuild.yaml) và [03-cloud-deployment/production-cloud-run/service.yaml](./03-cloud-deployment/production-cloud-run/service.yaml):

1. **Bước 1 (`test`):** Dùng image `python:3.11-slim` cài dependencies và chạy `pytest tests/ -v --tb=short`; nếu test fail thì dừng toàn bộ pipeline, không build hay deploy.
2. **Bước 2 (`build`, `waitFor: [test]`):** Dùng `gcr.io/cloud-builders/docker` build Docker image gắn hai tag (`$COMMIT_SHA` để truy vết từng bản phát hành và `latest`) kèm `--cache-from` tận dụng layer cache.
3. **Bước 3 (`push`, `waitFor: [build]`):** Đẩy toàn bộ tag image lên Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **Bước 4 (`deploy`, `waitFor: [push]`):** Dùng `gcloud run deploy` triển khai đúng image theo `$COMMIT_SHA` lên Cloud Run (`asia-southeast1`, `min-instances=1` tránh cold start, `max-instances=10`, `512Mi` RAM / `1` vCPU, timeout `60s`), đọc secret từ **Google Secret Manager** (`--set-secrets`) thay vì hardcode. Tệp `service.yaml` (chuẩn Knative) còn khai báo tường minh `containerConcurrency: 80`, `livenessProbe` (`/health`) và `startupProbe` (`/ready`).

---

## Part 4: API Security

### Exercise 4.1: API Key Authentication (`develop`)

Phân tích [04-api-gateway/develop/app.py](./04-api-gateway/develop/app.py):

- **Nơi kiểm tra API key:** Dependency `verify_api_key` ([dòng 39–54](./04-api-gateway/develop/app.py#L39-L54)) đọc header `X-API-Key` qua `APIKeyHeader(name="X-API-Key", auto_error=False)` và gắn vào `POST /ask` bằng `Depends(verify_api_key)` ([dòng 70](./04-api-gateway/develop/app.py#L70)). Các endpoint công khai (`/`, `/health`) không gắn dependency này để platform vẫn health-check được.
- **Khi thiếu hoặc sai key:** Thiếu header trả `401 Unauthorized`; sai giá trị `API_KEY` trả `403 Forbidden` (ở Part 6 theo hợp đồng chấm bài sẽ thống nhất trả `401` cho cả hai trường hợp để không tiết lộ trạng thái key).
- **Cách rotate key an toàn không downtime:** Không hardcode key; lưu danh sách key hợp lệ trong secret manager/env (vd hỗ trợ đồng thời `CURRENT_API_KEY` và `NEXT_API_KEY` trong thời gian chuyển tiếp), cập nhật client sang key mới, theo dõi log đảm bảo không còn traffic dùng key cũ rồi thu hồi key cũ.

Chạy thực tế `AGENT_API_KEY=secret-key-123 python app.py` và kiểm thử bằng `curl -i`:

```http
# 1. Không có X-API-Key → 401
$ curl -sS -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 401 Unauthorized
content-type: application/json

{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

# 2. Sai X-API-Key → 403
$ curl -sS -i -X POST http://localhost:8000/ask -H "X-API-Key: wrong-key" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 403 Forbidden
content-type: application/json

{"detail":"Invalid API key."}

# 3. Đúng X-API-Key → 200
$ curl -sS -i -X POST http://localhost:8000/ask -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question": "Hello"}'
HTTP/1.1 200 OK
content-type: application/json

{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

---

### Exercise 4.2: JWT Authentication (`production`)

Phân tích [04-api-gateway/production/auth.py](./04-api-gateway/production/auth.py):

- **JWT flow:** Client gửi `username`/`password` tới `POST /auth/token` → `authenticate_user` xác thực → `create_token` ([dòng 35–43](./04-api-gateway/production/auth.py#L35-L43)) ký token chuẩn `HS256` chứa `sub` (username), `role`, `iat`, `exp` (hết hạn sau 60 phút). Khi gọi `POST /ask`, client truyền `Authorization: Bearer <TOKEN>`, server chạy `verify_token` ([dòng 46–67](./04-api-gateway/production/auth.py#L46-L67)) kiểm tra chữ ký và hạn dùng hoàn toàn stateless mà không cần truy vấn DB mỗi request.

Chạy thực tế bản `04-api-gateway/production/app.py` (đã tắt bản `develop` trước; JWT token đã che trước khi dán):

```http
# 1. Gọi /ask không có JWT → 401
$ curl -sS -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question": "Explain JWT"}'
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":"Authentication required. Include: Authorization: Bearer <token>"}

# 2. Lấy JWT tại POST /auth/token (tài khoản student / demo123 — đã che token)
$ curl -sS -X POST http://localhost:8000/auth/token -H "Content-Type: application/json" -d '{"username": "student", "password": "demo123"}'
{
  "access_token": "eyJhbGciOiJIUzI1...[MASKED]",
  "token_type": "bearer",
  "expires_in_minutes": 60,
  "hint": "Include in header: Authorization: Bearer <MASKED_TOKEN>"
}

# 3. Gọi /ask kèm JWT hợp lệ (Request #1) → 200
$ curl -sS -i -X POST http://localhost:8000/ask -H "Authorization: Bearer <MASKED_TOKEN>" -H "Content-Type: application/json" -d '{"question": "Explain JWT"}'
HTTP/1.1 200 OK
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"question":"Explain JWT","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":9,"budget_remaining_usd":1.9e-05}}
```

---

### Exercise 4.3: Rate Limiting (`production`)

Phân tích [04-api-gateway/production/rate_limiter.py](./04-api-gateway/production/rate_limiter.py) và [04-api-gateway/production/app.py](./04-api-gateway/production/app.py):

- **Thuật toán:** **Sliding Window Log/Counter** dùng `deque` lưu timestamp các request của từng `user_id` ([dòng 27–66](./04-api-gateway/production/rate_limiter.py#L27-L66)). Trước mỗi request, xóa các timestamp cũ hơn `now - 60s`; nếu số phần tử `>= max_requests` thì trả `429 Too Many Requests` kèm `Retry-After` và `X-RateLimit-*`.
- **Giới hạn theo vai trò:** `user` (`student`) = **10 requests/phút** (`rate_limiter_user`, [dòng 86](./04-api-gateway/production/rate_limiter.py#L86)); `admin` (`teacher`) = **100 requests/phút** (`rate_limiter_admin`, [dòng 87](./04-api-gateway/production/rate_limiter.py#L87)).
- **Cách phân tier / bypass cho admin:** Trong [app.py (dòng 141)](./04-api-gateway/production/app.py#L141) kiểm tra `user["role"]` trích từ JWT đã xác thực để chọn limiter tương ứng (`rate_limiter_admin if role == "admin" else rate_limiter_user`), hoặc có thể bỏ qua bước `limiter.check()` cho role `admin` (nhưng trong production vẫn nên giữ trần cao thay vì tắt hẳn để tránh lỗi vòng lặp vô hạn làm sập dịch vụ).

Kết quả chạy vòng lặp liên tiếp với token của `student` (Request #1 ở trên + Request #2..#12):

```text
Request #2 -> HTTP 200
Request #3 -> HTTP 200
Request #4 -> HTTP 200
Request #5 -> HTTP 200
Request #6 -> HTTP 200
Request #7 -> HTTP 200
Request #8 -> HTTP 200
Request #9 -> HTTP 200
Request #10 -> HTTP 200
Request #11 -> HTTP 429
Request #12 -> HTTP 429
```

Output `curl -i` thực tế tại Request #11 khi chạm ngưỡng:

```http
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795680939
retry-after: 59
content-type: application/json
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":59}}
```

---

### Exercise 4.4: Cost Guard (bảo vệ ngân sách LLM)

Kiểm tra thực tế `GET /me/usage` sau 10 request thành công của `student`:

```http
HTTP/1.1 200 OK
content-type: application/json

{"user_id":"student","date":"2026-11-26","requests":10,"input_tokens":40,"output_tokens":292,"cost_usd":0.000181,"budget_usd":1.0,"budget_remaining_usd":0.999819,"budget_used_pct":0.0}
```

- **Vì sao cần cả Rate Limit lẫn Cost Guard?**
  - **Rate Limit** kiểm soát *tốc độ gọi* (số request/phút) để chống spam, DDoS và quá tải CPU/concurrency.
  - **Cost Guard** kiểm soát *tổng chi phí tiền tệ* dựa trên số input/output tokens. Với LLM, chi phí từng request chênh lệch rất lớn (một prompt dài kèm context 100k token đắt gấp hàng nghìn lần một câu `"Hello"`), nên chỉ giới hạn số request/phút không ngăn được việc vượt hóa đơn API.
- **Cách thiết kế Cost Guard dùng Redis cho môi trường production (đa worker / đa instance):**
  - Trong bản mẫu [cost_guard.py](./04-api-gateway/production/cost_guard.py#L49), trạng thái nằm trong `dict` của RAM nên sẽ mất khi restart và bị lệch giữa các instance.
  - Chuyển sang **Redis**: dùng key theo chu kỳ như `budget:{user_id}:{YYYY-MM}` (budget `\$10/tháng`) hoặc `budget:{scope}:{YYYY-MM-DD}` (budget ngày):
    1. **Trước khi gọi LLM (`check_budget`):** đọc `float(r.get(key) or 0)`. Nếu `current >= budget` (hoặc `current + estimated_cost > budget`) → trả `HTTP 402 Payment Required` (không gọi LLM).
    2. **Sau khi gọi LLM (`record_cost`):** tính chi phí từ `input_tokens` và `output_tokens`, cộng nguyên tử bằng `r.incrbyfloat(key, cost)` và đặt TTL bằng `r.expire(key, ttl_seconds)` (vd 32 ngày cho chu kỳ tháng hoặc 48 giờ cho chu kỳ ngày) để tự động reset khi sang kỳ mới.
    3. Kết hợp cảnh báo sớm ở ngưỡng 80% budget và trần global budget để bảo vệ toàn hệ thống.

---

## Part 5: Scaling & Reliability

### Exercise 5.1: Health Check (`/health`) vs Readiness Check (`/ready`)

Phân tích [05-scaling-reliability/develop/app.py](./05-scaling-reliability/develop/app.py#L104-L168) và [05-scaling-reliability/production/app.py](./05-scaling-reliability/production/app.py#L187-L215):

| Tiêu chí | Liveness Probe (`GET /health`) | Readiness Probe (`GET /ready`) |
| :--- | :--- | :--- |
| **Câu hỏi cốt lõi** | Process / container có còn sống không? | Instance có sẵn sàng phục vụ traffic ngay lúc này không? |
| **Khi trả non-200** | Orchestrator / cloud platform **restart container**. | Load balancer **tạm rút instance khỏi pool** (ngừng đẩy traffic mới), không kill container. |
| **Phụ thuộc Redis/DB** | Không nên fail cứng chỉ vì dependency ngoài tạm gián đoạn (tránh vòng lặp restart hàng loạt). | Phải kiểm tra kết nối Redis/DB và cờ `_is_ready`; mất kết nối hoặc đang shutdown → trả `503 Service Unavailable`. |

Kết quả gọi thực tế trên `05-scaling-reliability/develop/app.py`:

```http
$ curl -sS -i http://localhost:8000/health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":0.5,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:16:51.584372+00:00","checks":{"memory":{"status":"ok","note":"psutil not installed"}}}

$ curl -sS -i http://localhost:8000/ready
HTTP/1.1 200 OK
{"ready":true,"in_flight_requests":1}
```

---

### Exercise 5.2: Graceful Shutdown với `SIGTERM`

Trong [05-scaling-reliability/develop/app.py](./05-scaling-reliability/develop/app.py#L41-L67), ứng dụng theo dõi `_in_flight_requests` qua middleware và xử lý vòng đời shutdown trong `lifespan` kết hợp `timeout_graceful_shutdown=30` của `uvicorn`. Khi nhận tín hiệu `SIGTERM` (`kill -TERM <pid>`), quy trình diễn ra gồm: ngừng nhận kết nối mới → đặt `_is_ready = False` → chờ các request đang chạy hoàn tất → đóng tài nguyên và thoát sạch (exit code `0`) thay vì bị cắt ngang đột ngột như `SIGKILL`.

Log thực tế khi gửi `kill -TERM 2130` trong WSL2:

```text
INFO:     127.0.0.1:34926 - "GET /health HTTP/1.1" 200 OK
INFO:     127.0.0.1:34938 - "GET /ready HTTP/1.1" 200 OK
INFO:     Shutting down
INFO:     Waiting for application shutdown.
2026-11-26 15:16:51,771 INFO 🔄 Graceful shutdown initiated...
2026-11-26 15:16:51,771 INFO ✅ Shutdown complete
INFO:     Application shutdown complete.
INFO:     Finished server process [2130]
2026-11-26 15:16:51,771 INFO Received signal 15 — uvicorn will handle graceful shutdown
```

---

### Exercise 5.3: Thiết kế Stateless với Redis

- **Vì sao state lưu trong RAM hỏng khi chạy nhiều instance?** Mỗi container/process có vùng nhớ RAM độc lập. Khi chạy 3 instance phía sau Load Balancer (round-robin), request 1 của user vào `instance-1` (lưu lịch sử hội thoại trong dict RAM của `instance-1`), nhưng request 2 có thể được Nginx điều phối sang `instance-2` — nơi không có dữ liệu session đó → mất ngữ cảnh hội thoại (hoặc sai bộ đếm rate limit).
- **Giải pháp trong [05-scaling-reliability/production/app.py](./05-scaling-reliability/production/app.py#L59-L90):** Đưa toàn bộ session/history ra bộ nhớ dùng chung **Redis** (`setex` với key `session:{session_id}` và TTL 3600s). Mọi instance đều trở thành **stateless**, có thể scale ngang hoặc thay thế bất kỳ instance nào mà không mất dữ liệu người dùng.

---

### Exercise 5.4 & 5.5: Load Balancing 3 Instances + Kiểm chứng Stateless

Chạy stack trong `05-scaling-reliability/production/` (cổng `8080`, endpoint `POST /chat`) với project name riêng `-p k5-day14-scaling`:

```bash
docker compose -p k5-day14-scaling up -d --build --scale agent=3
python test_stateless.py
docker compose -p k5-day14-scaling down -v
```

Trạng thái 5 container đang chạy (`docker compose -p k5-day14-scaling ps`):

```text
NAME                       IMAGE                    SERVICE   STATUS                    PORTS
k5-day14-scaling-agent-1   k5-day14-scaling-agent   agent     Up 14 seconds (healthy)   8000/tcp
k5-day14-scaling-agent-2   k5-day14-scaling-agent   agent     Up 13 seconds (healthy)   8000/tcp
k5-day14-scaling-agent-3   k5-day14-scaling-agent   agent     Up 13 seconds (healthy)   8000/tcp
k5-day14-scaling-nginx-1   nginx:alpine             nginx     Up 12 seconds             0.0.0.0:8080->80/tcp
k5-day14-scaling-redis-1   redis:7-alpine           redis     Up 25 seconds (healthy)   6379/tcp
```

Kết quả thực tế khi chạy `python test_stateless.py`:

```text
Session ID: 5a65000f-94f9-46e4-a527-1733bbdd7d97

Request 1: [instance-ecc8ed]  Q: What is Docker?
Request 2: [instance-654df0]  Q: Why do we need containers?
Request 3: [instance-ecc8ed]  Q: What is Kubernetes?
Request 4: [instance-887398]  Q: How does load balancing work?
Request 5: [instance-654df0]  Q: What is Redis used for?

Total requests: 5
Instances used: {'instance-ecc8ed', 'instance-654df0', 'instance-887398'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
✅ Session history preserved across all instances via Redis!
```

Kiểm tra phân tải round-robin của Nginx qua header `X-Served-By` (6 request `GET /health` liên tiếp):

```text
X-Served-By: 172.21.0.4:8000  -> instance-887398 (storage: redis, redis_connected: true)
X-Served-By: 172.21.0.5:8000  -> instance-654df0 (storage: redis, redis_connected: true)
X-Served-By: 172.21.0.3:8000  -> instance-ecc8ed (storage: redis, redis_connected: true)
X-Served-By: 172.21.0.4:8000  -> instance-887398 (storage: redis, redis_connected: true)
X-Served-By: 172.21.0.5:8000  -> instance-654df0 (storage: redis, redis_connected: true)
X-Served-By: 172.21.0.3:8000  -> instance-ecc8ed (storage: redis, redis_connected: true)
```

**Giải thích kết quả:** 5 câu hỏi trong cùng một `session_id` được Nginx điều phối lần lượt qua cả 3 container (`instance-ecc8ed`, `instance-654df0`, `instance-887398`). Khi truy vấn `GET /chat/{session_id}/history`, hệ thống vẫn trả về đầy đủ **10 tin nhắn** (5 cặp user + assistant) theo đúng thứ tự nhờ toàn bộ trạng thái được đọc/ghi tập trung trên Redis (`storage: "redis"`).

---

## Part 6: Final Project — Production Readiness Check

Chạy đầy đủ script chấm [06-lab-complete/check_production_ready.py](./06-lab-complete/check_production_ready.py) trong WSL2 (`os.name=posix`, Docker `29.9.3`, không dùng `--static-only` hay `--skip-docker`):

```text
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 42/42 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

Một số chỉ số đo thực tế từ lần chạy kiểm chứng:

- **Docker image (`multi-stage python:3.11-slim`):** `273 MB` (`< 500 MB`), build `38s`.
- **Rate limiting (Redis Sorted Set, 2 workers):** trả `429` sau 5 request (`RATE_LIMIT_PER_MINUTE=5`), sau khi restart agent vẫn trả `429`.
- **Readiness vs Liveness:** Redis mất kết nối → `/ready` trả `503` trong khi `/health` vẫn trả `200`.
- **Cost guard (Redis `INCRBYFLOAT`):** trả `402` khi chạm ngưỡng budget.
- **Structured logging:** `17` dòng JSON hợp lệ (`0` dòng lỗi).
- **Graceful shutdown:** `SIGTERM` lúc đang có request → request vẫn trả `200`, process thoát với exit code `0`; `docker stop` thoát với exit code `0` trong `0.8s` (`< 10s`).

---

## AI Log

| Bước | Nội dung hỏi AI | Kết quả nhận được | Tự kiểm tra / Điều chỉnh |
| :--- | :--- | :--- | :--- |
| CP0–CP1 | Lập lộ trình thực hiện lab Day 14 theo chuẩn lớp K5, kiểm tra môi trường WSL2/Docker và hỗ trợ tổng hợp bảng đối chiếu Part 1. | Phát hiện Docker Desktop chưa bật WSL2 Integration cho `Ubuntu` và lỗi pull `429` từ Docker Hub; gợi ý tạo venv Python 3.11 bằng `uv` và cấu trúc mục Part 1. | Tự bật WSL2 Integration trên Docker Desktop, chạy kiểm chứng thực tế `docker run --rm hello-world` trong WSL2, chạy cả `develop/app.py` và `production/app.py` để ghi đúng output `curl` và số dòng mã nguồn thật. |
| CP2 | Hướng dẫn build 2 Dockerfile từ gốc repo, đo dung lượng và chạy Compose stack cô lập bằng project name riêng (`-p k5-day14-docker`). | Cung cấp kịch bản build/test/dọn dẹp tự động và tổng hợp sơ đồ kiến trúc từ `docker-compose.yml` và `nginx.conf`. | Đã chạy build thực tế đo được `1.67GB` vs `240MB` (giảm `85.6%`), test trực tiếp container `develop` và stack Nginx/Agent/Redis/Qdrant (`200 OK`), sau đó `down -v` và xóa file tạm `.env.local`. |
| CP3 | Hỗ trợ chạy thực nghiệm API Key, JWT, vòng lặp Rate Limit và tổng hợp thiết kế Cost Guard Redis cho Part 4. | Lưu ý endpoint thật là `POST /auth/token` với `student/demo123`, phát hiện lần đầu port 8000 còn giữ bởi reloader của bản `develop` nên đã tắt sạch trước khi chạy bản `production`. | Đã chạy kiểm chứng đầy đủ các mã `401`, `403`, `200`, `429` (Request #11) và `/me/usage` thực tế, che toàn bộ JWT token trước khi lưu vào `MISSION_ANSWERS.md`. |
| CP4 | Hỗ trợ kiểm chứng health/readiness, graceful shutdown `SIGTERM` và chạy stack scale 3 instance ở Part 5. | Thiết kế kịch bản chạy bản `develop` gửi `kill -TERM`, chạy stack `production` với `-p k5-day14-scaling --scale agent=3` và đối chiếu header `X-Served-By` của Nginx. | Đã chạy thực tế `test_stateless.py` xác nhận cả 3 instance (`instance-ecc8ed`, `instance-654df0`, `instance-887398`) đều nhận traffic và giữ đủ 10 messages trong Redis, sau đó `down -v` và xóa `.env.local`. |
| CP5 | Thiết kế và triển khai các module trong `06-lab-complete/` (`config`, `redis_client`, `auth`, `rate_limiter`, `cost_guard`, `main`, `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `render.yaml`) theo hợp đồng 12 tiêu chí. | Triển khai sliding-window Lua script trên Redis, cost guard Redis `INCRBYFLOAT`, JSON logger, lifespan graceful shutdown và multi-stage Dockerfile `/opt/venv` với `exec uvicorn`. | Chạy trực tiếp `python check_production_ready.py` đầy đủ trong WSL2 (có Docker) đạt `PASS 12/12` (`42/42 checks passed`, image `273 MB`, `docker stop` `0.8s`), kiểm tra riêng `docker compose up` và lỗi `422` đầu vào sai, không sửa `check_production_ready.py`. |
| CP6 | Hướng dẫn deploy `06-lab-complete/` kèm Redis lên Render, chẩn đoán lỗi build `go.mod not found` và tổng hợp tài liệu Part 3. | Phát hiện Render đang build nhầm `Dockerfile` Go ở gốc repo do chưa cấu hình `Root Directory: 06-lab-complete`; tạo `DEPLOYMENT.md`, bảng so sánh `railway.toml` vs `render.yaml` và phân tích CI/CD Cloud Run. | Tự cấu hình `Root Directory: 06-lab-complete`, tạo Render Key Value (Redis) và đặt biến môi trường trên Render Dashboard; xác minh thực tế Public URL trả `200` (`/health`, `/ready`), `401` (`/ask` không key) và chạy `check_production_ready.py --public-url`. |
| CP7–CP8 | Hỗ trợ bổ sung Histogram `agent_question_length_chars`, sửa `KNOWLEDGE_BASE`, viết workflow `.github/workflows/eval.yml`, chẩn đoán lỗi `ModuleNotFoundError: uvicorn` trong `production/Dockerfile` và tổng hợp báo cáo Part 7. | Phát hiện thiếu `ENV PYTHONUSERBASE=/home/agent/.local` trong `production/Dockerfile` và lưu ý `--no-deps` khi chạy Locust headless để không bị Compose đặt lại `replicas: 2`; hướng dẫn kịch bản chaos để kích hoạt đồng thời 4 alert firing trên Prometheus. | Chạy kiểm chứng thực tế toàn bộ 10 file JSON (`reports/`), eval v2 đạt `23/23` (`100%`, `0` regression), `promtool test rules` (`SUCCESS`), Locust headless 2 phút cho `scale=1` và `scale=3` (`benchmark-results/`), đối chiếu `trace_id` giữa Jaeger và log JSON, chụp đủ 4 ảnh Part 7 và dọn sạch stack (`down -v`). |
