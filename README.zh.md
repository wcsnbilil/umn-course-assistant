# UMN 双城选课问答助手

[English](README.md) | 中文

一个回答明尼苏达大学双城分校（UMN Twin Cities）选课问题的小工具。可以问：

- **先修课**："CSCI 4041 的先修课是什么？"
- **能不能选**："我修完了 CSCI 1933 和 CSCI 2011，可以选哪些 4 字头的 CSCI 课？" / "I took CSCI 2021 and 2041. Can I take CSCI 4061?"
- **专业要求和课程内容**："How many upper-division elective credits does the CS BS require?" / "Which course teaches computer vision?"

每个回答都带出处（课号 + 官方页面链接）。资料里查不到就回答"我不知道"。

网站还有这些页面（左侧边栏切换）：

- **课程目录 / 课程详情**：搜课，看先修课、学完能解锁哪些课、这学期的开课时间和教授。
- **自动排课**：一句话说要什么课、什么教授、什么时间（例如"周五不上课，10 点以后开始"），给出几种不冲突的周课表。模型只把这句话翻译成约束，冲突检查和搜索由代码完成（`src/scheduler.py`）。
- **教授**：这学期谁教哪些课，附 Rate My Professors 链接。RMP 的条款不允许抓取，所以只给链接，不显示它的评分；历年给分同理只链接到 Gopher Grades。
- **评测与数据**：直接读 `results/summary.md`，网页上的数字和评测结果一致。

开课时间来自 courses.umn.edu 公开接口（不登录），由 `scripts/build_sections.py` 整理成 `data/sections.json`，不存教师邮箱。

**在线试用**：https://umn-course-assistant-kfacm45x5qspwptg66kxii.streamlit.app/ （Streamlit Community Cloud 免费版，一段时间没人访问会休眠，打开后等几十秒唤醒。开放类问题用 Groq 免费额度，额度用完时会提示稍后再试。）

数据只用 UMN 公开数据，不登录。覆盖 CSCI、MATH、EE 三个学科（共 493 门课）和 CS&E 系的 4 个专业要求页。

