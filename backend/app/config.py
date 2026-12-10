from functools import lru_cache
from io import StringIO
import os
from pathlib import Path
import sys

from dotenv import dotenv_values
from dotenv.parser import parse_stream
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


def resolve_bundle_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent)).resolve()
    return Path(__file__).resolve().parents[2]


def resolve_runtime_root(bundle_dir: Path | None = None) -> Path:
    override = os.environ.get("STUDY_AGENT_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if ((exe_dir / "portable.flag").exists() or (exe_dir / ".env").exists()
                or (exe_dir / "data").is_dir()) and os.access(exe_dir, os.W_OK):
            return exe_dir
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        return (base / "AI-learner").resolve()
    return (bundle_dir or resolve_bundle_dir()).resolve()


BUNDLE_DIR = resolve_bundle_dir()
ROOT_DIR = resolve_runtime_root(BUNDLE_DIR)
ENV_FILE = ROOT_DIR / ".env"
DATA_ENV_FILE = ROOT_DIR / "data" / "runtime.env"
MANAGED_ENV_KEYS = (
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEEPSEEK_MODEL",
    "DEEPSEEK_FAST_MODEL",
    "VISION_MODEL",
    "TAVILY_API_KEY",
    "ALLOW_SHARED_LLM_FALLBACK",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BUNDLE_DIR / ".env", ENV_FILE) if BUNDLE_DIR != ROOT_DIR else ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    deepseek_fast_model: str = ""
    agent_max_steps: int = Field(default=6, ge=1)
    agent_max_tool_calls: int = Field(default=12, ge=1, le=12)
    agent_deadline_seconds: float = Field(default=45.0, gt=0, allow_inf_nan=False)
    orchestrator_enabled: bool = False
    exam_mode_enabled: bool = False
    ocr_llm_fix: bool = True
    pdf_ocr_fallback: bool = True
    ocr_llm_fix_timeout: float = Field(default=8.0, ge=1, le=10)
    vision_model: str = ""
    vision_api_key: str = ""
    vision_base_url: str = ""
    vision_timeout: float = Field(default=30.0, ge=5, le=90)
    ocr_transcribe_url: str = ""
    ocr_transcribe_key: str = ""
    tavily_api_key: str = ""
    allow_shared_llm_fallback: bool = True
    chat_web_coverage_threshold: float = Field(default=0.34, ge=0.1, le=0.9)
    web_usage_daily_limit: int = Field(default=50, ge=0, le=100000)
    embeddings: str = "auto"
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    cloud_embedding_base_url: str = ""
    cloud_embedding_api_key: str = ""
    cloud_embedding_model: str = "BAAI/bge-m3"
    cloud_rerank_base_url: str = ""
    cloud_rerank_api_key: str = ""
    cloud_rerank_model: str = "BAAI/bge-reranker-v2-m3"
    hf_endpoint: str = ""
    host: str = "127.0.0.1"
    port: int = 8000
    database_url: str = "sqlite:///./data/study.db"
    default_user_id: str = "local"
    auth_enabled: bool = False
    auth_secret_key: str = ""
    auth_cookie_secure: bool = False
    auth_session_ttl_days: int = Field(default=14, ge=1, le=90)
    auth_trust_proxy: bool = False
    admin_username: str = "admin"
    admin_password: str = ""
    initial_invite_code: str = ""
    member_daily_chat_limit: int = Field(default=100, ge=1, le=10000)
    member_daily_web_limit: int = Field(default=30, ge=0, le=10000)
    category_max_depth: int = Field(default=12, ge=1, le=100)
    category_max_nodes: int = Field(default=1000, ge=1, le=10000)
    category_max_total: int = Field(default=10000, ge=1, le=100000)
    answer_key_threshold: float = Field(default=0.55, ge=0, le=1)
    # B2 每日任务完成令牌的签名密钥；为空时使用内置常量（本地单用户足够，
    # 多用户部署应在 .env 配置独立随机值）。
    task_token_secret: str = ""
    # R7 复习/今日入口收敛（docs/design/r7-entry-convergence.md）：M1 只建立
    # 开关（默认关闭），due_service 尚未接入任何 router/plan，生产行为不变。
    r7_plan_enabled: bool = False
    # 旧四入口只读兼容投影；关闭时保留原列表实现。
    r7_compat_projection: bool = False
    # F1 论文四阶段导读（docs/tasks/F1_paper_four_stage_guide.md）：默认关闭，
    # 关闭时导读三个接口返回 404，论文分析/检查题等旧行为完全不变。
    paper_guide_enabled: bool = False

    def resolved_database_url(self) -> str:
        url = make_url(self.database_url)
        if url.get_backend_name() == "sqlite" and url.database not in (None, "", ":memory:"):
            path = Path(url.database)
            if not path.is_absolute():
                path = ROOT_DIR / path
            path = path.resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            url = url.set(database=path.as_posix())
        return url.render_as_string(hide_password=False)


