"""交易域数仓构建脚本：ODS -> DWD -> DWS -> ADS（DuckDB 本地单机）。

分层说明：
- ODS：原始埋点事件（JSON Lines 读入 DuckDB，不做加工）；
- DWD：明细层，1 张事实表 + 3 张维度表；
- DWS：汇总层，按天、按「天 + 渠道」、按「天 + 类目」三张汇总表；
- ADS：应用层，指标宽表 + 漏斗 + 次日留存 + 复购。

金额口径（与对账脚本完全一致）：
- amount = price * quantity（price 为单价，quantity 为数量）；
- 金额按「分」四舍五入成整数 amount_cents 再求和，避免浮点累加误差；
- GMV = 支付事件的 amount_cents 之和；order_amount = 下单事件的 amount_cents 之和。

相较原 rtdw_data_agent 的 PySpark 版本，本实现把计算引擎替换为 DuckDB：
无需 JDK / Spark / Kafka，纯 Python 虚拟环境即可复现同一套四层建模与指标口径。
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb  # noqa: E402

import config  # noqa: E402


def _fmt(v):
    """把 DuckDB 返回值中的非 JSON 类型（如 Decimal / date）转为普通 Python 值。"""
    if isinstance(v, dict):
        return {k: _fmt(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_fmt(x) for x in v]
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if hasattr(v, "item"):
        return v.item()
    return v


def _query(con: duckdb.DuckDBPyConnection, sql: str) -> list:
    rows = con.execute(sql).fetchall()
    cols = [d[0] for d in con.description]
    return [dict(zip(cols, [_fmt(x) for x in row])) for row in rows]


def build(con: duckdb.DuckDBPyConnection) -> dict:
    """执行 ODS -> DWD -> DWS -> ADS 全链路，返回指标报告。"""
    events_path = str(config.EVENTS_FILE)

    con.execute("CREATE SCHEMA IF NOT EXISTS ods")
    con.execute("CREATE SCHEMA IF NOT EXISTS dwd")
    con.execute("CREATE SCHEMA IF NOT EXISTS dws")
    con.execute("CREATE SCHEMA IF NOT EXISTS ads")

    # ODS：原始事件，显式指定列类型，避免 JSON 推断漂移
    con.execute(
        f"""
        CREATE OR REPLACE TABLE ods.raw_events AS
        SELECT
          event_id::VARCHAR  AS event_id,
          event_type::VARCHAR AS event_type,
          user_id::VARCHAR    AS user_id,
          session_id::VARCHAR AS session_id,
          product_id::VARCHAR AS product_id,
          category_id::VARCHAR AS category_id,
          channel::VARCHAR    AS channel,
          price::DOUBLE       AS price,
          quantity::BIGINT    AS quantity,
          ts::BIGINT          AS ts,
          event_date::VARCHAR AS event_date
        FROM read_json_auto('{events_path}', format='newline_delimited')
        """
    )
    source_rows = con.execute("SELECT COUNT(*) FROM ods.raw_events").fetchone()[0]

    # DWD：事实表（派生金额字段）
    con.execute(
        """
        CREATE OR REPLACE TABLE dwd.dwd_fact_events AS
        SELECT
          *,
          price * quantity AS amount,
          FLOOR(price * quantity * 100 + 0.5)::BIGINT AS amount_cents
        FROM ods.raw_events
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE dwd.dim_product AS
        SELECT DISTINCT product_id, category_id, price FROM ods.raw_events
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE dwd.dim_user AS
        SELECT DISTINCT user_id FROM ods.raw_events
        """
    )
    con.execute(
        """
        CREATE OR REPLACE TABLE dwd.dim_channel AS
        SELECT * FROM (VALUES
          ('app', 'App'),
          ('web', 'PC官网'),
          ('h5', '移动H5'),
          ('miniprogram', '小程序')
        ) t(channel, channel_name)
        """
    )

    # DWS：按天汇总
    con.execute(
        """
        CREATE OR REPLACE TABLE dws.dws_trade_daily AS
        SELECT
          event_date,
          COUNT(DISTINCT user_id) AS uv,
          SUM(CASE WHEN event_type = 'view' THEN 1 ELSE 0 END) AS view_count,
          SUM(CASE WHEN event_type = 'click' THEN 1 ELSE 0 END) AS click_count,
          SUM(CASE WHEN event_type = 'add_cart' THEN 1 ELSE 0 END) AS add_cart_count,
          SUM(CASE WHEN event_type = 'order' THEN 1 ELSE 0 END) AS order_count,
          SUM(CASE WHEN event_type = 'pay' THEN 1 ELSE 0 END) AS pay_count,
          SUM(CASE WHEN event_type = 'order' THEN amount_cents ELSE 0 END) AS order_amount_cents,
          SUM(CASE WHEN event_type = 'pay' THEN amount_cents ELSE 0 END) AS gmv_cents
        FROM dwd.dwd_fact_events
        GROUP BY event_date
        """
    )

    # DWS：按天 + 渠道汇总
    con.execute(
        """
        CREATE OR REPLACE TABLE dws.dws_trade_channel_daily AS
        SELECT
          event_date,
          channel,
          SUM(CASE WHEN event_type = 'view' THEN 1 ELSE 0 END) AS view_count,
          COUNT(DISTINCT user_id) AS uv,
          SUM(CASE WHEN event_type = 'order' THEN 1 ELSE 0 END) AS order_count,
          SUM(CASE WHEN event_type = 'pay' THEN 1 ELSE 0 END) AS pay_count,
          SUM(CASE WHEN event_type = 'pay' THEN amount_cents ELSE 0 END) AS gmv_cents
        FROM dwd.dwd_fact_events
        GROUP BY event_date, channel
        """
    )

    # DWS：按天 + 类目汇总（为异动分析提供类目下钻维度）
    con.execute(
        """
        CREATE OR REPLACE TABLE dws.dws_trade_category_daily AS
        SELECT
          event_date,
          category_id,
          SUM(CASE WHEN event_type = 'order' THEN 1 ELSE 0 END) AS order_count,
          SUM(CASE WHEN event_type = 'pay' THEN 1 ELSE 0 END) AS pay_count,
          SUM(CASE WHEN event_type = 'pay' THEN amount_cents ELSE 0 END) AS gmv_cents
        FROM dwd.dwd_fact_events
        GROUP BY event_date, category_id
        """
    )

    # ADS：每日指标宽表
    con.execute(
        """
        CREATE OR REPLACE TABLE ads.ads_trade_daily AS
        SELECT
          event_date,
          uv,
          view_count AS pv,
          view_count,
          click_count,
          add_cart_count,
          order_count,
          pay_count,
          order_amount_cents / 100.0 AS order_amount,
          gmv_cents / 100.0 AS gmv,
          order_count * 1.0 / NULLIF(view_count, 0) AS order_conversion,
          pay_count * 1.0 / NULLIF(view_count, 0) AS pay_conversion
        FROM dws.dws_trade_daily
        """
    )

    # ADS：漏斗
    con.execute(
        """
        CREATE OR REPLACE TABLE ads.funnel AS
        SELECT event_type AS stage, COUNT(*) AS cnt
        FROM dwd.dwd_fact_events
        GROUP BY event_type
        """
    )

    # ADS：次日留存（D 天活跃用户中，D+1 天仍活跃的比例）
    con.execute(
        """
        CREATE OR REPLACE TABLE ads.retention_d1 AS
        WITH dau AS (
          SELECT DISTINCT event_date, user_id FROM dwd.dwd_fact_events
        )
        SELECT
          a.event_date,
          COUNT(DISTINCT a.user_id) AS uv,
          COUNT(DISTINCT b.user_id) AS next_day_uv,
          COUNT(DISTINCT b.user_id) * 1.0 / COUNT(DISTINCT a.user_id) AS retention_rate
        FROM dau a
        LEFT JOIN dau b
          ON a.user_id = b.user_id
         AND b.event_date = strftime(
               CAST(a.event_date AS DATE) + INTERVAL 1 DAY, '%Y-%m-%d'
             )
        GROUP BY a.event_date
        HAVING COUNT(DISTINCT b.user_id) > 0
        ORDER BY a.event_date
        """
    )

    # ADS：复购
    con.execute(
        """
        CREATE OR REPLACE TABLE ads.repurchase AS
        WITH pay AS (
          SELECT user_id, COUNT(*) AS pay_times
          FROM dwd.dwd_fact_events
          WHERE event_type = 'pay'
          GROUP BY user_id
        )
        SELECT
          COUNT(*) AS paying_users,
          SUM(CASE WHEN pay_times >= 2 THEN 1 ELSE 0 END) AS repurchase_users,
          AVG(CASE WHEN pay_times >= 2 THEN 1.0 ELSE 0.0 END) AS repurchase_rate
        FROM pay
        """
    )

    # app schema：仅暴露白名单表给 NL2SQL / Data Agent 使用
    con.execute("CREATE SCHEMA IF NOT EXISTS app")
    con.execute("CREATE OR REPLACE VIEW app.ads_trade_daily AS SELECT * FROM ads.ads_trade_daily")
    con.execute(
        "CREATE OR REPLACE VIEW app.dws_trade_channel_daily AS "
        "SELECT event_date, channel, view_count, uv, order_count, pay_count, "
        "gmv_cents / 100.0 AS gmv FROM dws.dws_trade_channel_daily"
    )
    con.execute(
        "CREATE OR REPLACE VIEW app.dws_trade_category_daily AS "
        "SELECT event_date, category_id, order_count, pay_count, "
        "gmv_cents / 100.0 AS gmv FROM dws.dws_trade_category_daily"
    )
    con.execute("CREATE OR REPLACE VIEW app.funnel AS SELECT * FROM ads.funnel")
    con.execute("CREATE OR REPLACE VIEW app.retention_d1 AS SELECT * FROM ads.retention_d1")
    con.execute("CREATE OR REPLACE VIEW app.repurchase AS SELECT * FROM ads.repurchase")

    # 落 Parquet（可选产物，体现数仓落地）
    config.PARQUET_DIR.mkdir(parents=True, exist_ok=True)
    parquet_exports = {
        "ads_trade_daily": "ads",
        "dws_trade_daily": "dws",
        "dws_trade_channel_daily": "dws",
    }
    for name, schema in parquet_exports.items():
        con.execute(
            f"COPY (SELECT * FROM {schema}.{name}) TO "
            f"'{config.PARQUET_DIR / (name + '.parquet')}' (FORMAT PARQUET)"
        )

    # 汇总成 JSON 报告（供对账脚本与下游模块使用）
    daily = _query(con, "SELECT * FROM ads.ads_trade_daily ORDER BY event_date")
    channel = _query(
        con,
        "SELECT event_date, channel, view_count, uv, order_count, pay_count, "
        "gmv_cents / 100.0 AS gmv FROM dws.dws_trade_channel_daily "
        "ORDER BY event_date, channel",
    )
    funnel_rows = _query(con, "SELECT stage, cnt FROM ads.funnel")
    funnel = {r["stage"]: r["cnt"] for r in funnel_rows}
    stages = ["view", "click", "add_cart", "order", "pay"]
    view = funnel.get("view", 0)
    click = funnel.get("click", 0)
    add_cart = funnel.get("add_cart", 0)
    order = funnel.get("order", 0)
    pay = funnel.get("pay", 0)
    funnel_report = {
        "view_count": view,
        "click_count": click,
        "add_cart_count": add_cart,
        "order_count": order,
        "pay_count": pay,
        "click_rate": click / view if view else 0.0,
        "add_cart_rate": add_cart / click if click else 0.0,
        "order_rate": order / add_cart if add_cart else 0.0,
        "pay_rate": pay / order if order else 0.0,
    }
    retention = _query(con, "SELECT * FROM ads.retention_d1 ORDER BY event_date")
    repurchase = _query(con, "SELECT * FROM ads.repurchase")[0]

    report = {
        "source_rows": source_rows,
        "daily": daily,
        "channel_daily": channel,
        "funnel": funnel_report,
        "retention_d1": retention,
        "repurchase": repurchase,
    }
    return report


def main() -> None:
    config.WAREHOUSE_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(config.DUCKDB_FILE))
    try:
        report = build(con)
    finally:
        con.close()

    config.ADS_REPORT.parent.mkdir(parents=True, exist_ok=True)
    config.ADS_REPORT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"source_rows={report['source_rows']}")
    print(f"ADS report written: {config.ADS_REPORT}")


if __name__ == "__main__":
    main()
