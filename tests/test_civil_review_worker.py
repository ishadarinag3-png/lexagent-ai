import asyncio
import json
from pathlib import Path
import pytest
from lexagent import civil_review_worker as w
from lexagent.db import Database

@pytest.fixture
def mock_units(monkeypatch):
    c={"chapter":90,"source_path":"civil-practice/drive-review/chapter-90.html"}
    u={"id":"unit-a","text":"A fictional test claim about Order VII Rule 11 CPC.","observations":[]}
    monkeypatch.setattr(w,"load_units",lambda *a,**k:("a"*40,1,[(c,u)]))

def test_checkpoint_and_real_handoffs(tmp_path,mock_units):
    state=tmp_path/"private"
    args=("unused","unused",state)
    first=asyncio.run(w.run(*args,as_of="2027-01-01"))
    assert first["processed_this_run"]==1 and first["persisted_handoffs"]==5
    assert first["model_calls"]==0 and first["publication_allowed"] is False
    assert first["audit_chain"]["ok"]
    assert first["run_counts"]=={"abstained_insufficient_evidence":1}
    second=asyncio.run(w.run(*args,as_of="2027-01-02"))
    assert second["processed_this_run"]==0 and second["persisted_handoffs"]==5

def test_existing_db_not_used(tmp_path,mock_units):
    state=tmp_path/"private";state.mkdir(mode=0o700);(state/"other.db").touch()
    with pytest.raises(ValueError,match="non-worker"):
        asyncio.run(w.run("unused","unused",state))

def test_paused_and_locked(tmp_path,mock_units):
    state=tmp_path/"private"
    p,lock=w.state_lock(state)
    try:
        with pytest.raises(RuntimeError,match="already running"):
            w.state_lock(state)
    finally: lock.close()
    db=Database(p/"civil-review.sqlite3")
    db.set_control_mode("paused","test")
    result=asyncio.run(w.run("unused","unused",state))
    assert result["status"]=="paused" and result["publication_allowed"] is False

def test_interrupted_does_not_replay(tmp_path,mock_units,monkeypatch):
    async def crash(*a,**k): raise RuntimeError("test failure")
    monkeypatch.setattr(w,"run_coordinated_claim_verification",crash)
    args=("unused","unused",tmp_path/"private")
    first=asyncio.run(w.run(*args,as_of="2027-01-01"))
    assert first["run_counts"]=={"needs_recovery":1}
    second=asyncio.run(w.run(*args,as_of="2027-01-01"))
    assert second["processed_this_run"]==0 and second["run_counts"]=={"previous_needs_recovery":1}

def test_bounded(tmp_path,mock_units):
    with pytest.raises(ValueError,match="Bounded"):
        asyncio.run(w.run("unused","unused",tmp_path/"private",limit=31))
