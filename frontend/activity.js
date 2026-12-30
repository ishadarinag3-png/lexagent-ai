/**
 * LexAgent AI V2 — Grounded Mission Progress & "Ask About Activity" Explainer
 * Zero fabricated percentages or fake activity narratives.
 */

export function normalizeAgentStatus(agent, tasks = [], messages = [], online = true) {
  if (!online) return 'disconnected';
  if (agent.runtime && agent.runtime.enabled === false) return 'idle';

  const myTasks = tasks.filter((t) => t.assigned_agent === agent.id);
  const running = myTasks.some((t) => t.status === 'running');
  if (running) return 'working';

  const failed = myTasks.some((t) => t.status === 'failed' || t.status === 'blocked');
  if (failed) return 'failed';

  const recentMsg = messages.some(
    (m) =>
      (m.from_agent === agent.id || m.to_agent === agent.id) &&
      m.created_at &&
      Date.now() - Date.parse(m.created_at) >= 0 && Date.now() - Date.parse(m.created_at) < 120_000
  );
  if (recentMsg) return 'communicating';

  const waiting = myTasks.some((t) =>
    ['pending', 'queued', 'paused', 'awaiting_approval'].includes(t.status)
  );
  if (waiting) return 'waiting';

  if (myTasks.some(t => t._cloudResult && t.status === 'completed')) return 'completed';
  const lastStatus = String(agent.runtime?.last_status || '').toLowerCase();
  if (['running', 'running_cloud'].includes(lastStatus)) return 'working';
  if (['failed', 'error', 'blocked'].includes(lastStatus)) return 'failed';
  if (['paused', 'pending', 'queued', 'queued_cloud', 'awaiting_approval'].includes(lastStatus)) {
    return 'waiting';
  }
  if (['completed', 'ok', 'verified'].includes(lastStatus)) return 'completed';
  if (myTasks.some((t) => t.status === 'completed')) return 'completed';

  return 'idle';
}

export function computeMissionProgress(run, allTasks = [], approvals = []) {
  if (!run) {
    return {
      hasMission: false,
      objective: '',
      total: 0,
      completed: 0,
      running: 0,
      pending: 0,
      failed: 0,
      blocked: 0,
      approvalsPending: approvals.filter((a) => a.status === 'pending').length,
      percent: null,
      missionStatus: 'none',
      blockers: [],
      nextAction: 'Send an instruction to the Chief Agent to start a mission.',
    };
  }
  const tasks = allTasks.filter((t) => t.parent_id === run.id);
  const counts = {
    total: tasks.length,
    completed: 0,
    running: 0,
    pending: 0,
    failed: 0,
    blocked: 0,
  };
  const blockers = [];
  for (const t of tasks) {
    if (t.status === 'completed') counts.completed += 1;
    else if (t.status === 'running') counts.running += 1;
    else if (t.status === 'failed') {
      counts.failed += 1;
      blockers.push(`${t.assigned_agent}: ${t.error_message || 'Task failed'}`);
    } else if (t.status === 'blocked') {
      counts.blocked += 1;
      blockers.push(`${t.assigned_agent}: ${t.error_message || 'Blocked by dependency or guard'}`);
    } else {
      counts.pending += 1;
    }
  }
  const approvalsPending = approvals.filter((a) => a.status === 'pending').length;
  // Never invent a percentage when no recorded tasks exist for the run.
  let selected = run.selected_agents;
  if (!Array.isArray(selected)) { try { selected = JSON.parse(run.selected_agents_json || '[]'); } catch { selected = []; } }
  if (run.source === 'github_actions_cloud' && Array.isArray(selected) &&
      Array.isArray(run.report?.agent_outputs) && ['running_cloud', 'queued_cloud', 'running', 'paused'].includes(run.status)) {
    const missing = [...new Set(selected)].filter(id => !tasks.some(t => t.assigned_agent === id));
    counts.total += missing.length;
    counts.pending += missing.length;
  }
  const coverage = counts.total > tasks.length || !Array.isArray(selected) || selected.length === 0 || selected.every(id => tasks.some(t => t.assigned_agent === id));
  const percent = counts.total > 0 && coverage ? Math.round((counts.completed / counts.total) * 100) : null;

  let nextAction = 'Monitor recorded tasks until completion.';
  if (approvalsPending > 0) {
    nextAction = `Review ${approvalsPending} pending approval item(s) in Approvals.`;
  } else if (counts.failed > 0 || counts.blocked > 0) {
    nextAction = 'Inspect the failed or blocked task in Live → Mission Workflow.';
  } else if (['failed', 'cancelled', 'needs_review'].includes(run.status)) {
    nextAction = 'Mission stopped. Review the recorded results and status before retrying.';
  } else if (run.status === 'queued_cloud') {
    nextAction = 'Run is queued waiting for a cloud worker claim.';
  } else if (run.status === 'paused') {
    nextAction = 'Mission is paused. Tap Resume when ready.';
  } else if (run.status === 'completed' && counts.failed === 0 && counts.blocked === 0) {
    nextAction = 'Mission complete. Review outputs or start a new instruction.';
  }

  return {
    hasMission: true,
    id: run.id,
    objective: run.goal || '',
    source: run.source || 'api',
    createdAt: run.created_at || '',
    missionStatus: run.status || 'unknown',
    ...counts,
    approvalsPending,
    percent,
    blockers,
    nextAction,
  };
}

