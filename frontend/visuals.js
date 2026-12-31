/**
 * LexAgent AI V2 — Interactive Visual Collaboration Engine
 * Pure theme-aware SVG renderers (zero external libraries, crisp at Retina DPR).
 *
 * Modes:
 * - A: Interactive Agent Network (Chief + 20 specialists + genuine edges)
 * - B: Animated Virtual AI Office (Roman Chambers floorplan + workstations)
 * - C: Mission Workflow DAG + Legal Research Pipeline + Website Engineering Pipeline
 */

import { esc } from './api.js';

export const STATUS_META = {
  completed: { labelKey: 'statusCompleted', fallback: 'Completed', color: 'var(--st-completed)', glyph: '✓' },
  working: { labelKey: 'statusWorking', fallback: 'Working', color: 'var(--st-working)', glyph: '●' },
  communicating: { labelKey: 'statusCommunicating', fallback: 'Communicating', color: 'var(--st-comm)', glyph: '⇄' },
  waiting: { labelKey: 'statusWaiting', fallback: 'Waiting', color: 'var(--st-waiting)', glyph: '◷' },
  failed: { labelKey: 'statusFailed', fallback: 'Failed / Blocked', color: 'var(--st-failed)', glyph: '!' },
  idle: { labelKey: 'statusIdle', fallback: 'Idle', color: 'var(--st-idle)', glyph: '○' },
  disconnected: { labelKey: 'statusDisconnected', fallback: 'Disconnected', color: 'var(--st-idle)', glyph: '×' },
};

const ROLE_ICONS = {
  'chief-supervisor': 'crown',
  'software-architect': 'layers',
  'frontend-dev': 'layout',
  'backend-dev': 'server',
  'database-engineer': 'db',
  'fullstack-integrator': 'link',
  'ui-ux-designer': 'pen',
  'qa-testing': 'check',
  'debugging-repair': 'wrench',
  'sci-research': 'scale',
  'phhc-research': 'scale',
  'judgment-verifier': 'shieldcheck',
  'statutory-research': 'book',
  'rag-engineer': 'search',
  'legal-content': 'scroll',
  'cybersecurity': 'shield',
  'devops-deployment': 'git',
  'website-monitor': 'pulse',
  'performance-optimizer': 'gauge',
  'resource-cost-manager': 'coin',
  'independent-auditor': 'eye',
};

function iconPath(name) {
  switch (name) {
    case 'crown': return '<path d="M-6 4h12l1-7-4 3-3-4-3 4-4-3 1 7z"/>';
    case 'scale': return '<path d="M0-6v11M-5 5h10M-6-3h12M-5-3l-2.5 5h5zm10 0l-2.5 5h5z"/>';
    case 'shield': return '<path d="M0-6l5 2v4c0 3-2 5-5 6-3-1-5-3-5-6v-4l5-2z"/>';
    case 'shieldcheck': return '<path d="M0-6l5 2v4c0 3-2 5-5 6-3-1-5-3-5-6v-4l5-2zM-2 0l1.5 1.5L3-2"/>';
    case 'eye': return '<path d="M-7 0s2.8-4.5 7-4.5S7 0 7 0s-2.8 4.5-7 4.5S-7 0-7 0z"/><circle cx="0" cy="0" r="1.8"/>';
    case 'db': return '<ellipse cx="0" cy="-3.5" rx="5" ry="2"/><path d="M-5-3.5v7c0 1.1 2.2 2 5 2s5-.9 5-2v-7M-5 0c0 1.1 2.2 2 5 2s5-.9 5-2"/>';
    case 'search': return '<circle cx="-1" cy="-1" r="4"/><path d="M2 2l3.5 3.5"/>';
    case 'book': return '<path d="M-5-5h7a2 2 0 0 1 2 2v8H-5V-5zm0 0a2 2 0 0 0-2 2v8h2"/>';
    case 'scroll': return '<rect x="-4.5" y="-5.5" width="9" height="11" rx="1.5"/><path d="M-2.5-2h5M-2.5 0.5h5M-2.5 3h3"/>';
    case 'coin': return '<circle cx="0" cy="0" r="5"/><path d="M-2-2h4M-2 0h4M-1 0l3 3"/>';
    case 'check': return '<path d="M-5 0l3 3 7-7"/>';
    case 'wrench': return '<path d="M-4 4l6-6m0 0a2.5 2.5 0 1 0 3.5 3.5"/>';
    case 'git': return '<circle cx="-3" cy="-4" r="1.6"/><circle cx="-3" cy="4" r="1.6"/><circle cx="4" cy="0" r="1.6"/><path d="M-3-2.4v4.8M2.4 0H-1a2 2 0 0 1-2-2"/>';
    case 'server': return '<rect x="-5" y="-5" width="10" height="4" rx="1"/><rect x="-5" y="1" width="10" height="4" rx="1"/>';
    case 'layout': return '<rect x="-5" y="-5" width="10" height="10" rx="1.5"/><path d="M-5-1.5h10M-1.5-1.5v6.5"/>';
    case 'layers': return '<path d="M0-5l6 3-6 3-6-3 6-3zM-6 1l6 3 6-3M-6 4l6 3 6-3"/>';
    case 'link': return '<path d="M-2 2l4-4M-4 0a3 3 0 0 1 0 4m8-8a3 3 0 0 1 0 4"/>';
    case 'pen': return '<path d="M-4 4l2-.5 6-6-1.5-1.5-6 6-.5 2z"/>';
    case 'pulse': return '<path d="M-6 0h3l1.5-4 2.5 8 1.5-4H6"/>';
    case 'gauge': return '<path d="M-5 3a5.5 5.5 0 0 1 10 0"/><path d="M0 3l3-4"/>';
    default: return '<circle cx="0" cy="0" r="3"/>';
  }
}

