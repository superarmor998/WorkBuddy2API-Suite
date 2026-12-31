# WorkBuddy2API-Hub · Base + Portal Modules

English | [简体中文](README.md)

**WorkBuddy2API-Hub is the base. Your portal features are added as in-process modules — not the other way around.**

## Base (upstream `workbuddy2api-hub` v2.9.7)

- Runs via upstream's own `docker-entrypoint.sh` → `wb_upgrade.py` → `wb_proxy.py` (or upstream `start-wb-proxy.*` scripts locally).
- Listens on the base gateway port (default **8788**), with upstream `dashboard.html` as the `/` homepage, native `/v1/*` inference, native `/settings`, `/accounts`, `/panel/*` management routes, and upstream `./accounts` / `./usage` data directories.
- `Dockerfile` is upstream's original (compiling Go `wb-gateway` and the uTLS bridge) with one added line `COPY modules/ /app/modules/` and `GOPROXY` build args. `docker-entrypoint.sh` is untouched.

## Added Modules (`modules/`)

- A tiny optional hook `_install_optional_modules()` in `backend/wb_proxy.py` wraps the base `Handler` into `ModuleGatewayHandler` (skipped automatically if `modules/` is absent, `WB_SUITE_SKIP_MODULES=1`, or inside a Go worker).
- The module only mounts:
  - `/portal` and `/portal-assets/*` — the user portal / admin web UI (registration, email OTP, `sk-wb-` self-service API keys, model plaza, usage, plans & payments, redeem codes, invites, announcements and an admin console);
  - `/api/*` **excluding `/api/external/*`** (which belongs to the base) — module JSON APIs.
- A single link button "用户门户 / 运营模块 →" is injected into the base `/` HTML (using uncompressed `identity` transfer so gzip is never corrupted), opening `/portal` in a new tab on the same port.
- Module-issued `sk-wb-` keys are pushed into the base `api_keys` via `/settings/save` upsert, so users call the **base's native `/v1` directly**. Usage is pulled back into the module from `/usage/recent` (`usage.source="http"`, default 60s interval).

## Quick Start

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite
cp .env.example .env
docker compose up -d --build
```

- Base native dashboard: `http://127.0.0.1:8788/` (default password `admin` if untouched)
- Portal module: `http://127.0.0.1:8788/portal`
- Model API: `http://127.0.0.1:8788/v1` with a module-issued `sk-wb-` key

Module admin credentials (see `.env.example`):
- Email: `WB_MODULE_ADMIN_EMAIL` (default `admin@portal.local`)
- Initial password: `WB_MODULE_ADMIN_PASSWORD` or `portal-data/bootstrap-admin.txt` if auto-generated
- Verification codes (default `file` backend): newest file in `portal-data/outbox/`
- If you change the base panel password, set `WB_PANEL_PASSWORD` in `.env` to the same value so the module can still manage base keys.

## Tests

```bash
python -m unittest modules.tests.test_bridge -v
python -X utf8 modules/tests/smoke_module_mount.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

## License & Notes

MIT License. Base from `niyouqianma/workbuddy2api-hub` (MIT, original LICENSE in `docs/upstream/LICENSE-gateway`); module from `Workbuddy2API-Hub-Portal` (MIT). See [UPSTREAM_BASE.md](UPSTREAM_BASE.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/UPSTREAM_SYNC.md](docs/UPSTREAM_SYNC.md).

Use only in environments and with accounts you are authorized to operate.
