"""交易域 AI 业务工作台统一配置模块。

集中管理项目路径与 LLM 配置（从环境变量或根目录 .env 读取）。

安全约定：
- API Key 只存在环境变量或项目根目录的 .env 中；
- .env 已被 .gitignore 忽略，不会提交到 GitHub。
"""

import os
from pathlib import Path

# ===================== 路径配置 =====================
PROJECT_ROOT = Path(__file__).resolve().parent

DATA_DIR = PROJECT_ROOT / "data"
EVENTS_FILE = DATA_DIR / "events" / "events.jsonl"
WAREHOUSE_DIR = DATA_DIR / "warehouse"
DUCKDB_FILE = WAREHOUSE_DIR / "trade.duckdb"
PARQUET_DIR = WAREHOUSE_DIR / "parquet"
ADS_REPORT = WAREHOUSE_DIR / "report" / "ads_metrics.json"

METRICS_FILE = PROJECT_ROOT / "semantic" / "metrics.json"

CATALOG_DIR = DATA_DIR / "catalog"
ASSETS_FILE = CATALOG_DIR / "assets.json"
LINEAGE_FILE = CATALOG_DIR / "lineage.json"

KB_DIR = DATA_DIR / "kb"
KB_INDEX_FILE = KB_DIR / "index.json"

REPORT_DIR = DATA_DIR / "report"
ANOMALY_FILE = REPORT_DIR / "anomaly_report.json"
DAILY_REPORT = REPORT_DIR / "daily_report.md"

KNOWLEDGE_DIR = PROJECT_ROOT / "docs" / "knowledge"

# ===================== LLM 提供商预设 =====================
LLM_PROVIDERS = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "env_keys": ["LLM_API_KEY", "DEEPSEEK_API_KEY"],
    },
    "qwen": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "env_keys": ["LLM_API_KEY", "DASHSCOPE_API_KEY", "QWEN_API_KEY"],
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "env_keys": ["LLM_API_KEY", "OPENAI_API_KEY"],
    },
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "model": "qwen2.5:7b",
        "env_keys": [],
    },
}

_ENV_FILE = PROJECT_ROOT / ".env"


def _load_env_file(path: Path) -> None:
    """极简 .env 解析：读取 KEY=VALUE 行，不覆盖已存在的环境变量。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def _first_env(keys: list) -> str:
    """返回第一个非空的同名环境变量值。"""
    for key in keys:
        value = os.environ.get(key)
        if value:
            return value
    return ""


def get_llm_config() -> dict:
    """返回 LLM 配置：provider / base_url / api_key / model。"""
    _load_env_file(_ENV_FILE)
    provider = os.environ.get("LLM_PROVIDER", "").strip().lower() or "deepseek"
    preset = LLM_PROVIDERS.get(provider, LLM_PROVIDERS["deepseek"])
    return {
        "provider": provider,
        "base_url": os.environ.get("LLM_BASE_URL", preset["base_url"]),
        "api_key": _first_env(preset["env_keys"]),
        "model": os.environ.get("LLM_MODEL", preset["model"]),
    }
