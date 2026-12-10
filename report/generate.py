"""自动化报告生成：把指标快照 + 异动结果组装成 Markdown 日报。

- 无 LLM Key 时使用确定性模板生成，保证离线可跑；
- 配置 LLM Key 后可追加一段 AI 业务解读（见 _llm_narrative）。
"""

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _llm_narrative(snapshot: dict, anomalies: list) -> str:
    """可选：调用 LLM 生成业务解读（需配置 API Key）。"""
    from semantic import nl2sql  # noqa: E402

    cfg = config.get_llm_config()
    if not cfg["api_key"]:
        return ""
    prompt = (
        "你是交易域数据分析师。基于以下指标快照与异动检测结果，"
        "用 3~5 句话写一段客观的业务日报解读（不要编造数据）：\n"
        f"指标快照：{json.dumps(snapshot, ensure_ascii=False)}\n"
        f"异动检测：{json.dumps(anomalies, ensure_ascii=False)}\n"
    )
    messages = [
        {"role": "system", "content": "你是严谨的数据分析师，只基于给定数据下结论。"},
        {"role": "user", "content": prompt},
    ]
    try:
        return nl2sql.chat(messages, cfg).strip()
    except Exception:  # noqa: BLE001
        return ""


def generate() -> str:
    ads = _load(config.ADS_REPORT)
    anomaly = _load(config.ANOMALY_FILE)

    daily = ads["daily"]
    dates = [d["event_date"] for d in daily]
    total_gmv = sum(d["gmv"] for d in daily)
    total_pay = sum(d["pay_count"] for d in daily)
    total_view = sum(d["view_count"] for d in daily)
    funnel = ads["funnel"]
    repurchase = ads["repurchase"]
    anomalies = anomaly["anomalies"]

    lines = []
    lines.append("# 交易域 AI 业务工作台 · 数据日报")
    lines.append("")
    lines.append(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"数据窗口：{dates[0]} ~ {dates[-1]}（{len(dates)} 天）")
    lines.append("")

    lines.append("## 一、核心指标")
    lines.append("")
    lines.append("| 指标 | 数值 |")
    lines.append("| --- | --- |")
    lines.append(f"| 累计 GMV | {total_gmv:,.2f} 元 |")
    lines.append(f"| 累计支付订单 | {total_pay:,} |")
    lines.append(f"| 支付转化率 | {total_pay / total_view * 100:.2f}% |")
    lines.append(f"| 复购率 | {repurchase['repurchase_rate'] * 100:.2f}% |")
    lines.append(f"| 复购用户 | {repurchase['repurchase_users']:,} / {repurchase['paying_users']:,} |")
    lines.append("")

    lines.append("## 二、每日 GMV")
    lines.append("")
    lines.append("| 日期 | UV | PV | 支付数 | GMV（元） | 支付转化率 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for d in daily:
        lines.append(
            f"| {d['event_date']} | {d['uv']:,} | {d['pv']:,} | {d['pay_count']:,} "
            f"| {d['gmv']:,.2f} | {d['pay_conversion'] * 100:.2f}% |"
        )
    lines.append("")

    lines.append("## 三、行为漏斗")
    lines.append("")
    stages = [
        ("浏览", "view_count"),
        ("点击", "click_count"),
        ("加购", "add_cart_count"),
        ("下单", "order_count"),
        ("支付", "pay_count"),
    ]
    lines.append(" | ".join([f"**{name}**" for name, _ in stages]))
    lines.append(" | ".join(["---"] * len(stages)))
    lines.append(" | ".join([f"{funnel[key]:,}" for _, key in stages]))
    lines.append("")

    lines.append("## 四、异动分析")
    lines.append("")
    if not anomalies:
        lines.append("本窗口内未命中异动阈值（|环比| 或 |同比| > 20%）。")
    else:
        for a in anomalies:
            dod = f"{a['dod'] * 100:+.1f}%" if a["dod"] is not None else "—"
            wow = f"{a['wow'] * 100:+.1f}%" if a["wow"] is not None else "—"
            lines.append(
                f"**{a['event_date']}**：GMV {a['gmv']:,.2f} 元，环比 {dod}，同比 {wow}。"
            )
            if a["channel_contribution"]:
                top = "、".join(
                    f"{t['dimension']} {t['contribution_pct']:+.1f}%"
                    for t in a["channel_contribution"][:3]
                )
                lines.append(f"- 渠道贡献 Top：{top}")
            if a["category_contribution"]:
                top = "、".join(
                    f"{t['dimension']} {t['contribution_pct']:+.1f}%"
                    for t in a["category_contribution"][:3]
                )
                lines.append(f"- 类目贡献 Top：{top}")
        lines.append("")

    narrative = _llm_narrative(ads, anomalies)
    if narrative:
        lines.append("## 五、AI 业务解读")
        lines.append("")
        lines.append(narrative)
        lines.append("")

    lines.append("---")
    lines.append("*本报告由「交易域 AI 业务工作台」自动生成，指标口径见 semantic/metrics.json，对账结果见 warehouse/reconcile.py。*")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    config.REPORT_DIR.mkdir(parents=True, exist_ok=True)
    markdown = generate()
    config.DAILY_REPORT.write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"written: {config.DAILY_REPORT}")


if __name__ == "__main__":
    main()