function shortName(agent) {
  const map = {
    'chief-supervisor': 'Chief',
    'software-architect': 'Architect',
    'frontend-dev': 'Frontend',
    'backend-dev': 'Backend',
    'database-engineer': 'Database',
    'fullstack-integrator': 'Integrator',
    'ui-ux-designer': 'UI / UX',
    'qa-testing': 'QA Tests',
    'debugging-repair': 'Repair',
    'sci-research': 'Supreme Ct',
    'phhc-research': 'P&H HC',
    'judgment-verifier': 'Verifier',
    'statutory-research': 'Statutes',
    'rag-engineer': 'RAG Index',
    'legal-content': 'Legal Copy',
    'cybersecurity': 'Security',
    'devops-deployment': 'DevOps',
    'website-monitor': 'Monitor',
    'performance-optimizer': 'Perf',
    'resource-cost-manager': '₹0 Budget',
    'independent-auditor': 'Auditor',
  };
  return map[agent.id] || agent.name.split(' ')[0];
}

// Compute balanced non-overlapping layout for Agent Network (viewBox 1120 x 700)
function networkCoords(agents) {
  const coords = new Map();
  coords.set('chief-supervisor', { x: 560, y: 84 });

  const depts = {
    'Software Engineering': { x0: 120, x1: 284, y0: 242, y1: 500, cols: 2 },
    'Legal Research': { x0: 480, x1: 640, y0: 256, y1: 484, cols: 2 },
    'Infrastructure and Security': { x0: 836, x1: 1000, y0: 248, y1: 492, cols: 2 },
    'Independent Oversight': { x0: 560, x1: 560, y0: 632, y1: 632, cols: 1 },
  };

  for (const [deptName, cfg] of Object.entries(depts)) {
    const members = agents.filter((a) => a.department === deptName);
    if (deptName === 'Independent Oversight' && members[0]) {
      coords.set(members[0].id, { x: 560, y: 632 });
      continue;
    }
    const rows = Math.ceil(members.length / cfg.cols);
    members.forEach((m, idx) => {
      const col = idx % cfg.cols;
      const row = Math.floor(idx / cfg.cols);
      const x =
        cfg.cols === 1
          ? (cfg.x0 + cfg.x1) / 2
          : cfg.x0 + (col / (cfg.cols - 1)) * (cfg.x1 - cfg.x0);
      const y =
        rows === 1
          ? (cfg.y0 + cfg.y1) / 2
          : cfg.y0 + (row / (rows - 1)) * (cfg.y1 - cfg.y0);
      coords.set(m.id, { x, y });
    });
  }
  return coords;
}

