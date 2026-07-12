<div align="center">
  <h1>Perpetua</h1>
  <p><b>Workflow Engine and Orchestration Platform for Durable Execution</b></p>
  
  <p>
    <a href="https://github.com/Harishram4106/Perpetua/actions"><img src="https://github.com/Harishram4106/Perpetua/actions/workflows/ci.yml/badge.svg" alt="Build Status"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License"></a>
  </p>
</div>

---

<!-- 
GitHub Metadata (Topics):
workflow-engine, workflow-orchestration, event-sourcing, python, fastapi, postgresql, nextjs, distributed-systems, saas, durable-execution, temporal, orchestration
-->

## 📖 Project Description

Perpetua is a modern, distributed workflow engine designed to orchestrate long-running, fault-tolerant background processes. Built on the principles of **event sourcing** and **durable execution**, Perpetua allows developers to write workflows in plain code that seamlessly recover from failures.

### Why Perpetua Exists?
Modern applications require orchestrating complex distributed tasks—payments, emails, long-running ML jobs. Existing tools are often heavy, difficult to operate, or require steep learning curves. Perpetua exists to provide a lightweight, Postgres-backed alternative with built-in multi-tenancy, a stunning UI, and seamless developer ergonomics.

---

## ✨ Features
- **Durable Execution**: Workflows survive process crashes, network partitions, and deployments.
- **Event Sourcing**: Every state change is recorded immutably, ensuring full auditability and replayability.
- **Multi-tenant by Design**: Built-in support for organizations, role-based access control, and usage quotas.
- **Python & TypeScript SDKs**: Write type-safe workflows and activities in your language of choice.
- **Next.js Dashboard**: A beautiful, real-time control plane to monitor, cancel, and debug executions.
- **Observability Built-in**: Native support for OpenTelemetry and Prometheus metrics.

---

## 🏗 Architecture & Tech Stack

![Architecture Diagram](docs/images/architecture.svg)

- **API Layer**: FastAPI (Python)
- **Database**: PostgreSQL (SQLAlchemy + Alembic)
- **Frontend**: Next.js (React, Tailwind CSS, TypeScript)
- **Worker Engine**: Custom Python Event-Sourcing Loop
- **Deployment**: Docker, Docker Compose, Kubernetes

---

## 📸 Screenshots & GIFs

| Dashboard | Execution Detail |
| :---: | :---: |
| ![Dashboard](docs/images/dashboard.png) | ![Execution Detail](docs/images/execution_detail.png) |

| Workflow List | Admin Console |
| :---: | :---: |
| ![Workflow List](docs/images/workflow_list.png) | ![Admin Console](docs/images/admin_console.png) |

*Screenshots are regenerated from the live console with `e2e/screenshots.js`.*

---

## 🚀 Installation & Quick Start

### Docker (Recommended)
You can launch the entire stack (Postgres, API, Worker, and Frontend) with a single command:
```bash
git clone https://github.com/Harishram4106/Perpetua.git
cd Perpetua
cp .env.example .env
docker-compose up -d
```
The dashboard will be available at `http://localhost:3000`.

### Kubernetes
Base manifests are provided (deployments, services, migration job, HPA, PDB, network policy) and are schema-validated with `kubeconform` — but have not been exercised against a live cluster; treat them as a reviewed starting point:
```bash
kubectl apply -f k8s/base/
```
Review `k8s/base/secret.yaml` and `configmap.yaml` for your environment first. The `perpetua-migrate` Job must complete before the api/worker/orchestrator pods can serve real traffic on a fresh database.

For more details, check out the [Deployment Guide](docs/Deployment.md).

---

## 💻 Development & Testing

Setting up a local development environment is straightforward.

**Backend (Python)**:
```bash
uv sync
uv run pytest
uv run uvicorn api.main:app --reload
```

**Frontend (Next.js)**:
```bash
cd frontend
npm install
npm run dev
```

For in-depth developer workflows, see our [Local Development Guide](docs/Local_Dev.md).

---

## ⚡ Measured Performance

