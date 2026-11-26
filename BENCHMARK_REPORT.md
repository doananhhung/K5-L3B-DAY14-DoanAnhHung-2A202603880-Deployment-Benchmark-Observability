# Benchmark & Observability Report — Day 14

> Toàn bộ số liệu trong báo cáo này được trích nguyên văn từ các tệp báo cáo thật trong [reports/](./reports/), [benchmark-results/](./benchmark-results/) và ảnh chụp màn hình trong [screenshots/](./screenshots/).

**Họ tên:** Doan Anh Hung (`2A202603880`)  
**Ngày chạy:** 2026-11-26  
**Môi trường:** Windows + WSL2 Ubuntu (Python `3.11.15`, `posix`), Docker Desktop `29.9.3` (32 vCPU / 7.6 GiB RAM WSL2)

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
| :--- | :--- | :--- |
| p95 latency `/ask` | `< 500 ms` | Đảm bảo 95% người dùng nhận phản hồi dưới nửa giây (mock LLM bình thường ~190 ms); phát hiện sớm suy giảm hiệu năng khi tỷ lệ tail latency vượt 5% (vd `MOCK_SLOW_RATE = 0.1`). |
| Error rate `/ask` | `< 2.0 %` | Cao hơn nhẹ mức lỗi nền tự nhiên ~1% của upstream LLM để tránh báo động giả, nhưng vẫn bảo vệ trải nghiệm người dùng trước khi lỗi lan rộng (Error budget = 2%). |
| Accuracy trên golden dataset | `>= 85 %` (mục tiêu `100 %` sau sửa KB) | Chặn deploy nếu chất lượng trả lời tụt dưới 85% hoặc xuất hiện bất kỳ câu nào bị regression so với bản trước trong CI ([.github/workflows/eval.yml](./.github/workflows/eval.yml)). |

### Ghi chú Exercise 7.1 — Prometheus Metrics (`develop/app.py`)

- **3 loại metric chính trong `/metrics`:**
  - **Counter** (chỉ tăng): `http_requests_total{method="POST",route="/ask",status="200"}`
  - **Gauge** (lên xuống theo thời điểm): `agent_in_flight_requests`
  - **Histogram** (phân bố vào các bucket để tính percentile): `http_request_duration_seconds_bucket{le="0.3",method="POST",route="/ask"}` và metric bổ sung `agent_question_length_chars_bucket`
