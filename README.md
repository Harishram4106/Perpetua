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
Base manifests are provided as a starting point (deployments, services, HPA, PDB, network policy):
```bash
kubectl apply -f k8s/base/
```
Review `k8s/base/secret.yaml` and `configmap.yaml` for your environment first; the `k8s/overlays/` directories are empty placeholders for environment-specific kustomizations.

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
- [ ] Distributed Task Queues
- [ ] Cron Workflows
- [ ] Webhook triggers
- [ ] gRPC Worker API
- [ ] Enhanced UI metrics visualization

## ⚠️ Known Limitations
- Currently relies strictly on PostgreSQL for event sourcing. Support for other databases (MySQL, Spanner) is on the roadmap.
- The TypeScript SDK is currently in Alpha.

---

## 🤝 Contributing
We welcome contributions! Please see our [Contributing Guidelines](docs/Contributing.md) for details on how to get started.

## 📄 License
This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