**结果一览**（100 道评测题）：线上用的 Groq gpt-oss-20b 答案正确率 97%，本地 qwen2.5:7b 96%；先修和能不能选的 40 道题全对；资料里没有答案的 20 道题全部回答"不知道"。这 100 题也用来调过系统，算开发集；另有一份留出集，见[留出集](#留出集)。详见[评测](#评测)。

## 设计要点

1. **确定的结果由代码给出，LLM 只回答开放问题。** "修完 A 和 B 能不能选 C"是 AND/OR 判断，不是相似度问题。先修原文被解析成一棵布尔表达式树，用三值逻辑求值：满足 / 不满足 / 判断不了（比如需要老师同意）。先修和能不能选的回答都由代码模板生成，不经过 LLM。原因：试过让 7B 模型复述，它会漏掉列表里的大部分课，或者不说是哪门课的先修。
2. **来源由代码附加。** 模型只能引用上下文编号 [1][2]，链接由代码根据编号附在后面，模型没有机会编链接。
3. **查不到就不调模型。** 检索最高相似度低于阈值（0.60）时直接回答"我不知道"。阈值是看真实分数定的：无关问题（"附近哪家披萨好吃"）最高约 0.47，真实问题一般在 0.68 以上。
4. **路由用规则。** 课号用正则识别（支持 `csci4041`、裸数字 `4041` 沿用前一个学科、中文问句），再按关键词分成 prereq / eligible / section（谁教、几点、在哪）/ search 四类，只有 search 调 LLM。0 成本、可测试，出错时一眼能看出原因。
5. **专业要求页按 HTML 小节切块。** 按段落、列表项取文字，句子不会被行内链接切断；每块开头带"页面 > 上级标题 > 小节标题"，比如"Specializations > Robotics > Fundamental technical elective courses"，单看一块也知道它属于哪个方向。
6. **不用框架。** 没用 LangChain 之类的库，也没做多 Agent。整个流程就是：路由 → 结构化查询或检索 → 拼上下文 → 最多一次 LLM 调用。

## 架构

```mermaid
flowchart LR
    Q[用户问题] --> R{规则路由}
    R -- prereq --> S1[查 SQLite<br/>先修原文 + 解析树]
    R -- eligible --> S2[先修树三值求值<br/>能选 / 可能 / 不能选]
    R -- search --> V[检索<br/>vector / hybrid / hybrid_rerank]
    S1 --> T[代码模板生成回答]
    S2 --> T
    V -- 分数够高 --> C[带编号的上下文]
    V -- 分数太低 --> IDK[我不知道]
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

## 数据来源和合规

| 来源 | 内容 | 抓取方式 |
|---|---|---|
| `courses.umn.edu`（UMN ASR 公开接口） | 每个学科的课号、标题、学分、描述（含 "prereq:"）、course_id | 每个学科 1 个请求 |
| `umtc.catalog.prod.coursedog.com/courses/<id>` | 官方目录页，作为出处链接，描述以这里为准 | 每页间隔 ≥ 2 秒 |
| `cse.umn.edu/cs/...` 4 个页面 | CS 学位要求、技术选修、高年级数学要求、方向 | 每页间隔 ≥ 2 秒 |

- **只用公开数据，不登录。** 最初计划用 Coursedog 的 JSON 接口，但它返回 401（要登录）。我们不绕过登录，改成上面的公开来源。
- **遵守 robots.txt。** 目录站的 robots.txt 是 `Allow: /`；cse.umn.edu 只禁止带 `?` 的链接和后台路径，这几页允许。
- **限速、只抓一次。** 所有请求之间至少隔 2 秒，User-Agent 写明是学生项目。结果缓存在 `data/raw/`（不提交），可以断点续抓；之后都读缓存。493 门课的目录页全部找到（目录页 id 是 course_id 后面加 `1`，例如 CSCI 4041：`003675` → `0036751`，抓取时逐页核对了标题）。
- **数据快照**：2027 春季学期（ASR 学期代码 1273），2026-12-09 抓取。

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

课程库 `data/courses.db` 和检索索引 `data/index/` 已经提交在仓库里，可以直接启动页面：

```powershell
streamlit run app.py
```

跑测试（不调用 LLM、不联网）：

```powershell
python -m pytest -q
```

跑评测：

```powershell
python scripts/run_eval.py --mode hybrid --runs 3
```

用哪个模型由 `.env` 决定。结果按"模型 × 模式"写进 `results/summary.md`。

启动 HTTP 接口（FastAPI，和网站共用 `src/` 里的代码）：

```powershell
uvicorn api:app --reload
```

打开 http://127.0.0.1:8000/docs 看接口文档并在线试。接口有：`GET /health`、`GET /courses`、`GET /courses/{code}`、`GET /courses/{code}/prereqs`、`POST /eligible`、`POST /ask`、`POST /schedule`。`/schedule` 只用规则解析一句话，不调 LLM。输入由 Pydantic 校验，格式不对返回 422。

部署到 Streamlit Community Cloud：入口文件选 `app.py`，Python 选 3.12，在 Secrets 里填 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`（可选 `COUNTER_REST_URL`、`COUNTER_REST_TOKEN`）。第一次启动会下载约 65 MB 的向量模型，本地测约 6 秒。

想重新抓数据时（约 30–40 分钟）：

```powershell
python scripts/fetch_courses.py
python scripts/fetch_requirements.py --force
python scripts/build_db.py
python scripts/build_index.py
```

## 评测

评测题在 `eval/questions.jsonl`：100 道，5 类各 20 道，其中 14 道是中文问题。**评测题由 AI 辅助起草，逐条对照官方数据核对**：课程题对照目录里的先修原文（不是只看解析器的输出）、标题和学分；专业要求题对照 cse.umn.edu 页面原文。写法见 `eval/README.md`。

| 类型 | 例子 |
|---|---|
| prereq（20） | "What are the prerequisites for CSCI 4041?" |
| eligible（20） | "I took CSCI 1913 and CSCI 2011. Can I take CSCI 2041?" |
| requirement（20） | "How many semesters of second language does the CS BA require?" |
| description（20） | "Which course covers modern cryptography?" |
| unanswerable（20） | 不存在的课（CSCI 9999）、没覆盖的学科（PSY 1001）、数据里没有的信息（老师、教室、上课时间、教材、天气） |

指标：
- **答案正确率**：规则判分。标准课号和关键词都出现在答案里才算对（关键词可以写几种说法，如 `six|6`）；无法回答类要求答案说"不知道"。
- **纯检索命中率@5**：只用检索器、不经过路由，前 5 条里有没有标准课号（看标题和正文）。用来对比三种检索模式。
- **系统来源命中率@5**：整个系统给出的前 5 条来源里有没有标准课号。
- **拒答正确率**：无法回答的题里，回答"不知道"的比例（越高越好）。
- **误拒率**：能回答的题里，却回答"不知道"的比例（越低越好）。

### 结果（2026-12-09，temperature 0，100 题）

| 模型 | 模式 | 运行次数 | 答案正确率 | 纯检索命中率@5 | 系统来源命中率@5 | 拒答正确率 | 误拒率 |
|---|---|---|---|---|---|---|---|
| Groq openai/gpt-oss-20b | hybrid | 1 | **97.0%** | 86.6% | 95.5% | 100% | 3.8% |
| Groq openai/gpt-oss-20b | hybrid_rerank | 1 | **97.0%** | 94.0% | 95.5% | 100% | 3.8% |
| 本地 qwen2.5:7b | vector | 3 | 96.0% ± 0.0% | 65.7% | 95.5% | 100% | 5.0% |
| 本地 qwen2.5:7b | hybrid | 3 | 96.0% ± 0.0% | 86.6% | 95.5% | 100% | 5.0% |
| 本地 qwen2.5:7b | hybrid_rerank | 3 | 96.0% ± 0.0% | 94.0% | 95.5% | 100% | 5.0% |

按题型的答案正确率（所有行都一样）：

| 模型 | 先修 | 能不能选 | 专业要求 | 课程内容 | 无法回答 |
|---|---|---|---|---|---|
| Groq gpt-oss-20b | 100% | 100% | 95% | 90% | 100% |
| qwen2.5:7b | 100% | 100% | 90% | 90% | 100% |

- **Groq 只跑了 1 次。** 免费额度每天约 20 万 token，一轮 100 题用约 6.7 万 token（57 次模型调用），当天的额度只够试跑 1 轮加正式 2 轮。所以 Groq 没有标准差。本地 qwen 跑 3 次，结果完全一样（标准差 0）。
- **耗时。** 本地 qwen（RTX 4070）检索类题平均：vector 0.34 秒、hybrid 0.38 秒、hybrid_rerank 1.78 秒（取自上一轮单独运行的测量；这一轮和 Groq 评测同时跑，耗时不准）。Groq 平均约 6 秒，主要是在等免费额度的限流（每分钟 8000 token），不是模型本身慢。先修和能不能选的题不调 LLM，几乎不花时间。
- 完整结果（每道题的回答和来源）在 `results/`。

**错题逐条看过。** 规则判分和人工判断这一轮是一致的：判错的题都是真错。
- qwen 错 4 道：2 道中文内容题（d6 "哪门课讲数据挖掘"、d17 "哪门课讲计算机网络"），英文向量模型检索不到；2 道专业要求题答案在上下文里，模型仍然说"不知道"（r6、r15；hybrid_rerank 是 r6、r5）。
- Groq 错 3 道：同样的 d6、d17，加上 1 道误拒（hybrid 是 r15，hybrid_rerank 是 r5）。
- 剩下的错误全是"检索不到"或"说不知道"，没有一道是编造答案。

## 对比实验

### 1. 三种检索模式：检索差很多，答案一样

只看检索器本身，hybrid 比 vector 命中率高 20.9 个百分点（65.7% → 86.6%），重排再高 7.4 个（→ 94.0%）。但这一轮三种模式的答案正确率一样。按题型拆开：

| 题型 | 走哪条路 | 纯检索命中（vector → hybrid → rerank） | qwen 答案正确（三种模式） |
|---|---|---|---|
| 先修 20 + 能不能选 20 | 结构化查询，**不用检索** | 21/40 → 34/40 → 39/40 | 40/40、40/40、40/40 |
| 专业要求 20 + 课程内容 20 | 检索 + LLM | 23/27 → 24/27 → 24/27 | 36/40、36/40、36/40 |
| 无法回答 20 | 检索，分数低就直接说不知道 | — | 20/20、20/20、20/20 |

（检索命中只能算有标准课号的题，所以专业要求题只有 7 道计入。）

1. **检索命中率的提升大部分来自先修和能不能选的题**（21 → 39），而这些题根本不走检索，所以不影响答案。
2. **真正走检索的题，三种模式的命中几乎一样**（23 → 24 → 24）。原因是问题里点名的课会被直接放进上下文，专业要求页也只有几十块，vector 的前 5 条通常已经包含答案。
3. **上一轮（v5）的差距来自生成端。** 上一轮 vector 86%、hybrid 和 hybrid_rerank 90%。这一轮只改了一处：在问题后面用代码写明回答语言（"Answer in English." / "用中文回答。"），原来只在系统提示里写"用问题的语言回答"。改完后三种模式都到 96%，原来答错的 6–10 道专业要求题全部答对，没有新增错题。这说明 7B 模型对上下文的顺序和组合很敏感，提示词更明确以后，检索上的差别就不再影响结果。

结论：**页面默认用 hybrid**：正确率和 hybrid_rerank 一样，不需要额外下载 88 MB 的重排模型，每题快约 1.4 秒。vector 正确率也一样，但纯检索命中率低很多，题目更难时风险更大。

### 2. 先修和能不能选：结构化查询 vs 纯检索

只用 vector 检索时，这 40 道题里只有 21 道能把相关的课找进前 5；就算找到了，检索也没法做 AND/OR 判断。走结构化查询后，两个模型都是 40 道全对。这是"逻辑问题不能只靠向量搜索"最直接的证据。

### 3. 换模型：本地 7B vs Groq gpt-oss-20b

同样的检索和提示词，Groq gpt-oss-20b 比本地 qwen2.5:7b 多答对 1 道（97% vs 96%），误拒少 1 道。差别很小，因为一半的题由代码回答，剩下的错题主要是检索问题（中文）。换模型时发现 gpt-oss 会输出窄不换行空格（`CSCI\u202f5521`）和不换行连字符（`C\u2011`），代码里统一换成普通字符，否则用户复制课号会出问题，规则判分也会误判。

## 迭代记录

每一轮都是看失败的题找原因，改完再全量重跑。**前三轮是 40 道题，第四轮起是 100 道题，题目变了，前三轮的数字不能直接和最新结果比**。旧结果在 git 历史里（提交 `0f44b41` 的 `results/v1` 到 `results/v5`）。表里都是本地 qwen2.5:7b 的结果。

| 轮次 | 题数 | 答案正确率（vector / hybrid / hybrid_rerank） | 这一轮之后改了什么 |
|---|---|---|---|
| v1 | 40 | 80.0% / 77.5% / 80.0% | 路由 bug："requirement" 含 "require"，被分到先修；切块切断句子；回答不点名课号；评测脚本只看来源标题 |
| v2 | 40 | 85.0% / 87.5% / 85.0% | 专业要求页改成按 HTML 小节切块；提示词改成"上下文里有就回答"、是非题先答 Yes/No |
| v3 | 40 | 84.2% / 87.5% / 85.0% | 小节标题带上上级标题；评测集扩到 100 道；加拒答指标 |
| v4 | 100 | 82.0% / 87.0% / 86.0% | 先修回答改成代码模板（7B 模型常常不说是哪门课的先修） |
| v5 | 100 | 86.0% / 90.0% / 90.0% | 接入 Groq 时发现 gpt-oss 会把英文问题答成中文：改成由代码写明回答语言；清理不换行空格和连字符 |
| **最新** | 100 | **96.0% / 96.0% / 96.0%** | — |

v1 的命中率是在评测脚本 bug 修复前算的，和之后不可比。v5 之后的改动来自换模型时发现的问题，不是针对某道错题调的；之后也没有再针对剩下的错题调，避免过拟合这 100 道题。

### 留出集

用来调系统的题，分数一定好看。所以另写了 32 道新题（`eval/heldout.jsonl`）：换了课、换成学生真会用的随意说法，**在改任何代码之前先提交**。

它马上找到一个真 bug："can i take 4061 if i took 2021" 被很有把握地答成"还不能选"。原因是路由默认已修课写在前面，这句话顺序反了，两门课都被当成"想选的课"，已修课为空。开发集的 40 道先修题全是标准语序，一直没发现。

修了这个和另外三处：没说修过什么就不判断"能不能选"（改为给先修要求）；常见问法（"what do I need before"、"after"、"I've done"、"上了"）以前漏掉，会落到 LLM；聊天问"谁教、几点上"时说不知道，但网站自己有 Spring 2027 开课数据，现在由代码直接回答。顺便修了判分：以前答案里另一门课的 "Yes" 能让答错的题判成对。

开发集里 4 道"谁教 / 几点 / 哪个教室"的题原来算"资料里没有"，现在数据有了，改成 section 题。上面的表是 2026-12-09 改动前的结果。留出集带 LLM 的完整一轮还没跑：`python scripts/run_eval.py --set heldout --mode hybrid --runs 1`。

## 已知问题

- **假设用户是本科生。** "Graduate Student Standing"、博士/硕士身份这类条件一律当作不满足。
- **同意类条件判为"可能"。** "instructor consent"、"upper division standing"、"CSE student" 这类代码判断不了的条件，结果是"可能可以选"，需要学生自己确认。
- **共同修读（co-requisite）当作先修处理。** 偏保守：没修过就判"不能选"，实际上可以同时修。
- **部分课的先修没写在文字里。** 例如 CSCI 4551、4801、4921 在两个来源里都没有先修文字，会被当作"没有先修"。官方系统里可能有结构化的要求，我们拿不到。
- **解析器有剩余 warning。** 493 门课里有 71 门有 warning，大部分是无害的说明文字（例如 "offered for one yr"）。整段看不懂的先修会判为"可能"，不会误判成"能选"。
- **只覆盖 CSCI、MATH、EE。** 其他学科的课出现在先修里时，只能按课号判断；问这些课本身会查不到。
- **中文内容题较弱。** 向量模型 bge-small-en 是英文模型，纯中文的内容类问题检索不到（评测里 2 道这样的题两个模型都错了）。先修和能不能选的问题由规则处理，中文没问题。可以换成多语言向量模型，代价是模型更大、冷启动更慢。
- **会误拒。** 答案在上下文里，模型偶尔仍说"不知道"（能回答的题里误拒率：qwen 5%、Groq 3.8%）。宁可不答也不编，但会漏掉能答的问题。
- **Groq 结果只有 1 次运行。** 受免费额度限制，没有标准差。
- **规则判分。** 关键词匹配可能误判。这一轮的错题逐条看过，判分和人工一致；上一轮曾有 3 道答对但被判错。
- **线上计数会丢。** 没配置 Upstash 时，计数记在应用自己的 SQLite 文件里，Streamlit Cloud 重启或重新部署后会清零。
- **数据会过时。** 数据是 2027 春季学期的一次性快照。以官方目录为准。

## 隐私

页面只匿名统计每天的提问次数（key 形如 `q:2026-12-09`）。不保存问题内容、IP 或任何个人信息。配置了 Upstash Redis 就记在那里，否则记在本地 SQLite。

## 项目结构

```
src/
  config.py          路径和配置
  prereq_parser.py   先修原文 -> AND/OR 树，三值求值
  structured.py      查课、查先修、能选哪些课
  pages.py           专业要求页 HTML -> 带标题的小节
  retrieval.py       vector / hybrid / hybrid_rerank 检索
  router.py          规则路由
  llm.py             OpenAI 兼容客户端（Groq / Ollama）
  answer.py          代码模板回答、拼上下文、调用模型、附加来源
  counter.py         匿名每日计数
scripts/             抓取、建库、建索引、评测
eval/                评测题
results/             评测结果（最新一轮在根目录，旧轮次在 v1-v5）
tests/               单元测试（74 个）
app.py               Streamlit 页面
api.py               FastAPI 接口
```
