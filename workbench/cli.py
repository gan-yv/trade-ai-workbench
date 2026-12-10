"""交易域 AI 业务工作台统一入口。

用法：
  python -m workbench.cli pipeline         # 一键跑通全链路
  python -m workbench.cli build            # 数仓构建 + 对账 + 资产目录 + 知识库
  python -m workbench.cli ask "昨天GMV"     # NL2SQL 数据问答
  python -m workbench.cli rag "GMV口径"     # RAG 知识库检索
  python -m workbench.cli report           # 生成自动化日报
  python -m workbench.cli anomaly          # 异动分析
  python -m workbench.cli security         # 安全边界验收
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from catalog import build_catalog  # noqa: E402
from data_generator import generate_events  # noqa: E402
from anomaly import detect  # noqa: E402
from rag import build_kb, retrieve  # noqa: E402
from report import generate  # noqa: E402
from semantic import nl2sql, test_security  # noqa: E402
from warehouse import build_warehouse, reconcile  # noqa: E402


def step(title: str) -> None:
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def cmd_build() -> None:
    step("1/4 数仓构建（ODS -> DWD -> DWS -> ADS）")
    build_warehouse.main()
    step("2/4 指标对账（纯 Python 手工口径重算）")
    reconcile.main()
    step("3/4 数据资产目录 + 数据血缘")
    build_catalog.main()
    step("4/4 RAG 知识库构建")
    build_kb.main()


def cmd_pipeline() -> None:
    if not config.EVENTS_FILE.exists():
        step("0/5 生成交易域埋点事件")
        generate_events.main()
    cmd_build()
    step("5/6 异动分析")
    detect.main()
    step("6/6 自动化报告生成")
    generate.main()
    print("\n全链路完成。")


def cmd_ask(question: str) -> None:
    sql, columns, rows = nl2sql.ask(question)
    print("SQL:", sql)
    print("列:", columns)
    for row in rows:
        print(row)


def cmd_rag(query: str) -> None:
    index = build_kb.build()
    for r in retrieve.bm25(index, query, top_k=5):
        print(f"[{r['rank']}] ({r['score']}) {r['title']}")
        print(f"    {r['snippet']}\n")


def main() -> None:
    parser = argparse.ArgumentParser(prog="workbench", description="交易域 AI 业务工作台")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pipeline", help="一键跑通全链路")
    sub.add_parser("generate", help="生成埋点事件")
    sub.add_parser("build", help="数仓 + 对账 + 资产目录 + 知识库")
    sub.add_parser("reconcile", help="仅指标对账")
    sub.add_parser("catalog", help="仅生成资产目录与血缘")
    sub.add_parser("kb", help="仅构建 RAG 知识库")
    sub.add_parser("anomaly", help="仅异动分析")
    sub.add_parser("report", help="仅生成日报")
    sub.add_parser("security", help="安全边界验收")
    p_ask = sub.add_parser("ask", help="NL2SQL 数据问答")
    p_ask.add_argument("question")
    p_rag = sub.add_parser("rag", help="RAG 知识库检索")
    p_rag.add_argument("query")
    args = parser.parse_args()

    routes = {
        "pipeline": cmd_pipeline,
        "build": cmd_build,
        "generate": generate_events.main,
        "reconcile": reconcile.main,
        "catalog": build_catalog.main,
        "kb": build_kb.main,
        "anomaly": detect.main,
        "report": generate.main,
        "security": test_security.main,
    }
    if args.cmd == "ask":
        cmd_ask(args.question)
    elif args.cmd == "rag":
        cmd_rag(args.query)
    else:
        routes[args.cmd]()


if __name__ == "__main__":
    main()
