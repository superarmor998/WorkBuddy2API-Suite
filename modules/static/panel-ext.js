/* WorkBuddy2API-Hub 基座内原生模块页签扩展。
 * 直接渲染在上游 dashboard.html 的 .main-page 内容容器内，复用基座面板会话（X-Panel-Token）。
 * 不跳转任何外部页面，不加载第二套界面。
 */
(function () {
  'use strict';

  const PAGES = [
    { tab: 'modUsers', id: 'pageModUsers', title: '用户管理', desc: '门户用户的套餐、额度、启停与密钥重置（与基座面板同一会话）' },
    { tab: 'modModels', id: 'pageModModels', title: '模型广场', desc: '基座模型同步到门户后的档位与上下架管理' },
    { tab: 'modPlans', id: 'pageModPlans', title: '套餐与兑换', desc: '套餐额度配置与积分兑换码生成管理' },
    { tab: 'modOps', id: 'pageModOps', title: '运营后台', desc: '运营统计、网关同步、站点公告与审计日志' },
  ];
  const BY_TAB = {};
  PAGES.forEach(p => { BY_TAB[p.tab] = p; });

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function fmtNum(n) {
    const v = Number(n || 0);
    if (!Number.isFinite(v)) return '0';
    return v.toLocaleString(undefined, { maximumFractionDigits: 0 });
  }

  function fmtTime(ts) {
    if (!ts) return '—';
    const n = Number(ts);
    const d = isFinite(n) && n > 1000000000 ? new Date(n * 1000) : new Date(ts);
    if (isNaN(d.getTime())) return String(ts).slice(0, 16);
    return d.toLocaleString('zh-CN', { hour12: false });
  }

  function listOf(data, keys) {
    if (Array.isArray(data)) return data;
    if (data && typeof data === 'object') {
      for (const k of keys) if (Array.isArray(data[k])) return data[k];
    }
    return [];
  }

  function planOptions(cur) {
    return ['free', 'plus', 'pro', 'ultra'].map(p =>
      `<option value="${p}" ${p === cur ? 'selected' : ''}>${p.toUpperCase()}</option>`).join('');
  }

  function toastMsg(msg, kind) {
    if (typeof window.toast === 'function') {
      try { window.toast(msg, kind || 'ok'); return; } catch (e) {}
    }
    alert(msg);
  }

  async function api(path, method, body) {
    const headers = { 'Accept': 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    let tok = '';
    try { if (typeof PANEL_TOKEN !== 'undefined') tok = PANEL_TOKEN || ''; } catch (e) {}
    if (tok) headers['X-Panel-Token'] = tok;
    const r = await fetch(path, {
      method: method || 'GET', headers: headers, credentials: 'same-origin',
      cache: 'no-store', body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok || data.ok === false) {
      throw new Error(data.message || data.error || ('HTTP ' + r.status));
    }
    return data.data !== undefined ? data.data : data;
  }

  function ensureContainers() {
    const host = document.getElementById('nextContent') || document.getElementById('nextMain') || document.body;
    PAGES.forEach(p => {
      let el = document.getElementById(p.id);
      if (!el) {
        el = document.createElement('section');
        el.id = p.id;
        el.className = 'main-page mod-page';
        el.hidden = true;
        host.appendChild(el);
      }
    });
  }

  function hideModPages() {
    document.querySelectorAll('.mod-page').forEach(el => {
      el.classList.remove('active');
      el.hidden = true;
    });
    const realm = document.getElementById('nextRealmPill');
    if (realm) realm.hidden = false;
  }

  async function modOpen(tab) {
    const def = BY_TAB[tab];
    if (!def) return;
    ensureContainers();
    document.querySelectorAll('.main-page').forEach(el => el.classList.remove('active'));
    document.querySelectorAll('#nextNav [data-next-tab], #nextMoreSheet [data-next-tab]').forEach(item => {
      const on = item.getAttribute('data-next-tab') === tab;
      item.classList.toggle('active', on);
      if (on) item.setAttribute('aria-current', 'page');
      else item.removeAttribute('aria-current');
    });
    const realm = document.getElementById('nextRealmPill');
    if (realm) realm.hidden = true;
    const live = document.getElementById('liveStrip');
    if (live) live.hidden = true;
    const title = document.getElementById('nextPageTitle');
    const desc = document.getElementById('nextPageDesc');
    if (title) title.textContent = def.title;
    if (desc) desc.textContent = def.desc;
    try {
      const url = new URL(window.location.href);
      url.searchParams.set('tab', tab);
      history.replaceState(null, '', url.toString());
    } catch (e) {}

    const el = document.getElementById(def.id);
    el.hidden = false;
    el.classList.add('active');
    el.innerHTML = '<div class="card"><span class="mod-muted">正在加载…</span></div>';
    try {
      const html = await def.render();
      el.innerHTML = html;
    } catch (err) {
      el.innerHTML = `<div class="card"><b>加载失败</b><p class="mod-muted mt8">${esc(err.message || err)}</p>
        <button type="button" class="sec mt8" data-mod-act="reload">重试</button></div>`;
    }
  }

  /* ---------------- 用户管理 ---------------- */
  async function renderUsers() {
    const [stats, usersData] = await Promise.all([
      api('/api/admin/stats'),
      api('/api/admin/users?page=1&page_size=50'),
    ]);
    const users = listOf(usersData, ['users', 'items', 'rows']);
    const rows = users.map(u => {
      const id = u.id;
      const plan = String(u.plan_id || u.plan || 'free').toLowerCase();
      const active = (u.status || 'active') === 'active';
      return `<tr>
        <td><b>${esc(u.email)}</b></td>
        <td>${esc(u.role || 'user')}</td>
        <td><select class="mod-input mod-select-plan" data-id="${esc(id)}">${planOptions(plan)}</select></td>
        <td>${active ? '<span class="badge ok">正常</span>' : '<span class="badge bad">停用</span>'}</td>
        <td>${esc(u.plan_name || u.plan || '')}</td>
        <td class="mod-code">${esc(fmtTime(u.created_at))}</td>
        <td><div class="mod-form-row">
          <button type="button" class="mini ${active ? '' : 'sec'}" data-mod-act="toggle-user" data-id="${esc(id)}" data-next-status="${active ? 'suspended' : 'active'}">${active ? '停用' : '启用'}</button>
          <button type="button" class="mini sec" data-mod-act="reset-pw" data-id="${esc(id)}">重置密码</button>
        </div></td>
      </tr>`;
    }).join('');
    return `
      <div id="modResultBox"></div>
      <div class="cards">
        <div class="card"><div class="mod-label">门户用户</div><div class="mod-num">${fmtNum(stats.users)}</div><div class="mod-sub">管理员 ${fmtNum(stats.admins)}</div></div>
        <div class="card"><div class="mod-label">停用账号</div><div class="mod-num">${fmtNum(stats.suspended)}</div><div class="mod-sub">停用后用户 Key 不可调用</div></div>
        <div class="card"><div class="mod-label">模型目录</div><div class="mod-num">${fmtNum(stats.visible_models)} / ${fmtNum(stats.models)}</div><div class="mod-sub">开放 / 同步总数</div></div>
        <div class="card"><div class="mod-label">本月请求</div><div class="mod-num">${fmtNum((stats.month || {}).requests)}</div><div class="mod-sub">基座记账同步汇总</div></div>
      </div>
      <div class="card mod-mt">
        <div class="mod-sec-title">新建用户（同步生成 sk-wb- Key 到基座）</div>
        <div class="mod-form-row">
          <input class="mod-input mod-input-w" id="newUserEmail" type="email" placeholder="user@example.com">
          <input class="mod-input mod-input-w" id="newUserPwd" type="password" placeholder="初始密码（至少 8 位，不含邮箱前缀）">
          <select class="mod-input" id="newUserPlan">${planOptions('free')}</select>
          <button type="button" data-mod-act="create-user">创建用户</button>
        </div>
      </div>
      <div class="mod-sec-title">用户列表（${users.length}）</div>
      <div class="mod-table-wrap"><table>
        <thead><tr><th>邮箱</th><th>角色</th><th>套餐</th><th>状态</th><th>档位</th><th>创建时间</th><th>操作</th></tr></thead>
        <tbody>${rows || '<tr><td colspan="7" class="mod-muted">暂无用户</td></tr>'}</tbody>
      </table></div>`;
  }

  /* ---------------- 模型广场（管理同步模型） ---------------- */
  async function renderModels() {
    const data = await api('/api/admin/models');
    const models = listOf(data, ['models', 'items']);
    const rows = models.map(m => {
      const caps = m.capabilities || {};
      return `<tr data-mrow="${esc(m.id)}">
        <td><div class="mod-code"><b>${esc(m.id)}</b></div><div class="mod-muted">${esc(m.name || '')}</div></td>
        <td>${caps.reasoning ? '<span class="badge s">推理</span> ' : ''}${caps.vision ? '<span class="badge ok">视觉</span> ' : ''}${caps.tool_calls ? '<span class="badge off">工具</span>' : ''}</td>
        <td>${m.context_length ? fmtNum(m.context_length) : '—'}</td>
        <td><select class="mod-input mod-select-tier" data-id="${esc(m.id)}">${planOptions(m.tier || 'free')}</select></td>
        <td>${m.visible ? '<span class="badge ok">已开放</span>' : '<span class="badge off">已隐藏</span>'}</td>
        <td><button type="button" class="mini sec" data-mod-act="toggle-model" data-id="${esc(m.id)}" data-visible="${m.visible ? 0 : 1}">${m.visible ? '隐藏' : '开放'}</button></td>
      </tr>`;
    }).join('');
    return `
      <div class="card">
        <div class="mod-bar">
          <button type="button" data-mod-act="sync-models">从基座重新同步模型目录</button>
          <input class="mod-input mod-input-w" id="modelSearchInput" placeholder="搜索模型 ID 或名称过滤" data-mod-input="filter-models">
          <span class="mod-muted">共 ${models.length} 个模型 · 修改档位/上下架即时生效到用户门户</span>
        </div>
        <div class="mod-table-wrap"><table id="modModelsTable">
          <thead><tr><th>模型</th><th>能力</th><th>上下文</th><th>档位</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>${rows || '<tr><td colspan="6" class="mod-muted">暂无模型</td></tr>'}</tbody>
        </table></div>
      </div>`;
  }

  /* ---------------- 套餐与兑换 ---------------- */
  async function renderPlans() {
    const [plansData, codesData] = await Promise.all([
      api('/api/admin/plans'),
      api('/api/admin/redeem-codes?page=1&page_size=50'),
    ]);
    const plans = listOf(plansData, ['plans', 'items']);
    const codes = listOf(codesData, ['codes', 'items', 'rows']);
    const planCards = plans.map(p => {
      const pid = String(p.id || p.plan_id || '').toLowerCase();
      const monthly = p.monthly_tokens !== undefined ? p.monthly_tokens : p.monthly_credits;
      const conc = p.concurrency_limit || p.concurrency || 0;
      return `<div class="card">
        <div class="mod-bar" style="margin-bottom:8px"><b>${esc(p.name || pid)}</b><span class="badge s">${esc(pid)}</span></div>
        <div class="mod-label">月度额度（monthly_tokens）</div>
        <input class="mod-input" id="pm_tokens_${esc(pid)}" type="number" value="${esc(monthly || 0)}">
        <div class="mod-label mt8">并发限制（0=不限）</div>
        <input class="mod-input" id="pm_conc_${esc(pid)}" type="number" value="${esc(conc || 0)}">
        <div class="mt8"><button type="button" class="mini sec" data-mod-act="save-plan" data-id="${esc(pid)}">保存套餐</button></div>
      </div>`;
    }).join('');
    const codeRows = codes.map(c => {
      const on = c.enabled !== false && c.enabled !== 0;
      return `<tr>
        <td class="mod-code">${esc(c.code || c.masked || c.code_prefix || ('#' + c.id))}</td>
        <td>${esc(c.kind || 'quota')}</td>
        <td>${fmtNum(c.amount || c.quota_tokens || c.value || 0)}</td>
        <td>${fmtNum(c.used_count !== undefined ? c.used_count : c.used)} / ${fmtNum(c.max_uses || 1)}</td>
        <td>${on ? '<span class="badge ok">可用</span>' : '<span class="badge off">停用</span>'}</td>
        <td><button type="button" class="mini sec" data-mod-act="toggle-code" data-id="${esc(c.id)}" data-on="${on ? 0 : 1}">${on ? '停用' : '启用'}</button></td>
      </tr>`;
    }).join('');
    return `
      <div id="modResultBox"></div>
      <div class="mod-sec-title">套餐配置（保存后立即应用到用户套餐）</div>
      <div class="mod-card-grid">${planCards || '<div class="card mod-muted">暂无套餐数据</div>'}</div>
      <div class="card mod-mt">
        <div class="mod-sec-title">生成积分兑换码</div>
        <div class="mod-form-row">
          <span class="mod-muted">每个额度</span>
          <input class="mod-input" id="redeemAmount" type="number" value="100" min="1" style="width:120px">
          <span class="mod-muted">生成张数</span>
          <input class="mod-input" id="redeemCount" type="number" value="5" min="1" max="100" style="width:90px">
          <button type="button" data-mod-act="gen-code">生成兑换码</button>
        </div>
      </div>
      <div class="mod-sec-title">兑换码列表（最近 ${codes.length} 张）</div>
      <div class="mod-table-wrap"><table>
        <thead><tr><th>兑换码</th><th>类型</th><th>面值</th><th>已用 / 上限</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>${codeRows || '<tr><td colspan="6" class="mod-muted">暂无兑换码</td></tr>'}</tbody>
      </table></div>`;
  }

  /* ---------------- 运营后台 ---------------- */
  async function renderOps() {
    const [stats, ops, annData, auditData, schedData] = await Promise.all([
      api('/api/admin/stats'),
      api('/api/admin/ops').catch(() => ({})),
      api('/api/admin/announcements?page=1&page_size=20'),
      api('/api/admin/audit?page=1&page_size=20').catch(() => ({})),
      api('/api/admin/scheduler').catch(() => ({ jobs: [] })),
    ]);
    const gw = (ops && ops.gateway) || {};
    const anns = listOf(annData, ['announcements', 'items', 'rows']);
    const logs = listOf(auditData, ['logs', 'items', 'rows', 'audit']);
    const jobs = listOf(schedData, ['jobs']);
    const jobRows = jobs.map(j => {
      const stBadge = j.running ? '<span class="badge warn">执行中</span>'
        : (j.status === 'success' ? '<span class="badge ok">正常</span>'
        : (j.status === 'failed' ? '<span class="badge bad">失败</span>' : '<span class="badge off">待运行</span>'));
      return `<tr>
        <td><b>${esc(j.title || j.name)}</b><div class="mod-muted mod-code">${esc(j.name)}</div></td>
        <td>${fmtNum(j.interval_seconds)}s</td>
        <td>${stBadge}${j.consecutive_failures ? ` <span class="badge bad">连错 ${esc(j.consecutive_failures)}</span>` : ''}</td>
        <td>${esc(fmtTime(j.last_end_at || j.last_start_at))}<div class="mod-muted">耗时 ${esc(j.last_duration_ms || 0)}ms · 跑过 ${esc(j.run_count)} 次</div></td>
        <td>${j.running ? '—' : (esc(j.next_in_seconds) + 's 后')}</td>
        <td><button type="button" class="mini sec" data-mod-act="trigger-job" data-job="${esc(j.name)}" ${j.running ? 'disabled' : ''}>立即执行</button></td>
      </tr>`;
    }).join('');
    const annRows = anns.map(a => `<tr>
      <td>${a.pinned ? '<span class="badge warn">置顶</span> ' : ''}<b>${esc(a.title)}</b></td>
      <td class="mod-muted">${esc(String(a.content || '').slice(0, 40))}</td>
      <td>${a.enabled !== false ? '<span class="badge ok">展示中</span>' : '<span class="badge off">停用</span>'}</td>
      <td><button type="button" class="mini sec" data-mod-act="toggle-ann" data-id="${esc(a.id)}" data-on="${a.enabled !== false ? 0 : 1}">${a.enabled !== false ? '下线' : '上线'}</button></td>
    </tr>`).join('');
    const logRows = logs.slice(0, 15).map(l => `<tr>
      <td class="mod-code">${esc(fmtTime(l.at || l.created_at || l.time))}</td>
      <td>${esc(l.action)}</td>
      <td class="mod-code">${esc(l.target || l.actor_email || '')}</td>
    </tr>`).join('');
    return `
      <div class="cards">
        <div class="card"><div class="mod-label">基座管理面连接</div><div class="mod-num">${gw.panel_ok !== false ? '正常' : '异常'}</div><div class="mod-sub">默认网关 ${esc(gw.name || '默认网关')}</div></div>
        <div class="card"><div class="mod-label">基座可用账号</div><div class="mod-num">${fmtNum(gw.accounts_ready)} / ${fmtNum(gw.accounts)}</div><div class="mod-sub">基座号池实时状态</div></div>
        <div class="card"><div class="mod-label">本月用户请求</div><div class="mod-num">${fmtNum((stats.month || {}).requests)}</div><div class="mod-sub">活跃用户 ${fmtNum((stats.month || {}).active_users)}</div></div>
        <div class="card"><div class="mod-label">快捷同步</div><div class="mt8"><button type="button" class="mini sec" data-mod-act="sync-usage">立即同步用量</button></div><div class="mod-sub">从基座账本拉取用量</div></div>
      </div>
      <div class="mod-sec-title">定时任务运行状态（模块周期任务独立 worker 调度，互不拖队）</div>
      <div class="mod-table-wrap" style="margin-bottom:14px"><table>
        <thead><tr><th>任务</th><th>周期</th><th>状态</th><th>最近运行</th><th>下次触发</th><th>操作</th></tr></thead>
        <tbody>${jobRows || '<tr><td colspan="6" class="mod-muted">定时任务尚未启动</td></tr>'}</tbody>
      </table></div>
      <div class="card mod-mt">
        <div class="mod-sec-title">发布站点公告</div>
        <div class="mod-form-row">
          <input class="mod-input mod-input-w" id="annTitle" placeholder="公告标题">
          <input class="mod-input mod-input-lg" id="annContent" placeholder="公告正文">
          <button type="button" data-mod-act="create-ann">发布公告</button>
        </div>
      </div>
      <div class="mod-sec-title">公告列表（${anns.length}）</div>
      <div class="mod-table-wrap"><table>
        <thead><tr><th>标题</th><th>内容摘要</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>${annRows || '<tr><td colspan="4" class="mod-muted">暂无公告</td></tr>'}</tbody>
      </table></div>
      <div class="mod-sec-title">最近审计记录</div>
      <div class="mod-table-wrap"><table>
        <thead><tr><th>时间</th><th>动作</th><th>对象</th></tr></thead>
        <tbody>${logRows || '<tr><td colspan="3" class="mod-muted">暂无审计记录</td></tr>'}</tbody>
      </table></div>`;
  }

  BY_TAB.modUsers.render = renderUsers;
  BY_TAB.modModels.render = renderModels;
  BY_TAB.modPlans.render = renderPlans;
  BY_TAB.modOps.render = renderOps;

  function showResult(text) {
    const box = document.getElementById('modResultBox');
    if (box) box.innerHTML = `<div class="mod-result">${esc(text)}</div>`;
    else toastMsg(text);
  }

  const ACTIONS = {
    'reload': async () => { await modOpen(currentModTab()); },
    'create-user': async () => {
      const email = document.getElementById('newUserEmail').value.trim();
      const password = document.getElementById('newUserPwd').value;
      const plan = document.getElementById('newUserPlan').value;
      const d = await api('/api/admin/users/create', 'POST', { email, password, plan });
      toastMsg('用户已创建' + (d.key_provisioned ? '，Key 已下发到基座' : ''), 'ok');
      await modOpen('modUsers');
    },
    'toggle-user': async (n) => {
      await api('/api/admin/users/' + encodeURIComponent(n.getAttribute('data-id')), 'PATCH', { status: n.getAttribute('data-next-status') });
      toastMsg('用户状态已更新', 'ok');
      await modOpen('modUsers');
    },
    'reset-pw': async (n) => {
      const id = n.getAttribute('data-id');
      if (!confirm('确定重置该用户的登录密码吗？')) return;
      const d = await api('/api/admin/users/' + encodeURIComponent(id) + '/reset-password', 'POST', {});
      showResult('密码已重置：\n' + JSON.stringify(d, null, 2));
    },
    'toggle-model': async (n) => {
      await api('/api/admin/models/' + encodeURIComponent(n.getAttribute('data-id')), 'PATCH', { visible: n.getAttribute('data-visible') === '1' });
      toastMsg('模型上下架已更新', 'ok');
      await modOpen('modModels');
    },
    'sync-models': async () => {
      const d = await api('/api/admin/sync/models', 'POST', {});
      toastMsg('已从基座同步模型：' + (d.count !== undefined ? d.count : ''), 'ok');
      await modOpen('modModels');
    },
    'save-plan': async (n) => {
      const pid = n.getAttribute('data-id');
      const monthly = Number(document.getElementById('pm_tokens_' + pid).value);
      const conc = Number(document.getElementById('pm_conc_' + pid).value);
      await api('/api/admin/plans/' + encodeURIComponent(pid), 'PATCH', { monthly_tokens: monthly, concurrency_limit: conc });
      toastMsg('套餐已保存', 'ok');
      await modOpen('modPlans');
    },
    'gen-code': async () => {
      const amount = Number(document.getElementById('redeemAmount').value);
      const count = Number(document.getElementById('redeemCount').value);
      const d = await api('/api/admin/redeem-codes', 'POST', { kind: 'quota', amount, count, max_uses: 1 });
      const codes = listOf(d, ['codes']);
      const text = codes.length ? codes.map(c => c.code || JSON.stringify(c)).join('\n') : JSON.stringify(d, null, 2);
      showResult('生成成功（请立即复制保存）：\n' + text);
      toastMsg('兑换码已生成', 'ok');
      const panel = document.getElementById(BY_TAB.modPlans.id);
      if (panel) {
        const pre = document.createElement('pre');
        pre.className = 'mod-pre';
        pre.textContent = text;
        const box = document.getElementById('modResultBox');
        if (box) box.appendChild(pre);
      }
    },
    'toggle-code': async (n) => {
      await api('/api/admin/redeem-codes/' + encodeURIComponent(n.getAttribute('data-id')) + '/toggle', 'POST', { enabled: n.getAttribute('data-on') === '1' });
      toastMsg('兑换码状态已更新', 'ok');
      await modOpen('modPlans');
    },
    'sync-usage': async () => {
      const d = await api('/api/admin/sync/usage', 'POST', {});
      toastMsg('用量同步完成：新增 ' + (d.rows !== undefined ? d.rows : 0) + ' 行', 'ok');
    },
    'trigger-job': async (n) => {
      const name = n.getAttribute('data-job');
      const d = await api('/api/admin/scheduler/trigger', 'POST', { job: name });
      toastMsg(d.accepted ? '已通知 worker 立即执行' : '该任务正在执行或已排队，未重复叠加', 'ok');
      await new Promise(r => setTimeout(r, 800));
      await modOpen('modOps');
    },
    'create-ann': async () => {
      const title = document.getElementById('annTitle').value.trim();
      const content = document.getElementById('annContent').value.trim();
      if (!title || !content) { toastMsg('请填写公告标题与正文', 'bad'); return; }
      await api('/api/admin/announcements', 'POST', { title, content, enabled: true, pinned: false });
      toastMsg('公告已发布', 'ok');
      await modOpen('modOps');
    },
    'toggle-ann': async (n) => {
      await api('/api/admin/announcements/' + encodeURIComponent(n.getAttribute('data-id')), 'PATCH', { enabled: n.getAttribute('data-on') === '1' });
      toastMsg('公告状态已更新', 'ok');
      await modOpen('modOps');
    },
  };

  function currentModTab() {
    const active = document.querySelector('.mod-page.active');
    if (!active) return 'modUsers';
    const found = PAGES.find(p => p.id === active.id);
    return found ? found.tab : 'modUsers';
  }

  document.addEventListener('click', async (event) => {
    const btn = event.target && event.target.closest && event.target.closest('[data-mod-act]');
    if (!btn) return;
    const act = btn.getAttribute('data-mod-act');
    if (!ACTIONS[act]) return;
    event.preventDefault();
    btn.disabled = true;
    try { await ACTIONS[act](btn); }
    catch (err) { toastMsg('操作失败：' + (err.message || err), 'bad'); }
    finally { btn.disabled = false; }
  });

  document.addEventListener('change', async (event) => {
    const sel = event.target;
    if (!sel || !sel.classList) return;
    try {
      if (sel.classList.contains('mod-select-plan')) {
        await api('/api/admin/users/' + encodeURIComponent(sel.getAttribute('data-id')), 'PATCH', { plan: sel.value });
        toastMsg('用户套餐已更新', 'ok');
      } else if (sel.classList.contains('mod-select-tier')) {
        await api('/api/admin/models/' + encodeURIComponent(sel.getAttribute('data-id')), 'PATCH', { tier: sel.value });
        toastMsg('模型档位已更新', 'ok');
      }
    } catch (err) { toastMsg('更新失败：' + (err.message || err), 'bad'); }
  });

  document.addEventListener('input', (event) => {
    const inp = event.target;
    if (!inp || inp.getAttribute('data-mod-input') !== 'filter-models') return;
    const q = inp.value.trim().toLowerCase();
    document.querySelectorAll('#modModelsTable tbody tr[data-mrow]').forEach(tr => {
      tr.hidden = q && tr.getAttribute('data-mrow').toLowerCase().indexOf(q) < 0;
    });
  });

  function installRouterHooks() {
    if (typeof window.nextGo !== 'function') { setTimeout(installRouterHooks, 300); return; }
    if (window.__modRouterHooked) return;
    window.__modRouterHooked = true;
    ensureContainers();

    const origNextGo = window.nextGo;
    window.nextGo = function (tab) {
      if (BY_TAB[tab]) {
        hideModPages();
        modOpen(tab);
        return;
      }
      hideModPages();
      return origNextGo.apply(this, arguments);
    };

    if (typeof window.switchMainTab === 'function') {
      const origSwitch = window.switchMainTab;
      window.switchMainTab = function (tab) {
        if (BY_TAB[tab]) {
          hideModPages();
          modOpen(tab);
          return;
        }
        hideModPages();
        return origSwitch.apply(this, arguments);
      };
    }

    // 支持带 ?tab=modUsers 的书签在面板解锁后直达集成页签
    let bootChecked = false;
    const timer = setInterval(() => {
      let ready = false;
      try { ready = (typeof PANEL_READY !== 'undefined' && !!PANEL_READY); } catch (e) {}
      if (ready && !bootChecked) {
        bootChecked = true;
        const want = new URLSearchParams(location.search).get('tab');
        if (want && BY_TAB[want]) setTimeout(() => modOpen(want), 300);
      }
      if (bootChecked) clearInterval(timer);
    }, 500);
    setTimeout(() => clearInterval(timer), 45000);

    // 上游部分轮询回调会调用 nextSyncChrome('overview') 重置页头；仅在模块页签激活时守护页头与侧栏状态
    setInterval(() => {
      const cur = document.querySelector('.mod-page.active');
      if (!cur) return;
      const def = PAGES.find(p => p.id === cur.id);
      if (!def) return;
      const title = document.getElementById('nextPageTitle');
      const desc = document.getElementById('nextPageDesc');
      if (title && title.textContent !== def.title) title.textContent = def.title;
      if (desc && desc.textContent !== def.desc) desc.textContent = def.desc;
      document.querySelectorAll('#nextNav [data-next-tab]').forEach(item => {
        const on = item.getAttribute('data-next-tab') === def.tab;
        if (item.classList.contains('active') !== on) item.classList.toggle('active', on);
      });
    }, 1500);
  }

  installRouterHooks();

  // 管理员退出登录：复用基座原生 panelClearToken / panelNeedsLogin 清令牌并弹回登录闸门
  window.modPanelLogout = function () {
    try { if (typeof window.panelClearToken === 'function') window.panelClearToken(); } catch (e) {}
    hideModPages();
    document.querySelectorAll('.main-page').forEach(el => el.classList.remove('active'));
    try {
      const url = new URL(window.location.href);
      url.searchParams.delete('tab');
      url.searchParams.delete('group');
      history.replaceState(null, '', url.toString());
    } catch (e) {}
    try { if (typeof window.panelNeedsLogin === 'function') window.panelNeedsLogin(); } catch (e) {}
    const gate = document.getElementById('panelGate');
    if (gate) gate.style.display = 'flex';
    const inp = document.getElementById('panelPwdInput');
    if (inp) {
      inp.disabled = false;
      inp.value = '';
    }
  };
})();
