# UMN 双城选课问答助手

一个回答明尼苏达大学双城分校（UMN Twin Cities）选课问题的小工具。可以问：

- **先修课**："CSCI 4041 的先修课是什么？"
- **能不能选**："我修完了 CSCI 1933 和 CSCI 2011，可以选哪些 4 字头的 CSCI 课？" / "I took CSCI 2021 and 2041. Can I take CSCI 4061?"
- **专业要求和课程内容**："How many upper-division elective credits does the CS BS require?" / "Which course teaches computer vision?"

每个回答都带出处（课号 + 官方页面链接）。资料里查不到就回答"我不知道"。

数据只用 UMN 公开数据，不登录。覆盖 CSCI、MATH、EE 三个学科（共 493 门课）和 CS&E 系的 4 个专业要求页。

## 设计要点

1. **逻辑问题交给代码，不交给向量搜索。** "修完 A 和 B 能不能选 C"是 AND/OR 判断，不是相似度问题。先修原文被解析成一棵布尔表达式树，用三值逻辑求值：满足 / 不满足 / 判断不了（比如需要老师同意）。
2. **列表由代码生成。** "能选哪些课"的答案可能有几十门。试过让 7B 模型复述，11 门只写出 1 门，所以这类回答直接由代码写。
3. **来源由代码附加。** 模型只能引用上下文编号 [1][2]，链接由代码根据编号附在后面，模型没有机会编链接。
4. **查不到就不调模型。** 检索最高相似度低于阈值（0.60）时直接回答"我不知道"。阈值是看真实分数定的：无关问题（"附近哪家披萨好吃"）最高约 0.47，真实问题一般在 0.68 以上。
5. **路由用规则。** 课号用正则识别（支持 `csci4041`、裸数字 `4041` 沿用前一个学科、中文问句），再按关键词分成 prereq / eligible / search 三类。0 成本、可测试，出错时一眼能看出原因。
6. **不用框架。** 没用 LangChain 之类的库，也没做多 Agent。整个流程就是：路由 → 结构化查询或检索 → 拼上下文 → 一次 LLM 调用。

## 架构

```mermaid
flowchart LR
    Q[用户问题] --> R{规则路由}
    R -- prereq --> S1[查 SQLite<br/>先修原文 + 解析树]
    R -- eligible --> S2[先修树三值求值<br/>能选 / 可能 / 不能选]
    R -- search --> V[检索<br/>vector / hybrid / hybrid_rerank]
    S1 --> C[带编号的上下文]
    V -- 分数够高 --> C
    V -- 分数太低 --> IDK[我不知道]
    S2 --> T[代码直接生成回答]
    C --> L[LLM<br/>只根据上下文回答]
    L --> A[回答 + 代码附加的来源链接]
    T --> A

    subgraph 离线一次性
      F1[courses.umn.edu<br/>公开课程列表] --> DB[(courses.db)]
      F2[公开目录页<br/>每 2 秒 1 页] --> DB
      F3[CS 专业要求页] --> IDX[(向量 + BM25 索引)]
      DB --> IDX
    end
```

## 数据从哪来

| 来源 | 内容 | 抓取方式 |
|---|---|---|
| `courses.umn.edu`（UMN ASR 公开接口） | 每个学科的课号、标题、学分、描述（含 "prereq:"）、course_id | 每个学科 1 个请求 |
| `umtc.catalog.prod.coursedog.com/courses/<id>` | 官方目录页，作为出处链接，描述以这里为准 | 每页间隔 ≥ 2 秒，结果缓存，可断点续抓 |
| `cse.umn.edu/cs/...` 4 个页面 | CS 学位要求、技术选修、高年级数学要求、方向 | 每页间隔 ≥ 2 秒 |

最初计划用 Coursedog 的 JSON 接口，但它返回 401（要登录）。我们不绕过登录，所以改成上面的做法。目录页 id 是 course_id 后面加 `1`（例如 CSCI 4041：`003675` → `0036751`），抓取时逐页核对了标题。

## 运行方法（PowerShell）

需要 Python 3.12。虚拟环境放在 OneDrive 外面，避免同步几百 MB 的包。

