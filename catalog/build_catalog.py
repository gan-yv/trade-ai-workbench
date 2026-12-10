"""数据资产目录 + 数据血缘：从 DuckDB 元数据与语义层自动生成。

产出：
- data/catalog/assets.json：表、字段、指标的统一目录；
- data/catalog/lineage.json：表级血缘（ODS->DWD->DWS->ADS）与指标级血缘。
"""

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb  # noqa: E402

import config  # noqa: E402

TABLE_DESC = {
    "ods.raw_events": ("ODS", "原始埋点事件（view/click/add_cart/order/pay）"),
    "dwd.dwd_fact_events": ("DWD", "事件明细事实表（含 amount / amount_cents）"),
    "dwd.dim_product": ("DWD", "商品维度表（商品 -> 类目、单价）"),
    "dwd.dim_user": ("DWD", "用户维度表"),
    "dwd.dim_channel": ("DWD", "渠道维度表（channel -> channel_name）"),
    "dws.dws_trade_daily": ("DWS", "按天交易汇总"),
    "dws.dws_trade_channel_daily": ("DWS", "按天 + 渠道交易汇总"),
    "dws.dws_trade_category_daily": ("DWS", "按天 + 类目交易汇总（异动下钻）"),
    "ads.ads_trade_daily": ("ADS", "每日指标宽表（GMV/UV/PV/转化率）"),
    "ads.funnel": ("ADS", "全量行为漏斗"),
    "ads.retention_d1": ("ADS", "次日留存"),
    "ads.repurchase": ("ADS", "复购指标"),
}

TABLE_LINEAGE = [
    ("ods.raw_events", "dwd.dwd_fact_events", "清洗派生"),
    ("ods.raw_events", "dwd.dim_product", "维度抽取"),
    ("ods.raw_events", "dwd.dim_user", "维度抽取"),
    ("dwd.dwd_fact_events", "dws.dws_trade_daily", "按天聚合"),
    ("dwd.dwd_fact_events", "dws.dws_trade_channel_daily", "按天+渠道聚合"),
    ("dwd.dwd_fact_events", "dws.dws_trade_category_daily", "按天+类目聚合"),
    ("dws.dws_trade_daily", "ads.ads_trade_daily", "指标计算"),
    ("dwd.dwd_fact_events", "ads.funnel", "漏斗聚合"),
    ("dwd.dwd_fact_events", "ads.retention_d1", "留存计算"),
    ("dwd.dwd_fact_events", "ads.repurchase", "复购计算"),
]

METRIC_SOURCE = {
    "gmv": ("ads.ads_trade_daily", "gmv"),
    "uv": ("ads.ads_trade_daily", "uv"),
    "pv": ("ads.ads_trade_daily", "pv"),
    "order_count": ("ads.ads_trade_daily", "order_count"),
    "pay_count": ("ads.ads_trade_daily", "pay_count"),
    "conversion": ("ads.ads_trade_daily", "pay_conversion"),
    "retention": ("ads.retention_d1", "retention_rate"),
    "repurchase": ("ads.repurchase", "repurchase_rate"),
}


def load_column_descriptions() -> dict:
    metrics = json.loads(config.METRICS_FILE.read_text(encoding="utf-8"))
    desc = {}
    for table, info in metrics["tables"].items():
        for col, text in info["columns"].items():
            desc[f"{table}.{col}"] = text
    return desc


def build_assets() -> dict:
    col_desc = load_column_descriptions()
    con = duckdb.connect(str(config.DUCKDB_FILE), read_only=True)
    try:
        rows = con.execute(
            "SELECT table_schema, table_name, column_name, data_type "
            "FROM information_schema.columns "
            "WHERE table_schema IN ('ods','dwd','dws','ads') "
            "ORDER BY table_schema, table_name, ordinal_position"
        ).fetchall()
    finally:
        con.close()

    tables = {}
    for schema, table, column, dtype in rows:
        full = f"{schema}.{table}"
        layer, desc = TABLE_DESC.get(full, ("", "—"))
        rec = tables.setdefault(
            full,
            {"schema": schema, "name": table, "layer": layer, "description": desc, "columns": []},
        )
        rec["columns"].append(
            {
                "name": column,
                "type": dtype,
                "description": col_desc.get(f"{table}.{column}", "—"),
            }
        )

    metrics = json.loads(config.METRICS_FILE.read_text(encoding="utf-8"))
    metric_list = []
    for key, info in metrics["metrics"].items():
        src_table, src_col = METRIC_SOURCE.get(key, ("", ""))
        metric_list.append(
            {
                "key": key,
                "name": info["name"],
                "aliases": info["aliases"],
                "definition": info["definition"],
                "source": f"{src_table}.{src_col}" if src_table else "",
            }
        )

    return {
        "project": "交易域 AI 业务工作台",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "tables": [tables[k] for k in sorted(tables)],
        "metrics": metric_list,
    }


def build_lineage(assets: dict) -> dict:
    table_ids = {t["schema"] + "." + t["name"] for t in assets["tables"]}
    nodes = []
    for t in assets["tables"]:
        nodes.append(
            {
                "id": f"{t['schema']}.{t['name']}",
                "type": "table",
                "layer": t["layer"],
                "label": t["name"],
            }
        )
    for m in assets["metrics"]:
        nodes.append(
            {"id": f"metric.{m['key']}", "type": "metric", "layer": "SEMANTIC", "label": m["name"]}
        )

    edges = [
        {"source": s, "target": t, "type": rel}
        for s, t, rel in TABLE_LINEAGE
        if s in table_ids and t in table_ids
    ]
    for m in assets["metrics"]:
        src = m["source"]
        if src and src in table_ids:
            edges.append({"source": src, "target": f"metric.{m['key']}", "type": "口径定义"})

    return {
        "project": "交易域 AI 业务工作台",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "nodes": nodes,
        "edges": edges,
    }


def main() -> None:
    config.CATALOG_DIR.mkdir(parents=True, exist_ok=True)
    assets = build_assets()
    lineage = build_lineage(assets)
    config.ASSETS_FILE.write_text(
        json.dumps(assets, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    config.LINEAGE_FILE.write_text(
        json.dumps(lineage, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"资产目录: {len(assets['tables'])} 张表, {len(assets['metrics'])} 个指标")
    print(f"血缘: {len(lineage['nodes'])} 节点, {len(lineage['edges'])} 条边")
    print(f"written: {config.ASSETS_FILE}")
    print(f"written: {config.LINEAGE_FILE}")


if __name__ == "__main__":
    main()
