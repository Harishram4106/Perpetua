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

![Architecture Diagram](docs/images/architecture.png)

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

*Additional screenshots available for Billing, Metrics, and Observability in the `docs/images/` directory.*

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

Load-tested with [k6](https://k6.io) (`load_test/k6_load.js`) against a single-machine stack — one uvicorn API process, one worker, one orchestrator, local PostgreSQL 15 (pool: 5 + 10 overflow) on an Apple M5 / 16 GB. Each iteration starts a real workflow and polls it to completion:

| Concurrent users | p95 latency | p99 latency | HTTP errors | Complete lifecycles/sec | Completed < 5s |
|---:|---:|---:|---:|---:|---:|
| 10 | 16 ms | — | 0% | 2.5 | 100% |
| 300 | 56 ms | 97 ms | 0% (21,837 reqs) | 36 | 100% |
| 1,000 | 1.93 s | 2.12 s | **0%** (52,849 reqs) | 44 | 85% |

At 1,000 concurrent users the system **degrades gracefully rather than failing** — every request is served, but end-to-end completion latency exceeds the 5s target because the single poll-based worker/orchestrator pair saturates. Scaling workers horizontally (supported) or moving task dispatch from polling to `LISTEN/NOTIFY` (roadmap) lifts this ceiling.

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
- [ ] Task dispatch via Postgres `LISTEN/NOTIFY` (replace poll loops; lifts the measured 1k-user latency ceiling)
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
