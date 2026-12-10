"""交易域埋点事件生成器：模拟电商用户行为事件并写入 JSON Lines 文件。

事件类型: view / click / add_cart / order / pay
字段: event_id, event_type, user_id, session_id, product_id, category_id,
      channel, price, quantity, ts(epoch ms), event_date

该模块从 rtdw_data_agent 数仓项目迁移而来，作为「交易域 AI 业务工作台」的数据底座；
原项目代码未做任何改动，仅在本项目内独立维护。
"""

import argparse
import json
import random
import uuid
from datetime import datetime, timedelta
from pathlib import Path


EVENT_TYPES = ["view", "click", "add_cart", "order", "pay"]
EVENT_WEIGHTS = [50, 25, 10, 8, 7]
CHANNELS = ["app", "web", "h5", "miniprogram"]
CHANNEL_WEIGHTS = [40, 30, 15, 15]


def build_catalog(n_products: int) -> list:
    catalog = []
    for i in range(1, n_products + 1):
        category_id = f"cat_{(i - 1) % 20 + 1:03d}"
        price = round(random.uniform(9.9, 1999.0), 2)
        catalog.append(
            {
                "product_id": f"p{i:06d}",
                "category_id": category_id,
                "price": price,
            }
        )
    return catalog


def generate_events(
    n_events: int,
    n_users: int,
    n_products: int,
    start_ts: datetime,
    end_ts: datetime,
    seed: int,
) -> list:
    rng = random.Random(seed)
    catalog = build_catalog(n_products)
    users = [f"u{i:08d}" for i in range(1, n_users + 1)]

    events = []
    window_seconds = int((end_ts - start_ts).total_seconds())

    def random_cursor() -> datetime:
        offset = rng.randint(0, max(0, window_seconds - 3600))
        return start_ts + timedelta(seconds=offset)

    n_sessions = max(1, n_events // 8)
    sessions = {
        f"s{uuid.uuid4().hex[:16]}": {
            "user_id": rng.choice(users),
            "cursor": random_cursor(),
        }
        for _ in range(n_sessions)
    }

    for i in range(n_events):
        event_type = rng.choices(EVENT_TYPES, weights=EVENT_WEIGHTS, k=1)[0]
        session_id, session = rng.choice(list(sessions.items()))
        product = rng.choice(catalog)
        channel = rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0]

        session["cursor"] += timedelta(seconds=rng.randint(1, 300))
        if session["cursor"] > end_ts:
            session["cursor"] = end_ts
        ts = session["cursor"]

        quantity = 1
        price = product["price"]
        if event_type in ("order", "pay"):
            quantity = rng.randint(1, 3)

        events.append(
            {
                "event_id": f"e{i:010d}",
                "event_type": event_type,
                "user_id": session["user_id"],
                "session_id": session_id,
                "product_id": product["product_id"],
                "category_id": product["category_id"],
                "channel": channel,
                "price": price,
                "quantity": quantity,
                "ts": int(ts.timestamp() * 1000),
                "event_date": ts.strftime("%Y-%m-%d"),
            }
        )

    events.sort(key=lambda e: e["ts"])
    return events


def main() -> None:
    parser = argparse.ArgumentParser(description="生成交易域埋点事件")
    parser.add_argument("--events", type=int, default=50_000)
    parser.add_argument("--users", type=int, default=10_000)
    parser.add_argument("--products", type=int, default=500)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=str, default="data/events/events.jsonl")
    args = parser.parse_args()

    end_ts = datetime.now().replace(microsecond=0)
    start_ts = end_ts - timedelta(days=args.days)
    events = generate_events(
        args.events, args.users, args.products, start_ts, end_ts, args.seed
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for event in events:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    print(f"written={len(events)} file={out_path}")


if __name__ == "__main__":
    main()