```powershell
py -3.12 -m venv $env:USERPROFILE\.venvs\umn-course-assistant
& $env:USERPROFILE\.venvs\umn-course-assistant\Scripts\Activate.ps1
pip install -r requirements.txt
```

配置模型（复制 `.env.example` 为 `.env` 再改）。本地开发用 Ollama：

```powershell
Copy-Item .env.example .env
ollama pull qwen2.5:7b
```

在 `.env` 里换成 Ollama 那三行（`LLM_BASE_URL=http://localhost:11434/v1` 等）。线上用 Groq 时填 Groq 的 key。key 只放在 `.env` 或 Streamlit secrets 里，不进代码和 git。

准备数据（只需要一次，抓取约 30–40 分钟）：

```powershell
python scripts/fetch_courses.py
python scripts/fetch_requirements.py
python scripts/build_db.py
python scripts/build_index.py
```

启动页面、跑测试、跑评测：

```powershell
streamlit run app.py
```

```powershell
python -m pytest -q
```

```powershell
python scripts/run_eval.py --mode hybrid_rerank --runs 3
```

部署到 Streamlit Community Cloud 前要注意：`data/courses.db` 和 `data/index/` 现在在 `.gitignore` 里（合起来约 2 MB）。线上没有这两个文件就无法回答，部署时需要把它们提交上去，或者在启动时重新生成。

## 评测

评测题在 `eval/questions.jsonl`，共 40 道，5 类各 8 道（先修 / 能不能选 / 专业要求 / 课程内容 / 无法回答），中英文都有。**评测题由 AI 辅助起草，逐条对照官方数据核对**（课程数据库和抓下来的 cse.umn.edu 页面原文）。写法见 `eval/README.md`。

指标：
- **系统来源命中率@5**：整个系统给出的前 5 条来源里有没有标准课号。
- **纯检索命中率@5**：只用检索器、不经过路由，前 5 条里有没有标准课号。用来对比三种检索模式。
- **答案正确率**：规则判分。标准课号和关键词都出现在答案里才算对；"无法回答"类要求答案说"不知道"。

每个模式跑 3 次，报均值和标准差。检索是确定性的，3 次命中率一定相同；正确率的波动只来自 LLM。

### 结果（2026-12-09，本地 Ollama qwen2.5:7b，temperature 0，40 题 × 3 次）

| 模式 | 系统来源命中率@5 | 纯检索命中率@5 | 答案正确率（均值 ± 标准差） | 平均每题耗时 |
|---|---|---|---|---|
| vector | 96.3% | 63.0% | 85.0% ± 0.0% | 0.37 秒 |
| hybrid | 96.3% | 81.5% | **87.5% ± 0.0%** | 0.40 秒 |
| hybrid_rerank | 96.3% | **96.3%** | 85.0% ± 0.0% | 1.60 秒 |

按题型的答案正确率：

| 模式 | 先修 | 能不能选 | 专业要求 | 课程内容 | 无法回答 |
|---|---|---|---|---|---|
| vector | 88% | 100% | 50% | 88% | 100% |
| hybrid | 88% | 100% | 62% | 88% | 100% |
| hybrid_rerank | 88% | 100% | 50% | 88% | 100% |

3 次运行结果完全一样（标准差 0）：检索是确定性的，本地模型在 temperature 0 下输出也稳定。耗时包含 LLM 调用（RTX 4070）。完整结果在 `results/`。

### 第一轮 → 第二轮：评测找到的问题

第一轮（存档在 `results/v1/`）答案正确率是 vector 80.0% / hybrid 77.5% / hybrid_rerank 80.0%。看失败的题，找到 4 个问题：

1. **路由 bug**："requirement"（专业要求）里含 "require"，被错分到先修路由，上下文里没有要求页，模型只能说不知道。改成整词匹配，加了测试。
2. **切块切断句子**：答案所在的块以 "...passed with a grade of C- or better" 开头，前半句在上一块。改成按行切块。
3. **回答不点名课号**：比如问 CSCI 5105 的先修，模型只回答 "CSCI 4061 OR CSCI 5103 [1]"，内容对但没说是哪门课。提示词改成先说出被问的课号。
4. **评测脚本 bug**：命中率只看来源标题，专业要求页的标题是页面名，课号在正文里，所以永远算不中。改成标题和正文都看。所以第一轮的命中率和第二轮不能直接比。