export function answerActivityQuestion(question, ctx) {
  const q = String(question || '').toLowerCase();
  const lang = ctx.lang || 'en';
  const isPa = lang === 'pa';
  const isHi = lang === 'hi';
  const {
    role,
    agents = [],
    runs = [],
    tasks = [],
    approvals = [],
    judgments = [],
    events = [],
    controlMode = 'running',
  } = ctx;

  const working = agents.filter((a) => a._status === 'working');
  const failed = tasks.filter((t) => t.status === 'failed' || t.status === 'blocked');
  const pendingTasks = tasks.filter((t) => ['pending', 'queued', 'paused'].includes(t.status));
  const pendingApprovals = approvals.filter((a) => a.status === 'pending');
  const today = new Date().toISOString().slice(0, 10);
  const completedToday = tasks.filter(
    (t) => t.status === 'completed' && String(t.completed_at || t.updated_at || '').startsWith(today)
  );
  const verifiedRealJudgments = judgments.filter(
    (j) =>
      !j.is_sample &&
      ['verified', 'approved_for_publication', 'published'].includes(j.lifecycle_status)
  );
  const sampleCount = judgments.filter((j) => j.is_sample).length;

  if (role !== 'owner' && (q.includes('delay') || q.includes('today') || q.includes('incomplete') || q.includes('approve'))) {
    if (isPa) {
      return 'ਤੁਸੀਂ ਰੀਡ-ਓਨਲੀ ਪ੍ਰੀਵਿਊ ਮੋਡ ਵਿੱਚ ਹੋ। ਨਿੱਜੀ ਟਾਸਕ, ਲੌਗ ਅਤੇ ਮਨਜ਼ੂਰੀਆਂ ਦੀ ਅਸਲ ਸਥਿਤੀ ਜਾਣਨ ਲਈ ਸੈਟਿੰਗਜ਼ ਵਿੱਚ ਮਾਲਕ ਵਜੋਂ ਸਾਈਨ-ਇਨ ਕਰੋ।';
    }
    if (isHi) {
      return 'आप रीड-ओनली प्रीव्यू मोड में हैं। निजी कार्य, लॉग और स्वीकृतियों की वास्तविक स्थिति देखने के लिए सेटिंग्स में स्वामी के रूप में साइन-इन करें।';
    }
    return 'You are in read-only preview mode. Sign in as Owner in Settings to inspect private tasks, delays, and pending approvals.';
  }

  if (q.includes('quota') || q.includes('budget') || q.includes('cost') || q.includes('free') || q.includes('token') || q.includes('ਕੋਟਾ') || q.includes('ਬਜਟ') || q.includes('कोटा') || q.includes('बजट')) {
    const u = ctx.models?.usage || {};
    const act = ctx.models?.cloud_budget?.actions || {};
    const reqRem = typeof u.requests_remaining === 'number' ? u.requests_remaining : (typeof u.daily_request_cap === 'number' ? Math.max(0, u.daily_request_cap - (u.calls || 0)) : null);
    const tokRem = typeof u.daily_token_cap === 'number' ? Math.max(0, u.daily_token_cap - (u.total_tokens || 0)) : null;
    const spend = typeof u.estimated_cost_inr === 'number' ? u.estimated_cost_inr : 0;
    const actMins = typeof act.estimated_billed_minutes === 'number' ? `${act.estimated_billed_minutes}/${act.safe_monthly_minute_cap ?? '—'} mins` : 'unavailable';
    if (reqRem === null && tokRem === null) {
      return isPa
        ? 'ਕੋਟਾ ਜਾਣਕਾਰੀ ਅਜੇ ਲੋਡ ਨਹੀਂ ਹੋਈ (ਮਾਲਕ ਵਜੋਂ ਸਾਈਨ-ਇਨ ਕਰੋ ਜਾਂ ਮਾਡਲ ਸਥਿਤੀ ਵੇਖੋ)।'
        : isHi
          ? 'कोटा जानकारी अभी लोड नहीं हुई है (स्वामी के रूप में साइन-इन करें या मॉडल स्थिति देखें)।'
          : 'Free-quota details are not loaded yet. Sign in as Owner and check Settings/Models.';
    }
    return isPa
      ? `ਬਾਕੀ ਮੁਫ਼ਤ ਕੋਟਾ: ${reqRem ?? '—'} ਬੇਨਤੀਆਂ · ${tokRem ?? '—'} ਟੋਕਨ · ਖਰਚ: ₹${spend} · Actions ਮਹੀਨਾ: ${actMins}।`
      : isHi
        ? `शेष मुफ़्त कोटा: ${reqRem ?? '—'} अनुरोध · ${tokRem ?? '—'} टोकन · खर्च: ₹${spend} · Actions माह: ${actMins}।`
        : `Free quota remaining today: ${reqRem ?? '—'} requests · ${tokRem ?? '—'} tokens · estimated spend ₹${spend} · GitHub Actions month: ${actMins}.`;
  }

  if (q.includes('file') || q.includes('diff') || q.includes('changed') || q.includes('ਫਾਈਲ') || q.includes('फ़ाइल')) {
    const diffText = String(ctx.repoDiff?.diff?.diff || '');
    const changed = diffText
      ? diffText.split('\n').filter((l) => l.startsWith('diff --git ') || l.startsWith('+++ b/')).slice(0, 8).map((l) => l.replace('+++ b/', '')).join(', ')
      : '';
    if (ctx.repoDiff?.ok === false || !ctx.repoDiff) {
      return isPa
        ? 'ਰਿਪੋਜ਼ਿਟਰੀ ਬਦਲਾਅ ਉਪਲਬਧ ਨਹੀਂ ਹਨ (Criminal Law V5 ਚੈੱਕਆਊਟ/ਪਹੁੰਚ ਦੀ ਜਾਂਚ ਕਰੋ)।'
        : isHi
          ? 'रिपॉज़िटरी बदलाव उपलब्ध नहीं हैं (Criminal Law V5 चेकआउट/पहुंच की जांच करें)।'
          : 'No target repository diff is loaded right now (Criminal Law V5 checkout/GitHub access may be unavailable).';
    }
    return changed
      ? (isPa ? `ਬਦਲੀਆਂ ਫਾਈਲਾਂ: ${changed}` : isHi ? `बदली गई फ़ाइलें: ${changed}` : `Files changed in target repository: ${changed}`)
      : (isPa ? 'ਟਾਰਗੇਟ ਰਿਪੋਜ਼ਿਟਰੀ ਵਿੱਚ ਕੋਈ ਅਣ-ਕਮਿਟ ਬਦਲਾਅ ਨਹੀਂ ਹੈ।' : isHi ? 'टारगेट रिपॉज़िटरी में कोई अनकमिट बदलाव नहीं है।' : 'Target repository working tree is clean (no uncommitted file changes).');
  }

  if (q.includes('judgment') || q.includes('verif') || q.includes('ਫੈਸਲੇ') || q.includes('निर्णय')) {
    if (isPa) {
      return `ਅਸਲ ਤਸਦੀਕ ਹੋਏ ਫੈਸਲੇ (non-sample): ${verifiedRealJudgments.length}। ਵੱਖਰੇ ਤੌਰ 'ਤੇ ਸੁਰੱਖਿਅਤ ਰੱਖੇ ਗਏ SAMPLE ਅਧਿਐਨ ਰਿਕਾਰਡ: ${sampleCount}।`;
    }
    if (isHi) {
      return `वास्तव में सत्यापित निर्णय (non-sample): ${verifiedRealJudgments.length}। अलग सुरक्षित रखे गए SAMPLE अध्ययन रिकॉर्ड: ${sampleCount}।`;
    }
    return `Authenticated verified judgments (non-sample): ${verifiedRealJudgments.length}. Preserved fictional SAMPLE study records kept separate: ${sampleCount}.`;
  }

  if (q.includes('approv') || q.includes('ਮਨਜ਼ੂਰ') || q.includes('स्वीकृत')) {
    if (pendingApprovals.length === 0) {
      return isPa
        ? 'ਇਸ ਵੇਲੇ ਕੋਈ ਮਾਲਕ ਮਨਜ਼ੂਰੀ ਬਕਾਇਆ ਨਹੀਂ ਹੈ।'
        : isHi
          ? 'इस समय कोई स्वामी स्वीकृति लंबित नहीं है।'
          : 'There are currently 0 Owner approvals waiting.';
    }
    const names = pendingApprovals.slice(0, 3).map((a) => a.title).join('; ');
    return isPa
      ? `${pendingApprovals.length} ਮਨਜ਼ੂਰੀਆਂ ਬਕਾਇਆ ਹਨ: ${names}। ਮਨਜ਼ੂਰੀਆਂ ਟੈਬ ਖੋਲ੍ਹੋ।`
      : isHi
        ? `${pendingApprovals.length} स्वीकृतियाँ लंबित हैं: ${names}। स्वीकृतियाँ टैब खोलें।`
        : `${pendingApprovals.length} approval item(s) waiting: ${names}. Open the Approvals tab to review them.`;
  }

  if (q.includes('delay') || q.includes('time') || q.includes('slow') || q.includes('ਦੇਰੀ') || q.includes('ਸਮਾਂ') || q.includes('देरी') || q.includes('समय')) {
    if (controlMode !== 'running') {
      return isPa
        ? `ਸਿਸਟਮ ਇਸ ਵੇਲੇ '${controlMode}' ਮੋਡ ਵਿੱਚ ਹੈ — ਇਸ ਲਈ ਨਵੇਂ ਕੰਮ ਰੁਕੇ ਹੋਏ ਹਨ।`
        : isHi
          ? `सिस्टम वर्तमान में '${controlMode}' मोड में है — इसलिए नए कार्य रुके हुए हैं।`
          : `The system control mode is currently "${controlMode}", so execution is paused or stopped.`;
    }
    if (failed.length > 0) {
      const f = failed[0];
      return isPa
        ? `${failed.length} ਕੰਮ ਰੁਕੇ/ਅਸਫਲ ਹਨ। ਸਭ ਤੋਂ ਪਹਿਲਾਂ: ${f.assigned_agent} — ${f.error_message || 'ਲੌਗ ਵੇਖੋ'}।`
        : isHi
          ? `${failed.length} कार्य अवरुद्ध/विफल हैं। पहला: ${f.assigned_agent} — ${f.error_message || 'लॉग देखें'}।`
          : `${failed.length} task(s) are failed or blocked. First blocker: ${f.assigned_agent} (${f.error_message || 'see Live Timeline for details'}).`;
    }
    if (runs.some((r) => r.status === 'queued_cloud')) {
      return isPa
        ? 'ਇੱਕ ਕਲਾਊਡ ਮਿਸ਼ਨ ਕਤਾਰ (queued_cloud) ਵਿੱਚ GitHub Actions ਵਰਕਰ ਦੀ ਉਡੀਕ ਕਰ ਰਿਹਾ ਹੈ।'
        : isHi
          ? 'एक क्लाउड मिशन कतार (queued_cloud) में GitHub Actions वर्कर की प्रतीक्षा कर रहा है।'
          : 'A cloud mission is currently queued waiting for a GitHub Actions worker to claim it (runs automatically on schedule or via optional instant dispatch).';
    }
    return isPa
      ? 'ਇਸ ਵੇਲੇ ਕੋਈ ਰੁਕਿਆ ਜਾਂ ਦੇਰੀ ਵਾਲਾ ਕੰਮ ਰਿਕਾਰਡ ਨਹੀਂ ਹੈ।'
      : isHi
        ? 'वर्तमान में कोई रुका या विलंबित कार्य दर्ज नहीं है।'
        : 'No failed or blocked tasks are currently recorded.';
  }

  if (q.includes('today') || q.includes('completed') || q.includes('ਅੱਜ') || q.includes('ਪੂਰਾ') || q.includes('आज') || q.includes('पूर्ण')) {
    return isPa
      ? `ਅੱਜ (${today}) ਪੂਰੇ ਹੋਏ ਰਿਕਾਰਡ ਕੰਮ: ${completedToday.length}। ਕੁੱਲ ਆਡਿਟ ਘਟਨਾਵਾਂ: ${events.length}।`
      : isHi
        ? `आज (${today}) पूर्ण हुए दर्ज कार्य: ${completedToday.length}। कुल ऑडिट घटनाएँ: ${events.length}।`
        : `Completed tasks recorded today (${today}): ${completedToday.length}. Total audit events loaded: ${events.length}.`;
  }

  if (q.includes('incomplete') || q.includes('remain') || q.includes('ਅਧੂਰਾ') || q.includes('अधूरा')) {
    return isPa
      ? `ਬਾਕੀ/ਉਡੀਕ ਵਾਲੇ ਕੰਮ: ${pendingTasks.length} · ਅਸਫਲ/ਰੁਕੇ: ${failed.length} · ਬਕਾਇਆ ਮਨਜ਼ੂਰੀਆਂ: ${pendingApprovals.length}।`
      : isHi
        ? `शेष/प्रतीक्षारत कार्य: ${pendingTasks.length} · विफल/अवरुद्ध: ${failed.length} · लंबित स्वीकृतियाँ: ${pendingApprovals.length}।`
        : `Remaining pending/queued tasks: ${pendingTasks.length} · failed/blocked: ${failed.length} · pending approvals: ${pendingApprovals.length}.`;
  }

  // Default: "What are my agents doing now?"
  if (working.length > 0) {
    const names = working.map((a) => a.name).join(', ');
    return isPa
      ? `ਇਸ ਵੇਲੇ ${working.length} ਏਜੰਟ ਸਰਗਰਮ ਹਨ: ${names}। ਸਿਸਟਮ ਮੋਡ: ${controlMode}।`
      : isHi
        ? `अभी ${working.length} एजेंट कार्यरत हैं: ${names}। सिस्टम मोड: ${controlMode}।`
        : `${working.length} agent(s) are currently working: ${names}. System mode: ${controlMode}. Latest mission count: ${runs.length}.`;
  }
  return isPa
    ? `ਸਿਸਟਮ ਮੋਡ '${controlMode}' ਹੈ। ਸਾਰੇ 21 ਏਜੰਟ ਹੁਣ ਵਿਹਲੇ ਜਾਂ ਤਿਆਰ ਹਨ। ਰਿਕਾਰਡ ਕੀਤੇ ਮਿਸ਼ਨ: ${runs.length}, ਬਕਾਇਆ ਮਨਜ਼ੂਰੀਆਂ: ${pendingApprovals.length}।`
    : isHi
      ? `सिस्टम मोड '${controlMode}' है। सभी 21 एजेंट अभी निष्क्रिय या तैयार हैं। दर्ज मिशन: ${runs.length}, लंबित स्वीकृतियाँ: ${pendingApprovals.length}।`
      : `System mode is "${controlMode}". All ${agents.length || 21} agents are currently idle or standing by. Recorded missions: ${runs.length} · pending approvals: ${pendingApprovals.length}.`;
}

// Durable cloud jobs record agent results outside the local task table.
// Rebuild the view on every poll. Never infer messages or active execution.
export function withCloudResults(runs, tasks) {
  const local = tasks.filter(t => !t._cloudResult);
  const results = [];
  for (const run of runs) {
    if (run.source !== 'github_actions_cloud' || !Array.isArray(run.selected_agents)) continue;
    const outputs = run.report?.agent_outputs;
    if (!Array.isArray(outputs)) continue;
    const seen = new Set(local.filter(t => t.parent_id === run.id).map(t => t.assigned_agent));
    for (const o of outputs) {
      if (typeof o?.ok !== 'boolean' || typeof o.agent_id !== 'string' ||
          !run.selected_agents.includes(o.agent_id) || seen.has(o.agent_id)) continue;
      seen.add(o.agent_id);
      const blocked = String(o.inference_type || '').startsWith('blocked_');
      results.push({ _cloudResult: true, parent_id: run.id, assigned_agent: o.agent_id,
        id: run.id + '/' + o.agent_id, title: run.goal,
        status: blocked ? 'blocked' : o.ok ? 'completed' : 'failed',
        error_message: blocked ? o.inference_type : '', duration_ms: o.latency_ms });
    }
  }
  return [...results, ...local];
}
