# 定时任务配置与优化调研报告（SCHEDULER）

## 0. 使用约束（按项目要求明示）

> **本项目为非官方产品，其在上游基础上新增的独有功能模块仅供内部团队教学、研究和学习测试；如用于盈利等情况，造成的损失由使用者自行承担。**

上游 WorkBuddy2API-Hub 网关自身的定时签到/保活遵循上游设计与许可证；本项目在其之上挂载的用户与运营模块只服务于内部教学、研究与学习测试，不作为商业盈利系统交付。所有对上游的调用必须遵守账号安全与平台风控边界。

---

## 1. 「定时任务」在本项目里的三层边界（先划清再优化）

优化前先盘点清楚，避免动错对象或重复造轮子：

| 层级 | 位置 | 职责 | 本次策略 |
|---|---|---|---|
| **① 上游基座网关调度器** | `backend/wb_scheduler.py`（1308 行）+ `backend/wb_tasks.py` + `wb_settings.py` | 网关账号的签到、旅行/奖励时段、token 保活（`keepalive_hours`）、CodeArts/小浣熊续期、窗口探针、配额扫描、网页活跃时段等 | **以上游为主，逻辑原样保留**。上游已有 `_run_lock` 非阻塞防重入、3–8s 账号间隔（`checkin_delay_min/max`）、当日持久化随机奖励时段。只针对其默认 `checkin_jitter_minutes=0`（整点 0 分齐发）补入非破坏性错峰默认值 |
| **② 模块挂载周期任务** | 原 `modules/wbportal/service.py` 的 `_loop`（单线程串行循环） | 用户模块的权益到期降级、用量拉取、配额下发、模型同步、渠道同步、过期支付订单关闭、支付对账、过期数据清理 | **本次重构核心**：换成 `modules/wbportal/scheduler.py` 独立 worker 调度器，并接入管理面板「运营后台」页实时观测与手动触发 |
| **③ 仓库 CI 定时工作流** | `.github/workflows/` | 仓库级的定时自检、回归测试、打包保护、上游版本漂移巡检 | 新增 `scheduled-maintenance.yml` 每日双时段错峰只读自检（不在 CI 里定时调真实账号写接口） |

---

## 2. 第一阶段：多轮初筛（按相关性、成熟度、参考价值收敛）

### 2.1 第 1 轮：点名 18 个仓库逐一核验（API 直连 + 目录定位）

