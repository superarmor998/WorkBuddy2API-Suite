# AGENTS.md · WorkBuddy2API-Suite 维护指南

本仓库是 **WorkBuddy2API-Hub 网关 + Workbuddy2API-Hub-Portal 门户** 的源码级融合项目。

## 目录边界

- `backend/`、`frontend/`、`gateway/`、`tools/`、`wrt/`、`pricing/`、`ops/`：
  上游网关（基线 v2.9.7，commit `680b703`）。原始目录结构不要重排，上游测试依赖这些相对路径。
- `portal/wbportal/`：门户 Python 包与前端（`portal/wbportal/web/`）。所有内部 import 都是 `import wbportal.xxx`。
- `portal/run.py`：门户独立启动入口（`--config` / `--check` / `--version`）。注意 `wbportal.api.Api`
  查找前端目录是相对 `api.py` 所在包目录的 `web/`，不要移动 `portal/wbportal/web/`。
- `suite/`：一体化编排层（`config.py` 统一配置 → `bootstrap.py` 自动装配 → `supervisor.py` 双进程守护）。
  容器 PID 1 为 `python -X utf8 -u -m suite.entrypoint`。
- `tests/`：上游网关测试套件（`python tests/run_all.py [pattern]`）。
- `suite/tests/`：融合层单测与端到端冒烟测试。
- `docs/upstream/`：上游 README、AGENTS 与原始 LICENSE 归档，不作为当前项目 README 修改。

## 修改铁律

1. 改两侧接口契约或字段时，先读 [UPSTREAM_BASE.md](UPSTREAM_BASE.md) 中列出的本地补丁；合并上游新版本后
   重新应用/核对这些补丁，并在补丁处保留简短注释说明原因。
2. 机密不入库：`accounts/`、`usage/`、`runtime/`、`.env`、`suite.json`、`portal.config.json`、
   `bootstrap-admin.txt`、`totp.key` 都已在 `.gitignore` 忽略，提交前确认 `git status` 不含真实数据与密钥。
3. 网关写 Key 必须用 upsert 语义：`POST /settings/save` 必须带 `"deleted_api_key_ids": []`（或真实删除列表），
   否则没带到的存量 Key 会被网关软删。
4. 门户写文件用纯标准库；不要随意给 `portal/` 或 `suite/` 引入第三方运行时依赖（Docker 网关镜像里唯一的
   pip 依赖 `PyYAML` 仅供上游订阅桥使用）。

## 必跑验证

```bash
python -m unittest suite.tests.test_config suite.tests.test_bootstrap -v
python -X utf8 suite/tests/smoke_fusion.py
python tests/run_all.py settings --jobs 4
python tests/run_all.py accounts --jobs 4
```

Docker 构建验证：

```bash
docker build -t workbuddy2api-suite:local .
docker compose up -d
curl -fsS http://127.0.0.1:8090/api/health
```
