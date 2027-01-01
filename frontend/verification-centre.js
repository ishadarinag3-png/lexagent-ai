/**
 * LexAgent AI — Operational Verification Centre (iPhone-first, CSP-safe, zero fake metrics).
 * Grounded strictly in GET /api/legal-engine/verification-centre.
 */
import { apiRequest, esc } from './api.js';

function renderKV(label, val, cls = '') {
  return `<div class="list-row"><div class="list-main"><strong>${esc(label)}</strong></div><span class="meta-inline tabular ${cls}">${esc(val)}</span></div>`;
}

export async function refreshVerificationCentre() {
  const host = document.getElementById('vc-body');
  const badge = document.getElementById('vc-mode-badge');
  if (!host) return;
  try {
    const d = await apiRequest('/api/legal-engine/verification-centre');
    if (badge) {
      badge.textContent =
        d.genuine_model_calls > 0
          ? `Live LLM (${d.genuine_model_calls} calls)`
          : 'Deterministic only (0 live LLM)';
    }
    const sourcesHtml = (d.official_sources || [])
      .slice(0, 8)
      .map(
        (s) =>
          `<div class="list-row"><div class="list-main"><strong>${esc(s.title)}</strong><div class="meta-inline">${esc(s.source_code)} · ${esc(s.collection)} · ${esc(s.legislative_status || s.doc_kind)} · SHA ${esc(s.sha256)}</div></div><span class="meta-inline">${s.authenticity_confirmed ? 'Auth OK' : 'Pending auth'}</span></div>`
      )
      .join('');
    const corrHtml = (d.proposed_corrections || [])
      .slice(0, 6)
      .map(
        (c) =>
          `<div class="list-row"><div class="list-main"><strong>${esc(c.chapter_id || 'Unassigned')} (${esc(c.severity)})</strong><div class="meta-inline">${esc(c.proposed_english || '')}</div><div class="meta-inline">${esc(c.proposed_punjabi || '')}</div></div><span class="meta-inline">${esc(c.review_outcome)}</span></div>`
      )
      .join('');

    host.innerHTML = [
      '<div class="list-rows">',
      renderKV('Agents participating', d.agents_participating ?? 0),
      renderKV('Genuine model calls', d.genuine_model_calls ?? 0),
      renderKV('Chapters reviewed', d.chapters_reviewed ?? 0),
      renderKV('Total claims logged', d.total_claims ?? 0),
      renderKV('Reviewed / completion', `${d.completion_pct ?? 0}%`),
      renderKV('Unresolved / abstained', `${d.unresolved_abstained ?? 0} (${d.unresolved_pct ?? 0}%)`),
      renderKV('Outstanding discrepancies', d.discrepancies ?? 0),
      renderKV('Reviewer disagreements', d.disagreements ?? 0),
      renderKV('Ledger versions stored', d.ledger_entries ?? 0),
      renderKV('Operating cost (₹0 Guard)', `₹${Number(d.estimated_cost_inr ?? 0).toFixed(2)}`),
      renderKV('Publication gate', d.publication_allowed ? 'Open' : 'Approval required'),
      '</div>',
      sourcesHtml
        ? `<details class="acc" style="margin-top:0.75rem;"><summary>Official Source Evidence (${esc(d.official_sources_count ?? 0)})</summary><div class="list-rows">${sourcesHtml}</div></details>`
        : '',
      corrHtml
        ? `<details class="acc" style="margin-top:0.5rem;"><summary>Proposed Bilingual Corrections (${esc(d.proposed_corrections_count ?? 0)})</summary><div class="list-rows">${corrHtml}</div></details>`
        : '',
    ].join('');
  } catch (err) {
    if (badge) badge.textContent = 'Sign in required';
    host.innerHTML = `<p class="muted-line">${esc(err.status === 401 ? 'Sign in as Owner in Settings to view the live Legal Verification Centre.' : err.message)}</p>`;
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const btn = document.getElementById('btn-refresh-vc');
  if (btn) btn.addEventListener('click', () => refreshVerificationCentre());
  // Load politely when Approvals tab is clicked or already visible
  document.querySelectorAll('[data-view="approvals"]').forEach((el) => {
    el.addEventListener('click', () => refreshVerificationCentre());
  });
});