| 点名仓库 | 初筛结果 | 星数 / 最近活跃 | 初筛处置 |
|---|---|---|---|
| `niyouqianma/workbuddy2api-hub` | 存在 | 1137★ / 2026-12-31 | **核心基线必入深读**（本地 `backend/wb_scheduler.py` 全文分析） |
| `Sliverkiss/workbuddy2api` | **404 已删库** | — | 查 `Sliverkiss` 名下全部仓库及社区 fork 确认删库；改用其活跃后继分支 `linguo2625469`、`misakano7545` 与 Sliverkiss 血脉延续镜像 `HanawaBanana/workbuddy2api`（README 注明「原 Sliverkiss/workbuddy2api 已删库」）代替 |
| `L0NE-6/WorkBuddy-Daily` | 存在 | 958★ / 2026-12-31 | **入深读**：国内/国际每日活跃、Token 永续、任务状态回读与补领、Actions cron |
| `88lin/workbuddy-auto-signin` | 存在 | 3456★ / 2026-12-31 | **入深读**：高星轻量零依赖签到与系统计划任务（Windows 任务计划 / launchd / Actions） |
| `linguo2625469/workbuddy2api-panel` | 存在 | 5261★ / 2026-10-21 | **入深读**：星数最高的 `workbuddy2api` 后继 Go 分支之一，`internal/scheduler/` 体系完整 |
| `misakano7545/workbuddy2api-panel` | 存在 | 2568★ / 2026-12-30 | **入深读**（在 `linguo` 基础上继续演进）：含 `checkin_retry.go`、`runstamps.go`、`compensation` 等重试与补跑机制 |
| `Zhengyuuuui/workbuddy2api` | 存在 | 36★ / 2026-12-29 | **入深读**：Python 网关（`server/` 目录），`session_sync.py` 的 RT 一次性单飞与跨进程锁非常切题 |
| `yuanyuanyuan430/workbuddy2api-hub` | 存在 | 5★ / 2026-10-24 | **淘汰**：与我们基线同源的旧副本，无新增调度特性（差异可由基线代码直接覆盖） |
| `CangShui/workbuddy-cliproxy-fix` | **404** | — | 查 owner 主页找到其当前活跃网关仓 **`CangShui/workbuddy-gateway`（504★，2026-12-30）**，**以该活跃后继仓入深读**（`checkin.go` 状态机 + `keepalive.go` 启动补跑机制极佳） |
| `lovingfish/workbuddy-cliproxy` | 存在 | 202★ / 2026-07-08 | **降级低优先级**（仅作协议包装参考）：单文件 `main.go` 插件，最后提交距今近半年，无独立定时调度模块 |
| `mmqz/cpa-multi-plugins` | **404 已删库** | — | 全站搜索仅剩 0–2★ 个人拷贝（如 `ki11a-Conton/magpie-cpa-multi-plugins`）；改用同属插件生态、持续维护的 **`magpie-community/plugins`**（`packages/workbuddy` 相关协议与刷新参考）部分代替 |
| `rsfree/xhx2api` | **404 已删库** | — | 搜到现存社区 fork（`xingluoyuankong/xhx2api` 4★ 等），但体量极小且无突出调度实现 → **淘汰** |
| `aimod-cc/Agent2API` | 存在 | 4301★ / 2026-12-31 | **入深读（生态工程与 `task_state` 思路）**：星数高、工程成熟；`misakano` 注释亦提及 `agent2api` 的 `task_state.rs`「重启不重置节奏，停机期间只补一次」。其源码在 Rust workspace 深层子目录，重点参考其任务状态持久化思想与工程门禁 |
| `ardeyouxipianyi/workbuddy2api` | **404** | — | 上游 README 已明示原作者后续维护版本转移到现仓库 `niyouqianma/workbuddy2api-hub` → **已由基座本体覆盖** |
| `deepseek-ai/deepseek-harness` | 存在 | 30.3 万★ / 2026-12-29 | **入深读**：`packages/schedule/schedule/`（`TimeSource`、任务持久化运行时）与 `packages/jobs` 代表宿主级调度与后台任务生命周期设计 |
| `aodianjun/workbuddy2api-hub`（OpenWrt） | **404** | — | 上游 `workbuddy2api-hub` 已内置完整 OpenWrt `wrt/` 打包目录与 ipk/apk 发布流水线（OpenWrt 适配已并入上游基线）→ **打包适配直接考察本地 `wrt/` 与上游发布脚本** |
| `YTjungle666/workbuddy2api-hub`（Rust 分支） | **404** | — | owner 名下无同名公开仓；Rust 同方向社区实现参考 Rust 网关 `3304711297/workbuddy2api`（Rust Tauri 网关，风控削峰概念）及 `aimod-cc/Agent2API` → **合并为 Rust 风控参考，不单列深读** |
| `astral-sh/python-build-standalone` | 存在 | 4644★ / 2026-12-22 | **打包适配专项入深读**：上游 `release/portable_runtime.py` 正是固定下载它的 pinned release 并用硬编码 SHA-256 校验后裁剪 |

### 2.2 第 2 轮：GitHub 与 Gitee 同类扩展检索

