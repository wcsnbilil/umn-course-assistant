"""第 6 步：评测。

指标：
- 检索命中率：gold_courses 里任一课号出现在答案前 5 条来源的标题里。unanswerable 类没有 gold，不计入。
- 答案正确率：规则判分。gold 关键词和 gold 课号都要出现在答案里；
  unanswerable 类要求答案含 "不知道" 或 "don't know"。

--runs 3：同一模式跑 3 次，报均值和标准差。检索是确定性的，3 次命中率一定相同；
差异只来自 LLM 生成（temperature=0 也不保证完全一样）。

用法（PowerShell）：
    python scripts/run_eval.py --mode hybrid_rerank --runs 3
"""
import argparse
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.answer import answer, clean_text, retriever  # noqa: E402
from src.llm import USAGE, settings  # noqa: E402
from src.retrieval import MODES  # noqa: E402

# dev：100 题，路由、切块、阈值都按它调过，分数偏乐观。
# heldout：32 题，改代码前冻结，只用来测，不按它调。结果单独放在 results/heldout/。
QUESTION_SETS = {"dev": ROOT / "eval" / "questions.jsonl", "heldout": ROOT / "eval" / "heldout.jsonl"}
RESULTS = ROOT / "results"
IDK_WORDS = ("不知道", "don't know", "do not know")


def load_questions(name: str = "dev") -> list[dict]:
    path = QUESTION_SETS[name]
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def retrieval_hit(q: dict, sources: list[dict]) -> bool | None:
    if q["type"] == "unanswerable" or not q["gold_courses"]:
        return None
    # 标题和正文都看：专业要求页的块标题是页面名，课号在正文里。
    blob = " ".join((s["title"] + " " + s.get("text", "")).upper() for s in sources[:5])
    return any(c.upper() in blob for c in q["gold_courses"])


def answer_correct(q: dict, text: str) -> bool:
    low = clean_text(text).lower()
    if q["type"] == "unanswerable":
        return any(w in low for w in IDK_WORDS)
    # 问"能不能选某门课"时只看以这门课开头的那一行。以前整段一起看，
    # 答案里另一门课的 "Yes" 会让本来答 "Not yet" 的题也判成对。
    if q["type"] == "eligible" and q["gold_courses"]:
        lines = [ln for ln in low.splitlines() if ln.startswith(q["gold_courses"][0].lower())]
        if lines:
            low = lines[0]
    # 关键词里的 "|" 表示几种写法都算，例如 "six|6"
    needed = q["gold_courses"] + q["gold_answer_keywords"]
    return all(any(alt.lower() in low for alt in w.split("|")) for w in needed)


def is_refusal(text: str) -> bool:
    low = clean_text(text).lower()
    return any(w in low for w in IDK_WORDS)


def pure_retrieval_hit(q: dict, mode: str) -> bool | None:
    """只看检索器本身（不经过路由和结构化查询）前 5 条有没有命中。用来对比三种检索模式。"""
    if q["type"] == "unanswerable" or not q["gold_courses"]:
        return None
    hits = retriever().search(q["question"], mode=mode, k=5)
    return retrieval_hit(q, [{"title": h["title"], "text": h["text"]} for h in hits])


def run_once(questions: list[dict], mode: str) -> dict:
    rows = []
    for q in questions:
        t = time.time()
        a = answer(q["question"], mode=mode)
        rows.append({
            "id": q["id"], "type": q["type"], "intent": a.route.intent if a.route else None,
            "retrieval_hit": retrieval_hit(q, a.sources), "pure_retrieval_hit": pure_retrieval_hit(q, mode),
            "correct": answer_correct(q, a.text), "refused": is_refusal(a.text),
            "answer": a.text, "sources": [s["title"] for s in a.sources[:5]],
            "seconds": round(time.time() - t, 2),
        })
    hits = [r["retrieval_hit"] for r in rows if r["retrieval_hit"] is not None]
    pure = [r["pure_retrieval_hit"] for r in rows if r["pure_retrieval_hit"] is not None]
    by_type: dict[str, list[bool]] = {}
    for r in rows:
        by_type.setdefault(r["type"], []).append(r["correct"])
    answerable = [r for r in rows if r["type"] != "unanswerable"]
    unanswerable = [r for r in rows if r["type"] == "unanswerable"]
    return {
        "retrieval_hit_rate": sum(hits) / len(hits) if hits else None,
        "pure_retrieval_hit_rate": sum(pure) / len(pure) if pure else None,
        # 拒答正确率：资料里没有答案的题，说了"不知道"的比例（越高越好）
        "refusal_accuracy": sum(r["refused"] for r in unanswerable) / len(unanswerable) if unanswerable else None,
        # 误拒率：资料里有答案的题，却说了"不知道"的比例（越低越好）
        "false_refusal_rate": sum(r["refused"] for r in answerable) / len(answerable) if answerable else None,
        "answer_accuracy": sum(r["correct"] for r in rows) / len(rows),
        "accuracy_by_type": {k: sum(v) / len(v) for k, v in by_type.items()},
        "rows": rows,
    }


def mean_std(xs: list[float]) -> tuple[float, float]:
    return statistics.mean(xs), (statistics.stdev(xs) if len(xs) > 1 else 0.0)


