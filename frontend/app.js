(() => {
  'use strict';

  // Proactively scrub any legacy raw Owner token left in browser storage.
  try {
    sessionStorage.removeItem('lex_owner_token');
    localStorage.removeItem('lex_owner_token');
  } catch (_) {}

  const state = {
    view: 'overview',
    lang: localStorage.getItem('lex_lang') || 'en',
    ghDispatchToken: sessionStorage.getItem('lex_gh_dispatch_token') || '',
    role: 'checking',
    authMethod: 'none',
    previewEnabled: false,
    csrfToken: '',
    session: null,
    dept: 'All',
    repoPath: '',
  };
  let cloudPollTimer = null;

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function readCookie(name) {
    const m = document.cookie.match(new RegExp('(?:^|; )' + name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : '';
  }

  function esc(str) {
    return String(str ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  }

  let toastTimer = null;
  function toast(msg) {
    const el = $('#toast');
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 3500);
  }

  async function api(path, opts = {}) {
    const method = (opts.method || 'GET').toUpperCase();
    const headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers || {});
    if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
      const csrf = readCookie('lex_csrf') || state.csrfToken;
      if (csrf) headers['X-CSRF-Token'] = csrf;
    }
    const res = await fetch(path, { ...opts, method, headers, credentials: 'same-origin' });
    let data = {};
    try { data = await res.json(); } catch (_) {}
    if (!res.ok) {
      const error = new Error(data.detail || data.error || `HTTP ${res.status}`);
      error.status = res.status;
      if (res.status === 401 && path !== '/api/auth/login' && path !== '/api/auth/session' && state.role === 'owner') {
        refreshSession().catch(() => {});
      }
      throw error;
    }
    return data;
  }

  function t(key) {
    const dict = (window.LEX_I18N && window.LEX_I18N[state.lang]) || window.LEX_I18N.en;
    return dict[key] || window.LEX_I18N.en[key] || key;
  }

  function applyI18n() {
    document.documentElement.lang = state.lang;
    $$('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
    $$('[data-i18n-placeholder]').forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
    updateRoleUi();
  }

  function setTheme(mode) {
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (mode === 'reading') {
      document.documentElement.dataset.reading = 'true';
      meta.content = 'light';
      localStorage.setItem('lex_reading', '1');
      localStorage.setItem('lex_color_scheme', 'light');
    } else if (mode === 'light' || mode === 'dark') {
      delete document.documentElement.dataset.reading;
      meta.content = mode;
      localStorage.setItem('lex_reading', '0');
      localStorage.setItem('lex_color_scheme', mode);
    } else {
      delete document.documentElement.dataset.reading;
      meta.content = 'light dark';
      localStorage.removeItem('lex_reading');
      localStorage.removeItem('lex_color_scheme');
    }
    toast(`Theme: ${mode}`);
  }

  function updateRoleUi() {
    const pill = $('#auth-pill');
    const banner = $('#mode-banner');
    const curStatus = $('#auth-current-status');
    const btnRotate = $('#btn-rotate-session');
    const btnLogoutAll = $('#btn-logout-all');
    const btnLogout = $('#btn-clear-token');
    const devSec = $('#devices-section');

    if (state.role === 'owner') {
      pill.textContent = t('ownerBadge');
      pill.classList.add('owner');
      banner.hidden = true;
      if (btnRotate) btnRotate.hidden = false;
      if (btnLogoutAll) btnLogoutAll.hidden = false;
      if (btnLogout) btnLogout.hidden = false;
      if (devSec) devSec.hidden = false;
      if (curStatus) {
        const s = state.session;
        curStatus.textContent = s
          ? `Signed in on ${s.device_label} (${s.remember_device ? 'trusted device · 180-day max' : 'session only · 24h'}) · Expires ${String(s.expires_at || '').slice(0, 10)}`
          : 'Signed in as Owner.';
      }
    } else if (state.role === 'preview' && state.previewEnabled) {
      pill.textContent = t('previewBadge');
      pill.classList.remove('owner');
      banner.textContent = t('previewBanner');
      banner.hidden = false;
      if (btnRotate) btnRotate.hidden = true;
      if (btnLogoutAll) btnLogoutAll.hidden = true;
      if (btnLogout) btnLogout.hidden = true;
      if (devSec) devSec.hidden = true;
      if (curStatus) curStatus.textContent = 'Read-only preview mode active.';
    } else {
      pill.textContent = state.role === 'checking' ? '…' : 'Sign In';
      pill.classList.remove('owner');
      banner.hidden = true;
      if (btnRotate) btnRotate.hidden = true;
      if (btnLogoutAll) btnLogoutAll.hidden = true;
      if (btnLogout) btnLogout.hidden = true;
      if (devSec) devSec.hidden = true;
      if (curStatus) curStatus.textContent = state.role === 'checking' ? 'Checking persistent session…' : state.role === 'unavailable' ? 'Session service temporarily unavailable. Refresh before entering your token again.' : 'Signed out — enter your Owner token once to remember this device.';
    }

    const ghStatus = $('#gh-pat-status');
    if (ghStatus) {
      ghStatus.textContent = state.ghDispatchToken
        ? 'Instant dispatch active in this browser session (never sent to Cloud Run).'
        : 'Not set — queued cloud instructions run automatically on the 2-hour fallback poller (or trigger manually in GitHub Actions).';
    }
  }

  async function refreshSession() {
    try {
      const s = await api('/api/auth/session');
      state.role = s.role;
      state.authMethod = s.auth_method || 'none';
      state.previewEnabled = Boolean(s.preview_enabled);
      state.csrfToken = s.csrf_token || readCookie('lex_csrf') || '';
      state.session = s.session || null;
      updateRoleUi();
    } catch (_) {
      state.role = 'unavailable';
      state.previewEnabled = false;
      state.csrfToken = '';
      state.session = null;
      updateRoleUi();
    }
  }

  function statusBadge(status) {
    const s = String(status || '').toLowerCase();
    let cls = '';
    if (['ok', 'connected', 'completed', 'verified', 'approved', 'ready', 'running', 'published', 'verified_read_only', 'live_llm'].includes(s)) cls = 'ok';
    else if (['pending', 'pending_verification', 'paused', 'incomplete', 'persistence_blocked', 'completed_with_issues', 'degraded', 'not_configured', 'installed_needs_key', 'warning', 'awaiting_approval', 'queued_cloud', 'running_cloud', 'deterministic_only', 'cancelled', 'completed_with_issues'].includes(s)) cls = 'warn';
    else if (['failed', 'error', 'rejected', 'emergency_stop', 'blocked', 'blocked_by_zero_budget', 'blocked_pii', 'blocked_quota', 'blocked_actions_quota'].includes(s)) cls = 'err';
    return `<span class="badge ${cls}">${esc(status)}</span>`;
  }

  async function loadOverview() {
    const data = await api('/api/overview');
    const sum = data.summary;
    const mode = sum.control_mode?.mode || 'preview';
    $('#kpi-grid').innerHTML = `
      <div class="kpi"><div class="kpi-label">${esc(t('kpiMode'))}</div><div class="kpi-val">${esc(mode)}</div><div class="kpi-sub">${sum.audit_chain ? (sum.audit_chain.ok ? 'Audit chain intact' : 'Audit chain alert') : 'Owner only'}</div></div>
      <div class="kpi"><div class="kpi-label">${esc(t('kpiAgents'))}</div><div class="kpi-val">21</div><div class="kpi-sub">1 Chief · 20 Specialists</div></div>
      <div class="kpi"><div class="kpi-label">${esc(t('kpiApprovals'))}</div><div class="kpi-val">${sum.pending_approvals ?? '—'}</div><div class="kpi-sub">Owner gated</div></div>
      <div class="kpi"><div class="kpi-label">${esc(t('kpiSpend'))}</div><div class="kpi-val">${sum.usage ? '₹' + Number(sum.usage.estimated_cost_inr).toFixed(2) : '—'}</div><div class="kpi-sub">${sum.usage?.total_tokens ?? '—'} / ${sum.usage?.daily_token_cap ?? '—'} tok</div></div>
    `;
    $('#repo-target-meta').textContent = `Target repo: ${data.target_repo}`;
    const banner = $('#mode-banner');
    if (mode === 'emergency_stop' || mode === 'paused') {
      banner.textContent = `System mode: ${mode.toUpperCase()} — ${sum.control_mode.reason || ''}`;
      banner.classList.toggle('stopped', mode === 'emergency_stop');
      banner.hidden = false;
    } else if (state.role !== 'owner') {
      banner.textContent = t('previewBanner');
      banner.classList.remove('stopped');
      banner.hidden = false;
    } else {
      banner.hidden = true;
    }
    const runs = data.recent_runs || [];
    $('#recent-runs').innerHTML = runs.length
      ? runs.map((r) => `<div class="item"><div class="item-head"><span class="item-title" style="overflow-wrap:anywhere;">${esc(r.goal.length > 90 ? r.goal.slice(0, 88).trimEnd() + '…' : r.goal)}</span>${statusBadge(r.status)}</div><div class="meta">${esc(r.summary || '')} · ${esc(r.created_at.slice(0, 19))}Z</div>${state.role === 'owner' && mode === 'running' && r.source !== 'github_actions_cloud' && ['running','paused','incomplete','persistence_blocked'].includes(r.status) ? `<button type="button" class="btn" data-resume-run="${esc(r.id)}">${esc(t('resumeMission'))}</button>` : ''}</div>`).join('')
      : '<p class="meta">No runs yet. Unlock Owner mode and tap Run Agents.</p>';
    $$('[data-resume-run]', $('#recent-runs')).forEach((btn) => btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        const result = await api(`/api/chief/runs/${encodeURIComponent(btn.dataset.resumeRun)}/resume`, { method: 'POST' });
        toast(`Run ${result.status}: ${result.completed ?? 0} completed`);
        await loadOverview();
      } catch (err) { toast(err.message); }
      finally { btn.disabled = false; }
    }));
    const sdk = data.sdk;
    $('#sdk-summary').innerHTML = `
      <div class="item"><div class="item-head"><span class="item-title">google-antigravity SDK</span>${statusBadge(sdk.live_sdk_execution_ready ? 'ready' : (sdk.sdk_installed ? 'installed_needs_key' : 'missing'))}</div><div class="meta">Agents mapped: ${sdk.total_agents_mapped} · Max subagent depth: ${sdk.subagent_depth_ceiling}</div></div>
      <div class="item"><div class="item-head"><span class="item-title">Cloud Cron (₹0)</span>${statusBadge('github_actions')}</div><div class="meta">${esc(sdk.cloud_automations_note)}</div></div>
    `;
  }

  async function loadAgents() {
    const data = await api('/api/agents');
    const depts = ['All', ...data.departments];
    $('#dept-tabs').innerHTML = depts.map((d) => `<button type="button" role="tab" aria-selected="${state.dept === d}" data-dept="${esc(d)}">${esc(d)}</button>`).join('');
    $$('[role="tab"]', $('#dept-tabs')).forEach((btn) => {
      btn.addEventListener('click', () => {
        state.dept = btn.dataset.dept;
        btn.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        loadAgents();
      });
    });
    const list = data.agents.filter((a) => state.dept === 'All' || a.department === state.dept);
    $('#agents-list').innerHTML = list.map((a) => `
      <div class="item">
        <div class="item-head">
          <span class="item-title">#${a.number} ${esc(a.name)}</span>
          ${statusBadge(a.runtime.enabled ? a.runtime.last_status : 'disabled')}
        </div>
        <div class="meta">${esc(a.department)} · tier: <strong>${esc(a.model_tier)}</strong> · runs: ${a.runtime.runs_completed}/${a.runtime.runs_completed + a.runtime.runs_failed}</div>
        <p style="margin:0.35rem 0;font-size:0.88rem;">${esc(a.role)}</p>
        <div class="btn-row">
          <button type="button" class="btn sm inspect-agent" data-id="${esc(a.id)}">Inspect</button>
          <button type="button" class="btn sm toggle-agent" data-id="${esc(a.id)}" data-enabled="${!a.runtime.enabled}">${a.runtime.enabled ? 'Disable' : 'Enable'}</button>
        </div>
      </div>
    `).join('');
    $$('.inspect-agent').forEach((b) => b.addEventListener('click', () => {
      const a = data.agents.find((x) => x.id === b.dataset.id);
      if (!a) return;
      $('#detail-title').textContent = `#${a.number} ${a.name}`;
      $('#detail-body').innerHTML = `
        <p class="meta">${esc(a.department)} · namespace: <code>${esc(a.memory_namespace)}</code></p>
        <p style="font-size:0.9rem;">${esc(a.system_prompt)}</p>
        <p class="meta"><strong>Allowed tools:</strong> ${esc(a.allowed_tools.join(', '))}</p>
        <p class="meta"><strong>Denied tools:</strong> ${esc(a.denied_tools.join(', '))}</p>
        <p class="meta"><strong>Budget:</strong> ${a.budget.max_model_calls} model calls · ${a.budget.max_tool_calls} tool calls · ${a.budget.max_total_tokens} tokens · ${a.budget.timeout_seconds}s</p>
        <p class="meta"><strong>Verification:</strong> ${esc(a.verification_requirements.join(', '))}</p>
      `;
      $('#detail-dialog').showModal();
    }));
    $$('.toggle-agent').forEach((b) => b.addEventListener('click', async () => {
      try {
        await api(`/api/agents/${b.dataset.id}/toggle`, { method: 'POST', body: JSON.stringify({ enabled: b.dataset.enabled === 'true' }) });
        toast('Agent state updated.');
        loadAgents();
      } catch (e) { toast(e.message); }
    }));
  }

  async function loadTimeline() {
    const [td, ed] = await Promise.all([api('/api/tasks'), api('/api/events')]);
    $('#chain-badge').textContent = ed.chain.ok ? `Chain OK (${ed.chain.checked})` : 'Chain BROKEN';
    $('#chain-badge').className = `badge ${ed.chain.ok ? 'ok' : 'err'}`;
    $('#tasks-list').innerHTML = td.tasks.length
      ? td.tasks.slice(0, 25).map((t) => `<div class="item"><div class="item-head"><span class="item-title">${esc(t.title)}</span>${statusBadge(t.status)}</div><div class="meta">${esc(t.assigned_agent)} · attempts: ${t.attempts}/${t.max_retries + 1}${t.error_message ? ' · ' + esc(t.error_message) : ''}</div></div>`).join('')
      : '<p class="meta">No tasks executed yet.</p>';
    $('#events-list').innerHTML = ed.events.slice(0, 40).map((ev) => `
      <div class="item">
        <div class="item-head"><span class="item-title">${esc(ev.event_type)}</span><span class="meta">${esc(ev.created_at.slice(11, 19))}Z</span></div>
        <div class="meta">${esc(ev.agent_id)} · ${esc(ev.summary)}</div>
        <div class="meta"><code>hash: ${esc(ev.entry_hash.slice(0, 16))}…</code></div>
      </div>
    `).join('');
  }

  async function loadApprovals() {
    const data = await api('/api/approvals');
    $('#approvals-list').innerHTML = data.approvals.length
      ? data.approvals.map((a) => `
        <div class="item">
          <div class="item-head"><span class="item-title">${esc(a.title)}</span>${statusBadge(a.status)}</div>
          <div class="meta">${esc(a.action_type)} · requested by ${esc(a.requested_by)}</div>
          <p style="font-size:0.86rem;margin:0.3rem 0;">${esc(a.rationale)}</p>
          ${a.status === 'pending' ? `<div class="btn-row"><button class="btn sm primary decide-apr" data-id="${esc(a.id)}" data-d="approved">Approve</button><button class="btn sm danger decide-apr" data-id="${esc(a.id)}" data-d="rejected">Reject</button></div>` : `<div class="meta">Decided by ${esc(a.decided_by)}</div>`}
        </div>
      `).join('')
      : '<p class="meta">No approval requests queued.</p>';
    $$('.decide-apr').forEach((b) => b.addEventListener('click', async () => {
      try {
        await api(`/api/approvals/${b.dataset.id}/decide`, { method: 'POST', body: JSON.stringify({ decision: b.dataset.d }) });
        toast(`Approval ${b.dataset.d}`);
        loadApprovals();
      } catch (e) { toast(e.message); }
    }));
  }

  async function loadRepo(path = state.repoPath) {
    state.repoPath = path;
    $('#repo-path-display').value = path || '/';
    const [tree, diffData] = await Promise.all([
      api(`/api/repo/tree?path=${encodeURIComponent(path)}`),
      api('/api/repo/diff'),
    ]);
    if (tree.ok) {
      $('#repo-tree').innerHTML = tree.entries.slice(0, 60).map((e) => `
        <button type="button" class="item repo-entry" style="text-align:start;width:100%;cursor:pointer;" data-type="${e.type}" data-path="${esc(e.path)}">
          <span class="item-title">${e.type === 'dir' ? '📁' : '📄'} ${esc(e.name)}</span>
          <span class="meta">${e.type === 'file' ? e.size + ' B' : ''}</span>
        </button>
      `).join('');
      $$('.repo-entry').forEach((b) => b.addEventListener('click', async () => {
        if (b.dataset.type === 'dir') {
          $('#repo-file-view').hidden = true;
          loadRepo(b.dataset.path);
        } else {
          try {
            const f = await api(`/api/repo/file?path=${encodeURIComponent(b.dataset.path)}`);
            const view = $('#repo-file-view');
            view.textContent = f.content || f.error || '';
            view.hidden = false;
          } catch (e) { toast(e.message); }
        }
      }));
    }
    const prs = (diffData.github && diffData.github.prs) || [];
    $('#repo-prs').innerHTML = prs.length
      ? prs.map((p) => `<div class="item"><div class="item-head"><span class="item-title">PR #${p.number} ${esc(p.title)}</span>${statusBadge(p.state)}</div><div class="meta">${esc(p.headRefName)} → ${esc(p.baseRefName)}</div></div>`).join('')
      : '<p class="meta">No pull requests returned.</p>';
    $('#repo-diff-view').textContent = (diffData.diff && diffData.diff.diff) || '(Working tree clean)';
  }

  async function loadJudgments(q = '') {
    const [srcData, jdgData] = await Promise.all([
      api('/api/judgments/sources'),
      api(`/api/judgments?q=${encodeURIComponent(q)}`),
    ]);
    $('#sources-list').innerHTML = srcData.sources.map((s) => `
      <div class="item">
        <div class="item-head"><span class="item-title">${esc(s.name)}</span><button type="button" class="btn sm probe-src" data-code="${esc(s.code)}">Probe</button></div>
        <div class="meta">${esc(s.portal_url)} · ${esc(s.notes)}</div>
      </div>
    `).join('');
    $$('.probe-src').forEach((b) => b.addEventListener('click', async () => {
      try {
        const res = await api(`/api/judgments/sources/${b.dataset.code}/probe`, { method: 'POST' });
        toast(`${res.code}: reachable=${res.reachable} TLS=${res.tls_verified} ${res.status_code || res.error || ''}`);
      } catch (e) { toast(e.message); }
    }));
    $('#judgments-list').innerHTML = jdgData.judgments.length
      ? jdgData.judgments.map((j) => `
        <div class="item">
          <div class="item-head">
            <span class="item-title">${esc(j.case_title)}</span>
            <span>${j.is_sample ? '<span class="badge sample">SAMPLE</span> ' : ''}${statusBadge(j.lifecycle_status)}</span>
          </div>
          <div class="meta">${esc(j.court_name)} · ${esc(j.citation || 'No citation parsed')} · ${esc(j.decision_date || '')}</div>
          <div class="meta">${j.content_hash ? `<code>SHA-256: ${esc(j.content_hash.slice(0, 20))}…</code>` : 'Preserved sample record'}${j.scores ? ` · score: ${j.scores.hybrid}` : ''}</div>
          <p style="font-size:0.86rem;margin:0.3rem 0;">${esc(j.summary.slice(0, 240))}</p>
          ${!j.is_sample && j.lifecycle_status === 'verified' ? `<div class="btn-row"><button class="btn sm primary jdg-approve" data-id="${esc(j.id)}">Approve for Publication</button></div>` : ''}
        </div>
      `).join('')
      : '<p class="meta">No judgments matched.</p>';
    $$('.jdg-approve').forEach((b) => b.addEventListener('click', async () => {
      try {
        await api(`/api/judgments/${b.dataset.id}/transition`, { method: 'POST', body: JSON.stringify({ new_status: 'approved_for_publication' }) });
        toast('Judgment approved for publication.');
        loadJudgments(q);
      } catch (e) { toast(e.message); }
    }));
  }

  async function loadSchedules() {
    const data = await api('/api/schedules');
    $('#schedules-list').innerHTML = data.schedules.map((s) => `
      <div class="item">
        <div class="item-head"><span class="item-title">${esc(s.name)}</span>${statusBadge(s.last_status)}</div>
        <div class="meta">cron: <code>${esc(s.cron_expr)}</code> · last: ${esc(s.last_run_at || 'never')}</div>
        <p style="font-size:0.86rem;margin:0.3rem 0;">${esc(s.description)}</p>
        ${s.last_summary ? `<div class="meta">${esc(s.last_summary)}</div>` : ''}
        <div class="btn-row"><button type="button" class="btn sm primary run-sched" data-id="${esc(s.id)}">Run Now</button></div>
      </div>
    `).join('');
    $$('.run-sched').forEach((b) => b.addEventListener('click', async () => {
      try {
        toast('Running schedule…');
        const out = await api(`/api/schedules/${b.dataset.id}/run`, { method: 'POST' });
        toast(out.summary);
        loadSchedules();
      } catch (e) { toast(e.message); }
    }));
  }

  async function loadIntegrations() {
    const data = await api('/api/integrations');
    $('#integrations-list').innerHTML = data.integrations.map((i) => `
      <div class="item">
        <div class="item-head"><span class="item-title">${esc(i.name)}</span>${statusBadge(i.status)}</div>
        <div class="meta">permissions: <code>${esc(i.permissions)}</code> · checked: ${esc(i.checked_at.slice(0, 19))}Z</div>
        <div class="meta">${esc(JSON.stringify(i.details).slice(0, 260))}</div>
      </div>
    `).join('');
  }

  async function triggerGithubDispatch(target) {
    if (!state.ghDispatchToken || !target) return { dispatched: false, reason: 'no_pat' };
    try {
      const url = `https://api.github.com/repos/${target.repo}/actions/workflows/${target.workflow}/dispatches`;
      const res = await fetch(url, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${state.ghDispatchToken}`,
          Accept: 'application/vnd.github+json',
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ ref: target.ref || 'main', inputs: target.inputs || {} }),
      });
      if (res.status === 204 || res.ok) return { dispatched: true };
      return { dispatched: false, reason: `GitHub HTTP ${res.status}` };
    } catch (e) {
      return { dispatched: false, reason: e.message };
    }
  }

  function renderAgentOutput(o) {
    const tools = (o.tool_calls || []).map((tc) => `${tc.tool}(${tc.ok ? 'ok' : 'err'})`).join(', ');
    return `<details style="margin:0.35rem 0;border-top:1px solid var(--border);padding-top:0.3rem;">
      <summary style="cursor:pointer;font-size:0.84rem;display:flex;gap:0.35rem;flex-wrap:wrap;align-items:center;">
        <strong>${esc(o.agent_id)}</strong> ${statusBadge(o.inference_type)}
        <span class="meta">${esc(o.model)} · ${o.tokens_in || 0}+${o.tokens_out || 0} tok · ${o.latency_ms || 0}ms</span>
      </summary>
      <div class="meta" style="margin-top:0.25rem;">Tools: ${esc(tools || 'none')}</div>
      <div style="font-size:0.84rem;white-space:pre-wrap;margin:0.25rem 0;">${esc(o.response || o.error || '')}</div>
      ${(o.attempts || []).length > 1 ? `<div class="meta">Fallback attempts: ${esc(JSON.stringify(o.attempts))}</div>` : ''}
    </details>`;
  }

  async function loadCloudRuns() {
    if (cloudPollTimer) { clearTimeout(cloudPollTimer); cloudPollTimer = null; }
    const data = await api('/api/cloud/runs?limit=12');
    const b = data.budget || {};
    const g = b.gemini || {};
    const a = b.actions || {};
    const inlineEl = $('#cloud-budget-inline');
    if (inlineEl) {
      inlineEl.textContent = `Free-Tier Guard — Gemini: ${g.calls || 0}/${g.daily_request_cap || 250} reqs · ${g.total_tokens || 0}/${g.daily_token_cap || 200000} tok · GitHub Actions: ${a.estimated_billed_minutes || 0}/${a.safe_monthly_minute_cap || 1500} min (of 2,000 free)`;
    }
    const listEl = $('#cloud-runs-list');
    if (!listEl) return;
    const runs = data.runs || [];
    listEl.innerHTML = runs.length ? runs.map((r) => {
      const rep = r.report || {};
      const outs = rep.agent_outputs || [];
      const active = r.status === 'queued_cloud' || r.status === 'running_cloud';
      const resumable = ['paused', 'cancelled', 'failed', 'completed_with_issues', 'blocked_quota'].includes(r.status);
      const disc = rep.discovery;
      return `<div class="item">
        <div class="item-head"><span class="item-title">${esc(r.id)} · ${esc(rep.run_mode || 'queued')}</span>${statusBadge(r.status)}</div>
        <div class="meta" style="white-space:normal;">${esc(r.goal)}</div>
        <div class="meta">${esc(r.summary || '')} · Tokens: ${rep.tokens_in || 0}+${rep.tokens_out || 0} · Models: ${esc((rep.models_used || []).join(', ') || 'none')} · Est: ${rep.billed_minutes_estimate || 1}m</div>
        ${disc && disc.ok ? `<div class="meta">Discovered free models: <code>${esc((disc.free_eligible || []).join(', ') || 'none')}</code> (${disc.total_models_returned || 0} total)</div>` : ''}
        <div class="btn-row" style="margin:0.4rem 0;">
          ${active ? `<button class="btn sm danger cloud-cancel" data-id="${esc(r.id)}" type="button">Cancel</button>` : ''}
          ${resumable ? `<button class="btn sm navy cloud-resume" data-id="${esc(r.id)}" type="button">Resume Checkpoint</button>` : ''}
          ${active && state.ghDispatchToken ? `<button class="btn sm cloud-dispatch-now" data-id="${esc(r.id)}" data-mode="${esc(rep.run_mode || 'queued')}" type="button">Dispatch Now</button>` : ''}
        </div>
        ${outs.map(renderAgentOutput).join('')}
        ${(rep.logs || []).length ? `<details style="margin-top:0.3rem;"><summary class="meta" style="cursor:pointer;">Execution Logs (${rep.logs.length})</summary><pre class="codebox" style="margin-top:0.3rem;">${esc(rep.logs.join('\n'))}</pre></details>` : ''}
      </div>`;
    }).join('') : '<p class="meta">No cloud AI runs queued yet. Submit an instruction above or tap Test All 21 Agents (AI).</p>';

    $$('.cloud-cancel', listEl).forEach((bEl) => bEl.addEventListener('click', async () => {
      try { await api(`/api/cloud/runs/${bEl.dataset.id}/cancel`, { method: 'POST' }); toast('Cancel requested.'); loadCloudRuns(); } catch (e) { toast(e.message); }
    }));
    $$('.cloud-resume', listEl).forEach((bEl) => bEl.addEventListener('click', async () => {
      try {
        const res = await api(`/api/cloud/runs/${bEl.dataset.id}/resume`, { method: 'POST' });
        const disp = await triggerGithubDispatch(res.dispatch_target);
        toast(disp.dispatched ? 'Resumed & dispatched to GitHub Actions!' : 'Re-queued from checkpoint (poller picks up automatically).');
        loadCloudRuns();
      } catch (e) { toast(e.message); }
    }));
    $$('.cloud-dispatch-now', listEl).forEach((bEl) => bEl.addEventListener('click', async () => {
      const disp = await triggerGithubDispatch({
        repo: b.github_repo || 'ishadarinag3-png/lexagent-ai',
        workflow: b.workflow_file || 'chief-cloud-agent.yml',
        ref: 'main',
        inputs: { run_id: bEl.dataset.id, mode: bEl.dataset.mode },
      });
      toast(disp.dispatched ? 'Dispatched to GitHub Actions!' : `Dispatch skipped: ${disp.reason}`);
    }));

    if (state.view === 'chat' && runs.some((r) => r.status === 'queued_cloud' || r.status === 'running_cloud')) {
      cloudPollTimer = setTimeout(() => { if (state.view === 'chat') loadCloudRuns().catch(() => {}); }, 6000);
    }
  }

  async function loadModels() {
    const data = await api('/api/models');
    const u = data.usage;
    const cb = data.cloud_budget || {};
    const act = cb.actions || {};
    const disc = data.discovered_models;
    $('#budget-summary').innerHTML = `
      <div class="item"><div class="item-head"><span class="item-title">₹0 Strict Budget Guard</span>${statusBadge(u.free_tier_only ? 'ok' : 'warn')}</div>
        <div class="meta">Gemini Today: ${u.calls}/${u.daily_request_cap || 250} reqs · ${u.total_tokens}/${u.daily_token_cap} tok · Spend: ₹${u.estimated_cost_inr}</div>
        <div class="meta">GitHub Actions Month: ${act.estimated_billed_minutes || 0}/${act.safe_monthly_minute_cap || 1500} safe mins (of 2,000 free private-repo mins)</div>
        ${disc ? `<div class="meta">Last discovered free models: <code>${esc((disc.free_eligible || []).join(', '))}</code> (${esc((disc.checked_at || '').slice(0, 19))}Z)</div>` : ''}
      </div>`;
    $('#models-list').innerHTML = data.providers.map((p) => `
      <div class="item">
        <div class="item-head"><span class="item-title">${esc(p.name)}</span>${statusBadge(p.status)}</div>
        <div class="meta">model: <code>${esc(p.model)}</code> · tier: ${esc(p.tier)} · ₹${p.cost_per_1k_inr}/1k tok</div>
        <div class="meta">${esc(p.notes)}</div>
      </div>
    `).join('');
  }

  async function loadMemory(q = '') {
    const [mem, reg] = await Promise.all([api(`/api/memory?q=${encodeURIComponent(q)}`), api('/api/register')]);
    $('#memory-list').innerHTML = mem.entries.length
      ? mem.entries.map((m) => `<div class="item"><div class="item-head"><span class="item-title">${esc(m.namespace)} / ${esc(m.mem_key)}</span><span class="badge">v${m.version}</span></div><div class="meta">provenance: ${esc(m.provenance)} · ${esc(m.created_at.slice(0, 19))}Z</div><p style="font-size:0.86rem;margin:0.3rem 0;">${esc(m.content)}</p></div>`).join('')
      : '<p class="meta">No memory entries matched.</p>';
    $('#register-list').innerHTML = reg.items.length
      ? reg.items.map((r) => `<div class="item"><div class="item-head"><span class="item-title">${esc(r.title)}</span>${statusBadge(r.status)}</div><div class="meta">${esc(r.category)} · ${esc(r.evidence)}</div>${r.owner_action_required ? `<div class="meta"><strong>Owner action:</strong> ${esc(r.owner_action_required)}</div>` : ''}</div>`).join('')
      : '<p class="meta">Register empty.</p>';
  }

  async function switchView(viewName) {
    state.view = viewName;
    if (viewName !== 'chat' && cloudPollTimer) { clearTimeout(cloudPollTimer); cloudPollTimer = null; }
    $$('.view').forEach((el) => el.classList.toggle('active', el.id === `view-${viewName}`));
    $$('.nav-btn').forEach((b) => {
      if (b.dataset.view === viewName) b.setAttribute('aria-current', 'page');
      else b.removeAttribute('aria-current');
    });
    $$('.drawer-link').forEach((b) => {
      if (b.dataset.view === viewName) b.setAttribute('aria-current', 'page');
      else b.removeAttribute('aria-current');
    });
    try {
      if (viewName === 'overview') await loadOverview();
      else if (viewName === 'chat') await loadCloudRuns();
      else if (viewName === 'agents') await loadAgents();
      else if (viewName === 'timeline') await loadTimeline();
      else if (viewName === 'approvals') await loadApprovals();
      else if (viewName === 'repo') await loadRepo();
      else if (viewName === 'judgments') await loadJudgments();
      else if (viewName === 'schedules') await loadSchedules();
      else if (viewName === 'integrations') await loadIntegrations();
      else if (viewName === 'models') await loadModels();
      else if (viewName === 'memory') await loadMemory();
      else if (viewName === 'settings') await loadDevices();
    } catch (e) {
      toast(e.message);
    }
  }

  // Modern Web Guidance: scroll-snap Drawer with IntersectionObserver + fallbacks
  const drawer = $('#drawer');
  const openBtn = $('#drawer-open');
  const closeBtn = $('#drawer-close');
  const scroller = $('.Drawer-scroller', drawer);
  const sheet = $('.Drawer-sheet', drawer);

  async function openDrawer() {
    drawer.showModal();
    if (!CSS.supports('scroll-initial-target', 'nearest')) {
      scroller.scrollTo({ left: scroller.offsetWidth, behavior: 'instant' });
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    }
    scroller.scrollTo({ left: 0, behavior: 'auto' });
  }
  function closeDrawer() {
    scroller.scrollTo({ left: scroller.offsetWidth, behavior: 'auto' });
  }
  const visibleThreshold = 1 / Math.max(window.innerWidth, 1);
  new IntersectionObserver((entries) => {
    const entry = entries.at(-1);
    if (!drawer.open) return;
    if (entry.intersectionRatio < visibleThreshold) {
      drawer.close();
      openBtn.setAttribute('aria-expanded', 'false');
    } else if (entry.intersectionRatio === 1) {
      openBtn.setAttribute('aria-expanded', 'true');
    }
  }, { root: drawer, threshold: [visibleThreshold, 1] }).observe(sheet);
  if (!CSS.supports('animation-timeline', 'scroll()')) {
    scroller.addEventListener('scroll', () => {
      const ratio = Math.max(0, Math.min(1, 1 - scroller.scrollLeft / Math.max(sheet.offsetWidth, 1)));
      drawer.style.setProperty('--drawer-backdrop', String(ratio));
    });
  }
  openBtn.addEventListener('click', openDrawer);
  closeBtn.addEventListener('click', closeDrawer);
  drawer.addEventListener('click', (e) => { if (!sheet.contains(e.target)) closeDrawer(); });
  drawer.addEventListener('cancel', (e) => { if (e.cancelable) { e.preventDefault(); closeDrawer(); } });

  // Modern Web Guidance: closedby="any" light-dismiss fallback for Safari
  if (!('closedBy' in HTMLDialogElement.prototype)) {
    const outside = (e, dlg) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dlg of $$('dialog[closedby="any"]')) {
      let downOut = false;
      dlg.addEventListener('pointerdown', (e) => { downOut = outside(e, dlg); });
      dlg.addEventListener('pointerup', (e) => { if (downOut && outside(e, dlg)) dlg.close(); });
    }
  }

  // Event wiring
  $$('.nav-btn, .drawer-link').forEach((b) => b.addEventListener('click', () => {
    if (drawer.open) closeDrawer();
    switchView(b.dataset.view);
  }));
  $('#auth-pill').addEventListener('click', () => switchView('settings'));

  $('#btn-run-all').addEventListener('click', async () => {
    try {
      toast('Chief Agent running minimal specialist team…');
      const out = await api('/api/chief/run-all', { method: 'POST' });
      toast(`Run ${out.status}: ${out.completed} completed, ${out.failed} failed`);
      loadOverview();
    } catch (e) { toast(e.message); }
  });
  $('#btn-pause').addEventListener('click', async () => {
    try { await api('/api/control', { method: 'POST', body: JSON.stringify({ mode: 'paused', reason: 'Owner paused via iPhone PWA' }) }); toast('Paused.'); loadOverview(); } catch (e) { toast(e.message); }
  });
  $('#btn-resume').addEventListener('click', async () => {
    try { await api('/api/control', { method: 'POST', body: JSON.stringify({ mode: 'running', reason: 'Owner resumed via iPhone PWA' }) }); toast('Resumed.'); loadOverview(); } catch (e) { toast(e.message); }
  });
  const stopDlg = $('#confirm-stop-dialog');
  $('#btn-stop').addEventListener('click', () => stopDlg.showModal());
  stopDlg.addEventListener('close', async () => {
    const val = stopDlg.returnValue;
    stopDlg.returnValue = '';
    if (val === 'stop') {
      try { await api('/api/control', { method: 'POST', body: JSON.stringify({ mode: 'emergency_stop', reason: 'Emergency stop via iPhone PWA' }) }); toast('Emergency Stop active.'); loadOverview(); } catch (e) { toast(e.message); }
    }
  });

  async function queueCloudMode(mode, instructionText = '') {
    const log = $('#chat-log');
    try {
      const out = await api('/api/chief/cloud/dispatch', {
        method: 'POST',
        body: JSON.stringify({ instruction: instructionText, mode }),
      });
      const disp = await triggerGithubDispatch(out.dispatch_target);
      const dispNote = disp.dispatched
        ? 'GitHub Actions workflow dispatched immediately — streaming live progress below…'
        : (state.ghDispatchToken
            ? `Queued in Firestore (${esc(disp.reason)}). Poller or manual Dispatch Now will execute it.`
            : 'Queued in Firestore — add optional fine-grained GitHub PAT in Settings for instant launch, or wait for the 2-hour fallback poller.');
      log.insertAdjacentHTML(
        'beforeend',
        `<div class="chat-bubble agent"><strong>Cloud Run ${esc(out.run_id)} (${esc(out.status)})</strong>\nAgents: ${esc((out.selected_agents || []).join(', '))}\n${dispNote}</div>`
      );
      await loadCloudRuns();
    } catch (err) {
      log.insertAdjacentHTML('beforeend', `<div class="chat-bubble agent">⚠ ${esc(err.message)}</div>`);
      toast(err.message);
    }
  }

  $('#chat-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = $('#chat-input');
    const text = input.value.trim();
    if (!text) return;
    const engine = ($('#chat-mode-select') && $('#chat-mode-select').value) || 'cloud';
    const log = $('#chat-log');
    log.insertAdjacentHTML('beforeend', `<div class="chat-bubble user">${esc(text)}</div>`);
    input.value = '';
    if (engine === 'cloud') {
      await queueCloudMode('queued', text);
      return;
    }
    try {
      const out = await api('/api/chief/ask', { method: 'POST', body: JSON.stringify({ instruction: text }) });
      const taskSummary = (out.tasks || []).map((tk) => `• [${tk.status}] ${tk.agent}: ${tk.title}`).join('\n');
      log.insertAdjacentHTML('beforeend', `<div class="chat-bubble agent"><strong>Local Audit ${esc(out.run_id)} (${esc(out.status)})</strong>\n<em>[Deterministic Tools]</em>\n${esc(taskSummary)}${out.llm_note ? '\n\n' + esc(out.llm_note) : ''}</div>`);
    } catch (err) {
      log.insertAdjacentHTML('beforeend', `<div class="chat-bubble agent">⚠ ${esc(err.message)}</div>`);
    }
  });
  $('#btn-cloud-discover').addEventListener('click', () => queueCloudMode('discover_models', 'Discover available Gemini models and verify free-tier eligibility.'));
  $('#btn-cloud-test-21').addEventListener('click', () => queueCloudMode('test_all_21', 'Verify tool grounding and live Gemini free-tier reasoning across all 21 LexAgent AI agents.'));
  $('#btn-refresh-cloud').addEventListener('click', () => loadCloudRuns().catch((e) => toast(e.message)));
  $$('.quick-ask').forEach((b) => b.addEventListener('click', () => { $('#chat-input').value = b.dataset.q; }));

  $('#btn-repo-up').addEventListener('click', () => {
    const parts = state.repoPath.split('/').filter(Boolean);
    parts.pop();
    loadRepo(parts.join('/'));
  });
  $('#btn-sec-scan').addEventListener('click', async () => {
    try {
      const res = await api('/api/repo/security-scan', { method: 'POST' });
      $('#sec-scan-result').innerHTML = `<div class="banner">Scanned ${res.files_scanned} files — ${res.findings_count} findings: ${esc(JSON.stringify(res.counts_by_severity))}</div>`;
    } catch (e) { toast(e.message); }
  });

  $('#fetch-pdf-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const url = $('#pdf-url-input').value.trim();
    if (!url) return;
    try {
      toast('Fetching & verifying PDF…');
      const res = await api('/api/judgments/fetch', { method: 'POST', body: JSON.stringify({ pdf_url: url, court_code: 'SCI' }) });
      $('#fetch-pdf-result').innerHTML = `<div class="banner">${res.duplicate ? 'Duplicate prevented!' : (res.ok ? 'Staged & verified!' : 'Failed')} — ${esc(res.error || res.content_hash || '')}</div>`;
      loadJudgments();
    } catch (err) { toast(err.message); }
  });
  $('#jdg-search-form').addEventListener('submit', (e) => {
    e.preventDefault();
    loadJudgments($('#jdg-search-input').value.trim());
  });
  $('#mem-search-form').addEventListener('submit', (e) => {
    e.preventDefault();
    loadMemory($('#mem-search-input').value.trim());
  });
  $('#btn-check-int').addEventListener('click', async () => {
    try {
      toast('Running live integration probes…');
      await api('/api/integrations/check', { method: 'POST' });
      loadIntegrations();
    } catch (e) { toast(e.message); }
  });

  $$('.lang-btn').forEach((b) => b.addEventListener('click', () => {
    state.lang = b.dataset.lang;
    localStorage.setItem('lex_lang', state.lang);
    applyI18n();
    toast(`Language: ${state.lang}`);
  }));
  $$('.theme-btn').forEach((b) => b.addEventListener('click', () => setTheme(b.dataset.theme)));

  async function loadDevices() {
    const listEl = $('#devices-list');
    if (!listEl || state.role !== 'owner') return;
    try {
      const data = await api('/api/auth/sessions');
      const items = data.sessions || [];
      const activeCount = items.filter((s) => s.status === 'active').length;
      listEl.innerHTML = items.length ? `<div class="meta" style="margin-bottom:0.2rem;">${activeCount} active trusted/session device(s)</div>` + items.map((s) => `
        <div class="item">
          <div class="item-head">
            <span class="item-title">${esc(s.device_label)}${s.is_current ? ' (This Device)' : ''}</span>
            ${statusBadge(s.status === 'active' ? 'active' : 'revoked')}
          </div>
          <div class="meta">${s.remember_device ? 'Trusted device (180-day max)' : 'Session only (24h)'} · Seen: ${esc(String(s.last_seen_at || '').slice(0, 16))}Z · Exp: ${esc(String(s.expires_at || '').slice(0, 10))}</div>
          ${s.status === 'active' ? `<div class="btn-row" style="margin-top:0.35rem;"><button class="btn sm danger revoke-dev" data-id="${esc(s.id)}" type="button">Revoke Access</button></div>` : `<div class="meta">Revoked: ${esc(s.revoked_reason || 'manual')}</div>`}
        </div>
      `).join('') : '<p class="meta">No device sessions recorded.</p>';
      $$('.revoke-dev', listEl).forEach((b) => b.addEventListener('click', async () => {
        try {
          const res = await api(`/api/auth/sessions/${b.dataset.id}/revoke`, { method: 'POST' });
          toast(res.revoked_current ? 'This device was logged out.' : 'Device access revoked.');
          if (res.revoked_current) {
            await refreshSession();
          } else {
            await loadDevices();
          }
        } catch (e) { toast(e.message); }
      }));
    } catch (e) {
      listEl.innerHTML = `<p class="meta">${esc(e.message)}</p>`;
    }
  }

  $('#btn-save-token').addEventListener('click', async () => {
    const val = $('#token-input').value.trim();
    const remember = Boolean($('#remember-device-check') && $('#remember-device-check').checked);
    if (!val) return toast('Enter your Owner Bearer Token once to sign in.');
    try {
      const res = await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ token: val, remember_device: remember }),
      });
      $('#token-input').value = '';
      state.role = 'owner';
      state.authMethod = 'cookie';
      state.csrfToken = res.csrf_token || readCookie('lex_csrf') || '';
      state.session = res.session || null;
      updateRoleUi();
      toast(remember ? 'Signed in & device remembered!' : 'Signed in for this browser session.');
      await switchView('overview');
    } catch (e) {
      $('#token-input').value = '';
      toast(e.message || 'Invalid Owner Bearer Token.');
    }
  });

  $('#btn-clear-token').addEventListener('click', async () => {
    try {
      await api('/api/auth/logout', { method: 'POST' });
      state.role = state.previewEnabled ? 'preview' : 'anonymous';
      state.csrfToken = '';
      state.session = null;
      $('#token-input').value = '';
      updateRoleUi();
      toast('Logged out of this device.');
    } catch (e) { toast(e.message); }
  });

  $('#btn-rotate-session').addEventListener('click', async () => {
    try {
      const res = await api('/api/auth/rotate', { method: 'POST' });
      state.csrfToken = res.csrf_token || readCookie('lex_csrf') || '';
      state.session = res.session || null;
      updateRoleUi();
      await loadDevices();
      toast('Session token rotated — old cookie invalidated.');
    } catch (e) { toast(e.message); }
  });

  $('#btn-logout-all').addEventListener('click', async () => {
    try {
      const res = await api('/api/auth/logout-all', { method: 'POST' });
      state.role = state.previewEnabled ? 'preview' : 'anonymous';
      state.csrfToken = '';
      state.session = null;
      updateRoleUi();
      toast(`Logged out all ${res.revoked_count || 0} device(s).`);
    } catch (e) { toast(e.message); }
  });

  $('#btn-refresh-devices').addEventListener('click', () => loadDevices());

  $('#btn-save-gh-pat').addEventListener('click', () => {
    const val = $('#gh-dispatch-input').value.trim();
    if (!val) return toast('Paste a fine-grained GitHub PAT first.');
    state.ghDispatchToken = val;
    sessionStorage.setItem('lex_gh_dispatch_token', val);
    $('#gh-dispatch-input').value = '';
    updateRoleUi();
    toast('GitHub instant dispatch PAT saved to this browser session only.');
  });
  $('#btn-clear-gh-pat').addEventListener('click', () => {
    state.ghDispatchToken = '';
    sessionStorage.removeItem('lex_gh_dispatch_token');
    $('#gh-dispatch-input').value = '';
    updateRoleUi();
    toast('GitHub dispatch PAT cleared.');
  });

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }

  applyI18n();
  refreshSession().then(() => {
    if (state.role === 'unavailable') {
      toast('Session service unavailable. Refresh before signing in again.');
      return switchView('settings');
    }
    if (state.role === 'anonymous') {
      toast('Sign in once with your Owner token to remember this device.');
      return switchView('settings');
    }
    return loadOverview();
  }).catch(() => {});
})();