export function renderAgentNetwork(agents, messages = [], selectedId = '', t = (k) => k, { liveMotion = false } = {}) {
  if (!agents.length) {
    return '<div class="empty-state">Agent registry unavailable. Refresh or check connection.</div>';
  }
  const coords = networkCoords(agents);
  const chiefPos = coords.get('chief-supervisor') || { x: 560, y: 88 };

  const recentMessages = messages.filter(m => { const age = Date.now() - Date.parse(m.created_at); return Number.isFinite(age) && age >= 0 && age < 120000; });
  const activePairs = new Set();
  for (const m of recentMessages.slice(0, 20)) {
    if (m.from_agent && m.to_agent) activePairs.add(`${m.from_agent}->${m.to_agent}`);
  }

  // Build structural links from Chief + real active communication links
  const lines = [];
  const packets = [];
  for (const a of agents) {
    if (a.id === 'chief-supervisor') continue;
    const p = coords.get(a.id);
    if (!p) continue;
    const st = a._status || 'idle';
    const isActive =
      st === 'working' ||
      st === 'communicating' ||
      activePairs.has(`chief-supervisor->${a.id}`) ||
      activePairs.has(`${a.id}->chief-supervisor`);
    const stroke = isActive ? (STATUS_META[st]?.color || 'var(--st-working)') : 'var(--border)';
    const cls = isActive ? 'net-edge active' : 'net-edge';
    lines.push(
      `<line x1="${chiefPos.x}" y1="${chiefPos.y + 34}" x2="${p.x}" y2="${p.y - 25}" stroke="${stroke}" class="${cls}" />`
    );
  }

  // Real recorded message edges + genuine animated transfer packets (zero fake traffic when idle)
  let realPacketCount = 0;
  const reducedMotion = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  for (const m of recentMessages.slice(0, 12)) {
    const p1 = coords.get(m.from_agent);
    const p2 = coords.get(m.to_agent);
    if (!p1 || !p2) continue;
    const pathD = `M ${p1.x} ${p1.y} L ${p2.x} ${p2.y}`;
    lines.push(
      `<line x1="${p1.x}" y1="${p1.y}" x2="${p2.x}" y2="${p2.y}" stroke="var(--st-comm)" class="net-edge active msg" marker-end="url(#lex-arrow-comm)" />`
    );
    const dur = (2.2 + (realPacketCount % 3) * 0.45).toFixed(2);
    if (liveMotion && !reducedMotion) packets.push(
      `<circle r="4.5" fill="var(--st-comm)" class="transfer-packet"><animateMotion dur="${dur}s" repeatCount="1" path="${pathD}" /></circle>`
    );
    realPacketCount += 1;
  }

  // Generously padded department zones (zero node/label collisions)
  const headers = `
    <rect x="34" y="176" width="336" height="386" rx="18" class="net-zone"/>
    <rect x="394" y="176" width="332" height="386" rx="18" class="net-zone"/>
    <rect x="750" y="176" width="336" height="386" rx="18" class="net-zone"/>
    <rect x="434" y="576" width="252" height="114" rx="16" class="net-zone"/>
    <g class="net-zone-labels">
      <text x="202" y="200" text-anchor="middle">SOFTWARE ENGINEERING (8)</text>
      <text x="560" y="200" text-anchor="middle">LEGAL RESEARCH (6)</text>
      <text x="918" y="200" text-anchor="middle">INFRA &amp; SECURITY (5)</text>
      <text x="560" y="598" text-anchor="middle">INDEPENDENT OVERSIGHT (1)</text>
    </g>
  `;

  const nodes = agents
    .map((a) => {
      const p = coords.get(a.id);
      if (!p) return '';
      const st = a._status || 'idle';
      const meta = STATUS_META[st] || STATUS_META.idle;
      const isChief = a.id === 'chief-supervisor';
      const r = isChief ? 34 : 24;
      const sel = a.id === selectedId ? ' selected' : '';
      const label = shortName(a);
      const stText = t(meta.labelKey) || meta.fallback;
      return `
        <g class="net-node status-${esc(st)}${sel}" transform="translate(${p.x},${p.y})" data-agent-id="${esc(a.id)}" role="button" tabindex="0" aria-label="${esc(a.name)} — ${esc(stText)}">
          ${st === 'working' ? `<circle r="${r + 8}" class="node-pulse" fill="none" stroke="${meta.color}" stroke-width="2"/>` : ''}
          <circle r="${r}" class="node-disc" fill="var(--surface)" stroke="${meta.color}" stroke-width="${isChief ? 4 : 3}"/>
          <g fill="none" stroke="var(--text)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" transform="scale(${isChief ? 1.25 : 1})">
            ${iconPath(ROLE_ICONS[a.id])}
          </g>
          <text y="${r + 16}" text-anchor="middle" class="node-title">${esc(label)}</text>
          <text y="${r + 30}" text-anchor="middle" class="node-sub" fill="${meta.color}">${esc(meta.glyph)} ${esc(stText)}</text>
        </g>
      `;
    })
    .join('');

  const workingCount = agents.filter((a) => a._status === 'working').length;
  return `
    <div class="viz-meta-bar">
      <span>Nodes: <strong>${agents.length}</strong> (Chief + ${Math.max(0, agents.length - 1)} specialists)</span>
      <span>Active working: <strong>${workingCount}</strong> · Recorded messages: <strong>${realPacketCount}</strong></span>
    </div>
    <div class="viz-scroll">
      <svg viewBox="0 0 1120 706" class="viz-svg" role="img" aria-label="Interactive 21-agent communication network">
        <defs>
          <marker id="lex-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--st-working)"/>
          </marker>
          <marker id="lex-arrow-comm" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--st-comm)"/>
          </marker>
        </defs>
        ${headers}
        <g class="net-edges">${lines.join('')}</g>
        <g class="net-packets">${packets.join('')}</g>
        <g class="net-nodes">${nodes}</g>
      </svg>
    </div>
  `;
}

