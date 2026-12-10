"""NL2SQL 引擎：自然语言 -> 只读 SQL -> 执行返回结果（DuckDB 只读连接）。

安全设计：
- 只允许 SELECT / WITH 查询，拒绝 INSERT/UPDATE/DELETE/DROP 等写语句；
- 以只读模式打开 DuckDB，并把 search_path 限定到 app schema（仅白名单表）；
- 引用白名单之外的任何表都会被拒绝；
- 语法/执行失败时最多重试一次，把错误信息反馈给 LLM 修正。

离线降级：未配置 LLM API Key 时，对少量常见问法用内置模板直接回答，
保证核心链路可离线演示；其余问题返回明确提示。
"""

import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb  # noqa: E402

import config  # noqa: E402

FORBIDDEN_WORDS = [
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE",
    "ATTACH", "DETACH", "PRAGMA", "REPLACE", "GRANT", "REVOKE",
]

# (正则, 模板 SQL)：离线演示用，仅覆盖最常见问法
OFFLINE_TEMPLATES = [
    (r"GMV.*(总和|一共|总共|合计)|(总和|一共|总共|合计).*GMV", "SELECT SUM(gmv) AS total_gmv FROM ads_trade_daily"),
    (r"昨天|最近一天|最后一天", "SELECT event_date, gmv FROM ads_trade_daily ORDER BY event_date DESC LIMIT 1"),
    (r"GMV.*最高|最高.*GMV", "SELECT event_date, gmv FROM ads_trade_daily ORDER BY gmv DESC LIMIT 1"),
    (r"GMV.*最低|最低.*GMV", "SELECT event_date, gmv FROM ads_trade_daily ORDER BY gmv ASC LIMIT 1"),
    (r"整体.*浏览|浏览数", "SELECT cnt FROM funnel WHERE stage='view'"),
    (r"整体.*支付|支付数|支付订单", "SELECT SUM(pay_count) FROM ads_trade_daily"),
    (r"复购率", "SELECT repurchase_rate FROM repurchase"),
    (r"平均.*UV|UV.*平均", "SELECT AVG(uv) FROM ads_trade_daily"),
]


def load_metrics() -> dict:
    return json.loads(config.METRICS_FILE.read_text(encoding="utf-8"))


def get_schema(allowed_tables: list) -> str:
    """读取 app schema 白名单表的列定义，拼成 schema 文本。"""
    con = duckdb.connect(str(config.DUCKDB_FILE), read_only=True)
    try:
        rows = con.execute(
            "SELECT table_name, column_name, data_type "
            "FROM information_schema.columns "
            "WHERE table_schema = 'app' "
            "ORDER BY table_name, ordinal_position"
        ).fetchall()
    finally:
        con.close()

    ddl_lines = {}
    for table, column, dtype in rows:
        if table in allowed_tables:
            ddl_lines.setdefault(table, []).append(f"{column} {dtype}")
    return "\n".join(
        f"CREATE TABLE {t} (\n  " + ",\n  ".join(cols) + "\n)"
        for t, cols in ddl_lines.items()
    )


def build_messages(question: str, metrics: dict, schema: str) -> list:
    table_desc = "\n".join(
        f"- {name}: {info['description']}；字段：{info['columns']}"
        for name, info in metrics["tables"].items()
    )
    metric_desc = "\n".join(
        f"- {info['name']}({'/'.join(info['aliases'])}): {info['definition']}"
        for info in metrics["metrics"].values()
    )
    system = f"""你是资深数据分析 SQL 专家。请把用户的问题转换成一条 DuckDB SQL。

规则：
1. 只输出一条 SQL，不要任何解释、不要 markdown 代码块、不要分号。
2. 只允许 SELECT 或 WITH 开头的只读查询，禁止写操作。
3. 只能查询以下白名单表，表名不要加 schema 前缀。
4. 如果问题与数据查询无关、或无法用白名单表回答，只输出大写 NA，不要编造 SQL。

表结构：
{schema}

表与字段说明：
{table_desc}

指标口径：
{metric_desc}

示例：
问：2026-12-05 的 GMV 是多少
答：SELECT gmv FROM ads_trade_daily WHERE event_date='2026-12-05'
问：GMV 最高的是哪天
答：SELECT event_date FROM ads_trade_daily ORDER BY gmv DESC LIMIT 1
问：整体浏览数
答：SELECT cnt FROM funnel WHERE stage='view'
问：你好呀
答：NA
"""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ]