def write_summary() -> None:
    latest: dict[tuple[str, str], dict] = {}
    for p in sorted(RESULTS.glob("*_*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        latest[(data["model"], data["mode"])] = data  # 文件名按时间排序，后面的覆盖前面的
    models = sorted({m for m, _ in latest})
    keys = [(m, mode) for m in models for mode in MODES if (m, mode) in latest]
    lines = [
        "# 评测结果",
        "",
        "每个模型 × 模式取最近一次运行。检索是确定性的，多次运行的命中率相同；正确率的波动来自 LLM。",
        "",
        "- 系统来源命中率@5：整个系统（路由 + 结构化查询 + 检索）给出的前 5 条来源里有没有标准课号。",
        "- 纯检索命中率@5：只用检索器、不经过路由，前 5 条里有没有标准课号。用来对比三种检索模式。",
        "",
        "- 拒答正确率：资料里没有答案的题，回答\"不知道\"的比例（越高越好）。",
        "- 误拒率：资料里有答案的题，却回答\"不知道\"的比例（越低越好）。",
        "",
        "| 模式 | 题数 | 运行次数 | 系统来源命中率@5 | 纯检索命中率@5 | 答案正确率（均值 ± 标准差） | 拒答正确率 | 误拒率 | 模型 | 时间 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]

    def pct(x):
        return "—" if x is None else f"{x:.1%}"
    for key in keys:
        mode = key[1]
        d = latest[key]
        hit = "—" if d["retrieval_hit_rate_mean"] is None else f"{d['retrieval_hit_rate_mean']:.1%}"
        pure = d.get("pure_retrieval_hit_rate_mean")
        pure = "—" if pure is None else f"{pure:.1%}"
        lines.append(
            f"| {mode} | {d['n_questions']} | {d['runs']} | {hit} | {pure} | "
            f"{d['answer_accuracy_mean']:.1%} ± {d['answer_accuracy_std']:.1%} | "
            f"{pct(d.get('refusal_accuracy_mean'))} | {pct(d.get('false_refusal_rate_mean'))} | {d['model']} | {d['time']} |"
        )
    lines += ["", "## 按题型的答案正确率（均值）", "", "| 模型 | 模式 | " + " | ".join(
        ["prereq", "eligible", "section", "requirement", "description", "unanswerable"]) + " |", "|---" * 8 + "|"]
    for key in keys:
        if True:
            bt = latest[key]["accuracy_by_type_mean"]
            lines.append(f"| {key[0]} | {key[1]} | " + " | ".join(
                f"{bt[t]:.0%}" if t in bt else "—"
                for t in ["prereq", "eligible", "section", "requirement", "description", "unanswerable"]) + " |")
    (RESULTS / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=MODES, default="hybrid_rerank")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--set", choices=list(QUESTION_SETS), default="dev")
    args = ap.parse_args()

    questions = load_questions(args.set)
    runs = []
    for i in range(args.runs):
        print(f"第 {i + 1}/{args.runs} 次 ...")
        runs.append(run_once(questions, args.mode))
        print(f"  命中率 {runs[-1]['retrieval_hit_rate']}  正确率 {runs[-1]['answer_accuracy']:.3f}")

    hits = [r["retrieval_hit_rate"] for r in runs if r["retrieval_hit_rate"] is not None]
    pure = [r["pure_retrieval_hit_rate"] for r in runs if r["pure_retrieval_hit_rate"] is not None]
    acc_mean, acc_std = mean_std([r["answer_accuracy"] for r in runs])
    hit_mean, hit_std = mean_std(hits) if hits else (None, None)
    pure_mean = statistics.mean(pure) if pure else None
    types = runs[0]["accuracy_by_type"].keys()
    now = datetime.now()
    result = {
        "set": args.set, "mode": args.mode, "runs": args.runs, "n_questions": len(questions), "model": settings()[2],
        "time": now.strftime("%Y-%m-%d %H:%M"),
        "retrieval_hit_rate_mean": hit_mean, "retrieval_hit_rate_std": hit_std,
        "pure_retrieval_hit_rate_mean": pure_mean,
        "refusal_accuracy_mean": statistics.mean(r["refusal_accuracy"] for r in runs) if runs[0]["refusal_accuracy"] is not None else None,
        "false_refusal_rate_mean": statistics.mean(r["false_refusal_rate"] for r in runs) if runs[0]["false_refusal_rate"] is not None else None,
        "type_counts": {t: sum(1 for q in questions if q["type"] == t) for t in types},
        "answer_accuracy_mean": acc_mean, "answer_accuracy_std": acc_std,
        "accuracy_by_type_mean": {t: statistics.mean(r["accuracy_by_type"][t] for r in runs) for t in types},
        "llm_usage": dict(USAGE),
        "note": "检索是确定性的，多次运行命中率相同；正确率差异来自 LLM 生成。",
        "per_run": runs,
    }
    out_dir = RESULTS if args.set == "dev" else RESULTS / args.set
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = settings()[2].replace("/", "-").replace(":", "-")
    out = out_dir / f"{now:%Y%m%d-%H%M%S}_{args.mode}_{slug}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.set == "dev":
        write_summary()
    hit_s = "—" if hit_mean is None else f"{hit_mean:.1%} ± {hit_std:.1%}"
    print(f"\n{args.mode}: 检索命中率 {hit_s}（检索是确定性的，{args.runs} 次相同） | 答案正确率 {acc_mean:.1%} ± {acc_std:.1%}")
    print(f"写入 {out} 和 results/summary.md")


if __name__ == "__main__":
    main()
