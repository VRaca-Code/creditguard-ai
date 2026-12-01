"""Runtime configuration, read from environment variables.

Startup errors (raised by ``Settings.validate``) are deliberate: the spec makes
some combinations illegal, for example the mock validator in production.
"""
from __future__ import annotations

import os
import math
from dataclasses import dataclass, field


def _admin_tokens(raw: str) -> dict:
    """POLICY_ADMIN_TOKENS="alice:token1,bob:token2" -> {"token1": "alice", "token2": "bob"}."""
    out = {}
    for pair in filter(None, (p.strip() for p in raw.split(","))):
        who, _, tok = pair.partition(":")
        if who and tok:
            out[tok] = who
    return out


# OpenAI is the primary live provider. gpt-6.2-sol is the proposed initial model: it is listed in OpenAI's
# model documentation, but its compatibility with CreditGuard has not been verified by a live run. Override
# it with LLM_MODEL. Anthropic remains the alternative.
PRIMARY_LIVE_PROVIDER = "langchain_openai"
DEFAULT_OPENAI_MODEL = "gpt-6.2-sol"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
DETERMINISTIC_MODEL = "deterministic-offline-v1"


def _default_model(provider: str) -> str:
    return {"anthropic": DEFAULT_ANTHROPIC_MODEL, "langchain_anthropic": DEFAULT_ANTHROPIC_MODEL,
            "langchain_openai": DEFAULT_OPENAI_MODEL, "openai_compatible": DEFAULT_OPENAI_MODEL,
            }.get(provider.strip().lower(), DETERMINISTIC_MODEL)


class ConfigError(RuntimeError):
    """A configuration that CreditGuard must refuse to start with."""


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}



VALIDATOR_MODES = ("not_performed", "mock", "real")


def normalise_validator_mode(value: str | None) -> str:
    """NOT_PERFORMED (standalone default), MOCK (development and regression only), REAL (future UAAS)."""
    v = (value or "not_performed").strip().lower().replace("-", "_")
    return "not_performed" if v in ("none", "not_performed", "off", "standalone") else v

