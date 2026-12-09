"""检索：三种模式，用来做对比实验。

- vector：bge-small 向量 + 余弦相似度。
- hybrid：vector 和 BM25 各取前 50，用 RRF（k=60）合并。
  为什么加 BM25：课号、"4041"、"Graduate Student Standing" 这类精确词，向量模型容易抓不准，BM25 很擅长。
- hybrid_rerank：hybrid 的前 20 条再用 cross-encoder 重排。cross-encoder 把问题和文档放在一起看，
  更准但更慢，所以只对少量候选用。

文档：每门课一条，加上专业要求页按 800 字符切块（重叠 100）。每条都带 source_url，回答时引用。
向量存成 data/index/embeddings.npy，文档存成 data/index/docs.json。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3

import numpy as np

from src.config import CATALOG_BASE, DB_PATH, INDEX_DIR, RAW
from src.pages import section_chunks

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
MODES = ("vector", "hybrid", "hybrid_rerank")
RRF_K = 60
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100

# 模型缓存放在 OneDrive 外面（模型有一百多 MB）。
CACHE_DIR = os.environ.get("FASTEMBED_CACHE") or os.path.join(os.path.expanduser("~"), ".cache", "fastembed")

TOKEN_RE = re.compile(r"[a-z]+|\d{4}[a-z]?|\d+")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """按行切块，每块不超过约 size 字符，块之间重叠约 overlap 字符（按整行）。

    第一版按固定字符数切，评测发现句子会被切断：答案所在的块以
    "...be taken A-F and passed with a grade of C- or better" 开头，
    前半句 "all required courses must" 在上一块，模型就说不知道。按行切能保住整句。
    """
    lines = [ln for ln in text.splitlines() if ln.strip()]
    chunks: list[str] = []
    cur: list[str] = []
    for line in lines:
        if cur and sum(len(x) + 1 for x in cur) + len(line) > size:
            chunks.append("\n".join(cur))
            # 新块开头带上上一块末尾的几行作为重叠
            tail: list[str] = []
            for prev in reversed(cur):
                if sum(len(x) + 1 for x in tail) + len(prev) > overlap:
                    break
                tail.insert(0, prev)
            cur = tail
        cur.append(line)
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def course_doc_text(row: dict) -> str:
    text = f"{row['code']} {row['title']}. Credits: {row.get('credits') or 'unknown'}. {row['description'] or ''}"
    if row.get("prereq_text"):
        text += f" Prereq: {row['prereq_text']}"
    return text


def build_docs(db_path=DB_PATH) -> list[dict]:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    docs = []
    for row in con.execute("SELECT * FROM courses ORDER BY code"):
        row = dict(row)
        docs.append({
            "id": f"course:{row['code']}",
            "kind": "course",
            "code": row["code"],
            "title": f"{row['code']} {row['title']}",
            "text": course_doc_text(row),
            # 没找到目录页时退回目录首页，保证每条都有出处。
            "source_url": row["url"] or f"{CATALOG_BASE}/courses",
        })
    con.close()
    for path in sorted((RAW / "pages").glob("*.json")):
        page = json.loads(path.read_text(encoding="utf-8"))
        title = page["title"].split("|")[0].strip()
        # 有 HTML 就按小节切（句子完整、带小节标题）；旧缓存只有纯文本时退回按行切。
        chunks = section_chunks(title, page["html"]) if page.get("html") else chunk_text(page["text"])
        for i, chunk in enumerate(chunks):
            docs.append({
                "id": f"page:{path.stem}:{i}",
                "kind": "page",
                "code": None,
                "title": page["title"],
                "text": chunk,
                "source_url": page["url"],
            })
    return docs


_embedder = None
_reranker = None


def embedder():
    global _embedder
    if _embedder is None:
        from fastembed import TextEmbedding
        _embedder = TextEmbedding(EMBED_MODEL, cache_dir=CACHE_DIR)
    return _embedder


def reranker():
    global _reranker
    if _reranker is None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder
        _reranker = TextCrossEncoder(RERANK_MODEL, cache_dir=CACHE_DIR)
    return _reranker


def _normalize_rows(m: np.ndarray) -> np.ndarray:
    return m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-12, None)


def build_index(db_path=DB_PATH, index_dir=INDEX_DIR) -> int:
    docs = build_docs(db_path)
    vecs = np.array(list(embedder().passage_embed([d["text"] for d in docs])), dtype=np.float32)
    index_dir.mkdir(parents=True, exist_ok=True)
    np.save(index_dir / "embeddings.npy", _normalize_rows(vecs))
    (index_dir / "docs.json").write_text(json.dumps(docs, ensure_ascii=False), encoding="utf-8")
    return len(docs)


class Retriever:
    def __init__(self, index_dir=INDEX_DIR):
        from rank_bm25 import BM25Okapi
        self.docs: list[dict] = json.loads((index_dir / "docs.json").read_text(encoding="utf-8"))
        self.vecs: np.ndarray = np.load(index_dir / "embeddings.npy")
        self.bm25 = BM25Okapi([tokenize(d["text"]) for d in self.docs])

    def _vector_scores(self, query: str) -> np.ndarray:
        q = np.array(list(embedder().query_embed([query]))[0], dtype=np.float32)
        q /= max(np.linalg.norm(q), 1e-12)
        return self.vecs @ q

    def search(self, query: str, mode: str = "hybrid", k: int = 5) -> list[dict]:
        """返回前 k 条文档。每条带 score（该模式下的分数）和 vec_score（余弦相似度，用来判断"查不到"）。"""
        if mode not in MODES:
            raise ValueError(f"mode 必须是 {MODES}")
        vec = self._vector_scores(query)
        if mode == "vector":
            order = np.argsort(-vec)[:k]
            return [self._hit(i, float(vec[i]), vec) for i in order]

        bm = self.bm25.get_scores(tokenize(query))
        rrf: dict[int, float] = {}
        for ranking in (np.argsort(-vec)[:50], np.argsort(-bm)[:50]):
            for rank, i in enumerate(ranking):
                rrf[int(i)] = rrf.get(int(i), 0.0) + 1.0 / (RRF_K + rank + 1)
        fused = sorted(rrf, key=lambda i: -rrf[i])
        if mode == "hybrid":
            return [self._hit(i, rrf[i], vec) for i in fused[:k]]

        cands = fused[:20]
        scores = list(reranker().rerank(query, [self.docs[i]["text"] for i in cands]))
        order = sorted(range(len(cands)), key=lambda j: -scores[j])[:k]
        return [self._hit(cands[j], float(scores[j]), vec) for j in order]

    def _hit(self, i: int, score: float, vec: np.ndarray) -> dict:
        return {**self.docs[i], "score": score, "vec_score": float(vec[i])}
