from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    orchestrator_enabled: bool = False
    exam_mode_enabled: bool = False
    ocr_llm_fix: bool = True
    pdf_ocr_fallback: bool = True
    ocr_llm_fix_timeout: float = Field(default=8.0, ge=1, le=10)
    vision_model: str = ""
    vision_api_key: str = ""
    vision_base_url: str = ""
    vision_timeout: float = Field(default=30.0, ge=5, le=90)
    tavily_api_key: str = ""
    chat_web_coverage_threshold: float = Field(default=0.34, ge=0.1, le=0.9)
    web_usage_daily_limit: int = Field(default=50, ge=0, le=100000)
    embeddings: str = "auto"
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    hf_endpoint: str = ""
    host: str = "127.0.0.1"
    port: int = 8000
    database_url: str = "sqlite:///./data/study.db"
    default_user_id: str = "local"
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
