"""Regression from a real offline 21-agent mission against selected V5 files."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lexagent.cloud_worker import run_agent_step
from lexagent.db import Database


class DatabaseAgentIntegrityTests(unittest.IsolatedAsyncioTestCase):
    async def test_healthy_sqlite_and_chain_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Database(Path(directory) / "mission.sqlite")
            out = await run_agent_step({"db": db}, "database-engineer", "Check integrity",
                                       run_id="fixture", use_llm=False)
            self.assertTrue(out["ok"], out)
            self.assertTrue(out["evidence"]["db"]["integrity"]["sqlite_ok"])
            self.assertTrue(out["evidence"]["db"]["chain"]["ok"])

    async def test_both_integrity_and_chain_required(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Database(Path(directory) / "mission.sqlite")
            for sqlite_ok, chain_ok in ((False, True), (True, False), (False, False)):
                with self.subTest(sqlite_ok=sqlite_ok, chain_ok=chain_ok):
                    with patch.object(db, "integrity_check", return_value={
                        "sqlite_ok": sqlite_ok, "audit_chain": {"ok": chain_ok},
                    }):
                        out = await run_agent_step({"db": db}, "database-engineer", "Check integrity",
                                                   run_id="fixture", use_llm=False)
                    self.assertFalse(out["ok"], out)