@dataclass
class Settings:
    app_env: str = "development"  # development | staging | production
    # Interface A (POST /uaas/invoke)
    uaas_test_endpoint: bool = True
    uaas_invoke_token: str | None = None  # credential CreditGuard issues to UAAS
    invoke_timeout_s: float = 120.0
    include_structured_report: bool = True
    # Interface B (CreditGuard -> UAAS /api/v1/validate)
    validator_mode: str = "not_performed"  # not_performed (standalone default) | mock (dev/regression) | real (future UAAS)
    uaas_validate_url: str = "http://uaas-backend:8080/api/v1/validate"
    uaas_validate_token: str | None = None  # credential UAAS issues to CreditGuard
    validate_timeout_s: float = 60.0
    validate_async: bool = False  # 202 + polling; later UAAS version
    validate_poll_interval_s: float = 2.0
    max_agent_retries: int = 2
    # Underwriter-facing API
    api_token: str | None = None
    db_path: str = "creditguard.sqlite3"  # or DATABASE_URL=postgresql://... (primary business database)
    durable_workflow: bool = True          # persist agent stage state (no replay, no repeated LLM/tool calls)
    embedding_provider: str = "hashing"   # hashing (local, labelled) | openai (LangChain OpenAIEmbeddings)
    # LLM
    llm_provider: str = "deterministic"  # code default for regression tests; live: langchain_openai (primary) | langchain_anthropic | anthropic | openai_compatible
    llm_model: str = "deterministic-offline-v1"
    llm_temperature: float = 0.0
    llm_timeout_s: float = 120.0
    llm_reasoning_effort: str | None = None
    llm_extraction: str = "fallback"  # fallback: model reads only what the rule reader missed | always | off
    llm_max_tool_steps: int = 12
    fx_rates_file: str | None = None
    organisation_id: str = "demo-org"
    default_policy_id: str | None = None  # None: the approved policy in effect for the organisation
    seed_demo_policy: bool = True          # registers and approves synthetic CP-1; never in production
    policy_admin_tokens: dict = field(default_factory=dict)  # token -> administrator identity
    reviewer_tokens: dict = field(default_factory=dict)      # token -> reviewer identity (AUTH_MODE=legacy only)
    trusted_validator_names: tuple = ("UAAS",)
    supported_validator_versions: tuple = ()                 # e.g. ("0.2.0",); required for real validation  # approved FX rates (JSON list); none by default, so no conversion happens
    loop_limit_per_tool: int = 10
    # Orchestration (Phase 3): auto = LangGraph when installed, otherwise the legacy graph
    orchestrator: str = "auto"                 # auto | langgraph | legacy
    checkpointer: str = "memory"               # memory | sqlite | postgres (LangGraph case workflow)
    checkpoint_path: str = "creditguard-checkpoints.sqlite3"
    checkpoint_database_url: str | None = None  # postgresql://... for CHECKPOINTER=postgres
    node_timeout_s: float = 300.0              # per LangGraph node (async nodes)
    # Identity (security/identity.py): legacy | demo | oidc; production requires oidc
    portfolio_mode: bool = False
    portfolio_daily_limit: int = 20
    portfolio_concurrent_limit: int = 1
    portfolio_llm_attempt_limit: int = 12
    portfolio_max_output_tokens: int = 4096
    auth_mode: str = "legacy"
    oidc_issuer: str = "http://localhost:8000/oidc"
    oidc_audience: str = "creditguard"
    oidc_jwks_file: str | None = None
    oidc_jwks_url: str | None = None
    oidc_org_claim: str = "org"
    oidc_roles_claim: str = "roles"
    demo_key_path: str = "creditguard-demo-signing-key.pem"
    # Request controls (security/controls.py)
    max_request_bytes: int = 30 * 1024 * 1024
    rate_limit_per_minute: int = 600
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "Settings":
        app_env = os.environ.get("APP_ENV", "development").strip().lower()
        s = cls(
            app_env=app_env,
            # Off in production unless explicitly enabled; on elsewhere.
            uaas_test_endpoint=_bool("UAAS_TEST_ENDPOINT", app_env != "production"),
            uaas_invoke_token=os.environ.get("CREDITGUARD_UAAS_TOKEN") or None,
            invoke_timeout_s=float(os.environ.get("UAAS_INVOKE_TIMEOUT_S", "120")),
            include_structured_report=_bool("UAAS_INCLUDE_STRUCTURED_REPORT", True),
            validator_mode=normalise_validator_mode(os.environ.get("VALIDATOR_MODE", "not_performed")),
            uaas_validate_url=os.environ.get("UAAS_VALIDATE_URL", cls.uaas_validate_url),
            uaas_validate_token=os.environ.get("UAAS_VALIDATE_TOKEN") or None,
            validate_timeout_s=float(os.environ.get("UAAS_VALIDATE_TIMEOUT_S", "60")),
            validate_async=_bool("UAAS_VALIDATE_ASYNC", False),
            max_agent_retries=int(os.environ.get("MAX_AGENT_RETRIES", "2")),
            api_token=os.environ.get("CREDITGUARD_API_TOKEN") or None,
            # DATABASE_URL=postgresql://... selects PostgreSQL, the primary business database
            db_path=os.environ.get("DATABASE_URL") or os.environ.get("CREDITGUARD_DB_PATH", "creditguard.sqlite3"),
            embedding_provider=os.environ.get("EMBEDDING_PROVIDER", "hashing"),
            llm_provider=os.environ.get("LLM_PROVIDER", "deterministic").strip().lower(),
            llm_model=os.environ.get("LLM_MODEL") or _default_model(os.environ.get("LLM_PROVIDER", "deterministic")),
            llm_temperature=float(os.environ.get("LLM_TEMPERATURE", "0")),
            llm_timeout_s=float(os.environ.get("LLM_TIMEOUT_S", "120")),
            llm_reasoning_effort=os.environ.get("LLM_REASONING_EFFORT", "").strip().lower() or None,
            llm_extraction=os.environ.get("LLM_EXTRACTION", "fallback").strip().lower(),
            llm_max_tool_steps=int(os.environ.get("LLM_MAX_TOOL_STEPS", "12")),
            fx_rates_file=os.environ.get("FX_RATES_FILE") or None,
            organisation_id=os.environ.get("ORGANISATION_ID", "demo-org"),
            default_policy_id=os.environ.get("DEFAULT_POLICY_ID") or None,
            seed_demo_policy=_bool("SEED_DEMO_POLICY", app_env != "production"),
            policy_admin_tokens=_admin_tokens(os.environ.get("POLICY_ADMIN_TOKENS", "")),
            reviewer_tokens=_admin_tokens(os.environ.get("REVIEWER_TOKENS", "")),
            trusted_validator_names=tuple(filter(None, os.environ.get("UAAS_TRUSTED_NAMES", "UAAS").split(","))),
            supported_validator_versions=tuple(filter(None, os.environ.get("UAAS_SUPPORTED_VERSIONS", "").split(","))),
            orchestrator=os.environ.get("ORCHESTRATOR", "auto").strip().lower(),
            checkpointer=os.environ.get("CHECKPOINTER", "memory").strip().lower(),
            checkpoint_path=os.environ.get("CHECKPOINT_PATH", "creditguard-checkpoints.sqlite3"),
            checkpoint_database_url=os.environ.get("CHECKPOINT_DATABASE_URL") or None,
            node_timeout_s=float(os.environ.get("NODE_TIMEOUT_S", "300")),
            portfolio_mode=_bool("PORTFOLIO_MODE", False),
            portfolio_daily_limit=int(os.getenv("PORTFOLIO_DAILY_LIMIT", "20")),
            portfolio_concurrent_limit=int(os.getenv("PORTFOLIO_CONCURRENT_LIMIT", "1")),
            portfolio_llm_attempt_limit=int(os.getenv("PORTFOLIO_LLM_ATTEMPT_LIMIT", "12")),
            portfolio_max_output_tokens=int(os.getenv("PORTFOLIO_MAX_OUTPUT_TOKENS", "4096")),
            auth_mode=os.environ.get("AUTH_MODE", "legacy").strip().lower(),
            oidc_issuer=os.environ.get("OIDC_ISSUER", "http://localhost:8000/oidc").rstrip("/"),
            oidc_audience=os.environ.get("OIDC_AUDIENCE", "creditguard"),
            oidc_jwks_file=os.environ.get("OIDC_JWKS_FILE") or None,
            oidc_jwks_url=os.environ.get("OIDC_JWKS_URL") or None,
            oidc_org_claim=os.environ.get("OIDC_ORG_CLAIM", "org"),
            oidc_roles_claim=os.environ.get("OIDC_ROLES_CLAIM", "roles"),
            demo_key_path=os.environ.get("DEMO_SIGNING_KEY_PATH", "creditguard-demo-signing-key.pem"),
            max_request_bytes=int(os.environ.get("MAX_REQUEST_BYTES", str(30 * 1024 * 1024))),
            rate_limit_per_minute=int(os.environ.get("RATE_LIMIT_PER_MINUTE", "600")),
        )
        return s

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def fault_injection_allowed(self) -> bool:
        return not self.is_production and not self.portfolio_mode

    def validate(self) -> None:
        if self.portfolio_mode:
            for name in (
                "portfolio_daily_limit",
                "portfolio_concurrent_limit",
                "portfolio_llm_attempt_limit",
                "portfolio_max_output_tokens",
            ):
                value = getattr(self, name)
                if type(value) is not int or value < 1:
                    raise ConfigError(f"{name} must be a positive integer")
            if self.app_env != "staging":
                raise ConfigError("PORTFOLIO_MODE requires APP_ENV=staging")
            if self.auth_mode != "demo":
                raise ConfigError("PORTFOLIO_MODE requires AUTH_MODE=demo")
            if self.validator_mode != "not_performed":
                raise ConfigError("PORTFOLIO_MODE requires VALIDATOR_MODE=not_performed")
            if self.uaas_test_endpoint:
                raise ConfigError("PORTFOLIO_MODE requires UAAS_TEST_ENDPOINT=false")
            if self.orchestrator != "langgraph":
                raise ConfigError("PORTFOLIO_MODE requires ORCHESTRATOR=langgraph")
            if self.embedding_provider != "hashing":
                raise ConfigError("PORTFOLIO_MODE requires EMBEDDING_PROVIDER=hashing")
            if self.llm_provider not in ("deterministic", "langchain_openai"):
                raise ConfigError("PORTFOLIO_MODE requires an approved LLM provider")
            if not self.durable_workflow:
                raise ConfigError("PORTFOLIO_MODE requires durable workflow persistence")

        if self.app_env not in {"development", "staging", "production"}:
            raise ConfigError(f"APP_ENV must be development, staging or production, got {self.app_env!r}")
        if self.validator_mode not in VALIDATOR_MODES:
            raise ConfigError(f"VALIDATOR_MODE must be not_performed, mock or real, got {self.validator_mode!r}")
        if self.is_production and self.validator_mode == "mock":
            raise ConfigError("VALIDATOR_MODE=mock is not allowed with APP_ENV=production")
        if self.validator_mode == "real" and not self.uaas_validate_token:
            raise ConfigError("VALIDATOR_MODE=real needs UAAS_VALIDATE_TOKEN")
        if self.uaas_test_endpoint and not self.uaas_invoke_token:
            raise ConfigError(
                "The UAAS test endpoint is enabled but CREDITGUARD_UAAS_TOKEN is not set; "
                "set it, or set UAAS_TEST_ENDPOINT=false"
            )
        providers = {"deterministic", "anthropic", "openai_compatible", "langchain_anthropic", "langchain_openai"}
        if self.llm_provider not in providers:
            raise ConfigError(f"LLM_PROVIDER must be one of {', '.join(sorted(providers))}, got {self.llm_provider!r}")
        if self.llm_provider in ("anthropic", "langchain_anthropic") and not os.environ.get("ANTHROPIC_API_KEY"):
            raise ConfigError(f"LLM_PROVIDER={self.llm_provider} needs ANTHROPIC_API_KEY (live execution never falls back to the deterministic provider)")
        if self.llm_provider in ("openai_compatible", "langchain_openai") and not os.environ.get("OPENAI_API_KEY"):
            raise ConfigError(f"LLM_PROVIDER={self.llm_provider} needs OPENAI_API_KEY (and OPENAI_BASE_URL for non-OpenAI hosts); "
                              "live execution never falls back to the deterministic provider")
        if not math.isfinite(self.llm_timeout_s) or self.llm_timeout_s <= 0:
            raise ConfigError("LLM_TIMEOUT_S must be finite and positive")
        if self.llm_reasoning_effort not in {None, "medium"}:
            raise ConfigError("LLM_REASONING_EFFORT must be empty or medium")
        if self.llm_reasoning_effort is not None:
            from .llm import openai_fixed_temperature

            if self.llm_provider != "langchain_openai" or not openai_fixed_temperature("openai", self.llm_model):
                raise ConfigError("LLM_REASONING_EFFORT requires a LangChain OpenAI reasoning model")
        if self.llm_extraction not in {"fallback", "always", "off"}:
            raise ConfigError("LLM_EXTRACTION must be fallback, always or off")
        # production reviewers are authenticated by the identity provider (AUTH_MODE=oidc, checked below)
        if self.is_production and not self.supported_validator_versions:
            raise ConfigError("UAAS_SUPPORTED_VERSIONS is required in production")
        if self.is_production and self.seed_demo_policy:
            raise ConfigError("SEED_DEMO_POLICY is not allowed with APP_ENV=production")
        if self.is_production and not self.api_token:
            raise ConfigError("CREDITGUARD_API_TOKEN is required in production")
        if self.orchestrator not in {"auto", "langgraph", "legacy"}:
            raise ConfigError("ORCHESTRATOR must be auto, langgraph or legacy")
        if self.orchestrator == "langgraph":
            from .orchestration import langgraph_available

            if not langgraph_available():
                raise ConfigError("ORCHESTRATOR=langgraph but LangGraph is not installed: "
                                  "pip install -r requirements-langgraph.txt")
        if self.auth_mode not in {"legacy", "demo", "oidc"}:
            raise ConfigError("AUTH_MODE must be legacy, demo or oidc")
        if self.is_production and self.auth_mode != "oidc":
            raise ConfigError("production requires AUTH_MODE=oidc (an external identity provider)")
        if self.auth_mode == "oidc" and not (self.oidc_jwks_file or self.oidc_jwks_url):
            raise ConfigError("AUTH_MODE=oidc needs OIDC_JWKS_FILE or OIDC_JWKS_URL")
        if self.checkpointer not in {"memory", "sqlite", "postgres"}:
            raise ConfigError("CHECKPOINTER must be memory, sqlite or postgres")
        if self.checkpointer == "postgres" and not self.checkpoint_database_url:
            raise ConfigError("CHECKPOINTER=postgres needs CHECKPOINT_DATABASE_URL")
        if self.max_agent_retries < 0:
            raise ConfigError("MAX_AGENT_RETRIES must be >= 0")
