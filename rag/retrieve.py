"""RAG 检索：BM25 召回与知识库最相关的 Top-K 片段。"""

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402

from rag.build_kb import tokenize  # noqa: E402

K1 = 1.5
B = 0.75


def _load() -> dict:
    return json.loads(config.KB_INDEX_FILE.read_text(encoding="utf-8"))


def bm25(index: dict, query: str, top_k: int = 5) -> list:
    n = index["n_docs"]
    avgdl = index["avgdl"] or 1.0
    df = index["df"]
    q_terms = tokenize(query)

    scores = []
    for doc in index["docs"]:
        dl = len(doc["tokens"])
        tf = {}
        for t in doc["tokens"]:
            tf[t] = tf.get(t, 0) + 1
        score = 0.0
        for term in set(q_terms):
            if term not in df:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            f = tf.get(term, 0)
            score += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * dl / avgdl))
        scores.append(score)

    ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
    results = []
    for i in ranked[:top_k]:
        if scores[i] <= 0:
            continue
        doc = index["docs"][i]
        results.append(
            {
                "rank": len(results) + 1,
                "score": round(scores[i], 4),
                "title": doc["title"],
                "snippet": doc["text"][:220],
            }
        )
    return results


def main() -> None:
    query = sys.argv[1] if len(sys.argv) > 1 else "GMV 的口径是什么"
    results = bm25(_load(), query, top_k=5)
    print(f"问题: {query}\n")
    for r in results:
        print(f"[{r['rank']}] ({r['score']}) {r['title']}")
        print(f"    {r['snippet']}\n")
    if not results:
        print("未召回相关片段，请先运行 rag/build_kb.py。")


if __name__ == "__main__":
    main()