- **GitHub Search API**（6 组关键词 `workbuddy2api`、`workbuddy2api-hub`、`workbuddy auto signin`、`workbuddy 签到`、`workbuddy daily checkin`、`workbuddy cliproxy`）：共检出 **101 个唯一仓库**。高价值新发现：
  - `ithtelab/workbuddy-manager`（**3975★**，Python，2026-12-30 活跃，定时签到/保活与多服务后台调度）→ **补充入深读**；
  - `ggzhzc/workbuddy-trae-checkin`（195★，Cloudflare Worker cron 定时签到）→ 补充 cron 配置与超时 abort 参考；
  - `FXmonkey/workbuddy_auto_checkin`（96★，GitHub Actions 主时段+双备份时段 cron）→ 补充 Actions 多槽位兜底参考；
  - `baokun-l/workbuddy-daily-checkin`（7★，Windows 计划任务+联网即领+每日 5 次幂等兜底）→ 概念与多槽位补跑重合，只提炼「幂等多时段兜底」思路不单列深读文件；
  - `yreidev/workbuddy2api-panel`（447★）与 `magpie-community/plugins`（WorkBuddy 插件存在 ECONNRESET 重试与保活议题）→ 生态参考。
- **Gitee 检索**：Gitee API `/api/v5/search/repositories` 返回 403，`search.gitee.com` 前端页面返回 JS 壳/反爬拦截。改用 Bing RSS 做 `site:gitee.com` 站内检索，命中两个 Gitee 托管仓库并通过 `git clone --depth 1` **实际拉取源码验证**：
  1. `https://gitee.com/mp0106/workbuddy2api-panel`
  2. `https://gitee.com/yuan71058/workbuddy2api-panel`
  两者均为 Go 面板分支镜像，包含 `internal/scheduler/scheduler.go` 与 `internal/panel/autotask.go`、`tasksweep.go`（配合 `autotask_lock_test.go` 防重入测试、`timerange_test.go` 时间范围测试）——印证了国内托管分支同样重视「自动任务非阻塞锁与清扫并发隔离」。最终不单独改变技术路线，与 `linguo/misakano` 的证据相互印证。

**收敛结果**：从「点名 18 仓 + 101 个 GitHub 候选 + Gitee 命中仓」中，按相关性、成熟度、参考价值最终选定 **16 个深度分析对象**（基座本体、Sliverkiss 活跃血脉 `linguo`/`misakano`/`HanawaBanana`、轻量签到标杆 `88lin`/`L0NE-6`、高星管理器 `ithtelab`、保活状态机 `CangShui`、会话锁 `Zhengyuuuui`、工程与生态 `aimod-cc`/`Agent2API` 思路与 `deepseek-harness`、cron 实践 `FXmonkey`/`ggzhzc`、风控扩展 `3304711297`/`magpie`）。

---

## 3. 第二阶段：深入源码分析——可借鉴要点清单与取舍

下面每条都对应本次实际拉取并阅读的源码文件（不是凭仓库名猜的），并给出**是否采纳**的明确取舍。

### 3.1 架构维度

| # | 可借鉴要点（证据出处） | 本项目取舍 |
|---|---|---|
| A1 | **按领域拆独立循环，避免慢任务队头阻塞**（`ithtelab/workbuddy-manager` `server/main.py` 同时 `start_scheduler()` 了 media、renew、cooling、dailyplan、taskrun、watchdog 等 14 个独立服务；对比我们原 `service.py` `_loop` 把所有任务串在一个 `while` 里，`ingest_usage` 慢 30s 会拖住同轮 `close_expired_orders` 和权益到期） | **采纳**：8 个模块周期任务拆成 8 个独立 `wb-job-<name>` worker 线程，单测断言慢任务 sleep 期间快任务仍按时完成 |
| A2 | **业务写排程留在宿主进程内，外部定时器只做幂等/只读触发**（DSH `packages/schedule` README「Host-owned task persistence, scheduling, delivery」；上游 `wb_scheduler` 进程内常驻） | **采纳**：网关签到仍由上游原生调度器在进程内做；GitHub Actions cron 只做**测试/打包/上游版本只读巡检**，不在 CI 定时触发账号写请求，避免凭证外泄与多实例并发叠加 |

### 3.2 功能模块维度

