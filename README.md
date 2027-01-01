# SAGE: Sequence-Aware Gateway Engine (V2)

**SAGE** (Sequence-Aware Gateway Engine) is a behavioral machine-learning bot detection reverse proxy for e-commerce web applications. Instead of relying on brittle client fingerprints, IP blacklists, or User-Agent rules, SAGE evaluates **session-level navigation behavior and macro-timing features** using binary XGBoost classifiers behind a Spring Cloud Gateway reverse proxy.

[![CI](https://github.com/YashDevrukhakar14/sage-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/YashDevrukhakar14/sage-engine/actions/workflows/ci.yml)
![Enforcement Status](https://img.shields.io/badge/enforcement-disabled%20(shadow%20mode)-red)
![Gateway](https://img.shields.io/badge/gateway-Java%2021%20%7C%20Spring%20Cloud-blue)
![ML Service](https://img.shields.io/badge/ml--service-Python%20%7C%20FastAPI%20%7C%20XGBoost-green)

> **Scientific status.** Pre-registered live safety gates were **not met** (macro bot recall target >= 90%; observed 33.3%–66.7% across campaigns A–C because `asset_fetching_bot` evades all deployed models at 0.0% recall). **Automated blocking remains disabled (`ENFORCEMENT_ENABLED=false`)** — SAGE operates strictly in observe-only shadow mode. All numbers below match [`docs/RESULTS.md`](docs/RESULTS.md) and the committed JSON outputs under `results/`.

---

## Table of Contents

1. [At a Glance](#1-at-a-glance)
2. [Dashboard & Observability Showcase](#2-dashboard--observability-showcase)
3. [Architecture & Data Flow](#3-architecture--data-flow)
4. [Behavioral Feature Contract](#4-behavioral-feature-contract)
5. [Results of Record (Axes A–D)](#5-results-of-record-axes-ad)
6. [Limitations & Open Findings](#6-limitations--open-findings)
7. [Getting Started](#7-getting-started)
8. [Reproducing Results & Validation](#8-reproducing-results--validation)
9. [Documentation & Repository Map](#9-documentation--repository-map)

---

## 1. At a Glance

| Evaluation Axis | Dataset / Workload | Key Finding | Source |
|---|---|---|---|
| **A. Offline (6-month EClog)** | 35.2 M requests · 1.38 M sessions · 300 k clients | v7 prefix 8-feat: **0.9998 ROC-AUC**, **0.9896 PR-AUC**, 184/184 recall at **0.93% FPR**; `java` family holdout drops to **74.4%** | [`eclog6m_evaluation.json`](results/offline/eclog6m_evaluation.json) |
| **B. Timestamp Resolution** | 12,935 scored test sessions · 5 jitter draws | Sub-second jitter shifts **48.05%** of navigation gaps (>10%), yet moves client ROC-AUC by **<= 0.00056** | [`eclog6m_resolution_sensitivity.json`](results/offline/eclog6m_resolution_sensitivity.json) |
| **C. Gateway Overhead** | 4 modes × 3 concurrencies × 3 reps (single host) | Median (p50) async overhead **3.2–4.0 ms**; pre-registered gate **R7 fails at 52.07 ms** (p95 delta at c=8) | [`summary.json`](results/benchmark/bench-final-1971425f/summary.json) |
| **D. Live Shadow Campaigns** | Synthetic traffic · 7 profiles · Runs A, B, C | Timing shadow 8-feat: **0.00% human FPR**, **33.3%–66.7% recall** (G6 **failed**); `asset_fetching_bot` **0.0%** across all models | [`regrade_runs_AB.json`](results/regrade_runs_AB.json) · [`grade.json`](results/campaign_c/diverse-6a1619a7/grade.json) |

---

## 2. Dashboard & Observability Showcase

### React SOC Command Center (`sage-dashboard/sage-ui`)

Live observe-only dashboard connected to the Kafka telemetry stream (`gateway-telemetry`) via a Socket.IO bridge (`sage-dashboard/bridge.js`).

> *Capture note:* The two screenshots below were captured from the unmodified `sage-dashboard/sage-ui` frontend replaying genuine archived telemetry from Campaign C (`telemetry/campaign_c/diverse-6a1619a7/telemetry_diverse-6a1619a7.jsonl.gz`) over a local Socket.IO replay adapter. Service health latency (`2 ms`) reflects the median Campaign C `prodInferenceLatencyMs` (`2.43 ms`, n = 1,351). Because enforcement is disabled, `Allow` is 100.0% (`0` blocked, `0` throttled).

![SAGE Command Center Overview](docs/screenshots/dashboard_overview.png)
*Command Center overview showing service health indicators, global counters, traffic velocity gauge, shadow-mode action distribution (`Allow: 100.0%`), ML confidence gauge, threat-class breakdown (`Human 81.6%`, `Scraper 18.4%`), and top endpoint hotspots (`/api/search` flagged as `SCRAPER`).*

![SAGE Command Center Feature Monitor and Live Threat Log](docs/screenshots/dashboard_features_logs.png)
*Lower panels showing real-time behavioral feature telemetry (`Feature Monitor`) alongside the `Live Threat Log`, including high-confidence `Bot Detection` rows (`99.9%`) logged as `Allow` in shadow mode.*

### Grafana Monitoring Dashboards (`grafana/provisioning/`)

> *Capture note:* These screenshots originate from the repository's earlier Grafana captures (`evaluation/images/1.png` and `evaluation/images/2.png`), recorded during an enforcement-enabled load test run (which is why HTTP `403` blocks appear below). Current default configuration runs in shadow mode (`ENFORCEMENT_ENABLED=false`).

| Real-Time Traffic Overview | Threat Detection & Enforcement |
|---|---|
| ![Grafana Traffic Overview](docs/screenshots/grafana_traffic_overview.png) | ![Grafana Threat Detection](docs/screenshots/grafana_threat_detection.png) |

---

## 3. Architecture & Data Flow

SAGE separates **infrastructure capacity protection** from **behavioral bot classification**:

1. **Tier 1 — Gateway & Rate Limiter (Java 21 / Spring Cloud Gateway):** Virtual-thread reverse proxy using Redis 7 Lua scripts for generic token-bucket capacity protection and temporary ban enforcement memory. It does not classify bots via User-Agent rules, IP prefixes, or signatures.
2. **Tier 2 — Behavioral ML Service (Python / FastAPI / XGBoost):** Sole classification authority. Evaluates rolling sliding-window session features (up to 50 non-static requests, 5-minute inactivity timeout) once a session crosses the minimum scoring gate (**> 20 non-static requests** and **> 3 s duration**).
3. **Streaming & Observability:** Telemetry events publish asynchronously to Apache Kafka (`gateway-telemetry`) and feed Prometheus/Grafana and the React SOC dashboard (`sage-dashboard/`).

![SAGE V2 Architecture](archi_sage.png)

```mermaid
flowchart LR
    Client["HTTP Client"] -->|"HTTP :8083"| GW["SAGE Gateway (Java 21 + Virtual Threads)"]
    GW -->|"Tier 1: Lua Token Bucket + Ban Cache"| Redis[("Redis 7")]
    GW -->|"Proxy Request"| Target["Mock E-Commerce Target (:3030)"]
    GW -->|"Async POST /predict (>20 non-static req, >3s)"| ML["ML Inference Service (FastAPI + XGBoost :8000)"]
    ML -->|"prod_sage_binary_7feat + shadow_eclog_timing_8feat + extra shadow"| ML
    GW -->|"Telemetry Events"| Kafka["Kafka (gateway-telemetry)"]
    Kafka --> Bridge["Socket.IO Bridge (:6006)"] --> UI["React SOC UI (:5173)"]
    Prom["Prometheus (:9091)"] -->|"Scrape /actuator/prometheus & /metrics"| GW
    Prom -->|"Scrape /metrics"| ML
    Graf["Grafana (:5050)"] -->|"PromQL"| Prom
```

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant GW as SAGE Gateway
    participant R as Redis 7
    participant ML as FastAPI + XGBoost
    participant K as Kafka (gateway-telemetry)

    Client->>GW: HTTP Request
    GW->>R: Eval Lua token-bucket & temporary ban check
    alt Rate limit or active ban exceeded
        GW-->>Client: 429 / 403 (if ENFORCEMENT_ENABLED=true)
    else Allowed
        GW->>R: Update sliding-window session hash (<= 50 req / 5 min)
        GW-->>Client: Proxy response from Target
        opt Session > 20 non-static req and > 3s elapsed
            GW->>ML: Async POST /predict (9 behavioral features)
            ML-->>GW: Prod + Shadow scores & SHA-256 metadata
        end
        GW->>K: Publish telemetry event (shadow action = Allow)
    end
```

### Technology Stack

| Layer | Technologies |
|---|---|
| **Gateway / Reverse Proxy** | Java 21, Spring Boot, Spring Cloud Gateway, Virtual Threads (Project Loom) |
| **ML & Evaluation** | Python 3.12 (results of record) / 3.11 (container), XGBoost, Scikit-learn, FastAPI, Pandas, NumPy, SciPy |
| **State & Streaming** | Redis 7 (Lua token bucket + telemetry cache), Apache Kafka (single broker locally) |
| **Dashboard & Observability** | React 19, Vite, Recharts, Socket.IO (`sage-dashboard/`), Prometheus, Grafana |
| **Traffic & Testing** | Python ThreadPool harness, Locust, Playwright, Puppeteer Stealth, pytest, JUnit/Maven |
| **CI** | GitHub Actions (Java + Python test suites, frozen model integrity check, dashboard build/lint, Compose validation) |

Kafka producer guarantees (`acks=all`, idempotence, timeouts), multi-broker configuration (`RF=3`, `min.insync.replicas=2`), and the single-broker local Compose limitation are documented in [`docs/KAFKA_DELIVERY.md`](docs/KAFKA_DELIVERY.md).

---

## 4. Behavioral Feature Contract

Sessions are scored across a rolling sliding window once they pass the scoring gate (**> 20 non-static requests** and **> 3 s elapsed**).

| Feature | Definition | Detection Role |
|---|---|---|
| `SAGE_Session_Depth` | Count of non-static requests in the rolling window | Enforces minimum scoring gate (> 20) |
| `SAGE_Temporal_Variance` | Coefficient of variation (std / mean) of inter-arrival times (IAT) | Flags uniform or robotic request cadence |
| `SAGE_Request_Velocity` | Requests per second across active session duration | Captures volumetric bursts |
| `SAGE_Behavioral_Diversity` | Shannon entropy of visited canonical paths | Separates repetitive scraping from organic browsing |
| `SAGE_Endpoint_Concentration` | Share of requests targeting the single most frequent endpoint | Detects targeted hammering or price sweeps |
| `SAGE_Cart_Ratio` | Fraction of cart/checkout requests in the session | Captures conversion intent |
| `SAGE_Asset_Skip_Ratio` | Non-static requests relative to total requests | Flags clients that skip CSS/JS/image assets |
| `SAGE_NonStatic_Navigation_Gap` | Median IAT (seconds) between non-static requests | Captures human reading dwell vs. automation |
| `SAGE_NonStatic_Long_Gap_Ratio` | Fraction of non-static IAT intervals >= 500 ms | Distinguishes human pauses from scripted pacing |

---

## 5. Results of Record (Axes A–D)

Every metric below is generated by a committed script from committed or hash-pinned inputs and protocols committed **before** evaluation (`git log`). Full intervals, Brier scores, and hashes live in [`docs/RESULTS.md`](docs/RESULTS.md) and `results/`.

### Axis A — Six-Month EClog Offline Evaluation (Client Level)

Client-grouped 60/20/20 hash split (`configs/split_eclog6m_v1.json`) yielding **184 bot** and **7,307 human** scored test clients (client score = max across scored sessions). Thresholds are selected on **validation** (FPR <= 1%) and applied unchanged to test.

> *Label caveat:* EClog labels come from a **User-Agent rule** (`label_eclog.py`), not independent ground truth. AUCs measure agreement with self-identified crawlers; disguised bots are absent.

![Axis A Offline EClog6m Evaluation](docs/screenshots/eval_offline_eclog6m.png)

| Model | ROC-AUC (95% CI) | PR-AUC | Operating Point | Recall | Human FPR |
|---|---:|---:|---|---:|---:|
| **v7 prefix 8-feat** | **0.9998** (0.9995–1.0000) | **0.9896** | val FPR <= 1% (`thr 0.0176`) | 184/184 (100%) | **0.93%** (68/7,307) |
| **Markov path baseline** | **0.9989** (0.9982–0.9994) | **0.9381** | val FPR <= 1% (`thr -1.3517`) | 184/184 (100%) | **0.86%** (63/7,307) |
| **Frozen timing 8-feat** | **0.9980** (0.9965–0.9993) | **0.9293** | fixed `thr 0.35` | 180/184 (97.8%) | **0.30%** (22/7,307) |
| **Frozen 7-feat (`sage_binary_model`)** | 0.9128 (0.9053–0.9199) | 0.1417 | fixed `thr 0.50` | 184/184 (100%) | **82.07%** (5,997/7,307) |

Precision of the v7 operating point is **73%** at 2.5% bot prevalence. **Crawler-family holdout** (retrain with one family excluded): `bingbot` **99.6%** (503/505), `mj12bot` **97.2%** (279/287), `google` **100%** (71/71), `other` **100%** (36/36), `java` **74.4%** (32/43; 95% CI 59%–86%). Because `bingbot` and `mj12bot` represent **84%** of scored bot clients (792/942), pooled recall mostly reflects those two crawlers. Only **1.5%** of bot sessions and **9.4%** of human sessions reach the scoring gate.

### Axis B — Timestamp Resolution Sensitivity

EClog logs use 1-second timestamps while the gateway measures milliseconds. Perturbing 12,935 scored test sessions with uniform sub-second jitter (5 draws, seeds 42–46) shifts **48.05%** of `NonStatic_Navigation_Gap` values and **19.26%** of `NonStatic_Long_Gap_Ratio` values by >10%, yet moves client ROC-AUC by at most **0.00056** — crossing no pre-declared sensitivity threshold.

![Axis B Resolution Sensitivity](docs/screenshots/eval_resolution_sensitivity.png)

### Axis C — Gateway Overhead Benchmark (`bench-final-1971425f`)

4 modes (`off`, `features`, `async`, `sync`) × 3 concurrency levels (1, 8, 32) × 3 repetitions, 200 req/worker, 3:1 non-static:static mix, 20 ms think time, 0 errors.

![Axis C Gateway Overhead Benchmark](docs/screenshots/eval_gateway_overhead.png)

Median (p50) overhead of async scoring vs. proxy-only stays at **3.2–4.0 ms** across all concurrencies. However, the pre-registered tail-latency gate **R7 (max p95(async) − p95(off) < 50 ms) FAILED at 52.07 ms** at concurrency 8. All components and the load generator shared one laptop (i5-13420H, 12 threads, 16 GB RAM, CPU governor `powersave`), so p95 includes local CPU contention.

### Axis D — Live Shadow Campaigns (Runs A, B, and C)

Synthetic traffic with 7 profiles routed through the real gateway (`results/regrade_runs_AB.json` and `results/campaign_c/diverse-6a1619a7/grade.json`, tag `v3-campaign-c`). Runs A and B have 350 clients (200 human, 150 bot); Run C has 450 clients (300 human, 150 bot).

![Axis D Live Shadow Campaigns Comparison](docs/screenshots/eval_campaign_comparison.png)

| Run | Scored | Timing 8-feat Recall | Timing 8-feat Human FPR | Prod 7-feat Human FPR | Pre-registered G6 (>= 90%) |
|---|---:|---:|---:|---:|---|
| **A** (`diverse-8881bc1c`) | 341/350 | 60.67% | 0.00% (0/200) | 35.00% (70/200) | **FAILED** |
| **B** (`diverse-ba1a90e8`) | 297/350 | 33.33% | 0.00% (0/200) | 32.50% (65/200) | **FAILED** |
| **C** (`diverse-6a1619a7`) | 450/450 | 66.67% | 0.00% (0/300; upper 95% 0.99%) | 34.33% (103/300) | **FAILED** |

Key negative findings from Run C:
- **`asset_fetching_bot` evades every deployed model (0.0% recall).** Fetching CSS/JS/images produces browser-like asset ratios (26% skip) and 0.18 s gaps.
- **The production 7-feature model is not a safe baseline.** It flags 32.5%–35.0% of synthetic humans and 82.07% of EClog test humans at threshold 0.50.
- **EClog-calibrated v7 thresholds do not transfer.** On Run C, the frozen threshold (`0.0176`) flags **98.67%** of humans; the stricter threshold (`0.9929`) flags **0.00%** of bots due to 10–100× higher request velocity in synthetic traffic.
- **Enforcement remains disabled (`ENFORCEMENT_ENABLED=false`).**

> *Note on earlier README claims:* The one-day EClog holdout (95.87% / 1.21%), the unverified Zanbil.ir cross-site claim, the non-deployed LOPO Isolation Forest hybrid claim, and the old "60.67%–66.67%" recall range (omitting Run B's 33.33%) are superseded by the results of record above. See [`docs/RESULTS.md` §6](docs/RESULTS.md#6-results-that-differ-from-the-earlier-manuscriptreadme-claims) for the complete reconciliation table.

---

## 6. Limitations & Open Findings

1. **Weak offline labels:** EClog bot labels reflect a User-Agent rule (self-identified crawlers); stealth/disguised bots are absent.
2. **Synthetic live campaigns:** Seven scripted profiles on a mock target site, single gateway, one seed set per run; `asset_fetching_bot` remains undetected.
3. **Timestamp granularity gap:** EClog is 1 s while the gateway measures ms; Axis B bounds perturbation sensitivity but cannot substitute for native ms training logs.
4. **Threshold distribution shift:** EClog operating points fail to transfer directly to higher-velocity live traffic.
5. **Single-host benchmark:** Axis C overhead reflects laptop CPU contention (`powersave` governor); multi-host benchmarking is pending.
6. **Runtime Python mismatch:** Results of record ran on Python 3.12; the container image pins Python 3.11.
7. **Cross-site validation unavailable:** The restricted Zanbil.ir source file fails checksum verification here and is not reproduced or endorsed.
8. **Single-broker local Kafka:** `infra/docker-compose.yml` uses RF=1 / `min.insync.replicas=1` for local dev only; see [`docs/KAFKA_DELIVERY.md`](docs/KAFKA_DELIVERY.md).

Planned follow-ups are tracked in [`Future Enhancements.md`](Future%20Enhancements.md).

---

## 7. Getting Started

### Prerequisites

- Docker & Docker Compose (v2.20+)
- Java 21 JDK (for local gateway builds/tests)
- Python 3.11+ (3.12 used for results of record)
- Node.js 20.19+ or 22.12+ (for the optional React dashboard)

### Quick Start (Docker Compose)

```bash
# 1. Clone the repository
git clone https://github.com/YashDevrukhakar14/sage-engine.git
cd sage-engine

# 2. Configure optional environment overrides (copy infra/.env.example -> infra/.env)
export SAGE_REDIS_HOST_PORT=6390          # if host Redis occupies 6379
export SAGE_PROBE_SECRET=$(openssl rand -hex 16)
# export EXTRA_SHADOW_MODEL_FILES=eclog6m_prefix_8feature_v1.pkl  # Campaign C shadow only

# 3. Start the core stack
docker compose -f infra/docker-compose.yml up -d --build redis zookeeper kafka ecommerce-shell sage-ml sage-gateway

# 4. Verify health
curl http://localhost:8083/actuator/health
curl http://localhost:8000/health
```

Security and configuration notes (all options documented in [`infra/.env.example`](infra/.env.example)):
- Route admin endpoint (`POST /admin/routes`) is **disabled** unless `SAGE_ADMIN_TOKEN` is set (sent via `X-SAGE-Admin-Token`).
- `X-Forwarded-For` / `X-Real-IP` are honoured only from `SAGE_TRUSTED_PROXIES` (defaults to loopback + private ranges).

### Optional Live Dashboard

```bash
# Terminal 1: Kafka -> Socket.IO bridge (http://localhost:6006)
cd sage-dashboard && npm install && npm start

# Terminal 2: React SOC UI (http://localhost:5173)
cd sage-dashboard/sage-ui && npm install && npm run dev
```

### Service Endpoints & Key APIs

| Service | Endpoint / URL | Purpose |
|---|---|---|
| **SAGE Gateway** | `http://localhost:8083/actuator/health` | Gateway health & Actuator probes |
| **SAGE Gateway** | `POST http://localhost:8083/admin/routes` | Dynamic route admin (disabled unless `SAGE_ADMIN_TOKEN` is set) |
| **SAGE ML Service** | `POST http://localhost:8000/predict` | Score `GatewayTelemetry` across prod + shadow XGBoost models |
| **SAGE ML Service** | `GET http://localhost:8000/health` | Model readiness, SHA-256 hashes, feature maps & contract hash |
| **SAGE ML Service** | `GET http://localhost:8000/metrics` | Prometheus counters & latency histograms |
| **Mock E-Commerce Target** | `http://localhost:3030` (direct) · `http://localhost:8083/products` (via gateway) | Target web application |
| **React SOC Dashboard** | `http://localhost:5173` (bridge on `:6006`) | Live shadow-mode telemetry console |
| **Grafana / Prometheus** | `http://localhost:5050` / `http://localhost:9091` | Metrics visualization & scraping |
| **Kafka UI / RedisInsight** | `http://localhost:8090` / `http://localhost:5540` | Stream & cache inspection |

---

## 8. Reproducing Results & Validation

Full step-by-step instructions (including EClog download, session rebuild, Campaign C grading, and benchmark reruns) are in [`docs/REPRODUCE.md`](docs/REPRODUCE.md).

```bash
# Automated test suites
python3 -m venv .venv && .venv/bin/pip install -r ml_pipeline/requirements.txt -r ml_pipeline/requirements-harness.txt pytest==8.3.4
.venv/bin/python -m pytest ml_pipeline/tests -q             # 98 passed, 1 skipped locally
(cd sage-gateway && ./mvnw -o test)                         # 37 Java Gateway unit tests (requires JDK 21)

# Dashboard checks
(cd sage-dashboard && npm test)                             # 6 passed
(cd sage-dashboard/sage-ui && npm test && npm run lint && npm run build)

# Cryptographic frozen-model integrity check (tag v2-frozen-models-v6)
.venv/bin/python ml_pipeline/scripts/evaluate/verify_frozen_manifests.py
```

Running `load-tests/diverse-shadow-traffic.py` requires a clean git tree, `SAGE_PROBE_SECRET`, `--frozen-manifest`, and `--campaign-config`. Grading the archived Run C (`diverse-6a1619a7`) requires no Docker stack — see [`docs/REPRODUCE.md` §6](docs/REPRODUCE.md#6-axis-d-campaign-c---1-h).

---

## 9. Documentation & Repository Map

| Document | Contents |
|---|---|
| [`docs/RESULTS.md`](docs/RESULTS.md) | Canonical results of record across Axes A–D, limitations, and reconciliation with earlier claims |
| [`docs/REPRODUCE.md`](docs/REPRODUCE.md) | Hardware specs, data download, session build, and reproduction commands |
| [`docs/KAFKA_DELIVERY.md`](docs/KAFKA_DELIVERY.md) | Producer delivery guarantees, multi-broker config (`RF=3`, `min.insync.replicas=2`), and local limits |
| [`docs/jnsm/STEP_A_AUDIT.md`](docs/jnsm/STEP_A_AUDIT.md) | Engineering audit log and historical remediation notes |
| [`docs/jnsm/SESSION_IDENTITY.md`](docs/jnsm/SESSION_IDENTITY.md) | Sessionization identity design notes |
| [`Future Enhancements.md`](Future%20Enhancements.md) | Open research, deployment, reproducibility, and deferred audit items |
| [`results/benchmark/README.md`](results/benchmark/README.md) | Canonical benchmark selection and reasons for superseded runs |
| [`telemetry/README.md`](telemetry/README.md) | Archived Campaign A/B/C telemetry provenance and checksums |
| [`sage-dashboard/README.md`](sage-dashboard/README.md) | Kafka-to-Socket.IO bridge and React dashboard layout |
