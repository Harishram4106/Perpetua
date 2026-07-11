# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [v1.0.0-rc2] - 2026-07-11

### Added
- Complete rewrite of documentation and project structure for GitHub release.
- Added comprehensive `.env.example` and `.gitignore`.
- Next.js dashboard with full observability and workflow execution metrics.
- Added comprehensive examples for Python SDK, TypeScript SDK, REST API, and Workflow definitions.
- Initial CI pipeline for backend and frontend tests.
- MIT License.

### Changed
- Refactored `api/`, `worker/`, and `common/` namespaces to standard layouts.
- Migrated all markdown files into `docs/` and standardized naming.
- Cleaned up local artifacts and unnecessary caches.

### Security
- Audited repository for secrets. Removed dummy testing secrets and replaced with placeholders.
