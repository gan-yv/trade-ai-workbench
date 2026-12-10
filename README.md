# Trade AI Workbench（交易域 AI 业务工作台）

面向「数据与 AI 应用研发」方向的端到端实践项目：以一个交易域数仓为底座，在其上构建 AI 业务工作台，覆盖数据资产目录、数据血缘、RAG 知识库、NL2SQL 数据问答、异动分析与自动化报告生成。

## 能力矩阵

| 岗位要求 | 本项目的对应实现 |
| --- | --- |
| 数仓表 / 指标口径 / 数据血缘 | DuckDB 四层数仓 + 指标对账 + catalog 资产目录与血缘 |
| Prompt 工程 / Agent | NL2SQL Data Agent（语义层 + 只读白名单 + 失败重试） |
| RAG 知识库 | rag/ BM25 检索，语料含指标口径与 SOP 文档 |
| 异动分析逻辑 | anomaly/ 环比同比检测 + 渠道 / 类目贡献度归因 |
| 自动化报告生成 | report/ 指标快照 + 异动结论自动生成日报 |
| 方法论沉淀 / 交付 SOP | docs/knowledge 三份 SOP，纳入知识库 |

## 快速开始

环境要求：Python 3.9+（Windows）。

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

一键跑通全链路：

```powershell
scripts\run_pipeline.bat
```

或分步执行：

```powershell
.venv\Scripts\python.exe -m workbench.cli generate
.venv\Scripts\python.exe -m workbench.cli build
.venv\Scripts\python.exe -m workbench.cli anomaly
.venv\Scripts\python.exe -m workbench.cli report
```

数据问答（离线模板，无需 API Key）：

```powershell
.venv\Scripts\python.exe -m workbench.cli ask "整体浏览数"
```

RAG 检索：

```powershell
.venv\Scripts\python.exe -m workbench.cli rag "GMV 的口径是什么"
```

安全边界验收：

```powershell
.venv\Scripts\python.exe -m workbench.cli security
```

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

MIT