| # | 可借鉴要点（证据出处） | 本项目取舍 |
|---|---|---|
| F1 | **每次执行结果独立落盘 + trace/阶段可观测，不受普通日志滚动窗口影响**（`CangShui/workbuddy-gateway` `keepalive.go` 的 `writeKeepaliveResult`：`os.CreateTemp` + 写文件 + `Close` 检查 + `os.Rename` 原子替换生成 `keepalive-result.json`） | **采纳**：实现 `scheduler-state.json` 原子写（`.tmp` + `os.replace`、3 秒节流、停机强制刷盘），重启后仍保留上次成功时间与错误记录 |
| F2 | **后台任务状态与手动补做入口集中可查**（`misakano` `CompensationStatusAll()`、`benefitGuarded`） | **采纳**：新增 `/api/admin/scheduler`（状态查询）与 `/api/admin/scheduler/trigger`（手动触发），并在管理端「运营后台」页直接渲染「定时任务运行状态」表格与「立即执行」按钮 |

### 3.3 实现技巧维度

| # | 可借鉴要点（证据出处） | 本项目取舍 |
|---|---|---|
| T1 | **到点时刻由排程计划确定，唤醒后派发，唤醒可被取消与重排**（`linguo2625469`/`misakano` `waitSlot`：`select ctx.Done() / rearmSchedule / timer.C`，迟到唤醒不丢计划任务） | **采纳**：worker 用 `job.trigger_evt.wait(remain)` 等待，手动触发置位 `trigger_evt` 立即唤醒跳过剩余睡眠；停止信号随时可中断，停机不卡住 |
| T2 | **手动触发不另起并发线程，而是排队到本任务唯一执行体**（`misakano` `spreadRunning[k].CompareAndSwap(false, true)`：上一批未收尾则跳过/拒绝；`portal` 原有 `_payment_reconcile_lock` 非阻塞获取） | **采纳**：每个 job 只有一个常驻 worker 线程执行其 `fn`，`trigger()` 在任务 running 或已排队时直接返回 `False`，UI 提示「正在执行或已排队，未重复叠加」 |
| T3 | **单调时钟与墙钟分离**（DSH `TimeSource` 用 `Date.now()` 重判下一次唤醒；分段 timer 上限 `MAX_TIMER_DELAY_MS`，避免系统睡眠冻结 monotonic 导致跨时段漏跑） | **采纳**：用 `time.monotonic()` 计算周期间隔（NTP 回拨不会卡死周期任务），同时用 `Event.wait` 保证睡眠中断及时；上游网关日窗口仍由上游墙钟 `localtime` 逻辑负责 |

### 3.4 调度稳定性维度

| # | 可借鉴要点（证据出处） | 本项目取舍 |
|---|---|---|
| S1 | **按日落盘的补跑标记，重启不重复打**（`misakano` `runstamps.go`：「只记日期不记时刻…一天重开三次就是三倍无意义请求」，原子写 0600，落盘失败只告警不阻塞业务） | **采纳核心思想**：模块任务本身均为幂等同步/清理，落盘运行台账 + 首轮启动错峰延迟（`bootstrap()` 已同步过的用量/配额首轮顺延一个周期，不启动即重拉） |
| S2 | **只对可恢复错误退避重试；错误日志降频防刷屏**（`88lin/workbuddy-auto-signin` `qoder_signin.py` `RETRY_DELAYS = (5,15,30)`、`retryable = code == 0 or 429 or 500<=code<600`；`misakano` `checkinRetryDelays = [10m, 40m]`「需要稍后沉降的错误分钟级重试两轮就够」） | **采纳（避免内联长睡）**：job 失败后不睡满完整长周期（如模型同步 600s），而按 `max(min(10s, iv), min(iv*0.5, 300s) * failures)` 短步长沉降重试，封顶 `backoff_cap_seconds`（默认 1800s）；连续失败前 3 次与之后每第 5 次记 WARN；成功一次清零退避计数。不在循环里直接 `sleep(600)`（防队头阻塞） |
| S3 | **确定性条件跳过无效写调用**（`misakano` `checkinActivityClosed`：仅当活动可证明结束且非字段缺失才跳过，其余 fail-open；`ithtelab` `cooling.py` 先便宜检查无到期项则不动上游） | **部分采纳**：模块 `payment_reconcile` 沿用原非阻塞锁跳过未结束上轮（不重复派 worker）；其它同步任务的远端幂等与状态回读交由 `Portal` 原有服务方法处理，不重写业务判据 |
| S4 | **CI cron 主时段 + 备份时段，非 0 分错峰**（`FXmonkey/workbuddy_auto_checkin` `.github/workflows/daily.yml`：`10 0` 主 + `10 6`/`10 12` 备份；`88lin`/`ggzhzc` 避开整点） | **采纳**：新增 `scheduled-maintenance.yml` 用 `17 3 * * *`（北京 11:17）和 `17 15 * * *`（北京 23:17）双时段只读自检，配合 `concurrency: cancel-in-progress: false` 与 `timeout-minutes: 25` |