export function renderVirtualOffice(agents, messages = [], selectedId = '', t = (k) => k) {
  if (!agents.length) {
    return '<div class="empty-state">Agent registry unavailable.</div>';
  }
  const wings = [
    { dept: 'Executive Management', title: 'Executive Rotunda', cls: 'wing-exec' },
    { dept: 'Software Engineering', title: 'Engineering Studio', cls: 'wing-eng' },
    { dept: 'Legal Research', title: 'Legal Chambers & Archives', cls: 'wing-legal' },
    { dept: 'Infrastructure and Security', title: 'Security & Operations Vault', cls: 'wing-infra' },
    { dept: 'Independent Oversight', title: 'Independent Audit Alcove', cls: 'wing-audit' },
  ];

  const msgCounts = new Map();
  for (const m of messages.slice(0, 40)) {
    if (m.from_agent) msgCounts.set(m.from_agent, (msgCounts.get(m.from_agent) || 0) + 1);
    if (m.to_agent) msgCounts.set(m.to_agent, (msgCounts.get(m.to_agent) || 0) + 1);
  }

  return `
    <div class="office-floorplan">
      ${wings
        .map((w) => {
          const members = agents.filter((a) => a.department === w.dept);
          const wk = members.filter((a) => a._status === 'working').length;
          const wt = members.filter((a) => a._status === 'waiting').length;
          const fl = members.filter((a) => a._status === 'failed').length;
          return `
            <div class="office-wing ${w.cls}">
              <div class="office-wing-head">
                <span class="office-wing-title">${esc(w.title)}</span>
                <div class="office-wing-stats">
                  <span>${members.length} desk${members.length === 1 ? '' : 's'}</span>
                  ${wk ? `<strong style="color:var(--st-working);">${wk} working</strong>` : ''}
                  ${wt ? `<strong style="color:var(--st-waiting);">${wt} waiting</strong>` : ''}
                  ${fl ? `<strong style="color:var(--st-failed);">${fl} issue</strong>` : ''}
                </div>
              </div>
              <div class="office-desks">
                ${members
                  .map((a) => {
                    const st = a._status || 'idle';
                    const meta = STATUS_META[st] || STATUS_META.idle;
                    const sel = a.id === selectedId ? ' selected' : '';
                    const mc = msgCounts.get(a.id) || 0;
                    const activeChat = mc > 0 ? ' has-msg' : '';
                    const stText = t(meta.labelKey) || meta.fallback;
                    return `
                      <button type="button" class="desk-card status-${esc(st)}${sel}${activeChat}" data-agent-id="${esc(a.id)}" aria-label="${esc(a.name)} — ${esc(stText)}${mc ? `, ${mc} messages` : ''}">
                        ${mc > 0 ? `<span class="desk-msg-count" title="${mc} recorded message(s)">${mc}</span>` : ''}
                        <div class="desk-avatar" style="border-color:${meta.color};">
                          <svg viewBox="-10 -10 20 20" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                            ${iconPath(ROLE_ICONS[a.id])}
                          </svg>
                        </div>
                        <div class="desk-surface" aria-hidden="true">
                          <span class="desk-screen ${st === 'working' ? 'on' : ''}"></span>
                        </div>
                        <span class="desk-name">${esc(shortName(a))}</span>
                        <span class="desk-state" style="color:${meta.color};">${esc(meta.glyph)} ${esc(stText)}</span>
                      </button>
                    `;
                  })
                  .join('')}
              </div>
            </div>
          `;
        })
        .join('')}
    </div>
  `;
}

