/* WorkBuddy2API-Hub 用户中心独立页面逻辑（仅由 /user 页面加载）。
 * 用户登录/注册/工作台全部在当前 /user 文档内切换，与管理员面板 / 完全分离。
 */
(function () {
  'use strict';

  let CSRF = '';
  let ME = null;
  let bannerKeyPlain = '';
  let currentNav = 'overview';

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function fmtNum(n) {
    const v = Number(n || 0);
    return Number.isFinite(v) ? v.toLocaleString() : '0';
  }
  function fmtTime(ts) {
    if (!ts) return '—';
    const n = Number(ts);
    const d = isFinite(n) && n > 1000000000 ? new Date(n * 1000) : new Date(ts);
    return isNaN(d.getTime()) ? String(ts).slice(0, 19) : d.toLocaleString('zh-CN', { hour12: false });
  }
  function listOf(d, keys) {
    if (Array.isArray(d)) return d;
    if (d && typeof d === 'object') {
      for (const k of keys) if (Array.isArray(d[k])) return d[k];
    }
    return [];
  }

  function getFingerprint() {
    let fp = '';
    try { fp = localStorage.getItem('wb_usr_fp') || ''; } catch (e) {}
    if (!fp) {
      const rnd = (window.crypto && crypto.getRandomValues)
        ? Array.from(crypto.getRandomValues(new Uint8Array(16))).map(b => b.toString(16).padStart(2, '0')).join('')
        : ('fp-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 18));
      fp = rnd;
      try { localStorage.setItem('wb_usr_fp', fp); } catch (e) {}
    }
    return fp;
  }

  async function uApi(path, method, body, extraHeaders) {
    const m = method || 'GET';
    if (body && typeof body === 'object' && m !== 'GET' && body.idempotency_key === undefined) {
      body = Object.assign({}, body, { idempotency_key: 'ui-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12) });
    }
    const headers = { 'Accept': 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (m !== 'GET' && CSRF) headers['X-CSRF-Token'] = CSRF;
    Object.assign(headers, extraHeaders || {});
    const r = await fetch(path, {
      method: m, headers, credentials: 'same-origin', cache: 'no-store',
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || j.ok === false) {
      const e = new Error(j.message || j.error || ('HTTP ' + r.status));
      e.code = j.error || '';
      e.status = r.status;
      throw e;
    }
    return j.data !== undefined ? j.data : j;
  }

  async function refreshMe() {
    const d = await uApi('/api/me');
    ME = (d && d.user && d.user.email) ? d.user : d;
    CSRF = (d && d.csrf) || (ME && ME.csrf) || CSRF;
    return ME;
  }

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; }
    catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); } catch (e2) {}
      ta.remove(); return true;
    }
  }

  function toast(msg) {
    if (typeof window.toast === 'function') {
      try { window.toast(msg, 'ok'); return; } catch (e) {}
    }
  }

  /* ---------------- 登录 / 注册卡 ---------------- */
  function renderAuth(mode) {
    const isLogin = mode !== 'register';
    document.getElementById('uTabLogin').className = isLogin ? '' : 'sec';
    document.getElementById('uTabReg').className = !isLogin ? '' : 'sec';
    document.getElementById('uAuthMsg').textContent = '';
    const form = document.getElementById('uAuthForm');
    const msg = document.getElementById('uAuthMsg');
    const err = (t) => { msg.textContent = t || ''; };

    if (isLogin) {
      form.innerHTML = `
        <input id="uLgEmail" class="inp" type="email" placeholder="邮箱" autocomplete="email">
        <input id="uLgPwd" class="inp" type="password" placeholder="登录密码" autocomplete="current-password">
        <button type="button" id="uLgSendBtn" class="btn-full">获取邮箱验证码</button>
        <div id="uLgStepB" style="display:none;margin-top:14px;border-top:1px solid var(--line);padding-top:14px">
          <div id="uLgHint" style="font-size:12px;color:var(--dim);margin-bottom:8px"></div>
          <input id="uLgCode" class="inp" inputmode="numeric" placeholder="6 位邮箱验证码">
          <button type="button" id="uLgDoBtn" class="btn-full">登录并进入用户中心</button>
        </div>`;
      let challengeId = '';
      form.querySelector('#uLgSendBtn').onclick = async () => {
        err('');
        const email = form.querySelector('#uLgEmail').value.trim();
        const password = form.querySelector('#uLgPwd').value;
        if (!email || !password) { err('请填写邮箱和密码'); return; }
        const btn = form.querySelector('#uLgSendBtn');
        btn.disabled = true; btn.textContent = '发送中…';
        try {
          const d = await uApi('/api/auth/login', 'POST', { email, password, fingerprint: getFingerprint() });
          if (d && d.authenticated) {
            bannerKeyPlain = '';
            await enterWorkspace();
            return;
          }
          challengeId = (d && (d.id || d.challenge_id)) || '';
          form.querySelector('#uLgHint').textContent = '验证码已发送至 ' + email + '（10 分钟内有效）';
          form.querySelector('#uLgStepB').style.display = 'block';
          form.querySelector('#uLgCode').focus();
        } catch (e) { err(e.message); }
        finally { btn.disabled = false; btn.textContent = '获取邮箱验证码'; }
      };
      form.querySelector('#uLgDoBtn').onclick = async () => {
        err('');
        const email = form.querySelector('#uLgEmail').value.trim();
        const code = form.querySelector('#uLgCode').value.trim();
        const btn = form.querySelector('#uLgDoBtn');
        btn.disabled = true; btn.textContent = '验证中…';
        try {
          await uApi('/api/auth/login/verify', 'POST', { id: challengeId, challenge_id: challengeId, email, code, fingerprint: getFingerprint() });
          bannerKeyPlain = '';
          await enterWorkspace();
        } catch (e) { err(e.message); }
        finally { btn.disabled = false; btn.textContent = '登录并进入用户中心'; }
      };
    } else {
      form.innerHTML = `
        <input id="uRgEmail" class="inp" type="email" placeholder="邮箱" autocomplete="email">
        <input id="uRgPwd" class="inp" type="password" placeholder="设置密码（至少 8 位，勿含邮箱前缀）" autocomplete="new-password">
        <input id="uRgInvite" class="inp" type="text" placeholder="邀请码（可选）">
        <button type="button" id="uRgSendBtn" class="btn-full">发送注册验证码</button>
        <div id="uRgStepB" style="display:none;margin-top:14px;border-top:1px solid var(--line);padding-top:14px">
          <div style="font-size:12px;color:var(--dim);margin-bottom:8px">请输入邮箱中收到的验证码</div>
          <input id="uRgCode" class="inp" inputmode="numeric" placeholder="6 位验证码">
          <button type="button" id="uRgDoBtn" class="btn-full">完成注册并进入用户中心</button>
        </div>`;
      form.querySelector('#uRgSendBtn').onclick = async () => {
        err('');
        const email = form.querySelector('#uRgEmail').value.trim();
        const password = form.querySelector('#uRgPwd').value;
        const invite = form.querySelector('#uRgInvite').value.trim();
        if (!email || !password) { err('请填写邮箱和密码'); return; }
        const btn = form.querySelector('#uRgSendBtn');
        btn.disabled = true; btn.textContent = '发送中…';
        try {
          const body = { email, password, fingerprint: getFingerprint() };
          if (invite) body.invite_code = invite;
          await uApi('/api/auth/register/start', 'POST', body);
          form.querySelector('#uRgStepB').style.display = 'block';
          form.querySelector('#uRgCode').focus();
        } catch (e) { err(e.message); }
        finally { btn.disabled = false; btn.textContent = '发送注册验证码'; }
      };
      form.querySelector('#uRgDoBtn').onclick = async () => {
        err('');
        const email = form.querySelector('#uRgEmail').value.trim();
        const code = form.querySelector('#uRgCode').value.trim();
        const btn = form.querySelector('#uRgDoBtn');
        btn.disabled = true; btn.textContent = '验证中…';
        try {
          const d = await uApi('/api/auth/register/verify', 'POST', { email, code, fingerprint: getFingerprint() });
          bannerKeyPlain = (d && d.api_key) || '';
          await enterWorkspace();
        } catch (e) { err(e.message); }
        finally { btn.disabled = false; btn.textContent = '完成注册并进入用户中心'; }
      };
    }
  }

  function showLoginView(mode) {
    const ws = document.getElementById('userWorkspaceView');
    const lg = document.getElementById('userLoginView');
    if (ws) ws.style.display = 'none';
    if (lg) lg.style.display = 'flex';
    renderAuth(mode || 'login');
  }

  const NAV = [
    { key: 'overview', label: '总览', desc: '我的套餐额度、API Key 与接入信息' },
    { key: 'keys', label: '我的 Key', desc: '自助创建和管理你的 sk-wb- 模型调用密钥' },
    { key: 'models', label: '模型广场', desc: '当前账号可调用的模型目录与 ID' },
    { key: 'usage', label: '用量明细', desc: '本月调用汇总、分模型用量与最近记录' },
    { key: 'billing', label: '套餐与兑换', desc: '兑换码充值、套餐产品与我的订单' },
    { key: 'account', label: '账户中心', desc: '账户资料、修改登录密码与退出登录' },
  ];

  async function enterWorkspace() {
    try { await refreshMe(); }
    catch (e) { showLoginView('login'); return; }

    document.getElementById('userLoginView').style.display = 'none';
    document.getElementById('userWorkspaceView').style.display = 'block';

    const list = document.getElementById('usrNavList');
    list.innerHTML = NAV.map(n => `<button type="button" class="usr-nav" data-usernav="${n.key}"><span class="usr-dot"></span><span>${n.label}</span></button>`).join('');
    list.querySelectorAll('[data-usernav]').forEach(btn => {
      btn.onclick = () => go(btn.getAttribute('data-usernav'));
    });
    document.getElementById('usrSideEmail').textContent = (ME && ME.email) || '';
    document.getElementById('usrSidePlan').textContent = '套餐：' + ((ME && (ME.plan_name || ME.plan)) || '');
    currentNav = 'overview';
    go('overview');
  }

  function renderBannerKey(keyText, label) {
    const box = document.getElementById('usrBanner');
    if (!box) return;
    box.innerHTML = `<div class="card" style="border-left:4px solid var(--accent);margin-bottom:16px">
      <div style="font-weight:700;margin-bottom:6px">${esc(label || '请立即保存你的 API Key')}</div>
      <div style="font-size:12px;color:var(--dim);margin-bottom:8px">明文 Key 仅在此处完整显示一次，请复制保存到安全位置。调用接口时填入 Authorization: Bearer 请求头。</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <code style="flex:1;min-width:260px;background:var(--panel2);padding:9px 12px;border-radius:8px;border:1px solid var(--line);font-size:13px;word-break:break-all">${esc(keyText)}</code>
        <button type="button" onclick="UsrPortal.copyKey(this)" data-copy="${esc(keyText)}">复制 Key</button>
        <button type="button" class="sec" onclick="UsrPortal.dismissBanner()">我已保存，收起</button>
      </div>
    </div>`;
  }

  function setBannerNote(text, isError) {
    const box = document.getElementById('usrBanner');
    if (!box) return;
    box.innerHTML = `<div class="card" style="border-left:4px solid ${isError ? 'var(--bad)' : 'var(--accent)'};margin-bottom:16px;font-size:13px">${esc(text)}</div>`;
  }

  async function go(key) {
    const meta = NAV.find(n => n.key === key) || NAV[0];
    currentNav = meta.key;
    document.querySelectorAll('.usr-nav').forEach(b => {
      b.classList.toggle('active', b.getAttribute('data-usernav') === meta.key);
    });
    document.getElementById('usrTitle').textContent = meta.label;
    document.getElementById('usrDesc').textContent = meta.desc;
    const body = document.getElementById('usrBody');
    const banner = document.getElementById('usrBanner');
    if (banner) banner.innerHTML = '';
    body.innerHTML = '<div class="card">加载中…</div>';
    try {
      if (meta.key === 'overview') body.innerHTML = await viewOverview();
      else if (meta.key === 'keys') body.innerHTML = await viewKeys();
      else if (meta.key === 'models') body.innerHTML = await viewModels();
      else if (meta.key === 'usage') body.innerHTML = await viewUsage();
      else if (meta.key === 'billing') body.innerHTML = await viewBilling();
      else if (meta.key === 'account') body.innerHTML = await viewAccount();
      if (bannerKeyPlain && meta.key === 'overview') {
        renderBannerKey(bannerKeyPlain, '你的专属 API Key（注册赠送或刚开通）');
      }
    } catch (e) {
      body.innerHTML = `<div class="card"><b>加载失败</b><p style="color:var(--dim)">${esc(e.message)}</p><button type="button" class="sec" onclick="UsrPortal.go('${meta.key}')">重试</button></div>`;
    }
  }

  async function viewOverview() {
    const me = await refreshMe();
    const u = (me && me.user && me.user.email) ? me.user : me;
    const kd = await uApi('/api/keys').catch(() => ({ keys: [] }));
    const keys = listOf(kd, ['keys']);
    const baseUrl = location.origin + '/v1';
    const activeKeys = keys.filter(k => k.enabled !== false && k.enabled !== 0).length;
    return `
      <div class="cards">
        <div class="card"><div style="font-size:12px;color:var(--dim)">当前套餐</div><div style="font-size:26px;font-weight:750;margin-top:6px">${esc(u.plan_name || u.plan || 'free')}</div></div>
        <div class="card"><div style="font-size:12px;color:var(--dim)">我的 API Key</div><div style="font-size:26px;font-weight:750;margin-top:6px">${activeKeys} <span style="font-size:14px;color:var(--dim)">/ ${keys.length} 个</span></div></div>
        <div class="card"><div style="font-size:12px;color:var(--dim)">账户邮箱</div><div style="font-size:15px;font-weight:650;margin-top:10px;word-break:break-all">${esc(u.email)}</div></div>
        <div class="card"><div style="font-size:12px;color:var(--dim)">接口地址（Base URL）</div><div style="font-size:13px;font-weight:600;margin-top:12px;word-break:break-all">${esc(baseUrl)}</div></div>
      </div>
      <div class="card">
        <div style="font-weight:650;margin-bottom:10px">快速接入</div>
        <div style="font-size:12px;color:var(--dim);margin-bottom:10px">把下面地址和你在「我的 Key」里的 sk-wb- 密钥填入 OpenAI 兼容客户端即可使用。</div>
        <pre style="background:var(--panel2);padding:12px;border-radius:8px;border:1px solid var(--line);font-size:12px;overflow-x:auto">curl ${esc(baseUrl)}/models -H "Authorization: Bearer sk-wb-你的密钥"</pre>
        <div style="margin-top:10px;display:flex;gap:8px">
          <button type="button" class="sec" onclick="UsrPortal.copyText('${esc(baseUrl)}')">复制 Base URL</button>
          <button type="button" class="sec" onclick="UsrPortal.go('keys')">去开通 / 管理 Key</button>
        </div>
      </div>`;
  }

  async function viewKeys() {
    const data = await uApi('/api/keys');
    const keys = listOf(data, ['keys']);
    const rows = keys.map(k => {
      const kid = k.id || k.key_id || k.gateway_key_id || '';
      const on = k.enabled !== false && k.enabled !== 0;
      return `<tr>
        <td>${esc(k.name || '默认 Key')}</td>
        <td class="mod-code">${esc(k.masked || k.key_masked || k.key_preview || k.prefix || (String(k.api_key || '').slice(0, 12) + '****') || 'sk-wb-****')}</td>
        <td>${on ? '<span class="badge ok">启用中</span>' : '<span class="badge off">已停用</span>'}</td>
        <td class="mod-code">${esc(fmtTime(k.created_at))}</td>
        <td><button type="button" class="mini sec" onclick="UsrPortal.toggleKey('${esc(kid)}', ${on ? 'false' : 'true'})">${on ? '停用' : '启用'}</button></td>
      </tr>`;
    }).join('');
    return `
      <div class="card">
        <div style="font-weight:650;margin-bottom:10px">新建一个 API Key</div>
        <div class="mod-bar">
          <input class="mod-input mod-input-w" id="uNewKeyName" placeholder="备注名称（例如：我的编程工具）" value="我的 Key">
          <button type="button" onclick="UsrPortal.createKey()">邮箱验证后创建</button>
          <button type="button" class="sec" onclick="UsrPortal.provisionKey()">开通默认主 Key</button>
        </div>
        <div class="mod-muted">创建或启停 Key 时需要验证一次你的邮箱验证码，Key 会直接同步到基座网关立即生效。</div>
      </div>
      <div class="mod-sec-title">我的 Key 列表（${keys.length}）</div>
      <div class="mod-table-wrap"><table>
        <thead><tr><th>名称</th><th>Key</th><th>状态</th><th>创建时间</th><th>操作</th></tr></thead>
        <tbody>${rows || '<tr><td colspan="5" class="mod-muted">还没有 API Key，点上方按钮立即创建</td></tr>'}</tbody>
      </table></div>`;
  }

  async function viewModels() {
    const data = await uApi('/api/models');
    const models = listOf(data, ['models', 'items']);
    const baseUrl = location.origin + '/v1';
    const rows = models.map(m => {
      const caps = m.capabilities || {};
      return `<tr>
        <td class="mod-code"><b>${esc(m.id)}</b></td>
        <td>${esc(m.name || m.id)}</td>
        <td>${caps.reasoning ? '<span class="badge s">推理</span> ' : ''}${caps.vision ? '<span class="badge ok">视觉</span> ' : ''}${caps.tool_calls ? '<span class="badge off">工具</span>' : ''}</td>
        <td>${esc((m.tier || 'free').toUpperCase())}</td>
        <td>${m.context_length ? fmtNum(m.context_length) : '—'}</td>
        <td><button type="button" class="mini sec" onclick="UsrPortal.copyText('${esc(m.id)}')">复制 ID</button></td>
      </tr>`;
    }).join('');
    return `
      <div class="card" style="margin-bottom:14px">
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
          <b>调用 Base URL</b><code class="mod-code">${esc(baseUrl)}</code>
          <button type="button" class="mini sec" onclick="UsrPortal.copyText('${esc(baseUrl)}')">复制</button>
          <span class="mod-muted">共 ${models.length} 个可用模型</span>
        </div>
      </div>
      <div class="mod-table-wrap"><table>
        <thead><tr><th>模型 ID</th><th>名称</th><th>能力</th><th>档位</th><th>上下文</th><th>操作</th></tr></thead>
        <tbody>${rows || '<tr><td colspan="6" class="mod-muted">当前套餐暂无可见模型</td></tr>'}</tbody>
      </table></div>`;
  }

  async function viewUsage() {
    const data = await uApi('/api/usage').catch(() => ({}));
    const recent = await uApi('/api/usage/recent').catch(() => ({ rows: [] }));
    const ms = data.month_summary || {};
    const byModel = listOf(data, ['by_model']);
    const rows = listOf(recent, ['rows', 'items']);
    const bmRows = byModel.map(m => `<tr><td class="mod-code">${esc(m.model || m.model_id || '')}</td><td>${fmtNum(m.requests)}</td><td>${fmtNum(m.credit !== undefined ? m.credit : m.tokens)}</td></tr>`).join('');
    const rRows = rows.slice(0, 20).map(r => `<tr>
      <td class="mod-code">${esc(r.iso || fmtTime(r.at))}</td>
      <td class="mod-code">${esc(r.model || r.served_model || '')}</td>
      <td>${fmtNum(r.tokens !== undefined ? r.tokens : r.standard_tokens)}</td>
      <td>${esc(r.credit !== undefined ? r.credit : (r.error ? '失败' : '—'))}</td>
    </tr>`).join('');
    return `
      <div class="cards">
        <div class="card"><div style="font-size:12px;color:var(--dim)">本月请求次数</div><div style="font-size:26px;font-weight:750;margin-top:6px">${fmtNum(ms.requests)}</div></div>
        <div class="card"><div style="font-size:12px;color:var(--dim)">本月积分消耗</div><div style="font-size:26px;font-weight:750;margin-top:6px">${esc(ms.credit || 0)}</div></div>
        <div class="card"><div style="font-size:12px;color:var(--dim)">Token 统计</div><div style="font-size:26px;font-weight:750;margin-top:6px">${fmtNum(ms.tokens)}</div></div>
      </div>
      <div class="mod-sec-title">最近调用记录（${Math.min(rows.length, 20)}）</div>
      <div class="mod-table-wrap"><table>
        <thead><tr><th>时间</th><th>模型</th><th>Tokens</th><th>积分</th></tr></thead>
        <tbody>${rRows || '<tr><td colspan="4" class="mod-muted">本月还没有调用记录，用你的 sk-wb- Key 调 /v1/chat/completions 试试</td></tr>'}</tbody>
      </table></div>
      <div class="mod-sec-title">按模型汇总</div>
      <div class="mod-table-wrap"><table>
        <thead><tr><th>模型</th><th>请求</th><th>积分/用量</th></tr></thead>
        <tbody>${bmRows || '<tr><td colspan="3" class="mod-muted">暂无汇总数据</td></tr>'}</tbody>
      </table></div>`;
  }

  async function viewBilling() {
    const [prodsData, ordersData] = await Promise.all([
      uApi('/api/payment/products').catch(() => ({})),
      uApi('/api/payment/orders').catch(() => ({})),
    ]);
    const prods = listOf(prodsData, ['products', 'items', 'plans']);
    const orders = listOf(ordersData, ['orders', 'items']);
    const prodCards = prods.map(p => `<div class="card">
      <div style="font-weight:700;margin-bottom:6px">${esc(p.name || p.title || p.plan || '')}</div>
      <div style="font-size:22px;font-weight:750;margin-bottom:8px">¥ ${esc(p.price_cny !== undefined ? p.price_cny : (p.price !== undefined ? p.price : ''))}</div>
      <div class="mod-muted" style="margin-bottom:10px">${esc(p.description || p.summary || '')}</div>
      <button type="button" class="sec mini" onclick="UsrPortal.buyProduct('${esc(p.id || p.product_id || '')}')">购买 / 下单</button>
    </div>`).join('');
    const orderRows = orders.slice(0, 20).map(o => `<tr>
      <td class="mod-code">${esc(o.order_no || o.id)}</td>
      <td>${esc(o.title || o.product_name || o.plan || '')}</td>
      <td>${esc(o.amount || o.price || o.money || '')}</td>
      <td>${esc(o.status || o.state || '')}</td>
      <td class="mod-code">${esc(fmtTime(o.created_at))}</td>
    </tr>`).join('');
    return `
      <div class="card">
        <div style="font-weight:650;margin-bottom:10px">使用兑换码充值积分 / 兑换套餐</div>
        <div class="mod-bar">
          <input class="mod-input mod-input-w" id="uRedeemInput" placeholder="输入你的兑换码" style="min-width:260px">
          <button type="button" onclick="UsrPortal.redeem()">立即兑换</button>
        </div>
      </div>
      <div class="mod-sec-title">套餐与充值产品</div>
      <div class="mod-card-grid">${prodCards || '<div class="card mod-muted">当前未上架在线支付商品（可用兑换码充值）</div>'}</div>
      <div class="mod-sec-title">我的订单（${orders.length}）</div>
      <div class="mod-table-wrap"><table>
        <thead><tr><th>订单号</th><th>商品</th><th>金额</th><th>状态</th><th>时间</th></tr></thead>
        <tbody>${orderRows || '<tr><td colspan="5" class="mod-muted">暂无订单</td></tr>'}</tbody>
      </table></div>`;
  }

  async function viewAccount() {
    const me = await refreshMe();
    const u = (me && me.user && me.user.email) ? me.user : me;
    return `
      <div class="card" style="margin-bottom:14px">
        <div style="font-weight:650;margin-bottom:10px">账户资料</div>
        <div style="font-size:13px;line-height:2">
          邮箱：<b>${esc(u.email)}</b><br>
          用户 ID：${esc(u.id)}<br>
          套餐：${esc(u.plan_name || u.plan || '')}<br>
          状态：${esc(u.status || 'active')}
        </div>
      </div>
      <div class="card">
        <div style="font-weight:650;margin-bottom:10px">修改登录密码</div>
        <div class="mod-bar">
          <input class="mod-input mod-input-w" id="uOldPwd" type="password" placeholder="当前密码">
          <input class="mod-input mod-input-w" id="uNewPwd" type="password" placeholder="新密码（至少 8 位）">
          <button type="button" onclick="UsrPortal.changePwd()">修改密码</button>
        </div>
      </div>`;
  }

  function askCode(email) {
    return new Promise((resolve) => {
      const mask = document.createElement('div');
      mask.className = 'usr-mask';
      mask.innerHTML = `<div class="card" style="width:min(360px,92vw);border-radius:14px;padding:22px">
        <div style="font-weight:700;margin-bottom:8px">邮箱二次验证</div>
        <div style="font-size:12px;color:var(--dim);margin-bottom:12px">6 位验证码已发送到 <b>${esc(email || '你的邮箱')}</b>，5 分钟内有效。</div>
        <input id="suCodeInput" class="inp" inputmode="numeric" placeholder="输入 6 位验证码">
        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button type="button" class="sec" id="suCancelBtn">取消</button>
          <button type="button" id="suOkBtn">确认</button>
        </div></div>`;
      document.body.appendChild(mask);
      const inp = mask.querySelector('#suCodeInput');
      inp.focus();
      const done = (val) => { mask.remove(); resolve(val); };
      mask.querySelector('#suCancelBtn').onclick = () => done(null);
      mask.querySelector('#suOkBtn').onclick = () => done(inp.value.trim());
      inp.onkeydown = (e) => { if (e.key === 'Enter') done(inp.value.trim()); };
    });
  }

  async function runWithStepUp(action, requestFn) {
    const idem = 'su-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12);
    const call = (extra) => requestFn(Object.assign({ idempotency_key: idem }, extra || {}));
    try { return await call({}); }
    catch (e) {
      if (e.code !== 'step_up_required' && !(e.status === 403 && /step/i.test(e.code || ''))) throw e;
      const su = await uApi('/api/auth/step-up/start', 'POST', { action });
      const suId = su.id || su.challenge_id || '';
      const code = await askCode((ME && ME.email) || '');
      if (!code) throw new Error('已取消验证');
      return call({ step_up_challenge_id: suId, step_up_code: code });
    }
  }

  async function logout() {
    try { await uApi('/api/auth/logout', 'POST', {}); } catch (e) {}
    CSRF = ''; ME = null; bannerKeyPlain = '';
    showLoginView('login');
  }

  window.UsrPortal = {
    go, logout,
    dismissBanner: () => {
      bannerKeyPlain = '';
      const box = document.getElementById('usrBanner');
      if (box) box.innerHTML = '';
    },
    copyKey: async (btn) => {
      await copyText(btn.getAttribute('data-copy') || '');
      toast('Key 已复制到剪贴板');
    },
    copyText: async (text) => {
      await copyText(text);
      toast('已复制：' + text);
    },
    provisionKey: async () => {
      try {
        const d = await runWithStepUp('key_create', extra => uApi('/api/key/provision', 'POST', extra));
        if (d && d.api_key) {
          bannerKeyPlain = '';
          renderBannerKey(d.api_key, '你的主 API Key 已开通并写入基座');
          toast('Key 已开通');
        }
      } catch (e) { setBannerNote('操作失败：' + e.message, true); }
    },
    createKey: async () => {
      const nm = (document.getElementById('uNewKeyName') || {}).value || '我的 Key';
      try {
        const d = await runWithStepUp('key_create', extra => uApi('/api/keys/create', 'POST', Object.assign({ name: nm }, extra)));
        if (d && d.api_key) {
          bannerKeyPlain = '';
          renderBannerKey(d.api_key, '新 Key 创建成功');
          document.getElementById('usrBody').innerHTML = await viewKeys();
        } else { toast('Key 创建完成'); go('keys'); }
      } catch (e) { setBannerNote('创建失败：' + e.message, true); }
    },
    toggleKey: async (id, enabled) => {
      try {
        await runWithStepUp('key_create', extra => uApi('/api/keys/toggle', 'POST', Object.assign({ id, enabled }, extra)));
        toast(enabled ? 'Key 已启用' : 'Key 已停用');
        go('keys');
      } catch (e) { setBannerNote('操作失败：' + e.message, true); }
    },
    redeem: async () => {
      const input = document.getElementById('uRedeemInput');
      const code = input ? input.value.trim() : '';
      if (!code) { setBannerNote('请输入兑换码', true); return; }
      try { await uApi('/api/redeem', 'POST', { code }); toast('兑换成功'); go('billing'); }
      catch (e) { setBannerNote('兑换失败：' + e.message, true); }
    },
    buyProduct: async (pid) => {
      try {
        const d = await uApi('/api/payment/orders', 'POST', { product_id: pid, channel: 'alipay' });
        setBannerNote('订单已创建：' + JSON.stringify(d).slice(0, 400));
        go('billing');
      } catch (e) { setBannerNote('下单提示：' + e.message, true); }
    },
    changePwd: async () => {
      const cur = document.getElementById('uOldPwd').value;
      const nw = document.getElementById('uNewPwd').value;
      if (!cur || nw.length < 8) { setBannerNote('请填写当前密码与新密码（新密码至少 8 位）', true); return; }
      try {
        await runWithStepUp('auth_password', extra => uApi('/api/auth/password', 'POST', { current: cur, new: nw, ...extra }));
        await logout();
      } catch (e) { setBannerNote('修改失败：' + e.message, true); }
    },
  };

  document.getElementById('uTabLogin').onclick = () => renderAuth('login');
  document.getElementById('uTabReg').onclick = () => renderAuth('register');

  refreshMe().then(() => enterWorkspace()).catch(() => renderAuth('login'));
})();
