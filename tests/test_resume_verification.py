"""Regression checks for failure truthfulness and resumable persisted missions."""
from __future__ import annotations

import json

import pytest
from lexagent.cli import build_runtime
from lexagent.db import utc_now_iso


@pytest.mark.asyncio
async def test_failed_and_unknown_handlers_propagate_and_auditor_sees_failures(tmp_settings):
    rt = build_runtime(tmp_settings)
    q, chief = rt['queue'], rt['chief']
    async def negative(_task):
        return {'ok': False, 'retryable': False, 'error': 'source unavailable', 'proof': 'HTTP 503'}
    chief.register_custom_handler('negative', negative)
    parent = 'run_negative'
    bad = q.enqueue(goal='test', title='negative', assigned_agent='sci-research', parent_id=parent,
                    input_data={'kind': 'negative'})
    unknown = q.enqueue(goal='test', title='unknown', assigned_agent='frontend-dev', parent_id=parent,
                        input_data={'kind': 'unknown_function'})
    dependent = q.enqueue(goal='test', title='dependent', assigned_agent='rag-engineer', parent_id=parent,
                          depends_on=[bad['id']], input_data={'kind': 'rag_status'})
    audit = q.enqueue(goal='test', title='audit', assigned_agent='independent-auditor', parent_id=parent,
                      depends_on=[dependent['id'], unknown['id']], input_data={'kind': 'independent_audit'})
    result = await chief.drain_parent(parent)
    assert q.get(bad['id'])['status'] == 'failed'
    assert q.get(bad['id'])['result']['proof'] == 'HTTP 503'
    assert q.get(bad['id'])['attempts'] == 1
    assert q.get(unknown['id'])['status'] == 'failed'
    assert q.get(dependent['id'])['status'] == 'blocked'
    assert q.get(audit['id'])['result']['verdict'] == 'issues_flagged'
    assert result['failed'] == 2 and result['blocked'] == 1


@pytest.mark.asyncio
async def test_existing_run_resumes_after_new_runtime_and_stop(tmp_settings):
    rt = build_runtime(tmp_settings)
    db, q = rt['db'], rt['queue']
    run_id = 'run_resume_test'
    now = utc_now_iso()
    db.execute("INSERT INTO runs (id,goal,initiated_by,source,status,selected_agents_json,created_at,updated_at) VALUES (?,?,?,?,'paused',?,?,?)",
               (run_id, 'budget', 'owner', 'test', json.dumps(['resource-cost-manager','independent-auditor']), now, now))
    a = q.enqueue(goal='budget', title='cost', assigned_agent='resource-cost-manager', parent_id=run_id,
                  input_data={'kind': 'cost_audit'})
    b = q.enqueue(goal='budget', title='audit', assigned_agent='independent-auditor', parent_id=run_id,
                  depends_on=[a['id']], input_data={'kind': 'independent_audit'})
    db.set_control_mode('emergency_stop', 'owner', 'test stop')
    assert not q.claim_lease(a['id'], 'resource-cost-manager')
    assert (await rt['chief'].resume_run(run_id))['ok'] is False
    # New runtime reads the same SQLite state; no new mission is created.
    fresh = build_runtime(tmp_settings)
    fresh['db'].set_control_mode('running', 'owner', 'resume')
    result = await fresh['chief'].resume_run(run_id)
    assert result['ok'] and result['run_id'] == run_id and result['completed'] == 2
    assert fresh['queue'].get(b['id'])['status'] == 'completed'
    assert fresh['db'].query_one('SELECT COUNT(*) AS n FROM runs')['n'] == 1
    assert fresh['db'].verify_event_chain()['ok']


@pytest.mark.asyncio
async def test_persistence_failure_stops_before_work(tmp_settings):
    rt = build_runtime(tmp_settings)
    def unavailable():
        raise OSError('durable store unavailable')
    rt['chief'].checkpoint_sink = unavailable
    result = await rt['chief'].execute_instruction('Review cost budget')
    assert result['ok'] is False and result['status'] == 'persistence_blocked'
    assert result['completed'] == 0 and result['pending'] == 2
    rt['chief'].checkpoint_sink = lambda: None
    resumed = await rt['chief'].resume_run(result['run_id'])
    assert resumed['ok'] and resumed['completed'] == 2


def test_failed_hydration_does_not_start_stale_runtime(tmp_settings, monkeypatch):
    class Broken:
        def hydrate_db(self, _db):
            raise OSError('failed restore')
    monkeypatch.setattr('lexagent.cli.FirestoreSync.from_settings', lambda _s: Broken())
    with pytest.raises(OSError, match='failed restore'):
        build_runtime(tmp_settings)


def test_disabled_agent_is_blocked_and_not_claimable(tmp_settings):
    rt = build_runtime(tmp_settings)
    task = rt['queue'].enqueue(goal='budget', title='cost', assigned_agent='resource-cost-manager')
    rt['db'].execute("INSERT INTO agent_state (agent_id,enabled) VALUES ('resource-cost-manager',0)")
    assert not rt['queue'].claim_lease(task['id'], 'resource-cost-manager')
    assert rt['queue'].ready_tasks() == []
    assert rt['queue'].get(task['id'])['status'] == 'blocked'


@pytest.mark.asyncio
async def test_scheduled_work_respects_stop_and_disabled(tmp_settings):
    rt = build_runtime(tmp_settings)
    rt['db'].set_control_mode('emergency_stop', 'owner', 'stop')
    result = await rt['scheduler'].run_schedule('sched-daily-judgments')
    assert result['status'] == 'skipped'
    assert rt['db'].query_all("SELECT * FROM runs") == []
    rt['db'].set_control_mode('running', 'owner', 'resume')
    rt['db'].execute("UPDATE schedules SET enabled=0 WHERE id='sched-backup-verify'")
    assert (await rt['scheduler'].run_schedule('sched-backup-verify'))['status'] == 'skipped'


@pytest.mark.asyncio
async def test_backup_preserves_committed_audit_chain(tmp_settings):
    rt = build_runtime(tmp_settings)
    rt['db'].append_event('chief-supervisor', 'test', 'Committed before backup')
    result = await rt['scheduler'].run_schedule('sched-backup-verify')
    assert result['status'] == 'ok'
    from lexagent.db import Database
    backup = Database(result['result']['backup_file'])
    assert backup.query_one("SELECT COUNT(*) AS n FROM execution_events")['n'] >= 1
    assert backup.verify_event_chain()['ok']


@pytest.mark.asyncio
async def test_model_can_select_bounded_templates_and_reject_untrusted_plan(tmp_settings, monkeypatch):
    from lexagent.model_router import ModelResult
    rt = build_runtime(tmp_settings)
    chief = rt["chief"]
    monkeypatch.setattr(rt["router"], "list_status", lambda: {"providers": [{"status": "ready"}]})
    async def good(**kwargs):
        return ModelResult(True, "fixture", "fixture", text='{"categories":["cost"]}')
    monkeypatch.setattr(rt["router"], "complete", good)
    plan, source, _ = await chief._select_plan("Summarize today's operations", "test")
    assert source == "model_selected_templates"
    assert {t["kind"] for t in plan["tasks"]} == {"cost_audit", "independent_audit"}
    async def bad(**kwargs):
        return ModelResult(True, "fixture", "fixture", text='{"categories":["shell"],"command":"arbitrary"}')
    monkeypatch.setattr(rt["router"], "complete", bad)
    plan, source, _ = await chief._select_plan("Review cost budget", "test")
    assert source == "rule_based_fallback"
    assert {t["kind"] for t in plan["tasks"]} == {"cost_audit", "independent_audit"}
