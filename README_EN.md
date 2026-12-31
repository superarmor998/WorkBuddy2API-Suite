# WorkBuddy2API-Hub · Native Module Integration

English | [简体中文](README.md)

> **Credits & Attribution**: Built upon upstream [workbuddy2api-hub](https://github.com/niyouqianma/workbuddy2api-hub) by the original author & maintainer **[@ardeyouxipianyi](https://github.com/ardeyouxipianyi)** (hosted at `niyouqianma/workbuddy2api-hub`, base v2.9.7), enhanced by **[@superarmor998](https://github.com/superarmor998)** with portal modules from `superarmor998/Workbuddy2API-Hub-Portal` integrated into upstream's native admin UI plus a separate `/user` portal page.

**Built on top of upstream `workbuddy2api-hub`. Portal features are integrated directly into upstream's own `dashboard.html` and backend routes — no jump links, no separate page, no second login.**

## What you get

- Runs through upstream's unmodified launcher chain: `docker-entrypoint.sh` → `wb_upgrade.py` → `wb_proxy.py` on port **8788** (or upstream `start-wb-proxy.*` scripts locally).
- Visiting `/` serves upstream's native purple `WorkBuddy gateway console` (`frontend/dashboard.html`) — with a new native sidebar group **用户与运营** added directly inside `#nextNav`:
  - **用户管理 (`modUsers`)** — list users, create users (auto-provisions `sk-wb-` keys into the base `api_keys`), change plan, suspend/enable, reset password.
  - **模型广场 (`modModels`)** — base-synced model catalog with tier & visibility toggles, plus manual re-sync from base.
  - **套餐与兑换 (`modPlans`)** — plan quota/concurrency editing and redeem code generation/toggling.
  - **运营后台 (`modOps`)** — gateway sync health, on-demand usage sync, announcements, audit log.
- Clicking a new tab switches `.main-page` sections **inside the same page** (`/?tab=modUsers`), styled with upstream's own CSS variables and `.card` / `table` / `.badge` / `button` classes. Upstream's original 11 tabs continue to work untouched.
- Authentication reuses upstream's `X-Panel-Token` session: `/api/admin/*` requires `self._panel_ok()` and then calls `wbportal.api.Api` handler methods in-process. There is no second login and no proxy hop to another HTTP server.
- `/v1/*` inference goes 100% to the base's native routes with module-provisioned `sk-wb-` keys.

## Quick Start

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite
cp .env.example .env
docker compose up -d --build
```

Admin console: `http://127.0.0.1:8788/` (panel password, upstream default `admin`, plus a native sidebar Logout button).
User portal (separate page, no admin password field): `http://127.0.0.1:8788/user` (email register/login + self-service workspace).

**Password note**: if you change the base panel password, set `WB_PANEL_PASSWORD` in `.env` to the same value and run `docker compose up -d` so the module backend can keep syncing keys, models and usage to the base gateway.

## Tests

```bash
python -m unittest modules.tests.test_bridge -v
python -X utf8 modules/tests/smoke_module_mount.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

## Notes & License

- Requires `WB_GATEWAY_ENGINE=python` (default) for the in-process module.
- Module usage ledger pulls from `/usage/recent` every 60s (`usage.poll_seconds`).

MIT License. Base from `niyouqianma/workbuddy2api-hub` (MIT); module business logic from `Workbuddy2API-Hub-Portal` (MIT). See [UPSTREAM_BASE.md](UPSTREAM_BASE.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/UPSTREAM_SYNC.md](docs/UPSTREAM_SYNC.md).

Use only with accounts and environments you are authorized to operate.