### 3.5 风控维度

| # | 可借鉴要点（证据出处） | 本项目取舍 |
|---|---|---|
| R1 | **禁止整点 0 分同刻齐发；区间随机间隔比固定间隔更不像机器节拍**（`misakano` `checkinRetryMinGap` 注释：「实际间隔在 [gap, 2×gap) 里的随机值，等距也是可识别的节拍」；`misakano` `checkin_retry.go` 记录 36 个号准点齐发导致第 2 个号即回 429 实案） | **采纳**：模块任务每次周期重算 `random.uniform(1-jitter, 1+jitter)`（默认 `jitter=0.1`）；上游网关签到默认 `checkin_jitter_minutes=0`，我们在 `settings.json` **尚未配置过该键**时补入默认 `12` 分钟错峰（`WB_SCHEDULE_JITTER_MINUTES` 可调），一旦管理员显式设过就不覆盖 |
| R2 | **确定性种子当日随机时段，重启不漂移**（`HanawaBanana/workbuddy2api` `random_schedule.go` `scheduledSlot`：`sha256(seed+date+hour+kind)` 取模偏移，上限 60 分钟内不跨小时重叠） | **不重复造**：上游基座 `wb_settings.daily_chat_random_times` 已实现「每日落盘随机两个相隔 12 小时时段，重读不漂移」，保留上游实现 |
| R3 | **refreshToken 是一次性凭证，绝不能多进程/多线程各刷一次**（`Zhengyuuuui/workbuddy2api` `server/session_sync.py` 开头事故说明：同一 RT 用两次必撞 12153 invalid_grant 导致整条 RT 链作废；跨进程锁要用独立 `.lock` 文件固定 inode，且 flock 不可重入需记深度；`ithtelab` `filelock.py` 用 `flock(LOCK_NB)` 防跨进程卡死） | **严守边界（不越权刷新）**：账号 RT 刷新完全交给基座网关自身的刷新管理器负责。模块 8 个周期任务只做业务查询/同步/清理，**不在模块里绕过基座去刷新凭证 RT**，从架构上杜绝双写者抢 RT 导致 12153 掉登录 |

### 3.6 打包适配维度

| # | 可借鉴要点（证据出处） | 本项目取舍 |
|---|---|---|
| P1 | **发布输入固定版本 + 强校验 sha256 + 可复现构建**（`astral-sh/python-build-standalone` 在 `portable_runtime.py` 中被锁死为 `cpython-3.12.15+20261003` 及固定 `RUNTIME_SHA256`；`release_tools.py` 固定 `DEFAULT_EPOCH`） | **升级为完全自研打包体系**：早期版本复用上游打包器时曾靠静态清单抓到过新模块漏登，现已彻底改为自研 `packaging/builder.py` 动态扫描收集文件（不再依赖 `portable.txt` 清单）、自研 `prepare_python_runtime.py` 固定版本 + SHA-256 校验运行时、自研 `packaging/launcher/main.go` 编译桌面启动器，并由 `packaging/check_sources.py` 在 CI 与每日定时维护中持续校验 |

---

## 4. 优化落地后的模块定时任务配置

### 4.1 8 个周期任务（全部独立 worker、互不阻塞）