def chat(messages: list, cfg: dict) -> str:
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": 0,
        "max_tokens": 600,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")[:300]
        raise RuntimeError(f"LLM HTTP {exc.code}: {body}") from exc


def extract_sql(text: str) -> str:
    text = text.strip()
    if "```" in text:
        for part in text.split("```"):
            part = part.strip()
            if part.lower().startswith("sql"):
                part = part[3:].strip()
            if re.match(r"^(SELECT|WITH)\b", part, re.IGNORECASE):
                return part.rstrip(";")
    match = re.search(r"\b(SELECT|WITH)\b", text, re.IGNORECASE)
    if match:
        return text[match.start():].strip().rstrip(";")
    return text.rstrip(";")


def validate_sql(sql: str) -> None:
    upper = sql.upper()
    for word in FORBIDDEN_WORDS:
        if re.search(rf"\b{word}\b", upper):
            raise ValueError(f"包含禁止关键字: {word}")
    if not re.match(r"^\s*(SELECT|WITH)\b", sql, re.IGNORECASE):
        raise ValueError("只允许 SELECT/WITH 查询")
    statements = [s for s in sql.split(";") if s.strip()]
    if len(statements) > 1:
        raise ValueError("只允许一条 SQL")


def validate_tables(sql: str, allowed_tables: set) -> None:
    """校验 SQL 引用的表都在白名单内（容忍带 app. 前缀的写法）。"""
    referenced = re.findall(
        r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_.]*)", sql, re.IGNORECASE
    )
    for ref in referenced:
        name = ref.lower()
        if "." in name:
            schema, table = name.split(".", 1)
            candidate = table if schema == "app" else name
        else:
            candidate = name
        if candidate not in allowed_tables:
            raise ValueError(f"引用了白名单之外的表: {ref}")


def run_query(sql: str, allowed_tables: list) -> tuple:
    validate_sql(sql)
    allowed = set(allowed_tables)
    validate_tables(sql, allowed)
    con = duckdb.connect(str(config.DUCKDB_FILE), read_only=True)
    try:
        con.execute("SET search_path='app'")
        cursor = con.execute(sql)
        columns = [d[0] for d in cursor.description] if cursor.description else []
        rows = cursor.fetchall()
        return columns, [list(row) for row in rows]
    finally:
        con.close()


def offline_sql(question: str) -> str:
    for pattern, sql in OFFLINE_TEMPLATES:
        if re.search(pattern, question):
            return sql
    return ""


def ask(question: str) -> tuple:
    metrics = load_metrics()
    allowed_tables = list(metrics["tables"].keys())
    cfg = config.get_llm_config()

    if not cfg["api_key"]:
        sql = offline_sql(question)
        if not sql:
            raise ValueError(
                "未配置 LLM API Key，且该问题不在离线模板内。"
                "请设置 LLM_API_KEY（见 .env.example）后重试。"
            )
        columns, rows = run_query(sql, allowed_tables)
        return sql, columns, rows

    schema = get_schema(allowed_tables)
    messages = build_messages(question, metrics, schema)
    last_text = ""
    for attempt in range(2):
        last_text = chat(messages, cfg)
        sql = extract_sql(last_text)
        if sql.strip().upper() == "NA":
            raise ValueError("无法回答：问题与数据查询无关，请换个具体的指标问题")
        try:
            columns, rows = run_query(sql, allowed_tables)
            return sql, columns, rows
        except Exception as exc:  # noqa: BLE001
            if attempt == 1:
                raise
            messages.append({"role": "assistant", "content": last_text})
            messages.append(
                {"role": "user", "content": f"上面的 SQL 执行报错：{exc}。请修正后只输出一条 SQL。"}
            )
    raise RuntimeError("unreachable")


if __name__ == "__main__":
    question = sys.argv[1] if len(sys.argv) > 1 else "整体浏览数"
    sql, columns, rows = ask(question)
    print("SQL:", sql)
    print("列:", columns)
    for row in rows:
        print(row)
