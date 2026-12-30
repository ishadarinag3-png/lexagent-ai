"""Security regression tests for lexagent.public_report (public GitHub Actions output)."""
import json

import pytest

from lexagent.public_report import public_report


def test_omits_summary_and_error_and_sets_has_error_flag():
    report = {
        "ok": False,
        "status": "failed",
        "run_id": "cloud_42",
        "summary": "PRIVATE-SUMMARY token=ghp_1234567890abcdefghijklmnop alice@example.com",
        "error": "ValueError: secret at https://internal.example.com?key=PRIVATE",
        "unknown_extra": "PRIVATE-EXTRA",
    }
    out = public_report(report)
    dumped = json.dumps(out)
    assert "summary" not in out
    assert "error" not in out
    assert "unknown_extra" not in out
    assert out["has_error"] is True
    assert out["ok"] is False
    assert out["status"] == "failed"
    assert out["run_id"] == "cloud_42"
    assert "PRIVATE" not in dumped
    assert "ghp_" not in dumped
    assert "alice@example.com" not in dumped
    assert "ValueError" not in dumped


@pytest.mark.parametrize("falsy_error", [None, "", False])
def test_has_error_omitted_when_error_is_falsy_or_absent(falsy_error):
    assert "has_error" not in public_report({"ok": True})
    assert "has_error" not in public_report({"ok": True, "error": falsy_error})


def test_preserves_valid_report_fields_and_counters():
    report = {
        "ok": True,
        "status": "completed",
        "run_id": "cloud_1",
        "mode": "queued",
        "worker_id": "gha-12345-abc_1",
        "selected_agents": ["chief-supervisor", "software-architect"],
        "completed_keys": ["chief-supervisor", "software-architect"],
        "live_llm_ok": 1,
        "deterministic_only": 1,
        "failed_count": 0,
        "tokens_in": 120,
        "tokens_out": 45,
        "models_used": ["models/gemini-2.5-flash", "openrouter/meta-llama/llama-3:free"],
        "estimated_cost_inr": 0.0,
        "billed_minutes_estimate": 2,
        "completed_at": "2026-12-30T16:06:00.123456+00:00",
        "agent_outputs": [
            {
                "agent_id": "software-architect",
                "ok": True,
                "inference_type": "live_llm",
                "model": "gemini-2.5-flash",
                "tokens_in": 120,
                "tokens_out": 45,
                "latency_ms": 234.5,
                "response": "PRIVATE-MODEL-TEXT",
                "evidence": {"branch": "PRIVATE-BRANCH"},
                "error": "PRIVATE-AGENT-ERROR",
                "tool_calls": [
                    {"tool": "map_repository", "ok": True, "error": "PRIVATE-TOOL-ERROR"},
                ],
            }
        ],
    }
    out = public_report(report)
    assert out == {
        "ok": True,
        "status": "completed",
        "run_id": "cloud_1",
        "mode": "queued",
        "worker_id": "gha-12345-abc_1",
        "selected_agents": ["chief-supervisor", "software-architect"],
        "completed_keys": ["chief-supervisor", "software-architect"],
        "live_llm_ok": 1,
        "deterministic_only": 1,
        "failed_count": 0,
        "tokens_in": 120,
        "tokens_out": 45,
        "models_used": ["models/gemini-2.5-flash", "openrouter/meta-llama/llama-3:free"],
        "estimated_cost_inr": 0.0,
        "billed_minutes_estimate": 2,
        "completed_at": "2026-12-30T16:06:00.123456+00:00",
        "agent_outputs": [
            {
                "agent_id": "software-architect",
                "ok": True,
                "inference_type": "live_llm",
                "model": "gemini-2.5-flash",
                "tokens_in": 120,
                "tokens_out": 45,
                "latency_ms": 234.5,
                "tool_calls": [{"tool": "map_repository", "ok": True}],
            }
        ],
    }
    assert "PRIVATE" not in json.dumps(out)


@pytest.mark.parametrize(
    "bad_id",
    [
        "",
        "a" * 121,
        "cloud_1\n",
        "has space",
        "https://private.example.com/path?token=secret",
        "https://private.example.com/secret/path",
        "http://internal.local/admin",
        "user@example.com",
        "ghp_1234567890abcdefghijklmnop",
        "AIzaSyDummyKey12345678901234567890",
        "sk-1234567890abcdefghijklmnop",
        "lex_read_1234567890abcdefghijklmnop",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signature12",
        "AKIAIOSFODNN7EXAMPLE",
        "api_key:supersecretvalue123456",
        123,
        True,
        None,
        ["cloud_1"],
        {"id": "cloud_1"},
    ],
)
def test_rejects_unsafe_identifier_strings_and_non_strings(bad_id):
    out = public_report(
        {
            "run_id": bad_id,
            "status": bad_id,
            "mode": bad_id,
            "worker_id": bad_id,
            "selected_agents": [bad_id, "chief-supervisor"],
            "completed_keys": [bad_id],
            "models_used": [bad_id, "gemini-2.5-flash"],
            "agent_outputs": [
                {
                    "agent_id": bad_id,
                    "inference_type": bad_id,
                    "model": bad_id,
                    "tool_calls": [{"tool": bad_id, "ok": True}],
                }
            ],
        }
    )
    for key in ("run_id", "status", "mode", "worker_id"):
        assert key not in out
    assert out["selected_agents"] == ["chief-supervisor"]
    assert out["completed_keys"] == []
    assert out["models_used"] == ["gemini-2.5-flash"]
    agent = out["agent_outputs"][0]
    for key in ("agent_id", "inference_type", "model"):
        assert key not in agent
    assert agent["tool_calls"] == []