def mask_secret(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    if len(raw) <= 8:
        return "****"
    return f"{raw[:3]}****{raw[-4:]}"


def _write_managed_env(target: Path, managed: dict[str, str]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    existing = target.read_text(encoding="utf-8") if target.is_file() else ""
    remaining = managed.copy()
    output: list[str] = []
    for binding in parse_stream(StringIO(existing)):
        key = (binding.key or "").upper()
        if key in remaining:
            output.append(f"{key}={remaining.pop(key)}\n")
        elif key not in managed:
            output.append(binding.original.string)
    content = "".join(output)
    if content and not content.endswith("\n"):
        content += "\n"
    target.write_text(content + "".join(f"{key}={value}\n" for key, value in remaining.items()), encoding="utf-8")


def write_env_updates(updates: dict[str, str], env_path: Path | None = None,
                      *, sync_environ: bool = True) -> Path:
    managed = {key: value for key, value in updates.items() if key in MANAGED_ENV_KEYS}
    for key, value in managed.items():
        if "\r" in value or "\n" in value:
            raise ValueError(f"{key} 不能包含换行符")
    target = Path(env_path) if env_path is not None else ENV_FILE
    if env_path is None and (DATA_ENV_FILE.is_file() or (target.exists() and not os.access(target, os.W_OK))):
        target = DATA_ENV_FILE
    try:
        _write_managed_env(target, managed)
    except OSError:
        if env_path is not None or target == DATA_ENV_FILE:
            raise
        target = DATA_ENV_FILE
        _write_managed_env(target, managed)
    if sync_environ:
        for key in tuple(os.environ):
            if key.upper() in managed:
                os.environ[key] = managed[key.upper()]
    get_settings.cache_clear()
    return target


@lru_cache
def _load_settings() -> Settings:
    try:
        with DATA_ENV_FILE.open(encoding="utf-8") as stream:
            runtime_values = dotenv_values(stream=stream)
    except FileNotFoundError:
        runtime_values = {}
    overrides = {
        key.lower(): value for key, value in runtime_values.items()
        if key.upper() in MANAGED_ENV_KEYS and value is not None
    }

    env_files = [BUNDLE_DIR / ".env", ENV_FILE] if BUNDLE_DIR != ROOT_DIR else [ENV_FILE]
    while True:
        try:
            return Settings(_env_file=env_files, **overrides)
        except PermissionError as exc:
            if exc.filename is None or Path(exc.filename) not in env_files:
                raise
            env_files.remove(Path(exc.filename))


def get_settings() -> Settings:
    settings = _load_settings()
    if settings.auth_enabled:
        from .services.platform.auth_context import bound_user_id

        # Legacy callers still read default_user_id. Give them the same owner
        # as converted callers without mutating the cached desktop settings.
        user_id = bound_user_id()
        if user_id is not None and user_id != settings.default_user_id:
            return settings.model_copy(update={"default_user_id": user_id})
    return settings


get_settings.cache_clear = _load_settings.cache_clear