export function renderMissionWorkflow(mission, tasks = [], approvals = [], judgments = [], sources = [], repoInfo = null) {
  const missionTasks = mission ? tasks.filter((tk) => tk.parent_id === mission.id) : [];

  const taskNodesHtml = missionTasks.length
    ? `<div class="wf-grid">
        ${missionTasks
          .map((tk, i) => {
            const st =
              tk.status === 'completed'
                ? 'completed'
                : tk.status === 'running'
                  ? 'working'
                  : tk.status === 'failed' || tk.status === 'blocked'
                    ? 'failed'
                    : 'waiting';
            const meta = STATUS_META[st] || STATUS_META.idle;
            return `
              <button type="button" class="wf-step status-${esc(st)}" data-agent-id="${esc(tk.assigned_agent)}">
                <span class="wf-index">${String(i + 1).padStart(2, '0')}</span>
                <span class="wf-title">${esc(tk.title)}</span>
                <span class="meta-inline">${esc(tk.assigned_agent)} · <strong style="color:${meta.color};">${esc(meta.glyph)} ${esc(tk.status)}</strong></span>
              </button>
            `;
          })
          .join('')}
      </div>`
    : `<div class="empty-state">No active mission tasks recorded yet. Give the Chief Agent an instruction on Home to see the live mission DAG here.</div>`;

  // Honest Legal Research Intelligence Pipeline counts
  const realJudgments = judgments.filter((j) => !j.is_sample);
  const sampleJudgments = judgments.filter((j) => j.is_sample);
  const verifiedCount = realJudgments.filter((j) =>
    ['verified', 'approved_for_publication', 'published'].includes(j.lifecycle_status)
  ).length;
  const approvedCount = realJudgments.filter((j) =>
    ['approved_for_publication', 'published'].includes(j.lifecycle_status)
  ).length;
  const legalStages = [
    { name: 'Official Discovery', info: `${sources.length} portals` },
    { name: 'Download PDF', info: 'TLS + SSRF' },
    { name: 'Authenticate', info: '%PDF magic' },
    { name: 'SHA-256 Hash', info: 'Integrity' },
    { name: 'Citation Check', info: 'Verified only' },
    { name: 'Deduplicate', info: 'Hash unique' },
    { name: 'Quarantine / Accept', info: `${realJudgments.length} real · ${sampleJudgments.length} sample` },
    { name: 'Study Update Prep', info: 'Draft watermark' },
    { name: 'Independent Audit', info: `${verifiedCount} verified` },
    { name: 'Owner Approval', info: `${approvedCount} approved` },
  ];

  // Honest Website Engineering Pipeline
  const pendingRepoApprovals = approvals.filter((a) => a.status === 'pending').length;
  const engStages = [
    { name: 'Instruction', info: mission ? 'Recorded' : 'Waiting' },
    { name: 'Planning', info: 'Chief DAG' },
    { name: 'Repo Inspection', info: repoInfo ? 'Accessible' : 'Owner login' },
    { name: 'Isolated Branch', info: 'Never main' },
    { name: 'Code Changes', info: 'Worktree' },
    { name: 'Automated Tests', info: 'CI / pytest' },
    { name: 'Security Review', info: 'OWASP + secrets' },
    { name: 'Independent Audit', info: 'Agent #21' },
    { name: 'Pull Request', info: 'Draft PR' },
    { name: 'Owner Approval', info: `${pendingRepoApprovals} pending` },
    { name: 'Deployment', info: 'Approval gated' },
  ];

  const renderStrip = (stages) =>
    `<div class="pipeline-strip">
      ${stages
        .map(
          (s, idx) => `
          <div class="pipeline-step-wrap">
            <div class="pipeline-node">
              <span class="pipeline-num">${String(idx + 1).padStart(2, '0')}</span>
              <span class="pipeline-name">${esc(s.name)}</span>
              <span class="pipeline-meta">${esc(s.info)}</span>
            </div>
            ${idx < stages.length - 1 ? '<span class="pipeline-arrow" aria-hidden="true">→</span>' : ''}
          </div>`
        )
        .join('')}
    </div>`;

  const prsCount = repoInfo?.github?.prs?.length ?? 0;
  const repoSummaryHtml = `
    <div class="repo-summary-bar">
      <div><div class="kv-key">Target Repository</div><div class="kv-val tabular">crimimal-law-updation-v5-antigravity</div></div>
      <div><div class="kv-key">Branch Guard</div><div class="kv-val">Isolated branch only (never main)</div></div>
      <div><div class="kv-key">Open PRs Loaded</div><div class="kv-val tabular">${repoInfo ? prsCount : 'Owner sign-in required'}</div></div>
      <div><div class="kv-key">Deployment Status</div><div class="kv-val">Approval gated — never auto-deployed</div></div>
    </div>
  `;

  return `
    <div class="wf-section">
      <h3>Active Mission Process</h3>
      ${taskNodesHtml}
    </div>
    <div class="wf-section">
      <h3>Legal Research Intelligence Pipeline</h3>
      <p class="muted-line">Prioritizes Supreme Court of India, Punjab &amp; Haryana High Court, eCourts, and India Code. Sample educational records stay strictly separated.</p>
      ${renderStrip(legalStages)}
    </div>
    <div class="wf-section">
      <h3>Website Engineering Pipeline</h3>
      <p class="muted-line">Proposed changes are never marked deployed until tests, independent audit, and explicit Owner approval succeed.</p>
      ${repoSummaryHtml}
      ${renderStrip(engStages)}
    </div>
  `;
}

/**
 * Mobile-first Radial Constitutional Seal (420x420 SVG, zero horizontal panning).
 * Shows Chief at center with 20 specialists orbiting evenly; animates only genuine edges.
 */
