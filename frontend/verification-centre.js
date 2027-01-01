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

    const cur = d.curriculum_availability || {};
    const ms = d.manuscript_completeness || {};
    const proc = d.claims_processed || {};
    const ver = d.legally_verified_claims || {};
    const disp = d.disputed_claims || {};
    const pend = d.pending_independent_reviews || {};
    const engRows = (pend.by_engine || [])
      .map((e) => `<div class="list-row"><div class="list-main"><strong>${esc(e.engine)}</strong><div class="meta-inline">${esc(e.blocker || e.status)}</div></div><span class="meta-inline tabular">${esc(e.reviewed_count)} done · ${esc(e.pending_count)} pending</span></div>`)
      .join('');

    host.innerHTML = [
      '<div class="list-rows">',
      renderKV(
        'Curriculum availability',
        cur.recorded
          ? `${cur.canonical_chapters}/${cur.planned_chapters} canonical (${cur.pct_canonical}%) · ${cur.any_material_chapters} any (${cur.pct_any_material}%)`
          : 'No canonical snapshot imported'
      ),
      renderKV(
        'Manuscript completeness',
        ms.recorded
          ? `${ms.partial_review_count} partial · missing through Ph.10: ${(ms.missing_through_phase10 || []).join(', ') || 'none'}`
          : 'Not measured'
      ),
      renderKV(
        'Claims processed (≠ legal accuracy)',
        `${proc.non_abstained_processed ?? 0}/${proc.total_claims ?? 0} (${proc.processing_coverage_pct ?? 0}%)`
      ),
      renderKV(
        'Legally verified (primary source)',
        `${ver.verified_primary_source ?? 0} confirmed · ${ver.verified_local_pending_authenticity ?? 0} pending auth`
      ),
      renderKV(
        'Disputed / flagged claims',
        `${disp.total_disputed ?? 0} (${disp.discrepancies ?? 0} discrepancies · ${disp.quarantined_disagreements ?? 0} disagreements)`
      ),
      renderKV(
        'Unresolved / abstained',
        `${proc.abstained_unresolved ?? 0} (${proc.unresolved_pct ?? 0}%)`
      ),
      renderKV(
        'Pending independent reviews',
        `${pend.total_pending ?? 0} pending across ${(pend.by_engine || []).length} engine(s)`
      ),
      renderKV('Agents participating', d.agents_participating ?? 0),
      renderKV('Genuine AI calls', `${d.genuine_model_calls ?? 0} (${d.inference_mode || 'deterministic_only'})`),
      renderKV('Ledger versions stored', d.ledger_entries ?? 0),
      renderKV('Operating cost (₹0 Guard)', `₹${Number(d.estimated_cost_inr ?? 0).toFixed(2)}`),
      renderKV('Publication authorization', d.publication_allowed ? 'Open' : 'Blocked — owner approval required'),
      '</div>',
      engRows
        ? `<details class="acc" style="margin-top:0.75rem;"><summary>Independent Reviewer Status (${esc((pend.by_engine || []).length)})</summary><div class="list-rows">${engRows}</div></details>`
        : '',
      sourcesHtml
        ? `<details class="acc" style="margin-top:0.5rem;"><summary>Official Source Evidence (${esc(d.official_sources_count ?? 0)})</summary><div class="list-rows">${sourcesHtml}</div></details>`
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
