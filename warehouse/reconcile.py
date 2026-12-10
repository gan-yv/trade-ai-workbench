"""数仓对账脚本：用纯 Python 从原始事件重算指标，与 DuckDB 报告逐项比对。

目的：证明数仓产出的指标与手工口径完全一致（金额按「分」四舍五入后累加）。
"""

import json
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402

EVENT_TYPES = ["view", "click", "add_cart", "order", "pay"]


def to_cents(value: float) -> int:
    """元 -> 分，半分进位，与 build_warehouse 的 FLOOR(x*100 + 0.5) 一致。"""
    return math.floor(value * 100 + 0.5)


def compute_ground_truth() -> dict:
    daily: dict = {}
    channel_daily: dict = {}
    funnel = {t: 0 for t in EVENT_TYPES}
    users_by_day: dict = {}
    pay_times: dict = {}
    source_rows = 0

    with config.EVENTS_FILE.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            event = json.loads(line)
            source_rows += 1

            date = event["event_date"]
            channel = event["channel"]
            etype = event["event_type"]
            user = event["user_id"]
            cents = to_cents(event["price"] * event["quantity"])

            funnel[etype] += 1
            users_by_day.setdefault(date, set()).add(user)

            rec = daily.setdefault(
                date,
                {
                    "uv": set(),
                    "view_count": 0,
                    "click_count": 0,
                    "add_cart_count": 0,
                    "order_count": 0,
                    "pay_count": 0,
                    "order_amount_cents": 0,
                    "gmv_cents": 0,
                },
            )
            rec["uv"].add(user)
            rec[f"{etype}_count"] += 1
            if etype == "order":
                rec["order_amount_cents"] += cents
            if etype == "pay":
                rec["gmv_cents"] += cents
                pay_times[user] = pay_times.get(user, 0) + 1

            crec = channel_daily.setdefault(
                (date, channel),
                {
                    "view_count": 0,
                    "uv": set(),
                    "order_count": 0,
                    "pay_count": 0,
                    "gmv_cents": 0,
                },
            )
            if etype == "view":
                crec["view_count"] += 1
            crec["uv"].add(user)
            if etype == "order":
                crec["order_count"] += 1
            if etype == "pay":
                crec["pay_count"] += 1
                crec["gmv_cents"] += cents

    daily_list = []
    for date in sorted(daily):
        r = daily[date]
        view = r["view_count"]
        daily_list.append(
            {
                "event_date": date,
                "uv": len(r["uv"]),
                "pv": view,
                "view_count": view,
                "click_count": r["click_count"],
                "add_cart_count": r["add_cart_count"],
                "order_count": r["order_count"],
                "pay_count": r["pay_count"],
                "order_amount": r["order_amount_cents"] / 100.0,
                "gmv": r["gmv_cents"] / 100.0,
                "order_conversion": r["order_count"] / view if view else 0.0,
                "pay_conversion": r["pay_count"] / view if view else 0.0,
            }
        )

    channel_list = []
    for (date, channel) in sorted(channel_daily):
        r = channel_daily[(date, channel)]
        channel_list.append(
            {
                "event_date": date,
                "channel": channel,
                "view_count": r["view_count"],
                "uv": len(r["uv"]),
                "order_count": r["order_count"],
                "pay_count": r["pay_count"],
                "gmv": r["gmv_cents"] / 100.0,
            }
        )

    view = funnel["view"]
    click = funnel["click"]
    add_cart = funnel["add_cart"]
    order = funnel["order"]
    pay = funnel["pay"]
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

    retention = []
    for date in sorted(users_by_day):
        next_date = (
            datetime.strptime(date, "%Y-%m-%d") + timedelta(days=1)
        ).strftime("%Y-%m-%d")
        if next_date not in users_by_day:
            continue
        uv = len(users_by_day[date])
        next_uv = len(users_by_day[date] & users_by_day[next_date])
        retention.append(
            {
                "event_date": date,
                "uv": uv,
                "next_day_uv": next_uv,
                "retention_rate": next_uv / uv if uv else 0.0,
            }
        )

    paying_users = len(pay_times)
    repurchase_users = sum(1 for v in pay_times.values() if v >= 2)
    repurchase = {
        "paying_users": paying_users,
        "repurchase_users": repurchase_users,
        "repurchase_rate": repurchase_users / paying_users if paying_users else 0.0,
    }

    return {
        "source_rows": source_rows,
        "daily": daily_list,
        "channel_daily": channel_list,
        "funnel": funnel_report,
        "retention_d1": retention,
        "repurchase": repurchase,
    }


def deep_equal(a, b, eps: float = 1e-6):
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a.keys()) != set(b.keys()):
            return False, f"键不一致: {set(a.keys()) ^ set(b.keys())}"
        for key in a:
            ok, msg = deep_equal(a[key], b[key], eps)
            if not ok:
                return False, f"[{key}] {msg}"
        return True, ""
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return False, f"列表长度不一致: {len(a)} vs {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            ok, msg = deep_equal(x, y, eps)
            if not ok:
                return False, f"[{i}] {msg}"
        return True, ""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if abs(a - b) > eps:
            return False, f"{a} != {b}"
        return True, ""
    if a != b:
        return False, f"{a!r} != {b!r}"
    return True, ""


def main() -> None:
    truth = compute_ground_truth()
    report = json.loads(config.ADS_REPORT.read_text(encoding="utf-8"))
    ok, msg = deep_equal(truth, report)
    print("对账结果:", "PASS" if ok else "FAIL")
    if not ok:
        print("差异:", msg)

    print("\n每日指标（手工口径）:")
    for r in truth["daily"]:
        print(
            f"  {r['event_date']}  uv={r['uv']}  pv={r['pv']}  "
            f"gmv={round(r['gmv'], 2)}  支付转化率={round(r['pay_conversion'], 6)}"
        )
    print("漏斗:", truth["funnel"])
    print("复购:", truth["repurchase"])


if __name__ == "__main__":
    main()
