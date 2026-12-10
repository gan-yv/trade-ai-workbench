"""异动分析：GMV 环比 / 同比波动检测 + 渠道 / 类目下钻贡献度归因。

口径：
- 环比 dod = (当日 - 前一日) / 前一日；
- 同比 wow = (当日 - 7 天前) / 7 天前（数据不足 7 天时跳过）；
- 命中阈值：|dod| > 20% 或 |wow| > 20%；
- 贡献度 = 维度当日增量 / 总量当日增量（符号一致），按绝对值排序取 Top。
"""

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb  # noqa: E402

import config  # noqa: E402

THRESHOLD = 0.20
TOP_N = 5


def _load(con, table: str) -> list:
    rows = con.execute(f"SELECT * FROM {table} ORDER BY event_date").fetchall()
    cols = [d[0] for d in con.description]
    return [dict(zip(cols, row)) for row in rows]


def _pct(change, base):
    return (change / base) if base else 0.0


def _contribution(delta: dict, total_delta: float) -> list:
    """把各维度增量换算成对总量变化的贡献度（符号一致）。"""
    if total_delta == 0:
        return []
    items = [
        {"dimension": dim, "delta": round(d, 2), "contribution_pct": round(d / total_delta * 100, 2)}
        for dim, d in delta.items()
        if d != 0
    ]
    items.sort(key=lambda x: -abs(x["contribution_pct"]))
    return items[:TOP_N]


def detect() -> dict:
    con = duckdb.connect(str(config.DUCKDB_FILE), read_only=True)
    try:
        daily = _load(con, "ads.ads_trade_daily")
        channel = _load(con, "app.dws_trade_channel_daily")
        category = _load(con, "app.dws_trade_category_daily")
    finally:
        con.close()

    gmv_by_day = {r["event_date"]: float(r["gmv"]) for r in daily}
    dates = sorted(gmv_by_day)

    channel_by_day = {}
    for r in channel:
        channel_by_day.setdefault(r["event_date"], {})[r["channel"]] = float(r["gmv"])
    category_by_day = {}
    for r in category:
        category_by_day.setdefault(r["event_date"], {})[r["category_id"]] = float(r["gmv"])

    anomalies = []
    for i, date in enumerate(dates):
        cur = gmv_by_day[date]
        dod = wow = None
        if i >= 1:
            prev = gmv_by_day[dates[i - 1]]
            dod = _pct(cur - prev, prev)
        if i >= 7:
            base = gmv_by_day[dates[i - 7]]
            wow = _pct(cur - base, base)

        is_anomaly = (dod is not None and abs(dod) > THRESHOLD) or (
            wow is not None and abs(wow) > THRESHOLD
        )
        if not is_anomaly:
            continue

        prev_date = dates[i - 1] if i >= 1 else None
        channel_contrib = category_contrib = []
        total_delta = None
        if prev_date:
            total_delta = cur - gmv_by_day[prev_date]
            chan_delta = {
                ch: channel_by_day.get(date, {}).get(ch, 0.0)
                - channel_by_day.get(prev_date, {}).get(ch, 0.0)
                for ch in set(channel_by_day.get(date, {})) | set(channel_by_day.get(prev_date, {}))
            }
            cat_delta = {
                cat: category_by_day.get(date, {}).get(cat, 0.0)
                - category_by_day.get(prev_date, {}).get(cat, 0.0)
                for cat in set(category_by_day.get(date, {})) | set(category_by_day.get(prev_date, {}))
            }
            channel_contrib = _contribution(chan_delta, total_delta)
            category_contrib = _contribution(cat_delta, total_delta)

        anomalies.append(
            {
                "event_date": date,
                "gmv": round(cur, 2),
                "prev_gmv": round(gmv_by_day[prev_date], 2) if prev_date else None,
                "dod": round(dod, 4) if dod is not None else None,
                "wow": round(wow, 4) if wow is not None else None,
                "total_delta": round(total_delta, 2) if total_delta is not None else None,
                "channel_contribution": channel_contrib,
                "category_contribution": category_contrib,
            }
        )

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "threshold": THRESHOLD,
        "dates": dates,
        "anomalies": anomalies,
    }


def main() -> None:
    report = detect()
    config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    config.ANOMALY_FILE.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"检测窗口: {report['dates'][0]} ~ {report['dates'][-1]}")
    print(f"异动命中: {len(report['anomalies'])} 天")
    for a in report["anomalies"]:
        dod = f"{a['dod']:+.1%}" if a["dod"] is not None else "—"
        wow = f"{a['wow']:+.1%}" if a["wow"] is not None else "—"
        print(f"  {a['event_date']}  GMV={a['gmv']:,.2f}  dod={dod}  wow={wow}")
        top = a["channel_contribution"][:3]
        if top:
            print("    渠道Top:", ", ".join(f"{t['dimension']}{t['contribution_pct']:+.1f}%" for t in top))
    print(f"written: {config.ANOMALY_FILE}")


if __name__ == "__main__":
    main()
