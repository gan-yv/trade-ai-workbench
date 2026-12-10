"""RAG 知识库构建：把指标口径、数据资产目录与交付 SOP 文档切块、分词、建立 BM25 索引。

检索阶段使用 BM25（纯 Python 实现），离线可复现；若配置了 Embedding API，
可在此基础上扩展向量检索，不影响现有接口。
"""

import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import jieba  # noqa: E402

import config  # noqa: E402


def tokenize(text: str) -> list:
    """中文分词 + 英文小写化，过滤纯符号 token。"""
    text = text.lower()
    tokens = [t.strip() for t in jieba.lcut_for_search(text) if t.strip()]
    return [t for t in tokens if re.search(r"[0-9a-z\u4e00-\u9fff]", t)]


def _chunk_text(text: str, size: int = 320, overlap: int = 40) -> list:
    """按段落聚合到近似 size 的块，保持语义基本完整。"""
    paras = [p.strip() for p in text.split("\n") if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if cur and len(cur) + len(p) + 1 > size:
            chunks.append(cur)
            tail = cur[-overlap:] if overlap else ""
            cur = tail + p
        else:
            cur = f"{cur}\n{p}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def _corpus() -> list:
    """收集知识库语料：资产目录 + 语义层 + 知识文档。"""
    docs = []

    assets = json.loads(config.ASSETS_FILE.read_text(encoding="utf-8"))
    for table in assets["tables"]:
        cols = "；".join(
            f"{c['name']}（{c['description']}）" for c in table["columns"]
        )
        docs.append(
            {
                "title": f"数据资产表：{table['schema']}.{table['name']}",
                "text": f"{table['description']}。字段：{cols}",
            }
        )
    for metric in assets["metrics"]:
        docs.append(
            {
                "title": f"指标口径：{metric['name']}",
                "text": f"{metric['name']}（{'/'.join(metric['aliases'])}）："
                        f"{metric['definition']}。来源字段：{metric['source']}",
            }
        )

    for path in sorted(config.KNOWLEDGE_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for chunk in _chunk_text(text):
            docs.append({"title": f"知识文档：{path.stem}", "text": chunk})

    return docs


def build() -> dict:
    docs = _corpus()
    n = len(docs)
    doc_tokens = [tokenize(d["text"]) for d in docs]
    df = {}
    for tokens in doc_tokens:
        for term in set(tokens):
            df[term] = df.get(term, 0) + 1
    avgdl = sum(len(t) for t in doc_tokens) / n if n else 0.0

    index = {
        "built_at": None,
        "n_docs": n,
        "avgdl": avgdl,
        "df": df,
        "docs": [
            {"title": d["title"], "text": d["text"], "tokens": tokens}
            for d, tokens in zip(docs, doc_tokens)
        ],
    }
    return index


def main() -> None:
    import datetime as _dt

    index = build()
    index["built_at"] = _dt.datetime.now().isoformat(timespec="seconds")
    config.KB_DIR.mkdir(parents=True, exist_ok=True)
    config.KB_INDEX_FILE.write_text(
        json.dumps(index, ensure_ascii=False), encoding="utf-8"
    )
    print(f"知识库文档数: {index['n_docs']}")
    print(f"平均文档长度: {index['avgdl']:.1f} tokens")
    print(f"written: {config.KB_INDEX_FILE}")


if __name__ == "__main__":
    main()