改完后正确率变成 85.0% / 87.5% / 85.0%。没有再针对剩下的题继续调，避免过拟合这 40 道题。

### 剩下的错误

- **专业要求题（最弱，50–62%）**：上下文里有答案，7B 模型仍然说"不知道"（r5 最低成绩、r6 BA 学分），或者漏掉条件（r3 没提到 CSCI 5525 需要老师许可）。vector 模式下 r4 甚至答反了（说 MATH 4242 不算）。这是模型能力的问题，换更大的模型（比如 Groq 上的模型）可能会好。
- **中文内容题**（d6 "哪门课讲数据挖掘"）：英文向量模型检索不到。
- **判分偏严**：规则判分只看关键词。比如 hybrid_rerank 对 r4 的回答内容是对的，但没出现 "yes"，被判错。

## 对比实验

**1. 三种检索模式。** 只看检索器本身，hybrid 比 vector 命中率高 18.5 个百分点（63.0% → 81.5%），重排再高 14.8 个百分点（→ 96.3%）。说明 BM25 对课号这类精确词有用，cross-encoder 重排也有用。但最终答案正确率三者差不多（85–87.5%），因为：大部分题走的是结构化查询，不经过检索；剩下的错误主要卡在 7B 模型上。重排让每题多花约 1.2 秒。线上默认用 hybrid_rerank，因为它检索最准，生成模型换大以后收益会体现出来。

**2. 先修和能不能选：结构化查询 vs 纯检索。** 只用 vector 检索时，16 道先修/能不能选题里只有 7 道能把相关的课找进前 5（先修 5/8，能不能选 2/8）。而且就算找到了，向量检索也没法做 AND/OR 判断。走结构化查询后这 16 道题判对 15 道。剩下 1 道（p6）的先修内容是对的，只是回答没点名被问的课号 CSCI 4511W，被规则判错。

## 已知问题

- **假设用户是本科生。** "Graduate Student Standing"、博士/硕士身份这类条件一律当作不满足。
- **同意类条件判为"可能"。** "instructor consent"、"upper division standing"、"CSE student" 这类代码判断不了的条件，结果是"可能可以选"，需要学生自己确认。
- **共同修读（co-requisite）当作先修处理。** 偏保守：没修过就判"不能选"，实际上可以同时修。
- **部分课的先修没写在文字里。** 例如 CSCI 4551、4801、4921 在两个来源里都没有先修文字，会被当作"没有先修"。官方系统里可能有结构化的要求，我们拿不到。
- **解析器有剩余 warning。** 493 门课里约 70 门有 warning，大部分是无害的说明文字（例如 "offered for one yr"）。整段看不懂的先修会判为"可能"，不会误判成"能选"。
- **只覆盖 CSCI、MATH、EE。** 其他学科的课出现在先修里时，只能按课号判断，问这些课本身会查不到。
- **中文检索较弱。** 向量模型 bge-small-en 是英文模型，纯中文的内容类问题（例如"哪门课讲数据挖掘"）效果差。先修和能不能选的问题由规则处理，不受影响。
- **数据会过时。** 数据是 2027 春季学期的一次性快照。以官方目录为准。

## 隐私

页面只匿名统计每天的提问次数（key 形如 `q:2026-12-09`）。不保存问题内容、IP 或任何个人信息。

## 项目结构

```
src/
  config.py          路径和配置
  prereq_parser.py   先修原文 -> AND/OR 树，三值求值
  structured.py      查课、查先修、能选哪些课
  retrieval.py       vector / hybrid / hybrid_rerank 检索
  router.py          规则路由
  llm.py             OpenAI 兼容客户端（Groq / Ollama）
  answer.py          拼上下文、调用模型、附加来源
  counter.py         匿名每日计数
scripts/             抓取、建库、建索引、评测
eval/                评测题
tests/               单元测试
app.py               Streamlit 页面
```
