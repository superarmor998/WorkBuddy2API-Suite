# WorkBuddy2API-Suite · Single-Process Gateway + Portal

English | [简体中文](README.md)

**Truly fused into ONE program — not two services deployed side by side.**

- **One process**: `python run.py` (PID 1 in Docker). The gateway runtime is initialized inside the same Python process via `EmbeddedGatewayRuntime` (`backend/wb_embedded.py`), binding **no** separate socket and spawning **no** gateway child process.
- **One listening port**: a single `ThreadingHTTPServer` on port `8090` serves the portal SPA, portal `/api/*`, user model calls on `/v1/*` (portal self-metering proxy), and the native gateway panel routes (`/dashboard`, `/settings`, `/accounts`, `/panel/login`, `/health`, etc.).
- **One native web UI (no iframe)**: the portal's **运营后台 → 网关控制台** section provides four native pages in the same portal theme (Gateway Overview, Account Pool, Model Selection & Auto-Sync, Gateway Settings), calling backend bridge endpoints `/api/admin/gateway/*` server-to-server so panel tokens never reach the browser.
- **One deployment**: only `Dockerfile` and `docker-compose.yml` exist at the repository root — one service `app`, one published port `8090`, one host data directory `./runtime`.

## Quick Start

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite
cp .env.example .env
docker compose up -d --build
```

Or run locally without Docker (Python 3.9+, zero third-party runtime dependencies):

```bash
python run.py --port 8090 --data-dir ./runtime
```

Open `http://127.0.0.1:8090`:
- Initial admin password (if `SUITE_ADMIN_PASSWORD` is unset): `runtime/portal/bootstrap-admin.txt`
- Verification codes (default `file` mail backend): `runtime/outbox/*.txt`
- Native gateway panel password (for importing accounts in 网关控制台): `runtime/secrets/panel_password`

## Tests

```bash
python -m unittest suite.tests.test_config suite.tests.test_bootstrap -v
python -X utf8 suite/tests/smoke_fusion.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

## Architecture & Attribution

Routing and security design (including the per-start random `X-Suite-Internal-Hop` token preventing proxy recursion and the per-request gateway state reset): see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

MIT License. Gateway code from `niyouqianma/workbuddy2api-hub` (v2.9.7, MIT) and portal code from `superarmor998/Workbuddy2API-Hub-Portal` (MIT). See [UPSTREAM_BASE.md](UPSTREAM_BASE.md), [NOTICE](NOTICE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
