# WorkBuddy2API-Suite · Gateway + Portal All-in-One

English | [简体中文](README.md)

**One repository, one container, one command** that fuses the WorkBuddy2API-Hub gateway (data plane)
with the Workbuddy2API-Hub-Portal (control plane and user front end), plus a supervision layer that
wires them together automatically.

- **Gateway (upstream v2.9.7, kept intact under `backend/`, `gateway/`, `frontend/`, `tools/`)**:
  multi-provider OpenAI-compatible API (WorkBuddy intl/cn, CodeArts, Raccoon), Python & Go engines,
  multi-account pool, proxy slots, uTLS bridge and native admin dashboard.
- **Portal (`portal/wbportal/`)**: user registration with email OTP, TOTP 2FA, `sk-wb-` API key issuance
  and rotation, model plaza, usage insights, plan/payment/redeem modules and an operations admin panel.
- **Fusion layer (`suite/`)**: unified config (`suite.json` / env), persistent auto-generated secrets
  (gateway panel password and TOTP key, never written in plaintext to portal config files),
  health-gated startup (gateway first, then portal), exponential-backoff restarts and graceful
  process-group shutdown.

## Quick Start (Docker Compose)

```bash
git clone https://github.com/superarmor998/WorkBuddy2API-Suite.git
cd WorkBuddy2API-Suite
cp .env.example .env
docker compose up -d --build
# In China / restricted Go proxy networks:
# GOPROXY=https://goproxy.cn,direct docker compose up -d --build
```

| Endpoint | Default address | Notes |
|---|---|---|
| Portal UI & OpenAI API | `http://127.0.0.1:8090` and `http://127.0.0.1:8090/v1` | Exposed to LAN; single port via portal self-metering proxy |
| Gateway native dashboard | `http://127.0.0.1:8788` | Bound to host loopback only by default |
| Persistent state | `./runtime/` | Gateway accounts, portal DB, outbox, secrets, logs |

Initial admin:
- Set `SUITE_ADMIN_EMAIL` and `SUITE_ADMIN_PASSWORD` in `.env`, or leave the password empty and read
  `runtime/portal/bootstrap-admin.txt` (forced password change on first login).
- With default `SUITE_SMTP_BACKEND=file`, verification codes are written to `runtime/outbox/*.txt`.

Import upstream accounts via the gateway native dashboard (through an SSH local tunnel `ssh -L 8788:127.0.0.1:8788 ...`).

## Tests

```bash
python -m unittest suite.tests.test_config suite.tests.test_bootstrap -v
python -X utf8 suite/tests/smoke_fusion.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

## Attribution & License

MIT License. Gateway source from `niyouqianma/workbuddy2api-hub` (MIT, see `docs/upstream/LICENSE-gateway`)
and portal source from `superarmor998/Workbuddy2API-Hub-Portal` (MIT). See [NOTICE](NOTICE),
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [UPSTREAM_BASE.md](UPSTREAM_BASE.md)
for exact base commits, local patches and third-party license notices.

Use only in environments and with accounts you are authorized to operate.