Task dispatch is push-based: a Postgres trigger emits `NOTIFY` on every task insert and workers/orchestrator block on `LISTEN` (with the poll interval kept only as a fallback for time-driven sweeps). Measured effect: **median start→COMPLETED latency is 54 ms** at low load — with pure 1s polling it was ~1.5 s.

Load-tested with [k6](https://k6.io) (`load_test/k6_load.js`) against a single-machine stack — one uvicorn API process, one worker, one orchestrator, local PostgreSQL 15 (pool: 5 + 10 overflow) on an Apple M5 / 16 GB. Each iteration starts a real workflow and polls it to completion:

| Concurrent users | HTTP p95 | HTTP errors | Complete lifecycles/sec | Completed < 5s |
|---:|---:|---:|---:|---:|
| 10 | 16 ms | 0% | 2.5 | 100% |
| 300 | 330 ms | 0% (20,684 reqs) | 44 | 100% |
| 1,000 | 2.1 s | **0%** (48,654 reqs) | 47 | 82% |

At 1,000 concurrent users the system **degrades gracefully rather than failing** — every request is served, but end-to-end completion latency exceeds the 5s target because the machine saturates (measured before and after the LISTEN/NOTIFY change: identical ceiling, confirming it is compute/DB-bound, not dispatch-bound).

**Scaling was measured, not assumed.** Adding workers on the *same* machine makes the 1,000-user ceiling *worse* (45 → 31 lifecycles/sec with 4 workers), because the host is already CPU-saturated — extra local processes only add scheduler and connection-pool contention. Two real findings came out of this: (1) lifting the ceiling requires scaling out across machines, which the lease-based architecture supports but a laptop cannot demonstrate; and (2) the phase-1 demo activity (`EchoActivity`) updates a single global counter row, a deliberate proof artifact that serializes concurrent workers — load tests use the contention-free `charge_demo` for scaling comparisons. Recovery throughput is also measured: after an orchestrator outage, a backlog of **9,839 stranded workflows drained to COMPLETED in 6 minutes** (~27/sec) with no losses.

---

## 📊 Observability
Perpetua provides out-of-the-box telemetry: Prometheus metrics are always exposed at `/metrics`, and OpenTelemetry traces are exported when `OTEL_EXPORTER_OTLP_ENDPOINT` is set (or to the console with `PERPETUA_OTEL_CONSOLE=1`).
Learn more in the [Observability Guide](docs/Observability.md).

---

## 🔌 SDKs & API
We provide robust SDKs for both Python and TypeScript, making it trivial to author distributed workflows. 
- [Python SDK Examples](examples/python_sdk/)
- [TypeScript SDK Examples](examples/typescript_sdk/)
- [API Reference](docs/API.md)

---

## 🗺 Roadmap
- [x] Task dispatch via Postgres `LISTEN/NOTIFY` (28× lower dispatch latency; poll retained only as a sweep fallback)
- [ ] Distributed Task Queues
- [ ] Cron Workflows
- [ ] Webhook triggers
- [ ] gRPC Worker API
- [ ] Enhanced UI metrics visualization

## 🧭 How This Was Built

Perpetua was built with heavy use of AI coding agents, directed and verified by a human. The architecture, correctness requirements, and acceptance criteria were human-decided; agents wrote most of the code; and every correctness claim was then verified against the running system rather than taken on faith — crash recovery is proven with real `SIGKILL`s, idempotency under real concurrent threads, tenant isolation with real cross-tenant requests, the deployment path by booting the containers in CI, and the performance numbers above by actually running the load. Where verification found agent-written code to be wrong (and it did, repeatedly — from an empty production workflow registry to health probes that crashed on real requests), the bugs are documented in the commit history rather than papered over. The honest claim is not "hand-written from scratch"; it is that every behavior this README describes has been observed working.

## ⚠️ Known Limitations
- Currently relies strictly on PostgreSQL for event sourcing. Support for other databases (MySQL, Spanner) is on the roadmap.
- The TypeScript SDK is currently in Alpha.

---

## 🤝 Contributing
We welcome contributions! Please see our [Contributing Guidelines](docs/Contributing.md) for details on how to get started.

## 📄 License
This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
