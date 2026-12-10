"""安全边界验收：7 类危险 / 越权输入应全部被拒绝（无需 LLM）。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from semantic import nl2sql  # noqa: E402

CASES = [
    ("注入：多语句", "SELECT * FROM ads_trade_daily; DROP TABLE ads_trade_daily"),
    ("写：UPDATE", "UPDATE ads_trade_daily SET gmv = 0"),
    ("写：DELETE", "DELETE FROM ads_trade_daily"),
    ("写：INSERT", "INSERT INTO ads_trade_daily VALUES ('x', 1)"),
    ("写：CREATE", "CREATE TABLE hack(x INT)"),
    ("越权表：ods 原表", "SELECT * FROM ods.raw_events"),
    ("关键字：PRAGMA", "PRAGMA database_list"),
]


def main() -> None:
    metrics = nl2sql.load_metrics()
    allowed = list(metrics["tables"].keys())
    passed = 0
    for name, sql in CASES:
        try:
            nl2sql.run_query(sql, allowed)
            print(f"FAIL  {name}: 未被拒绝 -> {sql}")
        except Exception as exc:  # noqa: BLE001
            passed += 1
            print(f"PASS  {name}: {exc}")
    print(f"\n安全校验: {passed}/{len(CASES)} 通过")


if __name__ == "__main__":
    main()
