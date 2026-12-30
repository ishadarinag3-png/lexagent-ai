(() => {
  'use strict';

  // Proactively scrub any legacy raw Owner token left in browser storage.
  try {
    sessionStorage.removeItem('lex_owner_token');
    localStorage.removeItem('lex_owner_token');
  } catch (_) {}

  const state = {
    view: 'home',
    lang: localStorage.getItem('lex_lang') || 'en',
    theme: localStorage.getItem('lex_reading') === '1'
      ? 'reading'
      : (localStorage.getItem('lex_color_scheme') || 'system'),
    ghDispatchToken: sessionStorage.getItem('lex_gh_dispatch_token') || '',
    role: 'checking',
    authMethod: 'none',
    previewEnabled: false,
    csrfToken: '',
    session: null,
    controlMode: 'unknown',
    freeTierOnly: null,
    hasActiveRun: false,
    dept: 'All',
    repoPath: '',
    attachment: null, // { name, size, kind: 'text' | 'pdf', excerpt: '' }
    recognition: null,
    recording: false,
  };
  let pollTimer = null;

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

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes < 1024) return `${bytes || 0} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function t(key) {
    const dict = (window.LEX_I18N && window.LEX_I18N[state.lang]) || window.LEX_I18N.en;
    return dict[key] || window.LEX_I18N.en[key] || key;
  }

  let toastTimer = null;
  function toast(msg) {
    const el = $('#toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 4200);
  }

  function friendlyError(err) {
    const status = err && err.status;
    const raw = String((err && err.message) || err || '');
    if (status === 401) {
      return state.lang === 'pa'
        ? 'ਕਿਰਪਾ ਕਰਕੇ ਸੈਟਿੰਗਜ਼ ਵਿੱਚ ਆਪਣਾ ਮਾਲਕ ਟੋਕਨ ਇੱਕ ਵਾਰ ਦਰਜ ਕਰੋ।'
        : 'Please sign in once in Settings with your owner token to run this action.';
    }
    if (status === 403 && raw.toLowerCase().includes('fresh owner')) {
      return state.lang === 'pa'
        ? 'ਸੁਰੱਖਿਆ ਲਈ, ਇਸ ਖ਼ਾਸ ਮਨਜ਼ੂਰੀ ਤੋਂ ਪਹਿਲਾਂ ਸੈਟਿੰਗਜ਼ ਵਿੱਚ ਦੁਬਾਰਾ ਸਾਈਨ-ਇਨ ਕਰੋ।'
        : 'For your safety, please re-enter your owner token in Settings before approving this sensitive action.';
    }
    if (raw.includes('blocked_pii') || raw.toLowerCase().includes('sensitive/confidential')) {
      return 'For your privacy, personal or confidential client details were blocked before sending to free AI. Remove names, phone numbers, or IDs and try again.';
    }
    if (status === 429 || raw.toLowerCase().includes('quota') || raw.toLowerCase().includes('cap reached')) {
      return 'Today\'s free quota is paused to keep your bill at ₹0. Try again after the daily reset.';
    }
    if (status === 403) {
      return t('errRestricted');
    }
    if (status === 404) {
      return 'That item could not be found. Tap Refresh to update the list.';
    }
    if (status >= 500) {
      return 'The server ran into a problem. Please wait a moment and tap Refresh.';
    }
    if (status === 503) {
      return 'The service is temporarily unavailable. Please wait a moment and tap Refresh.';
    }
    if (raw === 'Failed to fetch') {
      return 'Cannot reach LexAgent right now. Check your internet connection and try again.';
    }
    return raw || 'Something went wrong. Please try again.';
  }

  function humanStatus(status) {
    const s = String(status || '').toLowerCase();
    const map = {
      ok: ['Ready', 'ok'],
      connected: ['Connected', 'ok'],
      completed: ['Completed', 'ok'],
      verified: ['Verified', 'ok'],
      approved: ['Approved', 'ok'],
      approved_for_publication: ['Approved', 'ok'],
      published: ['Published', 'ok'],
      ready: ['Ready', 'ok'],
      active: ['Active', 'ok'],
      running: ['Running', 'ok'],
      live_llm: ['Live AI', 'ok'],
      verified_read_only: ['Verified', 'ok'],
      queued_cloud: ['Queued', 'warn'],
      running_cloud: ['Working', 'warn'],
      pending: ['Pending', 'warn'],
      pending_verification: ['Checking', 'warn'],
      paused: ['Paused', 'warn'],
      incomplete: ['Incomplete', 'warn'],
      completed_with_issues: ['Needs review', 'warn'],
      needs_review: ['Needs review', 'warn'],
      deterministic_only: ['Tool check', 'warn'],
      degraded: ['Limited', 'warn'],
      not_configured: ['Not set up', 'warn'],
      installed_needs_key: ['Needs key', 'warn'],
      cancelled: ['Stopped', 'warn'],
      failed: ['Failed', 'err'],
      error: ['Error', 'err'],
      rejected: ['Declined', 'err'],
      revoked: ['Revoked', 'err'],
      emergency_stop: ['Stopped', 'err'],
      blocked: ['Blocked', 'err'],
      blocked_pii: ['Privacy block', 'err'],
      blocked_quota: ['Quota paused', 'err'],
      blocked_actions_quota: ['Quota paused', 'err'],
      blocked_budget_unverified: ['Budget check needed', 'err'],
      blocked_lease_unverified: ['Worker check needed', 'err'],
      persistence_blocked: ['Save paused', 'warn'],
      disabled: ['Paused', 'warn'],
      idle: ['Ready', 'ok'],
    };
    const [label, cls] = map[s] || [String(status || 'Unknown').replaceAll('_', ' '), ''];
    return { label, cls };
  }

  function statusBadge(status) {
    const { label, cls } = humanStatus(status);
    return `<span class="badge ${cls}">${esc(label)}</span>`;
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

  function applyI18n() {
    document.documentElement.lang = state.lang;
    $$('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
    $$('[data-i18n-placeholder]').forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
    $$('.lang-btn').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.lang === state.lang)));
    $$('.theme-btn').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.theme === state.theme)));
    updateStatusUi();
  }

  function setTheme(mode) {
    state.theme = mode;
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
    $$('.theme-btn').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.theme === mode)));
  }

  function updateStatusUi() {
    const pill = $('#auth-pill');
    const pillText = $('#status-pill-text');
    const liveTitle = $('#live-status-title');
    const liveMeta = $('#live-status-meta');
    const banner = $('#mode-banner');
    const curStatus = $('#auth-current-status');
    const btnRotate = $('#btn-rotate-session');
    const btnLogoutAll = $('#btn-logout-all');
    const btnLogout = $('#btn-clear-token');
    const devSec = $('#devices-section');

    // Compute honest pill state: Connected / Executing / Paused / Blocked / Sign In / Offline
    let pillCls = '';
    let pillLabel = t('statusSignIn');
    let title = t('signInTitle');
    let meta = t('signInMeta');

    if (state.role === 'checking') {
      pillLabel = '…';
      title = t('checkingTitle');
      meta = t('checkingMeta');
    } else if (state.role === 'unavailable') {
      pillCls = 'blocked';
      pillLabel = t('statusUnavailable');
      title = t('offlineTitle');
      meta = t('offlineMeta');
    } else if (state.role === 'anonymous') {
      pillCls = 'blocked';
      pillLabel = t('statusSignIn');
      title = t('signInTitle');
      meta = t('signInMeta');
    } else if (state.role === 'preview') {
      pillCls = 'paused';
      pillLabel = t('statusPreview');
      title = t('previewTitle');
      meta = t('previewMeta');
    } else if (state.controlMode === 'emergency_stop') {
      pillCls = 'blocked';
      pillLabel = t('statusBlocked');
      title = t('stoppedTitle');
      meta = t('stoppedMeta');
    } else if (state.controlMode === 'paused') {
      pillCls = 'paused';
      pillLabel = t('statusPaused');
      title = t('pausedTitle');
      meta = t('pausedMeta');
    } else if (state.hasActiveRun) {
      pillCls = 'executing';
      pillLabel = t('statusExecuting');
      title = t('executingTitle');
      meta = t('executingMeta');
    } else {
      pillCls = 'connected';
      pillLabel = t('statusConnected');
      title = t('connectedTitle');
      meta = state.freeTierOnly === false ? t('connectedMetaStd') : t('connectedMetaFree');
    }

    if (pill) pill.className = `status-pill ${pillCls}`.trim();
    if (pillText) pillText.textContent = pillLabel;
    if (liveTitle) liveTitle.textContent = title;
    if (liveMeta) liveMeta.textContent = meta;

    if (banner) {
      if (state.controlMode === 'emergency_stop') {
        banner.textContent = `${t('stoppedTitle')} — ${t('stoppedMeta')}`;
        banner.className = 'banner stopped';
        banner.hidden = false;
      } else if (state.role === 'preview' && state.previewEnabled) {
        banner.textContent = `${t('previewTitle')} — ${t('previewMeta')}`;
        banner.className = 'banner info';
        banner.hidden = false;
      } else {
        banner.hidden = true;
      }
    }

    const signedIn = state.role === 'owner';
    if (btnRotate) btnRotate.hidden = !signedIn;
    if (btnLogoutAll) btnLogoutAll.hidden = !signedIn;
    if (btnLogout) btnLogout.hidden = !signedIn;
    if (devSec) devSec.hidden = !signedIn;

    if (curStatus) {
      if (signedIn) {
        const s = state.session;
        curStatus.textContent = s
          ? `Signed in on ${s.device_label} (${s.remember_device ? 'trusted device · 180-day max' : 'session only · 24h'}) · Expires ${String(s.expires_at || '').slice(0, 10)}`
          : 'Signed in as Owner.';
      } else if (state.role === 'checking') {
        curStatus.textContent = t('checkingTitle');
      } else if (state.role === 'unavailable') {
        curStatus.textContent = t('offlineMeta');
      } else {
        curStatus.textContent = t('authNotSignedIn');
      }
    }

    const ghStatus = $('#gh-pat-status');
    if (ghStatus) {
      ghStatus.textContent = state.ghDispatchToken
        ? 'Instant dispatch token active for this tab session only.'
        : 'Optional — not set. Queued cloud tasks run on the scheduled worker when active.';
    }
  }

  async function refreshSession() {
    try {
      const [h, s] = await Promise.all([
        fetch('/api/health', { credentials: 'same-origin' }).then((r) => r.ok ? r.json() : null).catch(() => null),
        api('/api/auth/session'),
      ]);
      if (h && h.mode) state.controlMode = h.mode;
      if (h && typeof h.free_tier_only === 'boolean') state.freeTierOnly = h.free_tier_only;
      state.role = s.role;
      state.authMethod = s.auth_method || 'none';
      state.previewEnabled = Boolean(s.preview_enabled);
      state.csrfToken = s.csrf_token || readCookie('lex_csrf') || '';
      state.session = s.session || null;
    } catch (_) {
      state.role = 'unavailable';
      state.previewEnabled = false;
      state.csrfToken = '';
      state.session = null;
    }
    updateStatusUi();
  }

  function appendChatBubble(kind, label, text, meta = '') {
    const stream = $('#chat-stream');
    if (!stream) return;
    const div = document.createElement('div');
    div.className = `msg ${kind}`;
    div.innerHTML = `<span class="msg-label">${esc(label)}</span>${esc(text)}${meta ? `<span class="msg-meta">${esc(meta)}</span>` : ''}`;
    stream.appendChild(div);
  }

  function renderProgressFromRun(run) {
    const card = $('#active-progress');
    if (!card) return;
    if (!run) {
      card.hidden = true;
      state.hasActiveRun = false;
      updateStatusUi();
      return;
    }
    const rep = run.report || {};
    const status = String(run.status || '');
    const active = status === 'queued_cloud' || status === 'running_cloud';
    state.hasActiveRun = active;
    card.hidden = false;
    $('#active-progress-title').textContent = run.goal.length > 70 ? run.goal.slice(0, 68).trimEnd() + '…' : run.goal;
    const badge = $('#active-progress-badge');
    const hs = humanStatus(status);
    badge.textContent = hs.label;
    badge.className = `badge ${hs.cls}`;

    const totalAgents = (run.selected_agents || []).length;
    const doneAgents = (rep.completed_keys || []).length || (rep.agent_outputs || []).length;
    $('#active-progress-summary').textContent = run.summary
      || (active ? `${doneAgents} of ${totalAgents || '?'} specialists reported.` : `Status: ${hs.label}`);

    const steps = [
      ['Plan', true],
      ['Delegate', totalAgents > 0],
      ['Execute', doneAgents > 0 || status === 'running_cloud'],
      ['Verify', doneAgents > 0 && ['completed', 'completed_with_issues'].includes(status)],
      ['Report', ['completed', 'completed_with_issues', 'failed', 'cancelled'].includes(status)],
    ];
    $('#active-progress-steps').innerHTML = steps.map(([name, reached], i) => {
      const nextReached = i < steps.length - 1 ? steps[i + 1][1] : false;
      const cls = reached ? ((active && !nextReached) ? 'active' : 'done') : '';
      return `<span class="step-chip ${cls}">${esc(name)}</span>`;
    }).join('');
    updateStatusUi();
  }

  async function refreshApprovalBadge() {
    const el = $('#nav-approval-badge');
    if (!el) return;
    if (state.role !== 'owner') { el.hidden = true; return; }
    try {
      const [apr, jdg] = await Promise.all([
        api('/api/approvals'),
        api('/api/judgments?q='),
      ]);
      const pApr = (apr.approvals || []).filter((a) => a.status === 'pending').length;
      const pJdg = (jdg.judgments || []).filter((j) => !j.is_sample && j.lifecycle_status === 'verified').length;
      const total = pApr + pJdg;
      el.textContent = String(total);
      el.hidden = total === 0;
    } catch (_) {
      el.hidden = true;
    }
  }

  async function loadHome() {
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    const listEl = $('#recent-conversations');
    if (state.role !== 'owner' && !(state.role === 'preview' && state.previewEnabled)) {
      if (listEl) listEl.innerHTML = `<p class="meta">${esc(t('signInConvHint'))}</p>`;
      renderProgressFromRun(null);
      updateStatusUi();
      return;
    }
    try {
      const ov = await api('/api/overview');
      if (ov.summary && ov.summary.control_mode && ov.summary.control_mode.mode) {
        state.controlMode = ov.summary.control_mode.mode;
      }
      let cloudRuns = [];
      if (state.role === 'owner') {
        try {
          const cr = await api('/api/cloud/runs?limit=8');
          cloudRuns = cr.runs || [];
        } catch (_) {}
      }
      const activeRun = cloudRuns.find((r) => r.status === 'queued_cloud' || r.status === 'running_cloud');
      renderProgressFromRun(activeRun || cloudRuns[0] || null);

      const combined = [
        ...cloudRuns.map((r) => ({ ...r, kind: 'cloud' })),
        ...(ov.recent_runs || []).filter((r) => r.source !== 'github_actions_cloud').map((r) => ({ ...r, kind: 'local' })),
      ].sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || ''))).slice(0, 8);

      if (listEl) {
        listEl.innerHTML = combined.length
          ? combined.map((r) => `
            <button type="button" class="item item-btn open-conv" data-kind="${esc(r.kind)}" data-id="${esc(r.id)}">
              <div class="item-head">
                <span class="item-title">${esc(r.goal.length > 76 ? r.goal.slice(0, 74).trimEnd() + '…' : r.goal)}</span>
                ${statusBadge(r.status)}
              </div>
              <div class="meta">${esc(r.summary || 'Tap to view completion report')} · ${esc(String(r.created_at || '').slice(0, 10))}</div>
            </button>
          `).join('')
          : `<p class="meta">${esc(t('noConvYet'))}</p>`;
        $$('.open-conv', listEl).forEach((b) => b.addEventListener('click', () => {
          const item = combined.find((x) => x.id === b.dataset.id);
          if (!item) return;
          showRunDetails(item);
        }));
      }
      refreshApprovalBadge();
      if (activeRun && state.view === 'home') {
        pollTimer = setTimeout(() => { if (state.view === 'home') loadHome().catch(() => {}); }, 8000);
      }
    } catch (e) {
      if (listEl) listEl.innerHTML = `<p class="meta">${esc(friendlyError(e))}</p>`;
    }
    updateStatusUi();
  }

  function showRunDetails(run) {
    const rep = run.report || {};
    const outs = rep.agent_outputs || [];
    const agents = run.selected_agents || [];
    $('#detail-title').textContent = 'Completion Report';
    $('#detail-body').innerHTML = `
      <div class="item-head" style="margin-bottom:0.5rem;">
        ${statusBadge(run.status)}
        <span class="meta">${esc(run.kind === 'cloud' ? 'Cloud AI Worker' : 'Local Tool Check')}</span>
      </div>
      <p class="body-text"><strong>Request:</strong> ${esc(run.goal)}</p>
      <p class="body-text"><strong>Result:</strong> ${esc(run.summary || 'Waiting for worker output.')}</p>
      ${agents.length ? `<p class="meta" style="margin-top:0.5rem;"><strong>Specialists assigned (${agents.length}):</strong> ${esc(agents.join(', '))}</p>` : ''}
      ${outs.length ? `<div class="list" style="margin-top:0.6rem;">${outs.map((o) => `
        <div class="item">
          <div class="item-head"><span class="item-title">${esc(o.agent_name || o.agent_id)}</span>${statusBadge(o.inference_type || (o.ok ? 'ok' : 'error'))}</div>
          <p class="meta" style="white-space:pre-wrap;">${esc((o.response || o.error || '').slice(0, 600))}</p>
        </div>`).join('')}</div>` : ''}
    `;
    $('#detail-dialog').showModal();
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

  async function submitInstruction(rawText) {
    let text = rawText.trim();
    if (text.length < 3) {
      toast('Please type at least a short request for your Chief Agent.');
      return;
    }
    if (state.role !== 'owner') {
      $('#chat-input').value = text;
      toast('Sign in once in Settings to send this request to your team.');
      await switchView('settings');
      return;
    }
    if (state.attachment && state.attachment.kind === 'text' && state.attachment.excerpt) {
      text = `${text}\n\n[Attached file excerpt: ${state.attachment.name}]\n${state.attachment.excerpt}`.slice(0, 2000);
    } else if (state.attachment && state.attachment.kind === 'pdf') {
      text = `${text}\n\n[Note: User selected local PDF "${state.attachment.name}" (${formatBytes(state.attachment.size)}). Server PDF upload is not enabled in this version — ask the owner to share an official court PDF URL or paste key excerpts.]`.slice(0, 2000);
    }

    const engine = ($('#chat-mode-select') && $('#chat-mode-select').value) || 'cloud';
    const sendBtn = $('#btn-send');
    if (sendBtn) sendBtn.disabled = true;
    appendChatBubble('user', 'You', rawText.trim(), state.attachment ? `Attachment: ${state.attachment.name}` : '');
    $('#chat-input').value = '';
    clearAttachment();

    try {
      if (engine === 'local') {
        const out = await api('/api/chief/ask', { method: 'POST', body: JSON.stringify({ instruction: text }) });
        const lines = (out.tasks || []).map((tk) => `• ${humanStatus(tk.status).label}: ${tk.title}`).join('\n');
        appendChatBubble(
          'chief',
          'Chief Agent (Local Tool Check)',
          `${out.status === 'completed' ? 'Completed.' : 'Finished with items needing review.'}\n${lines || 'No specialist tasks executed.'}`,
          'No live AI model was called — deterministic tool checks only.'
        );
      } else {
        const out = await api('/api/chief/cloud/dispatch', {
          method: 'POST',
          body: JSON.stringify({ instruction: text, mode: 'queued' }),
        });
        const disp = await triggerGithubDispatch(out.dispatch_target);
        const note = disp.dispatched
          ? 'Sent to the cloud worker now. Progress will appear above automatically.'
          : 'Saved in your task queue. Note: Instant cloud launch requires a GitHub dispatch token in Settings → Advanced Settings (otherwise it runs when the scheduled worker checks in).';
        appendChatBubble(
          'chief',
          'Chief Agent',
          `Got it — I planned this request and selected ${(out.selected_agents || []).length} specialist(s). ${note}`,
          `Assigned: ${(out.selected_agents || []).join(', ')}`
        );
      }
      await loadHome();
    } catch (err) {
      appendChatBubble('chief', 'Chief Agent', friendlyError(err));
      toast(friendlyError(err));
    } finally {
      if (sendBtn) sendBtn.disabled = false;
    }
  }

  function clearAttachment() {
    state.attachment = null;
    const prev = $('#attachment-preview');
    if (prev) { prev.hidden = true; prev.innerHTML = ''; }
    const input = $('#doc-file-input');
    if (input) input.value = '';
  }

  function renderAttachmentChip() {
    const prev = $('#attachment-preview');
    if (!prev || !state.attachment) return;
    const a = state.attachment;
    const note = a.kind === 'pdf'
      ? 'Local PDF selected. Direct server upload is not enabled yet — paste key text or use Official Court Sources in Advanced Settings to verify a PDF URL.'
      : `Text excerpt ready (${a.excerpt.length} chars will be attached to your message).`;
    prev.hidden = false;
    prev.innerHTML = `<div class="attach-chip"><span>${a.kind === 'pdf' ? '📄' : '📝'} ${esc(a.name)} (${esc(formatBytes(a.size))})</span><button type="button" id="btn-remove-attach" aria-label="Remove attachment">✕</button></div><p class="hint" style="margin:0 0 0.4rem;">${esc(note)}</p>`;
    $('#btn-remove-attach').addEventListener('click', clearAttachment);
  }

  function setupVoiceInput() {
    const btn = $('#btn-voice');
    if (!btn) return;
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      btn.addEventListener('click', () => {
        toast('Voice input is not supported in this browser. Use your iPhone keyboard microphone button instead.');
      });
      return;
    }
    btn.addEventListener('click', () => {
      if (state.recording && state.recognition) {
        state.recognition.stop();
        return;
      }
      try {
        const rec = new SpeechRec();
        rec.lang = state.lang === 'pa' ? 'pa-IN' : (state.lang === 'hi' ? 'hi-IN' : 'en-IN');
        rec.interimResults = false;
        rec.maxAlternatives = 1;
        state.recognition = rec;
        state.recording = true;
        btn.classList.add('recording');
        btn.setAttribute('aria-pressed', 'true');
        toast('Listening… speak your request.');
        rec.onresult = (ev) => {
          const spoken = ev.results && ev.results[0] && ev.results[0][0] ? ev.results[0][0].transcript : '';
          if (spoken) {
            const box = $('#chat-input');
            box.value = (box.value ? `${box.value} ` : '') + spoken;
            box.focus();
          }
        };
        rec.onerror = (ev) => {
          if (ev.error === 'not-allowed') toast('Microphone permission denied. Allow microphone access or type your message.');
          else toast(`Voice input stopped (${ev.error}).`);
        };
        rec.onend = () => {
          state.recording = false;
          btn.classList.remove('recording');
          btn.setAttribute('aria-pressed', 'false');
        };
        rec.start();
      } catch (_) {
        state.recording = false;
        btn.classList.remove('recording');
        btn.setAttribute('aria-pressed', 'false');
        toast('Could not start voice input. You can use the iPhone keyboard microphone instead.');
      }
    });
  }

  async function loadAgents() {
    const tabsEl = $('#dept-tabs');
    const listEl = $('#agents-list');
    if (state.role !== 'owner' && !(state.role === 'preview' && state.previewEnabled)) {
      if (tabsEl) tabsEl.innerHTML = '';
      if (listEl) listEl.innerHTML = `<div class="card"><p class="meta">${esc(t('signInConvHint'))}</p></div>`;
      return;
    }
    let data;
    try {
      data = await api('/api/agents');
    } catch (e) {
      if (tabsEl) tabsEl.innerHTML = '';
      if (listEl) listEl.innerHTML = `<div class="card"><p class="meta">${esc(friendlyError(e))}</p></div>`;
      return;
    }
    const depts = ['All', ...data.departments];
    tabsEl.innerHTML = depts.map((d) => `<button type="button" role="tab" aria-selected="${state.dept === d}" data-dept="${esc(d)}">${esc(d)}</button>`).join('');
    $$('[role="tab"]', tabsEl).forEach((btn) => btn.addEventListener('click', () => {
      state.dept = btn.dataset.dept;
      btn.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      loadAgents().catch((e) => toast(friendlyError(e)));
    }));
    const list = data.agents.filter((a) => state.dept === 'All' || a.department === state.dept);
    listEl.innerHTML = list.map((a) => `
      <div class="item">
        <div class="item-head">
          <span class="item-title">${esc(a.name)}</span>
          ${statusBadge(a.runtime.enabled ? a.runtime.last_status : 'disabled')}
        </div>
        <p class="body-text" style="color:var(--text-muted);">${esc(a.role)}</p>
        <div class="btn-row">
          <button type="button" class="btn sm inspect-agent" data-id="${esc(a.id)}">Details</button>
          ${state.role === 'owner' ? `<button type="button" class="btn sm toggle-agent" data-id="${esc(a.id)}" data-enabled="${!a.runtime.enabled}">${a.runtime.enabled ? 'Pause' : 'Enable'}</button>` : ''}
        </div>
      </div>
    `).join('');
    $$('.inspect-agent').forEach((b) => b.addEventListener('click', () => {
      const a = data.agents.find((x) => x.id === b.dataset.id);
      if (!a) return;
      $('#detail-title').textContent = a.name;
      $('#detail-body').innerHTML = `
        <p class="meta">${esc(a.department)} · Runs completed: ${a.runtime.runs_completed}</p>
        <p class="body-text">${esc(a.role)}</p>
        ${a.allowed_tools ? `<p class="meta" style="margin-top:0.6rem;"><strong>Tools:</strong> ${esc(a.allowed_tools.join(', '))}</p>` : ''}
        ${a.verification_requirements ? `<p class="meta" style="margin-top:0.35rem;"><strong>Checks:</strong> ${esc(a.verification_requirements.join(', '))}</p>` : ''}
      `;
      $('#detail-dialog').showModal();
    }));
    $$('.toggle-agent').forEach((b) => b.addEventListener('click', async () => {
      try {
        await api(`/api/agents/${b.dataset.id}/toggle`, { method: 'POST', body: JSON.stringify({ enabled: b.dataset.enabled === 'true' }) });
        toast('Agent updated.');
        loadAgents();
      } catch (e) { toast(friendlyError(e)); }
    }));
  }

  async function loadTasks() {
    const el = $('#tasks-missions-list');
    if (!el) return;
    if (state.role !== 'owner') {
      el.innerHTML = '<div class="card"><p class="meta">Sign in once in Settings to view and manage tasks.</p></div>';
      return;
    }
    try {
      const [cloud, td, ov] = await Promise.all([
        api('/api/cloud/runs?limit=15'),
        api('/api/tasks'),
        api('/api/overview'),
      ]);
      if (ov.summary && ov.summary.control_mode && ov.summary.control_mode.mode) {
        state.controlMode = ov.summary.control_mode.mode;
      }
      const runs = cloud.runs || [];
      const tasks = td.tasks || [];
      const cloudHtml = runs.map((r) => {
        const rep = r.report || {};
        const outs = rep.agent_outputs || [];
        const active = r.status === 'queued_cloud' || r.status === 'running_cloud';
        const resumable = ['paused', 'cancelled', 'failed', 'completed_with_issues', 'blocked_quota'].includes(r.status);
        return `
          <div class="item">
            <div class="item-head">
              <span class="item-title">${esc(r.goal)}</span>
              ${statusBadge(r.status)}
            </div>
            <p class="meta">${esc(r.summary || 'Waiting for worker')} · ${(rep.completed_keys || outs).length}/${(r.selected_agents || []).length || '?'} specialists</p>
            <div class="btn-row">
              <button class="btn sm view-cloud-run" data-id="${esc(r.id)}" type="button">View Report</button>
              ${active ? `<button class="btn sm danger cloud-cancel" data-id="${esc(r.id)}" type="button">Stop</button>` : ''}
              ${resumable ? `<button class="btn sm navy cloud-resume" data-id="${esc(r.id)}" type="button">${esc(t('resumeMission'))}</button>` : ''}
            </div>
          </div>`;
      }).join('');
      const taskHtml = tasks.slice(0, 15).map((tk) => `
        <div class="item">
          <div class="item-head"><span class="item-title">${esc(tk.title)}</span>${statusBadge(tk.status)}</div>
          <p class="meta">${esc(tk.assigned_agent)}${tk.error_message ? ' · ' + esc(tk.error_message) : ''}</p>
        </div>`).join('');
      el.innerHTML = (cloudHtml + taskHtml) || '<div class="card"><p class="meta">No tasks yet. Start a conversation on Home.</p></div>';

      $$('.view-cloud-run', el).forEach((b) => b.addEventListener('click', () => {
        const r = runs.find((x) => x.id === b.dataset.id);
        if (r) showRunDetails({ ...r, kind: 'cloud' });
      }));
      $$('.cloud-cancel', el).forEach((b) => b.addEventListener('click', async () => {
        try { await api(`/api/cloud/runs/${b.dataset.id}/cancel`, { method: 'POST' }); toast('Stop requested.'); loadTasks(); } catch (e) { toast(friendlyError(e)); }
      }));
      $$('.cloud-resume', el).forEach((b) => b.addEventListener('click', async () => {
        try {
          const res = await api(`/api/cloud/runs/${b.dataset.id}/resume`, { method: 'POST' });
          const disp = await triggerGithubDispatch(res.dispatch_target);
          toast(disp.dispatched ? 'Task resumed and sent to cloud worker.' : 'Task re-queued from checkpoint.');
          loadTasks();
        } catch (e) { toast(friendlyError(e)); }
      }));
      updateStatusUi();
    } catch (e) {
      el.innerHTML = `<div class="card"><p class="meta">${esc(friendlyError(e))}</p></div>`;
    }
  }

  async function loadApprovals() {
    const el = $('#approvals-list');
    const jEl = $('#pending-judgments-list');
    if (state.role !== 'owner') {
      if (el) el.innerHTML = '<div class="card"><p class="meta">Sign in once in Settings to review approvals.</p></div>';
      if (jEl) jEl.innerHTML = '<p class="meta">Sign in required.</p>';
      return;
    }
    try {
      const [data, jdg] = await Promise.all([api('/api/approvals'), api('/api/judgments?q=')]);
      const items = data.approvals || [];
      el.innerHTML = items.length
        ? items.map((a) => `
          <div class="item">
            <div class="item-head"><span class="item-title">${esc(a.title)}</span>${statusBadge(a.status)}</div>
            <p class="body-text">${esc(a.rationale)}</p>
            <p class="meta">Requested by ${esc(a.requested_by)}</p>
            ${a.status === 'pending'
              ? `<div class="btn-row"><button class="btn primary decide-apr" data-id="${esc(a.id)}" data-d="approved" type="button">Approve</button><button class="btn danger decide-apr" data-id="${esc(a.id)}" data-d="rejected" type="button">Decline</button></div>`
              : `<p class="meta">Decided by ${esc(a.decided_by)}</p>`}
          </div>`).join('')
        : '<div class="card"><p class="meta">Nothing waiting for your approval right now.</p></div>';
      $$('.decide-apr', el).forEach((b) => b.addEventListener('click', async () => {
        try {
          await api(`/api/approvals/${b.dataset.id}/decide`, { method: 'POST', body: JSON.stringify({ decision: b.dataset.d }) });
          toast(b.dataset.d === 'approved' ? 'Approved.' : 'Declined.');
          loadApprovals();
          refreshApprovalBadge();
        } catch (e) { toast(friendlyError(e)); }
      }));

      const ready = (jdg.judgments || []).filter((j) => !j.is_sample && j.lifecycle_status === 'verified');
      jEl.innerHTML = ready.length
        ? ready.map((j) => `
          <div class="item">
            <div class="item-head"><span class="item-title">${esc(j.case_title)}</span>${statusBadge(j.lifecycle_status)}</div>
            <p class="meta">${esc(j.court_name)} · ${esc(j.citation || 'No citation')} · ${esc(j.decision_date || '')}</p>
            <p class="body-text">${esc((j.summary || '').slice(0, 220))}</p>
            <div class="btn-row"><button class="btn primary sm jdg-approve" data-id="${esc(j.id)}" type="button">Approve for Publication</button></div>
          </div>`).join('')
        : '<p class="meta">No verified court judgments waiting for publication.</p>';
      $$('.jdg-approve', jEl).forEach((b) => b.addEventListener('click', async () => {
        try {
          await api(`/api/judgments/${b.dataset.id}/transition`, { method: 'POST', body: JSON.stringify({ new_status: 'approved_for_publication' }) });
          toast('Judgment approved for publication.');
          loadApprovals();
          refreshApprovalBadge();
        } catch (e) { toast(friendlyError(e)); }
      }));
      refreshApprovalBadge();
    } catch (e) {
      el.innerHTML = `<div class="card"><p class="meta">${esc(friendlyError(e))}</p></div>`;
    }
  }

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
        } catch (e) { toast(friendlyError(e)); }
      }));
    } catch (e) {
      listEl.innerHTML = `<p class="meta">${esc(friendlyError(e))}</p>`;
    }
  }

  // Advanced Settings loaders (lazy — only hit when owner clicks inside Advanced Settings)
  async function loadModels() {
    try {
      const data = await api('/api/models');
      const u = data.usage || {};
      const act = (data.cloud_budget && data.cloud_budget.actions) || {};
      const disc = data.discovered_models;
      $('#budget-summary').innerHTML = `
        <div class="item">
          <div class="item-head"><span class="item-title">₹0 Free-Tier Guard</span>${statusBadge(u.free_tier_only ? 'ok' : 'warn')}</div>
          <div class="meta">Gemini today: ${u.calls ?? 0}/${u.daily_request_cap ?? '—'} requests · ${u.total_tokens ?? 0}/${u.daily_token_cap ?? '—'} tokens · Spend: ₹${u.estimated_cost_inr ?? 0}</div>
          <div class="meta">GitHub Actions month: ${act.estimated_billed_minutes ?? 0}/${act.safe_monthly_minute_cap ?? '—'} safe mins</div>
          ${disc ? `<div class="meta">Discovered free models: <code>${esc((disc.free_eligible || []).join(', '))}</code></div>` : ''}
        </div>`;
      $('#models-list').innerHTML = (data.providers || []).map((p) => `
        <div class="item">
          <div class="item-head"><span class="item-title">${esc(p.name)}</span>${statusBadge(p.status)}</div>
          <div class="meta">model: <code>${esc(p.model)}</code> · tier: ${esc(p.tier)}</div>
        </div>`).join('');
    } catch (e) { toast(friendlyError(e)); }
  }

  async function loadLogs() {
    try {
      const ed = await api('/api/events');
      $('#chain-badge').textContent = ed.chain.ok ? `Chain OK (${ed.chain.checked})` : 'Chain Alert';
      $('#chain-badge').className = `badge ${ed.chain.ok ? 'ok' : 'err'}`;
      $('#events-list').innerHTML = (ed.events || []).slice(0, 30).map((ev) => `
        <div class="item">
          <div class="item-head"><span class="item-title">${esc(ev.event_type)}</span><span class="meta">${esc(ev.created_at.slice(11, 19))}Z</span></div>
          <div class="meta">${esc(ev.agent_id)} · ${esc(ev.summary)}</div>
        </div>`).join('');
    } catch (e) { toast(friendlyError(e)); }
  }

  async function loadIntegrations() {
    try {
      const [intData, per] = await Promise.all([
        api('/api/integrations'),
        api('/api/system/persistence-status').catch(() => null),
      ]);
      $('#persistence-status').textContent = per
        ? `Database persistence: ${per.firestore_enabled ? 'Firestore connected' : 'Local SQLite only'}${per.database_id ? ' (' + per.database_id + ')' : ''}`
        : 'Database persistence status unavailable.';
      $('#integrations-list').innerHTML = (intData.integrations || []).map((i) => `
        <div class="item">
          <div class="item-head"><span class="item-title">${esc(i.name)}</span>${statusBadge(i.status)}</div>
          <div class="meta">${esc(i.permissions || '')} · checked ${esc(String(i.checked_at || '').slice(0, 19))}Z</div>
        </div>`).join('');
    } catch (e) { toast(friendlyError(e)); }
  }

  async function loadCourts(q = '') {
    try {
      const [srcData, jdgData] = await Promise.all([
        api('/api/judgments/sources'),
        api(`/api/judgments?q=${encodeURIComponent(q)}`),
      ]);
      $('#sources-list').innerHTML = (srcData.sources || []).map((s) => `
        <div class="item">
          <div class="item-head"><span class="item-title">${esc(s.name)}</span><button type="button" class="btn sm probe-src" data-code="${esc(s.code)}">Test</button></div>
          <div class="meta">${esc(s.portal_url)}</div>
        </div>`).join('');
      $$('.probe-src').forEach((b) => b.addEventListener('click', async () => {
        try {
          const res = await api(`/api/judgments/sources/${b.dataset.code}/probe`, { method: 'POST' });
          toast(`${res.code}: reachable=${res.reachable} TLS=${res.tls_verified}`);
        } catch (e) { toast(friendlyError(e)); }
      }));
      $('#judgments-list').innerHTML = (jdgData.judgments || []).length
        ? jdgData.judgments.map((j) => `
          <div class="item">
            <div class="item-head"><span class="item-title">${esc(j.case_title)}</span><span>${j.is_sample ? '<span class="badge sample">SAMPLE</span> ' : ''}${statusBadge(j.lifecycle_status)}</span></div>
            <div class="meta">${esc(j.court_name)} · ${esc(j.citation || 'No citation')} · ${esc(j.decision_date || '')}</div>
          </div>`).join('')
        : '<p class="meta">No judgments matched.</p>';
    } catch (e) { toast(friendlyError(e)); }
  }

  async function loadRepo(path = state.repoPath) {
    state.repoPath = path;
    $('#repo-path-display').value = path || '/';
    try {
      const [tree, diffData] = await Promise.all([
        api(`/api/repo/tree?path=${encodeURIComponent(path)}`),
        api('/api/repo/diff'),
      ]);
      if (tree.ok) {
        $('#repo-tree').innerHTML = (tree.entries || []).slice(0, 50).map((e) => `
          <button type="button" class="item item-btn repo-entry" data-type="${e.type}" data-path="${esc(e.path)}">
            <span class="item-title">${e.type === 'dir' ? '📁' : '📄'} ${esc(e.name)}</span>
          </button>`).join('');
        $$('.repo-entry').forEach((b) => b.addEventListener('click', async () => {
          if (b.dataset.type === 'dir') { $('#repo-file-view').hidden = true; loadRepo(b.dataset.path); }
          else {
            try {
              const f = await api(`/api/repo/file?path=${encodeURIComponent(b.dataset.path)}`);
              const view = $('#repo-file-view');
              view.textContent = f.content || f.error || '';
              view.hidden = false;
            } catch (e) { toast(friendlyError(e)); }
          }
        }));
      }
      const prs = (diffData.github && diffData.github.prs) || [];
      $('#repo-prs').innerHTML = prs.length
        ? prs.map((p) => `<div class="item"><div class="item-head"><span class="item-title">PR #${p.number} ${esc(p.title)}</span>${statusBadge(p.state)}</div></div>`).join('')
        : '<p class="meta">No pull requests available.</p>';
      const diffText = diffData.diff && diffData.diff.diff;
      const dv = $('#repo-diff-view');
      dv.textContent = diffText || '(Working tree clean)';
      dv.hidden = false;
    } catch (e) { toast(friendlyError(e)); }
  }

  async function loadSchedules() {
    try {
      const data = await api('/api/schedules');
      $('#schedules-list').innerHTML = (data.schedules || []).map((s) => `
        <div class="item">
          <div class="item-head"><span class="item-title">${esc(s.name)}</span>${statusBadge(s.last_status)}</div>
          <p class="meta">${esc(s.description)}</p>
          <div class="btn-row"><button type="button" class="btn sm primary run-sched" data-id="${esc(s.id)}">Run Now</button></div>
        </div>`).join('');
      $$('.run-sched').forEach((b) => b.addEventListener('click', async () => {
        try {
          const out = await api(`/api/schedules/${b.dataset.id}/run`, { method: 'POST' });
          toast(out.summary);
          loadSchedules();
        } catch (e) { toast(friendlyError(e)); }
      }));
    } catch (e) { toast(friendlyError(e)); }
  }

  async function loadMemory(q = '') {
    try {
      const [mem, reg] = await Promise.all([api(`/api/memory?q=${encodeURIComponent(q)}`), api('/api/register')]);
      $('#memory-list').innerHTML = (mem.entries || []).length
        ? mem.entries.map((m) => `<div class="item"><div class="item-head"><span class="item-title">${esc(m.namespace)} / ${esc(m.mem_key)}</span><span class="badge">v${m.version}</span></div><p class="meta">${esc(m.content)}</p></div>`).join('')
        : '<p class="meta">No memory entries matched.</p>';
      $('#register-list').innerHTML = (reg.items || []).map((r) => `<div class="item"><div class="item-head"><span class="item-title">${esc(r.title)}</span>${statusBadge(r.status)}</div><p class="meta">${esc(r.evidence || '')}</p></div>`).join('');
    } catch (e) { toast(friendlyError(e)); }
  }

  async function switchView(viewName) {
    state.view = viewName;
    if (viewName !== 'home' && pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    $$('.view').forEach((el) => el.classList.toggle('active', el.id === `view-${viewName}`));
    $$('.nav-btn').forEach((b) => {
      if (b.dataset.view === viewName) b.setAttribute('aria-current', 'page');
      else b.removeAttribute('aria-current');
    });
    const titles = { home: 'LexAgent AI', agents: 'Agents | LexAgent AI', tasks: 'Tasks | LexAgent AI', approvals: 'Approvals | LexAgent AI', settings: 'Settings | LexAgent AI' };
    document.title = titles[viewName] || 'LexAgent AI';
    try {
      if (viewName === 'home') await loadHome();
      else if (viewName === 'agents') await loadAgents();
      else if (viewName === 'tasks') await loadTasks();
      else if (viewName === 'approvals') await loadApprovals();
      else if (viewName === 'settings') await loadDevices();
    } catch (e) {
      toast(friendlyError(e));
    }
  }

  // Light-dismiss fallback for <dialog closedby="any"> on older Safari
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

  // Primary 5-tab nav
  $$('.nav-btn').forEach((b) => b.addEventListener('click', () => switchView(b.dataset.view)));
  $('#auth-pill').addEventListener('click', () => switchView('settings'));

  // Home composer + Quick actions + Emergency stop
  $('#chat-form').addEventListener('submit', (e) => {
    e.preventDefault();
    submitInstruction($('#chat-input').value);
  });
  $$('.quick-btn').forEach((b) => b.addEventListener('click', () => submitInstruction(b.dataset.prompt)));
  $('#btn-refresh-home').addEventListener('click', () => loadHome());

  $('#btn-attach').addEventListener('click', () => $('#doc-file-input').click());
  $('#doc-file-input').addEventListener('change', (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) {
      toast('Please choose a file smaller than 10 MB.');
      e.target.value = '';
      return;
    }
    const isPdf = file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf');
    if (isPdf) {
      state.attachment = { name: file.name, size: file.size, kind: 'pdf', excerpt: '' };
      renderAttachmentChip();
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const content = String(reader.result || '').slice(0, 1400);
      state.attachment = { name: file.name, size: file.size, kind: 'text', excerpt: content };
      renderAttachmentChip();
    };
    reader.onerror = () => toast('Could not read that file.');
    reader.readAsText(file);
  });

  setupVoiceInput();

  const stopDlg = $('#confirm-stop-dialog');
  $('#btn-stop').addEventListener('click', () => stopDlg.showModal());
  $('#btn-stop-tasks').addEventListener('click', () => stopDlg.showModal());
  stopDlg.addEventListener('close', async () => {
    const val = stopDlg.returnValue;
    stopDlg.returnValue = '';
    if (val === 'stop') {
      try {
        await api('/api/control', { method: 'POST', body: JSON.stringify({ mode: 'emergency_stop', reason: 'Emergency stop via iPhone' }) });
        state.controlMode = 'emergency_stop';
        state.hasActiveRun = false;
        toast('Emergency Stop is now active. All agents halted.');
        updateStatusUi();
        if (state.view === 'home') loadHome();
        else if (state.view === 'tasks') loadTasks();
      } catch (e) { toast(friendlyError(e)); }
    }
  });

  $('#btn-pause').addEventListener('click', async () => {
    try {
      await api('/api/control', { method: 'POST', body: JSON.stringify({ mode: 'paused', reason: 'Paused via iPhone' }) });
      state.controlMode = 'paused';
      toast('All agents paused.');
      updateStatusUi();
    } catch (e) { toast(friendlyError(e)); }
  });
  $('#btn-resume').addEventListener('click', async () => {
    try {
      await api('/api/control', { method: 'POST', body: JSON.stringify({ mode: 'running', reason: 'Resumed via iPhone' }) });
      state.controlMode = 'running';
      toast('Agents resumed.');
      updateStatusUi();
    } catch (e) { toast(friendlyError(e)); }
  });
  $('#btn-refresh-tasks').addEventListener('click', () => loadTasks());
  $('#btn-refresh-approvals').addEventListener('click', () => loadApprovals());

  // Settings: Language, Theme, 180-day Auth
  $$('.lang-btn').forEach((b) => b.addEventListener('click', () => {
    state.lang = b.dataset.lang;
    localStorage.setItem('lex_lang', state.lang);
    applyI18n();
  }));
  $$('.theme-btn').forEach((b) => b.addEventListener('click', () => setTheme(b.dataset.theme)));

  $('#btn-save-token').addEventListener('click', async () => {
    const val = $('#token-input').value.trim();
    const remember = Boolean($('#remember-device-check') && $('#remember-device-check').checked);
    if (!val) return toast('Enter your owner token once to sign in.');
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
      updateStatusUi();
      toast(remember ? 'Signed in — this device is remembered for up to 180 days.' : 'Signed in for this browser session.');
      await switchView('home');
    } catch (e) {
      $('#token-input').value = '';
      toast(friendlyError(e));
    }
  });
  $('#btn-clear-token').addEventListener('click', async () => {
    try {
      await api('/api/auth/logout', { method: 'POST' });
      state.role = state.previewEnabled ? 'preview' : 'anonymous';
      state.csrfToken = '';
      state.session = null;
      $('#token-input').value = '';
      updateStatusUi();
      toast('Logged out of this device.');
    } catch (e) { toast(friendlyError(e)); }
  });
  $('#btn-rotate-session').addEventListener('click', async () => {
    try {
      const res = await api('/api/auth/rotate', { method: 'POST' });
      state.csrfToken = res.csrf_token || readCookie('lex_csrf') || '';
      state.session = res.session || null;
      updateStatusUi();
      await loadDevices();
      toast('Session cookie rotated.');
    } catch (e) { toast(friendlyError(e)); }
  });
  $('#btn-logout-all').addEventListener('click', async () => {
    try {
      const res = await api('/api/auth/logout-all', { method: 'POST' });
      state.role = state.previewEnabled ? 'preview' : 'anonymous';
      state.csrfToken = '';
      state.session = null;
      updateStatusUi();
      toast(`Logged out ${res.revoked_count || 0} device(s).`);
    } catch (e) { toast(friendlyError(e)); }
  });
  $('#btn-refresh-devices').addEventListener('click', () => loadDevices());

  // Advanced Settings handlers
  $('#btn-load-models').addEventListener('click', () => loadModels());
  $('#btn-cloud-discover').addEventListener('click', async () => {
    try {
      const out = await api('/api/chief/cloud/dispatch', { method: 'POST', body: JSON.stringify({ mode: 'discover_models', instruction: 'Discover available free-tier Gemini models.' }) });
      const disp = await triggerGithubDispatch(out.dispatch_target);
      toast(disp.dispatched ? 'Model discovery dispatched.' : 'Model discovery queued.');
    } catch (e) { toast(friendlyError(e)); }
  });
  $('#btn-cloud-test-21').addEventListener('click', async () => {
    try {
      const out = await api('/api/chief/cloud/dispatch', { method: 'POST', body: JSON.stringify({ mode: 'test_all_21', instruction: 'Verify all 21 agents using free-tier Gemini.' }) });
      const disp = await triggerGithubDispatch(out.dispatch_target);
      toast(disp.dispatched ? '21-agent test dispatched.' : '21-agent test queued.');
    } catch (e) { toast(friendlyError(e)); }
  });
  $('#btn-load-logs').addEventListener('click', () => loadLogs());
  $('#btn-load-int').addEventListener('click', () => loadIntegrations());
  $('#btn-check-int').addEventListener('click', async () => {
    try { await api('/api/integrations/check', { method: 'POST' }); loadIntegrations(); toast('Probes completed.'); } catch (e) { toast(friendlyError(e)); }
  });
  $('#btn-save-gh-pat').addEventListener('click', () => {
    const val = $('#gh-dispatch-input').value.trim();
    if (!val) return toast('Enter a fine-grained GitHub token first.');
    state.ghDispatchToken = val;
    sessionStorage.setItem('lex_gh_dispatch_token', val);
    $('#gh-dispatch-input').value = '';
    updateStatusUi();
    toast('Saved for this browser tab session only.');
  });
  $('#btn-clear-gh-pat').addEventListener('click', () => {
    state.ghDispatchToken = '';
    sessionStorage.removeItem('lex_gh_dispatch_token');
    $('#gh-dispatch-input').value = '';
    updateStatusUi();
    toast('Dispatch token cleared.');
  });
  $('#btn-load-courts').addEventListener('click', () => loadCourts());
  $('#fetch-pdf-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const url = $('#pdf-url-input').value.trim();
    if (!url) return;
    try {
      const res = await api('/api/judgments/fetch', { method: 'POST', body: JSON.stringify({ pdf_url: url, court_code: 'SCI' }) });
      $('#fetch-pdf-result').innerHTML = `<div class="banner">${res.duplicate ? 'Duplicate prevented.' : (res.ok ? 'Downloaded and verified.' : 'Failed')} ${esc(res.error || res.content_hash || '')}</div>`;
      loadCourts();
    } catch (err) { toast(friendlyError(err)); }
  });
  $('#jdg-search-form').addEventListener('submit', (e) => {
    e.preventDefault();
    loadCourts($('#jdg-search-input').value.trim());
  });
  $('#btn-load-repo').addEventListener('click', () => loadRepo());
  $('#btn-repo-up').addEventListener('click', () => {
    const parts = state.repoPath.split('/').filter(Boolean);
    parts.pop();
    loadRepo(parts.join('/'));
  });
  $('#btn-sec-scan').addEventListener('click', async () => {
    try {
      const res = await api('/api/repo/security-scan', { method: 'POST' });
      $('#sec-scan-result').innerHTML = `<div class="banner">Scanned ${res.files_scanned} files — ${res.findings_count} findings.</div>`;
    } catch (e) { toast(friendlyError(e)); }
  });
  $('#btn-load-schedules').addEventListener('click', () => loadSchedules());
  $('#mem-search-form').addEventListener('submit', (e) => {
    e.preventDefault();
    loadMemory($('#mem-search-input').value.trim());
  });

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }

  applyI18n();
  refreshSession().then(() => loadHome()).catch(() => {});
})();
