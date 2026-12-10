# Trade AI Workbench · 交易域 AI 业务工作台

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-1.4-FFF200?logo=duckdb&logoColor=black)
![License](https://img.shields.io/badge/License-MIT-2ea44f)
![CI](https://github.com/gan-yv/trade-ai-workbench/actions/workflows/ci.yml/badge.svg)

以交易域数仓为底座、面向「数据与 AI 应用研发」的端到端工作台：数据资产目录与血缘、RAG 知识库、NL2SQL 数据问答、异动分析与自动化报告生成。全链路真实跑通、可对账、可复现，无需 JDK / Spark / Kafka。

## 亮点（真实运行结果）

- 50,000 条交易埋点事件 → DuckDB 四层数仓（ODS → DWD → DWS → ADS），指标与纯 Python 手工口径对账 PASS
- 数据资产目录 12 张表 / 8 个指标，自动生成表级与指标级血缘
- RAG 知识库 26 个片段（BM25）；NL2SQL 只读白名单 + 安全边界 7/7 通过
- 异动分析命中 2 天，输出渠道 / 类目贡献度归因；自动化日报一键生成

## 架构

```mermaid
flowchart TB
    GEN[埋点事件生成器] --> ODS[ODS · raw_events]
    ODS --> DWD[DWD · 事实表 + 维度表]
    DWD --> DWS[DWS · 按天 / 渠道 / 类目汇总]
    DWS --> ADS[ADS · 指标宽表 / 漏斗 / 留存 / 复购]
    ADS --> REC[指标对账 reconcile]
    ADS --> CAT[资产目录 + 血缘 catalog]
    ADS --> NL2SQL[NL2SQL Data Agent]
    ADS --> ANOM[异动分析 anomaly]
    ADS --> RPT[自动化报告 report]
    CAT --> KB[RAG 知识库]
    NL2SQL -.只读白名单.-> KB
    ANOM -.异动结论.-> RPT
```

## 能力矩阵

| 岗位要求 | 对应实现 |
| --- | --- |
| 数仓表 / 指标口径 / 数据血缘 | DuckDB 四层数仓 + 指标对账 + 资产目录与血缘 |
| Prompt 工程 / Agent | NL2SQL Data Agent（语义层 + 只读白名单 + 失败重试） |
| RAG 知识库 | BM25 检索，语料含指标口径与交付 SOP |
| 异动分析 | 环比 / 同比检测 + 渠道 / 类目贡献度归因 |
| 自动化报告 | 指标快照 + 异动结论自动生成日报，可选 LLM 解读 |
| 方法论沉淀 / 交付 SOP | docs/knowledge 三份 SOP，纳入知识库 |

## 快速开始

环境要求：Python 3.9+（Windows / Linux / macOS 均可）。

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt   # macOS/Linux: .venv/bin/python
```

一键跑通全链路：

```powershell
scripts\run_pipeline.bat        # Windows
```

或分步执行：

```powershell
.venv\Scripts\python.exe -m workbench.cli generate
.venv\Scripts\python.exe -m workbench.cli build
.venv\Scripts\python.exe -m workbench.cli anomaly
.venv\Scripts\python.exe -m workbench.cli report
```

## CLI 参考

| 命令 | 作用 |
| --- | --- |
| `python -m workbench.cli pipeline` | 一键跑通全链路 |
| `python -m workbench.cli build` | 数仓 + 对账 + 资产目录 + 知识库 |
| `python -m workbench.cli ask "整体浏览数"` | NL2SQL 数据问答（离线模板，无需 Key） |
| `python -m workbench.cli rag "GMV 的口径是什么"` | RAG 知识库检索 |
| `python -m workbench.cli anomaly` | 异动分析 + 归因 |
| `python -m workbench.cli report` | 生成自动化日报 |
| `python -m workbench.cli security` | 安全边界验收 |

## 目录结构

```text
trade-ai-workbench/
├── data_generator/   埋点事件生成
├── warehouse/        DuckDB 四层数仓 + 对账
├── semantic/         语义层 + NL2SQL + 安全验收
├── catalog/          数据资产目录 + 数据血缘
├── anomaly/          异动分析 + 贡献度归因
├── report/           自动化日报生成
├── rag/              BM25 知识库构建与检索
├── workbench/        统一 CLI 入口
├── docs/             架构、运行结果与知识文档
├── .github/          CI 流水线（自动跑通全链路）
└── scripts/          Windows 一键脚本
```

## LLM 配置（可选）

复制 `.env.example` 为 `.env` 并填入 API Key，即可启用完整的 LLM NL2SQL 与 AI 业务解读。未配置时，NL2SQL 使用内置离线模板，报告使用确定性模板，核心链路仍可完整复现。

## 安全设计

- API Key 只存环境变量或 `.env`，`.env` 已 gitignore；
- NL2SQL 只读连接 + 白名单表 + 危险关键字拦截，越权表 / 写语句 / 多语句全部拒绝；
- 所有指标与手工口径对账一致（warehouse/reconcile.py）。

## 真实运行结果

见 [docs/results.md](docs/results.md)。

## License

[MIT](LICENSE)
