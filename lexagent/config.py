"""Runtime configuration, isolation constants, and strict ₹0 budget guardrails."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent

# Official Indian judicial & statutory repositories permitted for TLS-verified access.
APPROVED_COURT_HOSTS: Tuple[str, ...] = (
    "sci.gov.in",
    "www.sci.gov.in",
    "api.sci.gov.in",
    "escr.sci.gov.in",
    "highcourtchd.gov.in",
    "www.highcourtchd.gov.in",
    "phhc.gov.in",
    "www.phhc.gov.in",
    "judgments.ecourts.gov.in",
    "ecourts.gov.in",
    "services.ecourts.gov.in",
    "sangrur.dcourts.gov.in",
    "districts.ecourts.gov.in",
    "www.indiacode.nic.in",
    "indiacode.nic.in",
    "egazette.gov.in",
    "www.egazette.gov.in",
    "legislative.gov.in",
    "www.mha.gov.in",
    "mha.gov.in",
    "punjab.gov.in",
    "www.punjab.gov.in",
    "github.com",
    "api.github.com",
)

# Forbidden Civil Academy identifiers — preserves Criminal Law Practice Academy isolation.
FORBIDDEN_CROSS_ACADEMY_PATTERNS: Tuple[str, ...] = (
    "civil-law-practice",
    "civil_law_practice",
    "civil-academy",
    "civil_academy",
    "civil-litigation",
    "civil_db",
)

# Files/paths that autonomous agents are NEVER allowed to modify.
PROTECTED_SELF_PATHS: Tuple[str, ...] = (
    "lexagent/security.py",
    "lexagent/config.py",
    ".env",
    "data/owner_token.secret",
    "firestore.rules",
)

# Actions that always require explicit human owner approval.
OWNER_APPROVAL_ACTIONS: Tuple[str, ...] = (
    "production_deploy",
    "destructive_operation",
    "sensitive_db_write",
    "financial_commitment",
    "credential_change",
    "permission_change",
    "merge_to_main",
    "publish_judgment",
)


def _bool_env(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or val.strip() == "":
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int) -> int:
    val = os.getenv(name)
    if val is None or val.strip() == "":
        return default
    try:
        return int(val.strip())
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    app_name: str = "LexAgent AI"
    version: str = "0.1.0"
    owner_email: str = "babbushergill73@gmail.com"
    owner_token: str = field(default="", repr=False)
    allow_preview: bool = False  # fail-closed (owner-approved security repair)
    trust_proxy: bool = False
    worker_token_hash: str = field(default="", repr=False)  # sha256 hex of scoped worker token (never the raw token)
    read_token_hash: str = field(default="", repr=False)  # sha256 hex of scoped read-only service token
    worker_token_expires_at: str = ""  # optional ISO8601 expiry; past/malformed = fail-closed
    read_token_expires_at: str = ""  # optional ISO8601 expiry; past/malformed = fail-closed
    task_submit_token_hash: str = field(default="", repr=False)  # scope task:submit only (Phase 3)
    task_approve_token_hash: str = field(default="", repr=False)  # scope task:approve only (Phase 3)
    task_submit_token_expires_at: str = ""
    task_approve_token_expires_at: str = ""
    statutory_read_token_hash: str = field(default="", repr=False)
    statutory_read_token_expires_at: str = ""
    execution_mode: str = "mock"  # service tasks: mock default, no credits
    real_dispatch_enabled: bool = False  # owner enable flag, default off
    app_host_allowlist: str = ""  # comma-separated hosts for LEXAGENT_APP_URL validation

    # Target LegalTech project (CLPA)
    target_repo: str = "ishadarinag3-png/crimimal-law-updation-v5-antigravity"
    target_repo_path: Path = Path(
        "/home/antigravity/ishadarinag3-png/crimimal-law-updation-v5-antigravity"
    )
    target_website_url: str = ""
    firebase_project_id: str = "intelligent-cosine-kghtt"
    firestore_database_id: str = "ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34"
    academy_id: str = "criminal-law-practice-academy"

    # Budget & quota controls (strict ₹0 default)
    free_tier_only: bool = True
    monthly_budget_inr: float = 0.0
    daily_token_cap: int = 200_000
    daily_request_cap: int = 250
    monthly_actions_minute_cap: int = 1_500  # 500-min safety buffer below GitHub's 2,000 free private-repo mins
    lexagent_github_repo: str = "ishadarinag3-png/lexagent-ai"
    cloud_workflow_file: str = "chief-cloud-agent.yml"
    max_pdf_bytes: int = 25 * 1024 * 1024  # 25 MB
    max_http_bytes: int = 8 * 1024 * 1024  # 8 MB HTML/JSON
    http_timeout_seconds: float = 20.0

    # AI providers
    gemini_api_key: str = field(default="", repr=False)
    deepseek_api_key: str = field(default="", repr=False)
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    openai_compat_api_key: str = field(default="", repr=False)
    openai_compat_base_url: str = ""
    openai_compat_model: str = ""
    openai_compat_free_verified: bool = False  # owner must explicitly verify endpoint is free
    muse_ai_free_verified: bool = False
    muse_ai_api_key: str = field(default="", repr=False)
    muse_ai_base_url: str = ""
    local_llm_base_url: str = ""
    local_llm_model: str = ""
    litert_model_path: str = ""

    # Telegram bot
    telegram_bot_token: str = field(default="", repr=False)
    telegram_allowed_user_id: str = ""
    telegram_webhook_secret: str = field(default="", repr=False)

    # Storage & server
    data_dir: Path = ROOT_DIR / "data"
    state_firestore_project_id: str = ""
    state_firestore_database_id: str = ""
    host: str = "127.0.0.1"
    port: int = 8090
    allowed_hosts: Tuple[str, ...] = field(default_factory=lambda: APPROVED_COURT_HOSTS)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "lexagent.db"

    @property
    def downloads_dir(self) -> Path:
        return self.data_dir / "downloads"

    @property
    def worktrees_dir(self) -> Path:
        return self.data_dir / "worktrees"

    @property
    def owner_token_file(self) -> Path:
        return self.data_dir / "owner_token.secret"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self.worktrees_dir.mkdir(parents=True, exist_ok=True)

    def resolve_owner_token(self) -> str:
        if self.owner_token:
            return self.owner_token
        if self.owner_token_file.is_file():
            return self.owner_token_file.read_text(encoding="utf-8").strip()
        return ""

    def assert_isolation(self) -> None:
        for val in (
            self.academy_id,
            self.target_repo,
            str(self.target_repo_path),
            self.firebase_project_id,
            self.firestore_database_id,
        ):
            lower = val.lower()
            for pat in FORBIDDEN_CROSS_ACADEMY_PATTERNS:
                if pat in lower:
                    raise RuntimeError(
                        f"[Isolation Guard] Refusing cross-academy identifier matching '{pat}'."
                    )


def load_settings(data_dir: Path | str | None = None) -> Settings:
    dd = Path(data_dir) if data_dir else Path(os.getenv("LEXAGENT_DATA_DIR", str(ROOT_DIR / "data")))
    if not dd.is_absolute():
        dd = (ROOT_DIR / dd).resolve()
    repo_path = Path(
        os.getenv(
            "LEXAGENT_TARGET_REPO_PATH",
            "/home/antigravity/ishadarinag3-png/crimimal-law-updation-v5-antigravity",
        )
    )
    settings = Settings(
        owner_email=os.getenv("LEXAGENT_OWNER_EMAIL", "babbushergill73@gmail.com").strip().lower(),
        owner_token=os.getenv("LEXAGENT_OWNER_TOKEN", "").strip(),
        allow_preview=_bool_env("LEXAGENT_ALLOW_PREVIEW", False),
        trust_proxy=_bool_env("LEXAGENT_TRUST_PROXY", False),
        worker_token_hash=os.getenv("LEXAGENT_WORKER_TOKEN_HASH", "").strip().lower(),
        read_token_hash=os.getenv("LEXAGENT_READ_TOKEN_HASH", "").strip().lower(),
        worker_token_expires_at=os.getenv("LEXAGENT_WORKER_TOKEN_EXPIRES_AT", "").strip(),
        read_token_expires_at=os.getenv("LEXAGENT_READ_TOKEN_EXPIRES_AT", "").strip(),
        task_submit_token_hash=os.getenv("LEXAGENT_TASK_SUBMIT_TOKEN_HASH", "").strip().lower(),
        task_approve_token_hash=os.getenv("LEXAGENT_TASK_APPROVE_TOKEN_HASH", "").strip().lower(),
        task_submit_token_expires_at=os.getenv("LEXAGENT_TASK_SUBMIT_TOKEN_EXPIRES_AT", "").strip(),
        task_approve_token_expires_at=os.getenv("LEXAGENT_TASK_APPROVE_TOKEN_EXPIRES_AT", "").strip(),
        statutory_read_token_hash=os.getenv("LEXAGENT_STATUTORY_READ_TOKEN_HASH", "").strip().lower(),
        statutory_read_token_expires_at=os.getenv("LEXAGENT_STATUTORY_READ_TOKEN_EXPIRES_AT", "").strip(),
        execution_mode=os.getenv("LEXAGENT_EXECUTION_MODE", "mock").strip().lower() or "mock",
        real_dispatch_enabled=_bool_env("LEXAGENT_REAL_DISPATCH_ENABLED", False),
        app_host_allowlist=os.getenv("LEXAGENT_APP_HOST_ALLOWLIST", "").strip(),
        target_repo=os.getenv(
            "LEXAGENT_TARGET_REPO",
            "ishadarinag3-png/crimimal-law-updation-v5-antigravity",
        ).strip(),
        target_repo_path=repo_path,
        target_website_url=os.getenv("LEXAGENT_TARGET_WEBSITE_URL", "").strip(),
        firebase_project_id=os.getenv("LEXAGENT_FIREBASE_PROJECT_ID", "intelligent-cosine-kghtt").strip(),
        firestore_database_id=os.getenv(
            "LEXAGENT_FIRESTORE_DATABASE_ID",
            "ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34",
        ).strip(),
        free_tier_only=_bool_env("LEXAGENT_FREE_TIER_ONLY", True),
        daily_token_cap=_int_env("LEXAGENT_DAILY_TOKEN_CAP", 200_000),
        daily_request_cap=_int_env("LEXAGENT_DAILY_REQUEST_CAP", 250),
        monthly_actions_minute_cap=_int_env("LEXAGENT_MONTHLY_ACTIONS_MIN_CAP", 1_500),
        lexagent_github_repo=os.getenv("LEXAGENT_GITHUB_REPO", "ishadarinag3-png/lexagent-ai").strip(),
        cloud_workflow_file=os.getenv("LEXAGENT_CLOUD_WORKFLOW_FILE", "chief-cloud-agent.yml").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        deepseek_api_key=os.getenv("DEEPSEEK_API_KEY", "").strip(),
        deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").strip(),
        openai_compat_api_key=os.getenv("OPENAI_COMPAT_API_KEY", "").strip(),
        openai_compat_base_url=os.getenv("OPENAI_COMPAT_BASE_URL", "").strip(),
        openai_compat_model=os.getenv("OPENAI_COMPAT_MODEL", "").strip(),
        openai_compat_free_verified=_bool_env("OPENAI_COMPAT_FREE_VERIFIED", False),
        muse_ai_free_verified=_bool_env("MUSE_AI_FREE_VERIFIED", False),
        muse_ai_api_key=os.getenv("MUSE_AI_API_KEY", "").strip(),
        muse_ai_base_url=os.getenv("MUSE_AI_BASE_URL", "").strip(),
        local_llm_base_url=os.getenv("LOCAL_LLM_BASE_URL", "").strip(),
        local_llm_model=os.getenv("LOCAL_LLM_MODEL", "").strip(),
        litert_model_path=os.getenv("LITERT_MODEL_PATH", "").strip(),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_allowed_user_id=os.getenv("TELEGRAM_ALLOWED_USER_ID", "").strip(),
        telegram_webhook_secret=os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip(),
        data_dir=dd,
        state_firestore_project_id=os.getenv("LEXAGENT_STATE_FIRESTORE_PROJECT_ID", "").strip(),
        state_firestore_database_id=os.getenv("LEXAGENT_STATE_FIRESTORE_DATABASE_ID", "").strip(),
        host=os.getenv("LEXAGENT_HOST", "127.0.0.1").strip(),
        port=_int_env("LEXAGENT_PORT", 8090),
    )
    settings.assert_isolation()
    return settings
