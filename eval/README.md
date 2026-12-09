# 评测题

`questions.jsonl` 每行一道题：

```json
{"id": "p1", "type": "prereq", "question": "...", "gold_courses": ["CSCI 4041"], "gold_answer_keywords": ["CSCI 2011"]}
```

- `type`：prereq（先修）/ eligible（修完某些课能选什么）/ requirement（专业要求）/ description（课程内容）/ unanswerable（资料里没有答案）
- `gold_courses`：正确答案必须提到的课号。也用来算检索命中率（前 5 条来源里出现任一个就算命中）。
- `gold_answer_keywords`：答案里必须出现的词（不分大小写）。unanswerable 类留空，判分看答案里有没有"不知道 / don't know"。

现在有 100 条，5 类各 20 条，其中 13 条是中文问题。**评测题由 AI 辅助起草，逐条对照官方数据核对**：课程题对照目录里的先修原文（不是只看解析器的输出，避免"拿系统自己的结果当标准答案"）、标题和学分；专业要求题对照 cse.umn.edu 页面原文。

- `gold_answer_keywords` 里可以用 `|` 写几种说法，例如 `"six|6"`，答案里出现任一个就算。
- unanswerable 类包括：目录里不存在的课（CSCI 9999、CSCI 1000）、没覆盖的学科（PSY 1001），以及数据里没有的信息（老师、教室、上课时间、选课开放时间、教材、评价、天气等）。

以后加题时：
1. 标准答案要对照官方数据核对：课程用 `python scripts/build_db.py` 生成的 data/courses.db，或者目录网页；专业要求看 data/raw/pages/ 里的页面。
2. 关键词选答案里一定会出现、又不会碰巧出现的词（比如课号、"23"），不要选太宽泛的词。
3. 中英文问题都要有。

跑评测：

```powershell
python scripts/run_eval.py --mode hybrid_rerank --runs 3
```