export function renderAgentSeal(agents, messages = [], selectedId = '', t = (k) => k) {
  if (!agents.length) {
    return '<div class="empty-state">Agent registry unavailable. Refresh or check connection.</div>';
  }
  const chief = agents.find((a) => a.id === 'chief-supervisor') || agents[0];
  const specialists = agents.filter((a) => a.id !== chief.id);
  const innerGroup = specialists.filter(
    (a) => a.department === 'Legal Research' || a.department === 'Independent Oversight'
  );
  const outerGroup = specialists.filter(
    (a) => a.department !== 'Legal Research' && a.department !== 'Independent Oversight'
  );

  const recentMessages = messages.filter((m) => {
    const age = Date.now() - Date.parse(m.created_at);
    return Number.isFinite(age) && age >= 0 && age < 120000;
  });
  const activeIds = new Set();
  for (const m of recentMessages.slice(0, 20)) {
    if (m.from_agent) activeIds.add(m.from_agent);
    if (m.to_agent) activeIds.add(m.to_agent);
  }

  const cx = 230;
  const cy = 226;
  const rInner = 104;
  const rOuter = 184;
  const edges = [];
  const nodes = [];

  const placeRing = (group, radius, discR) => {
    group.forEach((a, i) => {
      const ang = (i / Math.max(1, group.length)) * Math.PI * 2 - Math.PI / 2;
      const x = cx + Math.cos(ang) * radius;
      const y = cy + Math.sin(ang) * radius;
      const st = a._status || 'idle';
      const meta = STATUS_META[st] || STATUS_META.idle;
      const active = st === 'working' || st === 'communicating' || activeIds.has(a.id);
      const sel = a.id === selectedId ? ' selected' : '';
      const stText = t(meta.labelKey) || meta.fallback;
      const ic = ROLE_ICONS[a.id] || 'dot';
      edges.push(
        `<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${active ? meta.color : 'var(--border)'}" stroke-width="${active ? 2 : 1}" stroke-opacity="${active ? 0.85 : 0.4}" class="${active ? 'seal-edge-active' : ''}" />`
      );
      nodes.push(
        `<g class="seal-node status-${esc(st)}${sel}" data-agent-id="${esc(a.id)}" role="button" tabindex="0" aria-label="${esc(a.name)} — ${esc(stText)}">
          ${st === 'working' ? `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${discR + 5}" fill="none" stroke="${meta.color}" stroke-width="1.8" class="seal-ring-pulse"/>` : ''}
          <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${discR}" class="seal-disc" fill="var(--surface)" stroke="${meta.color}" stroke-width="2.2"/>
          <g transform="translate(${x.toFixed(1)}, ${y.toFixed(1)}) scale(1.05)" fill="none" stroke="var(--text)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${iconPath(ic)}</g>
          <text x="${x.toFixed(1)}" y="${(y + discR + 12).toFixed(1)}" text-anchor="middle" class="seal-label">${esc(shortName(a))}</text>
          <circle cx="${(x + discR - 3).toFixed(1)}" cy="${(y - discR + 3).toFixed(1)}" r="7" fill="var(--surface)" stroke="${meta.color}" stroke-width="1.5"/>
          <text x="${(x + discR - 3).toFixed(1)}" y="${(y - discR + 6.8).toFixed(1)}" text-anchor="middle" class="seal-glyph" fill="${meta.color}" aria-hidden="true">${esc(meta.glyph)}</text>
        </g>`
      );
    });
  };

  placeRing(outerGroup, rOuter, 17);
  placeRing(innerGroup, rInner, 18);

  const cSt = chief._status || 'idle';
  const cMeta = STATUS_META[cSt] || STATUS_META.idle;
  const cSel = chief.id === selectedId ? ' selected' : '';
  const cText = t(cMeta.labelKey) || cMeta.fallback;
  const workingCount = agents.filter((a) => a._status === 'working').length;

  return `
    <div class="viz-meta-bar">
      <span>Chamber Seal: <strong>${agents.length}</strong> agents (${innerGroup.length} legal/audit · ${outerGroup.length} eng/infra)</span>
      <span>Working: <strong>${workingCount}</strong> · Active msgs: <strong>${recentMessages.length}</strong></span>
    </div>
    <div class="seal-wrap">
      <svg viewBox="0 0 460 458" class="seal-svg" role="img" aria-label="Two-ring radial 21-agent constitutional seal">
        <circle cx="${cx}" cy="${cy}" r="${rOuter}" fill="none" stroke="var(--border)" stroke-dasharray="4 4"/>
        <circle cx="${cx}" cy="${cy}" r="${rInner}" fill="none" stroke="var(--gold)" stroke-opacity="0.55" stroke-dasharray="3 3"/>
        <circle cx="${cx}" cy="${cy}" r="54" fill="none" stroke="var(--gold)" stroke-opacity="0.28"/>
        ${edges.join('')}
        ${nodes.join('')}
        <g class="seal-node status-${esc(cSt)}${cSel}" data-agent-id="${esc(chief.id)}" role="button" tabindex="0" aria-label="${esc(chief.name)} — ${esc(cText)}">
          ${cSt === 'working' ? `<circle cx="${cx}" cy="${cy}" r="39" fill="none" stroke="${cMeta.color}" stroke-width="2" class="seal-ring-pulse"/>` : ''}
          <circle cx="${cx}" cy="${cy}" r="30" class="seal-disc" fill="var(--navy)" stroke="var(--gold)" stroke-width="3"/>
          <g transform="translate(${cx}, ${cy - 7}) scale(1.1)" fill="none" stroke="#F8F4EA" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${iconPath('crown')}</g>
          <text x="${cx}" y="${cy + 12}" text-anchor="middle" fill="#F8F4EA" font-size="11.5" font-weight="700">Chief</text>
          <text x="${cx}" y="${cy + 23}" text-anchor="middle" fill="#D6B477" font-size="10.5" font-weight="700">${esc(cMeta.glyph)}</text>
        </g>
      </svg>
    </div>
  `;
}

/**
 * Pure CSS conic-gradient ring gauges grounded strictly in real backend telemetry.
 */
export function renderLedgerGauges({ cloudBudget = null, usage = {}, judgments = [], auditChain = null, isOwner = false } = {}) {
  const actions = cloudBudget?.actions || null;
  const actsUsed = Number.isFinite(actions?.estimated_billed_minutes) ? actions.estimated_billed_minutes : null;
  const actsCap = Number.isFinite(actions?.safe_monthly_minute_cap) ? actions.safe_monthly_minute_cap : 1500;
  const actsPct = actsUsed !== null && actsCap > 0 ? Math.min(100, Math.round((actsUsed / actsCap) * 100)) : 0;
  const actsColor = actsUsed === null ? 'var(--st-idle)' : actsPct >= 90 ? 'var(--st-failed)' : actsPct >= 65 ? 'var(--st-waiting)' : 'var(--st-completed)';

  const tokUsed = Number.isFinite(usage?.total_tokens) ? usage.total_tokens : null;
  const tokCap = Number.isFinite(usage?.daily_token_cap) ? usage.daily_token_cap : 200000;
  const tokPct = tokUsed !== null && tokCap > 0 ? Math.min(100, Math.round((tokUsed / tokCap) * 100)) : 0;
  const tokColor = tokUsed === null ? 'var(--st-idle)' : tokPct >= 90 ? 'var(--st-failed)' : tokPct >= 65 ? 'var(--st-waiting)' : 'var(--st-working)';

  const realJudgments = judgments.filter((j) => !j.is_sample);
  const pendingVerify = realJudgments.filter((j) => j.lifecycle_status === 'pending_verification').length;
  const jPct = realJudgments.length ? Math.round((pendingVerify / realJudgments.length) * 100) : 0;

  const auditOk = auditChain?.ok === true;
  const auditChecked = Number.isFinite(auditChain?.checked) ? auditChain.checked : null;

  return `
    <div class="gauge-grid" aria-label="Free-tier budget and verification gauges">
      <div class="gauge-card">
        <div class="gauge-ring" style="--g-pct:${actsPct};--g-color:${actsColor};">
          <div class="gauge-inner">
            <div class="gauge-val">${actsUsed !== null ? `${actsPct}%` : '—'}</div>
            <div class="gauge-sub">mins</div>
          </div>
        </div>
        <div class="gauge-title">Actions Cap</div>
        <div class="gauge-note">${actsUsed !== null ? `${actsUsed}/${actsCap} · ₹0` : 'Unverified'}</div>
      </div>
      <div class="gauge-card">
        <div class="gauge-ring" style="--g-pct:${tokPct};--g-color:${tokColor};">
          <div class="gauge-inner">
            <div class="gauge-val">${tokUsed !== null ? `${tokPct}%` : '—'}</div>
            <div class="gauge-sub">toks</div>
          </div>
        </div>
        <div class="gauge-title">Gemini Free</div>
        <div class="gauge-note">${tokUsed !== null ? `${Math.round(tokUsed / 1000)}k/${Math.round(tokCap / 1000)}k` : 'Unavailable'}</div>
      </div>
      <div class="gauge-card">
        <div class="gauge-ring" style="--g-pct:${jPct};--g-color:${pendingVerify > 0 ? 'var(--st-waiting)' : 'var(--st-completed)'};">
          <div class="gauge-inner">
            <div class="gauge-val">${pendingVerify}/${realJudgments.length}</div>
            <div class="gauge-sub">real</div>
          </div>
        </div>
        <div class="gauge-title">Pending Verify</div>
        <div class="gauge-note">${pendingVerify > 0 ? '◷ Owner review' : '✓ Queue clear'}</div>
      </div>
      <div class="gauge-card">
        <div class="gauge-ring" style="--g-pct:${auditOk ? 100 : 0};--g-color:${!isOwner ? 'var(--st-idle)' : auditOk ? 'var(--st-completed)' : 'var(--st-failed)'};">
          <div class="gauge-inner">
            <div class="gauge-val">${auditChecked !== null ? auditChecked : '—'}</div>
            <div class="gauge-sub">evts</div>
          </div>
        </div>
        <div class="gauge-title">Audit Chain</div>
        <div class="gauge-note">${!isOwner ? '○ Sign in' : auditOk ? '✓ Hash intact' : '! Check chain'}</div>
      </div>
    </div>
  `;
}

/**
 * LexBot — Cute acting judicial robot companion (Roman Burgundy robe, Ivory shell,
 * Imperial Navy visor, Muted Gold crest). Mood reflects real recorded backend state only.
 */
export function renderLexBot(mood = 'idle', moodLabel = 'Ready', ariaDetail = '') {
  const safeMood = ['idle', 'working', 'communicating', 'waiting', 'alert', 'completed'].includes(mood) ? mood : 'idle';
  const visorColor = {
    idle: 'var(--st-idle)',
    working: 'var(--st-working)',
    communicating: 'var(--st-comm)',
    waiting: 'var(--st-waiting)',
    alert: 'var(--st-failed)',
    completed: 'var(--st-completed)',
  }[safeMood];

  let eyes = `
    <circle cx="24" cy="24" r="2.6" fill="${visorColor}"/>
    <circle cx="36" cy="24" r="2.6" fill="${visorColor}"/>
  `;
  if (safeMood === 'completed') {
    eyes = `
      <path d="M21 25c1.5-2.6 4.5-2.6 6 0M33 25c1.5-2.6 4.5-2.6 6 0" fill="none" stroke="${visorColor}" stroke-width="2.2" stroke-linecap="round"/>
    `;
  } else if (safeMood === 'alert') {
    eyes = `
      <path d="M21.5 22l4.5 4M26 22l-4.5 4M34 22l4.5 4M38.5 22L34 26" stroke="${visorColor}" stroke-width="2.1" stroke-linecap="round"/>
    `;
  } else if (safeMood === 'waiting') {
    eyes = `
      <ellipse cx="24" cy="24.5" rx="2.5" ry="1.8" fill="${visorColor}"/>
      <ellipse cx="36" cy="24.5" rx="2.5" ry="1.8" fill="${visorColor}"/>
    `;
  }

  let prop = '';
  if (safeMood === 'working') {
    prop = '<path d="M47 36l6-6m-1 5l2 2" stroke="var(--gold)" stroke-width="2" stroke-linecap="round"/>';
  } else if (safeMood === 'communicating') {
    prop = '<rect x="46" y="29" width="10" height="7" rx="1.2" fill="var(--surface)" stroke="var(--gold)" stroke-width="1.4"/><path d="M46 30l5 3.2L56 30" fill="none" stroke="var(--burgundy)" stroke-width="1.2"/>';
  } else if (safeMood === 'waiting') {
    prop = '<path d="M49 39V28m-3.5 0h7" stroke="var(--gold)" stroke-width="2.2" stroke-linecap="round"/>';
  } else if (safeMood === 'alert') {
    prop = '<path d="M51 28l4.5 2v4c0 3-2 4.6-4.5 5.4-2.5-.8-4.5-2.4-4.5-5.4v-4z" fill="var(--st-failed)" stroke="var(--bg)" stroke-width="1.2"/>';
  } else if (safeMood === 'completed') {
    prop = '<circle cx="51" cy="31" r="5" fill="var(--st-completed)"/><path d="M48.5 31l1.8 1.8 3.2-3.4" fill="none" stroke="var(--bg)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>';
  }

  const labelText = ariaDetail || `LexBot status: ${moodLabel}`;
  return `
    <span class="lexbot-mood-${safeMood}" style="display:inline-flex;align-items:center;gap:0.5rem;">
      <svg viewBox="0 0 60 60" class="lexbot-svg" role="img" aria-label="${esc(labelText)}">
        <g class="lexbot-body">
          <!-- Gold judicial antenna crest -->
          <line x1="30" y1="7" x2="30" y2="12" stroke="var(--gold)" stroke-width="2" stroke-linecap="round"/>
          <circle cx="30" cy="6" r="2.8" fill="var(--gold)"/>
          <!-- Ivory ceramic head -->
          <rect x="13" y="12" width="34" height="24" rx="11" fill="#F8F4EA" stroke="var(--navy)" stroke-width="2"/>
          <!-- Side audio buds -->
          <rect x="9.5" y="20" width="3.5" height="8" rx="1.6" fill="var(--gold)" stroke="var(--navy)" stroke-width="1.2"/>
          <rect x="47" y="20" width="3.5" height="8" rx="1.6" fill="var(--gold)" stroke="var(--navy)" stroke-width="1.2"/>
          <!-- Imperial Navy visor -->
          <rect x="17" y="17" width="26" height="14" rx="6.5" fill="var(--navy)"/>
          <g class="lexbot-eyes">${eyes}</g>
          <rect class="lexbot-eyelid" x="17" y="17" width="26" height="14" rx="6.5" fill="var(--navy)" style="transform:scaleY(0);"/>
          <!-- Roman Burgundy judicial robe torso -->
          <path d="M17 37c0-1.5 1.5-2.5 3-2.5h20c1.5 0 3 1 3 2.5v13a4 4 0 0 1-4 4H21a4 4 0 0 1-4-4z" fill="var(--burgundy)" stroke="var(--navy)" stroke-width="1.8"/>
          <!-- Crisp white & gold advocate bands -->
          <path d="M27 36v8l-3.5 1.5m9.5-9.5v8l3.5 1.5" fill="none" stroke="#F8F4EA" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
          <path d="M22 36l8 5 8-5" fill="none" stroke="var(--gold)" stroke-width="1.5" stroke-linejoin="round"/>
          <!-- Left hand -->
          <circle cx="12" cy="41" r="3.4" fill="#F8F4EA" stroke="var(--navy)" stroke-width="1.6"/>
          <!-- Acting right arm + prop -->
          <g class="lexbot-arm-r">
            <circle cx="47" cy="39" r="3.4" fill="#F8F4EA" stroke="var(--navy)" stroke-width="1.6"/>
            ${prop}
          </g>
        </g>
      </svg>
      <span class="lexbot-meta">
        <span class="lexbot-name">LexBot</span>
        <span class="lexbot-mood" style="color:${visorColor};">${esc(moodLabel)}</span>
      </span>
    </span>
  `;
}
