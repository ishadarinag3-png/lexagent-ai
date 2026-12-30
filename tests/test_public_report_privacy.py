"""Public Actions output must never echo free-form private or malformed data."""
import json

from lexagent.public_report import public_report


def test_public_report_rebuilds_text_and_filters_nested_values():
    private = "SYNTHETIC_PRIVATE_DETAIL"
    report = {
        "ok": False, "status": "completed_with_issues", "mode": "queued",
        "run_id": "cloud_0123456789ab", "worker_id": private,
        "completed_at": private, "summary": private, "error": private,
        "selected_agents": ["software-architect", private],
        "completed_keys": ["software-architect"], "failed_count": 1,
        "tokens_in": 10, "tokens_out": 0,
        "models_used": ["gemini-3.5-flash-lite", private, {"text": private}],
        "agent_outputs": [{"agent_id": "software-architect", "ok": False,
            "inference_type": "deterministic_only", "model": "none", "tokens_in": 0,
            "tokens_out": 0, "latency_ms": 10.5, "response": private,
            "tool_calls": [{"tool": "map_repository", "ok": False, "error": private},
                           {"tool": private, "ok": True}, {"tool": "map_repository", "ok": private}]},
            {"agent_id": private, "ok": True}],
    }
    safe = public_report(report)
    assert private not in json.dumps(safe, allow_nan=False)
    assert safe["run_id"] == report["run_id"]
    assert safe["status"] == "completed_with_issues" and safe["failed_count"] == 1
    assert safe["models_used"] == ["gemini-3.5-flash-lite"]
    assert "Agents: 1/1" in safe["summary"]
    assert safe["agent_outputs"][0]["tool_calls"] == [{"tool": "map_repository", "ok": False}]
    assert len(safe["agent_outputs"]) == 1


def test_public_report_rejects_unexpected_scalar_and_nested_types():
    private = "SYNTHETIC_PRIVATE_DETAIL"
    safe = public_report({"status": {"message": private}, "run_id": private,
                          "mode": private, "ok": private, "tokens_in": private,
                          "tokens_out": True, "estimated_cost_inr": float("inf"),
                          "models_used": private, "agent_outputs": [None, private,
                          {"agent_id": "chief-supervisor", "model": [private],
                           "inference_type": private, "latency_ms": float("nan"), "tool_calls": private}]})
    assert private not in json.dumps(safe, allow_nan=False)
    assert safe["status"] == "unknown"
    assert "run_id" not in safe and "tokens_out" not in safe
    assert safe["agent_outputs"] == [{"agent_id": "chief-supervisor", "tool_calls": []}]


def test_public_cli_catches_worker_exceptions_without_printing_private_text(monkeypatch, capsys):
    import pytest
    from lexagent import cli, cloud_worker

    async def fail(**kwargs):
        raise RuntimeError("SYNTHETIC_PRIVATE_EXCEPTION")

    monkeypatch.setattr(cloud_worker, "execute_cloud_run", fail)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cli.main(["run-cloud"]) == 1
    result = capsys.readouterr()
    assert "SYNTHETIC_PRIVATE_EXCEPTION" not in result.out + result.err
    assert json.loads(result.out)["status"] == "failed"
    monkeypatch.delenv("GITHUB_ACTIONS")
    with pytest.raises(RuntimeError, match="SYNTHETIC_PRIVATE_EXCEPTION"):
        cli.main(["run-cloud"])