| 任务 ID | 面板显示名 | 周期（秒） | 启动后首轮延迟 | 说明 |
|---|---|---|---|---|
| `entitlements` | 权益周期与到期降级 | 60 | 15s | 预计算降级 → 周期到期回 Free → 赠送额度到期（严格不受慢 HTTP 任务拖累） |
| `usage_sync` | 网关用量归集 | `usage.poll_seconds`（默认 60） | `poll_seconds + grace` | 因 `bootstrap()` 已完成首轮拉取，首轮顺延一个周期避免启动重读 |
| `quota_sync` | 用户配额同步到基座 | `quota.sync_seconds`（默认 60） | `poll + grace + 2s` | 下发配额到基座 Key |
| `model_sync` | 模型目录同步 | `models.sync_seconds`（默认 600） | 90s + grace | 定期同步基座 `/v1/models` 与勾选清单 |
| `channel_sync` | 渠道控制面同步 | `max(15, channels.sync_seconds)`（默认 60） | 60s + grace | 渠道状态拉取 |
| `order_close` | 过期支付订单关闭 | 60 | 25s + grace | 未支付超时单关闭，独立线程不排队 |
| `payment_reconcile` | 支付对账 | `PAYMENT_RECONCILE_SECONDS`（300） | 30s + grace | 仍走原 `_start_payment_reconcile` 非阻塞子 worker，上一轮未完自动跳过 |
| `cleanup` | 过期数据清理 | 3600 | 120s + grace | 清理过期会话、验证码、审计与幂等记录 |

### 4.2 环境变量（写入 `.env`，`docker compose up -d` 生效）

| 变量 | 默认 | 作用 |
|---|---|---|
| `WB_SCHEDULE_JITTER_MINUTES` | `12` | 基座签到整点排程随机错峰分钟（仅当 `settings.json` 未显式配置该键时写入） |
| `WB_SCHEDULE_CHECKIN_HOURS` | 空（用上游默认 `[9,21]`） | 显式填写如 `8,20` 时写入基座签到小时（非必须不建议乱改） |
| `WB_MODULE_SCHED_JITTER` | `0.1` | 模块周期任务间隔随机抖动比例（0–0.5） |
| `WB_MODULE_SCHED_STARTUP_GRACE` | `5` | 模块任务启动网络宽限（秒） |
| `WB_MODULE_SCHED_BACKOFF_CAP` | `1800` | 连续失败退避上限（秒） |

### 4.3 管理面板入口与接口

- **界面**：管理员登录 `http://<host>:8788/` → 左侧「用户与运营」→「运营后台」页签 → 页面顶部「**定时任务运行状态**」卡片：
  - 每 1.5s 状态刷新由点击重进或点「立即执行」触发刷新；显示每个任务的周期、当前状态（正常/执行中/失败/待运行）、连续失败徽标、最近运行时间与耗时、累计执行次数、距下次触发的秒数；
  - 点「立即执行」调用后端非阻塞派发，按钮在任务运行或已排队时自动置灰，杜绝手工连点造成并发重入。
- **接口**（均要求基座面板令牌 `X-Panel-Token`）：
  - `GET /api/admin/scheduler` → `{ok:true, data:{running, started_at, jitter_ratio, jobs:[...]}}`
  - `POST /api/admin/scheduler/trigger` body `{"job": "cleanup"}` → `{ok:true, data:{job, accepted:true}}`；任务名不存在返回 404；正在运行或已排队返回 `accepted:false`。

## 5. 仓库级定时维护（`scheduled-maintenance.yml`）

每日两次（UTC `03:17` 与 `15:17`）自动执行：

1. 调度器单测（`test_scheduler.py`）+ 桥接单测 + 25 项端到端冒烟（含定时任务 API 断言）；
2. 上游 `settings` / `accounts` 回归；
3. `release/check_suite_packaging.py` 校验 `release/portable.txt` 和 Docker zip 均完整包含最新模块文件；
4. 只读查询上游 `niyouqianma/workbuddy2api-hub` 最新 Release tag 并与 `UPSTREAM_BASE.md` 基线 commit 对照，输出到 Actions Summary 供团队评估是否跟进上游，绝不自动覆盖本地文件。
