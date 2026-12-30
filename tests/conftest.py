from __future__ import annotations

from pathlib import Path
import pytest

from lexagent.config import Settings
from lexagent.db import Database


@pytest.fixture
def tmp_settings(tmp_path: Path) -> Settings:
    repo = tmp_path / "target_repo"
    repo.mkdir()
    (repo / "package.json").write_text('{"name":"clpa-test","version":"0.1.0","scripts":{"test":"true"}}', encoding="utf-8")
    (repo / "firebase-applet-config.json").write_text(
        '{"projectId":"intelligent-cosine-kghtt","firestoreDatabaseId":"ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34","authDomain":"intelligent-cosine-kghtt.firebaseapp.com"}',
        encoding="utf-8",
    )
    (repo / "firestore.rules").write_text("rules_version = '2';", encoding="utf-8")
    s = Settings(
        data_dir=tmp_path / "data",
        target_repo_path=repo,
        owner_token="lex_test_owner_token_1234567890abcdef",
        allow_preview=True,
        free_tier_only=True,
        telegram_bot_token="123456789:ABCDEFGHijklmnopqrstuvwxyz_123456",
        telegram_allowed_user_id="99887766",
        telegram_webhook_secret="tg_secret_xyz_123",
    )
    s.ensure_dirs()
    return s


@pytest.fixture
def tmp_db(tmp_settings: Settings) -> Database:
    return Database(tmp_settings.db_path)