- **Vì sao dùng `route.path` (template) thay vì `request.url.path`?** Nếu lấy URL thật làm label, khi bot quét hàng nghìn đường dẫn lạ (`/wp-admin`, `/.env`, `/a1b2c3`...), mỗi URL tạo ra một time series mới làm bùng nổ **cardinality** và tràn RAM của Prometheus. Gán `unmatched` cho route không khớp giữ số lượng series cố định.
- **Metric đã thêm:** Histogram `agent_question_length_chars` (buckets `20..2000`) trong [develop/app.py](./06-lab-complete/benchmark-observability/develop/app.py#L95-L98), đã xác minh xuất hiện tại `/metrics` (`agent_question_length_chars_count 1.0`, `agent_question_length_chars_sum 20.0`).

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

Nguồn số liệu: [load_v2_c1.json](./reports/load_v2_c1.json), [load_v2_c10.json](./reports/load_v2_c10.json), [load_v2_c50.json](./reports/load_v2_c50.json), [load_v2_c100.json](./reports/load_v2_c100.json) (300 requests/lần, `MOCK_SLOW_RATE=0.03`).

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
| ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 1 | 4.21 | 190.2 | 221.6 | 1686.3 | 1.33% | PASS |
| 10 | 39.60 | 190.2 | 219.5 | 1706.2 | 0.67% | PASS |
| 50 | 109.27 | 199.5 | 280.8 | 1703.6 | 1.67% | PASS |
| 100 | 41.81 | 907.0 | 5018.1 | 5404.8 | 0.67% | FAIL |

**Nhận xét:** RPS **không** tăng tuyến tính mãi theo concurrency. Từ `c=1` (`4.21 req/s`) lên `c=10` (`39.60 req/s`, gần gấp 10 lần) và `c=50` (`109.27 req/s`), hệ thống tận dụng tốt async I/O nên thông lượng tăng mạnh trong khi `p50` giữ quanh `190–200 ms`. Tuy nhiên tới `c=100`, single-worker `uvicorn` bị bão hòa hàng đợi sự kiện và tranh chấp kết nối trên cùng máy local, khiến `p50` vọt lên `907.0 ms`, `p95` nhảy lên `5018.1 ms` (vi phạm SLO `<= 500 ms`) và RPS sụt mạnh xuống còn `41.81 req/s`.

### 2.2 Tail latency

Nguồn số liệu (`--requests 300 --concurrency 20`): [load_v2_slow_0.json](./reports/load_v2_slow_0.json), [load_v2_slow_0.03.json](./reports/load_v2_slow_0.03.json), [load_v2_slow_0.1.json](./reports/load_v2_slow_0.1.json).

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
| :--- | ---: | ---: | ---: |
| `0` | 190.4 | 219.2 | 229.9 |
| `0.03` (mặc định) | 235.9 | 226.8 | 1697.3 |
| `0.1` | 315.6 | 1681.7 | 1712.3 |

**Nhận xét:** `p99` (và `p95` khi tỷ lệ chậm > 5%) là chỉ số nhạy nhất với request chậm bất thường. Ở `MOCK_SLOW_RATE = 0.03`, `avg` chỉ tăng nhẹ `+45.5 ms` (`190.4 → 235.9 ms`) trông có vẻ bình thường, nhưng `p99` nhảy vọt gấp `7.4` lần lên `1697.3 ms`. Ở `MOCK_SLOW_RATE = 0.1` (10% request chậm), `avg` mới là `315.6 ms` nhưng `p95` đã vọt lên `1681.7 ms` và làm **FAIL** SLO. Vì vậy SLO **không nên đặt theo average** (dễ che giấu nhóm người dùng phải chờ lâu) mà phải đặt theo percentile (`p95` / `p99`).

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

Nguồn số liệu: [eval_v1.json](./reports/eval_v1.json), [eval_v2.json](./reports/eval_v2.json), [eval_v2_fixed.json](./reports/eval_v2_fixed.json).

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
| :--- | ---: | ---: | ---: |
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100.0% (23/23) |
| Avg tokens / câu | 57.2 | 109.1 | 113.8 |
| Tổng cost (USD) | 0.000405 | 0.000762 | 0.000792 |
| Cost / câu đúng (USD) | 0.00040515 | 0.00003627 | 0.00003443 |
| Quality gate | FAIL | PASS (`>= 80%`) | PASS (`>= 100%`, 0 regression) |

**Những câu v2 trả lời sai ban đầu và cách sửa** (sửa `KNOWLEDGE_BASE` trong [develop/utils/mock_llm.py](./06-lab-complete/benchmark-observability/develop/utils/mock_llm.py#L115-L120) và đồng bộ sang [production/utils/mock_llm.py](./06-lab-complete/benchmark-observability/production/utils/mock_llm.py#L115-L120), không sửa `golden_dataset.jsonl`):

| ID | Keyword bị thiếu | Cách đã sửa |
| :--- | :--- | :--- |
| `security-02` | `token`, `hết hạn`, `chữ ký` | Thêm entry cho từ khóa `["jwt"]` giải thích khác biệt giữa API key cố định và JWT token có chữ ký số, chứa thông tin user và thời điểm hết hạn, xác minh stateless không cần tra database. |
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Thêm entry cho từ khóa `["hpa", "kubernetes", "autoscal"]` giải thích Kubernetes HPA tự động scale số pod theo CPU, memory hoặc custom metrics (RPS, độ dài hàng đợi). |

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

- So với `v1` (không có retrieval), `v2` sau khi sửa KB tốn gấp ~`1.99x` lượng token mỗi câu (`113.8` vs `57.2`) và ~`1.96x` tổng chi phí (`0.000792` vs `0.000405` USD), đồng thời `p50` latency tăng nhẹ ~`22 ms` (`188.2` vs `165.8 ms`) do thêm bước retrieval.
- Đổi lại, độ chính xác nhảy từ `4.3%` lên `100.0%` (`23/23`), khiến **chi phí trên mỗi câu trả lời đúng** (`cost_per_correct_usd`) giảm mạnh từ `0.00040515` USD xuống `0.00003443` USD (**rẻ hơn ~11.8 lần**). Điều này chứng minh `cost / câu đúng` là thước đo thực chất hơn `cost / câu` khi đánh giá nâng cấp RAG.

**Quality gate trong CI/CD (Exercise 7.3):** Đã cấu hình GitHub Actions workflow tại [.github/workflows/eval.yml](./.github/workflows/eval.yml) chạy tự động trên mỗi `pull_request` vào `main`. Script `eval/run_eval.py --min-accuracy 0.85` trả **exit code `1`** nếu `accuracy < 85%` hoặc phát hiện bất kỳ câu nào bị regression so với baseline, khiến CI job fail và chặn merge PR vào nhánh chính.

---

## 4. Observability stack (production)

### 4.1 Screenshot & Trả lời Exercise 7.4

- [x] Dashboard Grafana khi đang có tải ([grafana-dashboard.png](./screenshots/grafana-dashboard.png))
- [x] Một trace chậm trong Jaeger ([jaeger-slow-trace.png](./screenshots/jaeger-slow-trace.png))
- [x] Một trace lỗi trong Jaeger ([jaeger-error-trace.png](./screenshots/jaeger-error-trace.png))
- [x] Trang Alerts của Prometheus với 4/4 alert đang **firing** cùng lúc ([prometheus-alert-firing.png](./screenshots/prometheus-alert-firing.png))

**Trả lời Exercise 7.4 (quan sát thực tế từ Grafana + Prometheus + Nginx):**

1. **p95 và avg đang là bao nhiêu? Khoảng cách giữa chúng nói lên điều gì?**
   Trên Prometheus/Grafana khi chạy tải bình thường (`MOCK_SLOW_RATE = 0.03`), `avg` latency `/ask` là **`231.5 ms`** (`0.2315 s`) còn `p95` là **`291.3–293.4 ms`** (chênh lệch ~`60 ms`), trong khi đường `p99` trên biểu đồ Grafana vọt lên **`~1.7 s`**. Khoảng cách lớn giữa `avg`/`p95` và `p99` chứng tỏ phân phối latency bị lệch phải (heavy-tailed) do ~3% request dính tail latency `+1500 ms` từ upstream LLM.
2. **Panel "Requests/s theo instance": Nginx có chia đều traffic cho các instance không?**
   Có — Nginx phân tải round-robin gần như tuyệt đối đều nhau (trên Prometheus với 3 instance dưới tải 100 users: `172.21.0.5:8000` đạt **`20.40 req/s`**, `172.21.0.8:8000` đạt **`20.05 req/s`**, `172.21.0.9:8000` đạt **`19.99 req/s`**; dưới tải 30 users trên Grafana lần lượt là `4.56`, `4.47`, `4.45 req/s`).
3. **Vì sao input tokens/s lớn hơn output tokens/s?**
   Số liệu Prometheus đo được **`4667.8 input tokens/s`** so với **`2446.8 output tokens/s`** (input gấp ~`1.91x` output). Nguyên nhân là agent `v2` (RAG) luôn gửi kèm **system prompt + đoạn tài liệu ngữ cảnh được retrieve từ Knowledge Base + câu hỏi người dùng** vào phần input, nên prompt đầu vào dài gần gấp đôi câu trả lời ngắn gọn ở đầu ra.
4. **`curl -i http://localhost:8080/metrics` trả về gì? Vì sao?**
   Trả về **`HTTP/1.1 404 Not Found`** (từ Nginx `nginx/1.28.3`). Trong [nginx/nginx.conf](./06-lab-complete/benchmark-observability/production/nginx/nginx.conf#L22-L24), location `= /metrics` cố tình `return 404` để chặn truy cập công khai từ ngoài internet vì `/metrics` làm lộ cấu trúc route, lưu lượng, chi phí và nội bộ hệ thống; chỉ Prometheus trong mạng Docker nội bộ `obs_net` mới scrape trực tiếp `agent:8000/metrics`.

---

### 4.2 Thí nghiệm "phá hệ thống" và Unit Test Alert Rules

Kiểm thử đơn vị alert rules bằng `promtool`:

```text
$ docker run --rm -v "$PWD/prometheus:/p" --entrypoint promtool prom/prometheus:v3.16.0 test rules /p/alert_rules_test.yml
Processing test file: /p/alert_rules_test.yml
  SUCCESS
```

Kết quả chạy thực tế 5 thí nghiệm (truyền biến môi trường trực tiếp cho `docker compose`, chạy tải nền 30 users, đo thời gian thực từ lúc áp dụng lỗi đến lúc chuyển `firing` qua Prometheus `/api/v1/alerts` — xem 4 alert cùng firing tại [prometheus-alert-firing.png](./screenshots/prometheus-alert-firing.png)):

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
| :---: | :--- | :--- | :--- | :--- |
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` (`severity=critical`, giá trị `20.9%–23.6% > 5%`) | ~`85 s` (`pending` ở `+5.0 s` sau khi bật tải, `firing` ở `+60.2 s`, khớp `for: 1m`) | Golden Signals **Error rate** (đỏ) & **LLM calls theo kết quả** (`error` tăng mạnh) |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` (`severity=warning`, giá trị `1.93 s > 1 s`) | ~`145 s` (`pending` ở `+5.0 s`, `firing` ở `+120.3 s`, khớp `for: 2m`) | Golden Signals **Latency p95** (đỏ > 1s) & **Latency `/ask` — p50/p95/p99** |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` (`severity=warning`, giá trị `11.36 USD/h > 2 USD/h`) | ~`180 s` (`pending` ở `+35.1 s`, `firing` sau đủ `for: 2m` trên cửa sổ `rate(...[5m])`) | **Cost burn rate (USD/giờ)** (vọt vượt đường đỏ 2 USD/giờ) & **LLM cost (1h)** |
| D | `docker pause k5-day14-observability-agent-1` | `AgentInstanceDown` (`severity=critical`, `up == 0` trên `172.21.0.5:8000`) | `40.1 s` (`pending` ở `+10.1 s` sau lệnh pause, `firing` ở `+40.1 s`, khớp `for: 30s`) | Golden Signals **Instances up** (giảm từ 2 xuống 1) & **Requests/s theo instance** |
| E | `AGENT_VERSION=v1` | **Không có alert nào firing** (`active alerts: []`) | Không áp dụng | **Phiên bản đang chạy** (đổi sang `v1`), **Retrieval hit ratio** mất dữ liệu và **Tokens/s** giảm gần một nửa |

**Giải thích sâu thí nghiệm D & E:**

- **Thí nghiệm D (`docker pause` vs `docker stop`, và vì sao lỗi `504` không hiện trên metric của agent):** Dùng `docker pause` đóng băng process nhưng giữ container trong Docker DNS nên Prometheus scrape bị timeout và ghi nhận `up == 0` → kích hoạt `AgentInstanceDown` (nếu `docker stop`, container biến mất khỏi DNS nên Prometheus không còn target để báo down). Ngoài ra, khi Nginx gặp timeout chờ container treo và trả `504 Gateway Timeout`, request không bao giờ đi tới code middleware của agent nên metric `http_requests_total` của agent không đếm lỗi này — do đó production cần giám sát thêm ở tầng load balancer/ingress hoặc synthetic probe từ bên ngoài.
- **Thí nghiệm E không làm alert nào firing — cách phát hiện sự cố suy giảm chất lượng trong production:** Metric hạ tầng (RPS, latency, error rate 5xx) đều xanh khi agent trả HTTP `200` nhưng nội dung sai hoặc mất ngữ cảnh RAG. Để phát hiện sự cố chất lượng này, cần kết hợp: (1) **CI/CD Quality Gate** chạy `eval/run_eval.py` trên golden dataset trước mọi lần deploy (đã thiết lập ở [.github/workflows/eval.yml](./.github/workflows/eval.yml)), (2) **Online Evaluation** lấy mẫu định kỳ traffic production chấm bằng LLM-as-a-judge hoặc so khớp retrieval hit ratio (đặt thêm alert khi `retrieval_hit_ratio < 0.7` trên bản RAG), và (3) **User Feedback Signals** (thumbs up/down, tỷ lệ hỏi lại/thoát phiên).

---

### 4.3 Debug bằng trace (Jaeger + Log JSON khớp `trace_id`)

**1. Trace chậm nhất được phân tích** (ảnh [jaeger-slow-trace.png](./screenshots/jaeger-slow-trace.png)):

- `trace_id`: `b0b7a13ea188a533f3a362476e854282`
- Tổng thời gian: **`1665.6 ms`** (`1.7 s` trên giao diện Jaeger)
- Phân rã từng span (`service: observable-agent`):
  - `POST /ask`: `1665.6 ms`
  - `agent.run`: `1662.7 ms`
  - `agent.retrieve_context`: `23.3 ms` (`1.4%`)
  - **Span chiếm nhiều thời gian nhất:** **`chat mock-llm-small`** — **`1639.1 ms`** (**`98.4%`** tổng thời gian request; chứng minh nút thắt là cuộc gọi upstream LLM chứ không phải retrieval hay code FastAPI)
- Dòng log JSON tương ứng trích từ `docker compose -p k5-day14-observability logs agent | grep b0b7a13ea188a533f3a362476e854282`:

```json
{"ts": "2026-11-26T09:39:54.456436+00:00", "level": "INFO", "service": "observable-agent", "instance": "22726528a53d", "event": "llm_call", "trace_id": "b0b7a13ea188a533f3a362476e854282", "span_id": "dad96876461ea244", "request_id": "f44657e3bc6e", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 72, "output_tokens": 40, "cost_usd": 3.5e-05, "llm_ms": 1638.9}
```

**2. Trace lỗi được phân tích** (ảnh [jaeger-error-trace.png](./screenshots/jaeger-error-trace.png)):

- `trace_id`: `e2e6bd0a3f29ae308a7eb61ef20ef8f1`
- Tổng thời gian: **`103.7 ms`** (`POST /ask` trả `HTTP 503`; `agent.retrieve_context` = `16.4 ms`; `chat mock-llm-small` = `84.0 ms` đánh dấu `error.type = upstream_unavailable` kèm event `exception` tại `102.15 ms`: `utils.mock_llm.LLMError: Upstream LLM error: 503 Service Unavailable (mock)`).
- Dòng log JSON tương ứng trích từ container `agent`:

```json
{"ts": "2026-11-26T09:39:52.530928+00:00", "level": "INFO", "service": "observable-agent", "instance": "22726528a53d", "event": "llm_error", "trace_id": "e2e6bd0a3f29ae308a7eb61ef20ef8f1", "span_id": "a1d5a6b8b04ceda0", "request_id": "62d2c39887e9", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}
```

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Nguồn số liệu nguyên văn từ [scale_1_stats.csv](./benchmark-results/scale_1_stats.csv) (đúng 1 instance `agent` với `--no-deps`) và [scale_3_stats.csv](./benchmark-results/scale_3_stats.csv) (đúng 3 instance `agent` với `--no-deps`, giới hạn `0.5 CPU / 256M RAM` mỗi container):

### Bảng tổng hợp `Aggregated` (toàn bộ request `/ask` + `/health`)

| Số instance | Tổng request | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 7,740 | 65.15 | 190 | 460 | 1700 | 72 (0.93%) |
| 3 | 7,830 | 65.97 | 190 | 230 | 1700 | 60 (0.77%) |

### Bảng riêng endpoint chính `POST /ask`

| Số instance | Request `/ask` | RPS `/ask` | p50 (ms) | p95 (ms) | p99 (ms) | Failures `/ask` |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 7,031 | 59.18 | 200 | 500 | 1700 | 72 (1.02%) |
| 3 | 7,125 | 60.03 | 190 | 240 | 1700 | 60 (0.84%) |

**Giải thích kết quả:**

- **Scale từ 1 lên 3 instance cải thiện rõ rệt `p95` (giảm một nửa, từ `460 ms → 230 ms` ở Aggregated và `500 ms → 240 ms` ở `POST /ask`):** Với 1 container bị giới hạn `0.5 CPU`, tải 100 users gây hàng đợi trên event loop và tăng nhẹ thời gian chờ cục bộ (thậm chí `/health` p95 lên tới `54 ms`). Khi chia đều sang 3 container (~`20 req/s` mỗi instance), hàng đợi phía agent biến mất và `p95` rơi về đúng ngưỡng tự nhiên `230–240 ms` (`/health` p95 giảm còn `11 ms`).
- **Tuy nhiên `p50` (`190 ms`), `p99` (`1700 ms`) và tổng RPS (`~65–66 req/s`) gần như không đổi:** Nút thắt ở mức từng request nằm ở **độ trễ upstream LLM** (thời gian chờ I/O bình thường ~`150–190 ms` và tail latency ~`1700 ms` chiếm >98% tổng thời gian span như đã thấy trên Jaeger), còn tổng RPS bị chặn trên bởi số lượng user ảo cố định (`100 users` kèm think time 1–2s của Locust). Do đó scale ngang chỉ loại bỏ nghẽn CPU/queue ở tầng agent, muốn giảm `p99` phải xử lý ở tầng LLM (streaming, timeout + fallback model, caching câu hỏi lặp lại, hoặc tối ưu prompt).

---

## 6. Kết luận

- **3 bài học cốt lõi về benchmark & observability:**
  1. **Luôn đo và đặt SLO theo percentile (`p95`/`p99`) thay vì trung bình:** Chỉ 3–10% request chậm làm `p99`/`p95` vọt lên ~`1.7 s` trong khi `average` mới quanh `235–315 ms`, dễ tạo cảm giác an toàn giả.
  2. **Liên kết 3 trụ cột Metrics → Traces → Logs giúp rút ngắn thời gian tìm nguyên nhân gốc (MTTR):** Prometheus/Grafana cảnh báo *có vấn đề* (`p95`/`Error rate` đỏ) → Jaeger chỉ chính xác *chậm/lỗi ở span nào* (`chat mock-llm-small` chiếm `98.4%`) → `trace_id` kết nối thẳng tới dòng log JSON chi tiết để chẩn đoán.
  3. **Hạ tầng xanh không đồng nghĩa chất lượng AI tốt:** Đổi sang `v1` không kích hoạt bất kỳ alert hạ tầng nào dù accuracy tụt từ `100%` xuống `4.3%`; bắt buộc phải có Eval Quality Gate trên golden dataset trong CI/CD kết hợp theo dõi `cost / câu đúng`.
- **Metric và alert sẽ bổ sung khi đưa agent lên production thật:**
  - **Tầng Edge/Load Balancer:** Metric `nginx_http_requests_total{status=~"502|504"}` và synthetic blackbox healthcheck từ ngoài để bắt các lỗi timeout/bad gateway mà metric nội bộ của agent không nhìn thấy.
  - **Tầng Chất lượng & RAG:** Alert `LowRetrievalHitRatio` (`retrieval_hit_ratio < 0.7` trong 10 phút), theo dõi điểm online LLM-as-a-judge theo mẫu và tỷ lệ phản hồi tiêu cực từ người dùng.
  - **Tầng Bảo mật & Tài nguyên:** Metric đếm số lần bị chặn `401` (brute-force key), `429` (rate limit hit rate), `402` (budget exhausted), độ trễ kết nối Redis (`redis_command_duration_seconds`), và alert `HighContainerMemoryUsage` để phòng OOMKill.