def test_accepts_max_length_and_min_length_safe_identifiers():
    id_120 = "a" * 120
    out = public_report({"run_id": "x", "worker_id": id_120})
    assert out["run_id"] == "x"
    assert out["worker_id"] == id_120


def test_rejects_bool_as_int_and_invalid_numeric_types():
    out = public_report(
        {
            "ok": 1,
            "live_llm_ok": True,
            "deterministic_only": False,
            "failed_count": 1.0,
            "tokens_in": -1,
            "tokens_out": "42",
            "billed_minutes_estimate": True,
            "estimated_cost_inr": False,
            "agent_outputs": [
                {
                    "agent_id": "chief-supervisor",
                    "ok": "true",
                    "tokens_in": True,
                    "tokens_out": 2.5,
                    "latency_ms": float("nan"),
                    "tool_calls": [{"tool": "map_repository", "ok": 1}],
                },
                {
                    "agent_id": "qa-testing",
                    "latency_ms": float("inf"),
                },
                {
                    "agent_id": "backend-dev",
                    "latency_ms": -0.5,
                },
                {
                    "agent_id": "frontend-dev",
                    "latency_ms": True,
                },
            ],
        }
    )
    for key in (
        "ok",
        "live_llm_ok",
        "deterministic_only",
        "failed_count",
        "tokens_in",
        "tokens_out",
        "billed_minutes_estimate",
        "estimated_cost_inr",
    ):
        assert key not in out
    assert out["agent_outputs"][0] == {
        "agent_id": "chief-supervisor",
        "tool_calls": [{"tool": "map_repository"}],
    }
    assert out["agent_outputs"][1] == {"agent_id": "qa-testing", "tool_calls": []}
    assert out["agent_outputs"][2] == {"agent_id": "backend-dev", "tool_calls": []}
    assert out["agent_outputs"][3] == {"agent_id": "frontend-dev", "tool_calls": []}


def test_accepts_zero_int_and_float_for_cost_and_latency():
    out = public_report(
        {
            "estimated_cost_inr": 0,
            "agent_outputs": [{"agent_id": "qa-testing", "latency_ms": 0}],
        }
    )
    assert out["estimated_cost_inr"] == 0 and type(out["estimated_cost_inr"]) is int
    assert out["agent_outputs"][0]["latency_ms"] == 0 and type(out["agent_outputs"][0]["latency_ms"]) is int


@pytest.mark.parametrize(
    "valid_ts",
    [
        "2026-12-30T16:06:00Z",
        "2026-12-30T16:06:00+00:00",
        "2026-12-30T16:06:00.123456+05:30",
        "2026-12-30T16:06:00",
    ],
)
def test_accepts_valid_iso8601_completed_at(valid_ts):
    assert public_report({"completed_at": valid_ts})["completed_at"] == valid_ts


@pytest.mark.parametrize(
    "bad_ts",
    [
        "",
        "2026-12-30",
        "2026-13-45T99:99:99Z",
        "2026-12-30T16:06:00+99:99",
        "2026-12-30T16:06:00Z PRIVATE-NOTE",
        "2026-12-30T16:06:00Z\n",
        "not-a-timestamp",
        1735574760,
        None,
        True,
    ],
)
def test_rejects_invalid_completed_at(bad_ts):
    assert "completed_at" not in public_report({"completed_at": bad_ts})


def test_handles_non_list_and_non_dict_containers_safely():
    assert public_report("PRIVATE") == {}  # type: ignore[arg-type]
    assert public_report(None) == {}  # type: ignore[arg-type]
    out = public_report(
        {
            "selected_agents": "PRIVATE",
            "completed_keys": {"a": 1},
            "models_used": 123,
            "agent_outputs": [
                "PRIVATE-ENTRY",
                None,
                {"agent_id": "qa-testing", "tool_calls": "PRIVATE-TOOLS"},
                {"agent_id": "backend-dev", "tool_calls": ["PRIVATE-CALL", None]},
            ],
        }
    )
    assert "selected_agents" not in out
    assert "completed_keys" not in out
    assert "models_used" not in out
    assert out["agent_outputs"] == [
        {"agent_id": "qa-testing", "tool_calls": []},
        {"agent_id": "backend-dev", "tool_calls": []},
    ]
    assert "PRIVATE" not in json.dumps(out)
