# UMN Course Assistant

English | [中文](README.zh.md)

An AI assistant that helps University of Minnesota Twin Cities students plan their courses.
Students ask questions in plain English or Chinese. The assistant answers with a link to the official source.

**Try it live:** https://umn-course-assistant-kfacm45x5qspwptg66kxii.streamlit.app/
(No sign-up needed. The free host sleeps when idle, so the first load can take about 30 seconds.)

## The problem

Picking courses at UMN is slow. The information is spread across the course catalog, department pages, and the class schedule. Students have to read long prerequisite rules like "CSCI 2011 or MATH 2283, and CSCI 1933" and work out by hand if they qualify.

## What it does

- **Answers course questions.** For example: "What are the prerequisites for CSCI 4041?", "I took CSCI 2021 and 2041. Can I take CSCI 4061?" or "Who teaches CSCI 4041 this spring?"
- **Shows its sources.** Every answer links to the official UMN page it came from.
- **Says "I don't know" instead of guessing.** If the answer is not in the data, it does not make one up.
- **Builds a weekly schedule.** Students describe what they want, such as "no classes on Friday, nothing before 10 AM". The assistant suggests several weekly schedules with no time conflicts, using real Spring 2027 class times.
- **Course catalog.** Browse 493 courses and see what each course requires and what it unlocks next.
- **Professor page.** See who teaches what this semester, with links to Rate My Professors and Gopher Grades.
- **REST API.** The same features are available as a JSON API built with FastAPI, so other apps can use them.

## Results

I tested the assistant on 100 questions and checked each answer against official UMN data.
These 100 questions were also used to tune the system, so treat them as a development set. A separate held-out set is described below.

| What was measured | Result |
|---|---|
| Correct answers, live version (Groq `openai/gpt-oss-20b`, 1 run) | **97%** |
| Correct answers, local model (`qwen2.5:7b`, 3 runs, same result each time) | **96%** |
| Prerequisite and "can I take it?" questions (40 questions, answered by code, not the LLM) | **100%** for both models |
| Questions with no answer in the data, where it correctly said "I don't know" (20 questions) | **100%** |
| Made-up answers among the wrong ones | **0** |

**Held-out check.** A 100-question set you tune on will always look good. So I wrote 32 new questions in messier, real-student wording (`eval/heldout.jsonl`) and committed them before changing any code. They found a real bug: "can I take 4061 if I took 2021" was answered "Not yet" with full confidence, because the router expected the courses in the other order. The 40 dev questions never caught it. That bug and three similar gaps are fixed, and the questions are now regression tests.

Held-out results (hybrid search, 1 run each): `qwen2.5:7b` 96.9%, `gpt-oss-20b` 93.8%, `gpt-oss-120b` 96.9%. Every model said "I don't know" on all unanswerable questions, and none refused an answerable one. Since I looked at these questions while fixing bugs, they are no longer a clean held-out set; the next round needs new questions.

**Chinese questions.** Users of the live site said it answered "I don't know" to almost everything. The cause was not the LLM: the search model only reads English, so Chinese questions retrieved unrelated courses, and the LLM correctly refused. Chinese open questions are now translated to English before search. With that fix and `gpt-oss-120b`, the dev set reached 97% with a 1.2% false-refusal rate (was 3.6%-4.8%).
The dev numbers above are from 2026-12-09. Since then, 4 questions about class times moved from "no answer in the data" to answerable, because the chat now uses the schedule data.

All wrong answers were cases where the assistant could not find the information or said "I don't know". None were invented facts. Full results are in [`results/summary.md`](results/summary.md).

## Key facts

- **Coverage:** 493 courses in Computer Science (CSCI), Math (MATH), and Electrical Engineering (EE), plus 4 Computer Science degree requirement pages.
- **Schedule data:** Spring 2027, 231 courses, 1,103 class sections, 190 instructors.
- **Data:** Public UMN data only. No logins. It follows each site's rules for automated access and waits at least 2 seconds between page requests.
- **Privacy:** It only counts how many questions are asked per day. It does not store questions or personal information.
- **Rate My Professors and Gopher Grades:** Links only. No data is copied from these sites.
- **Quality checks:** 74 automated tests.
- **Interface language:** The website menus are in Chinese. Questions can be asked in English or Chinese, and it answers in the same language.

## Skills shown

Python, large language model (LLM) applications, retrieval-augmented generation (RAG), search and ranking, evaluation design, web scraping, SQLite, FastAPI (REST API), Streamlit, and cloud deployment.

---

## Technical details

The rest of this page is for engineers.

### How it works

```mermaid
flowchart LR
    Q[Question] --> R{Rule-based router}
    R -- prerequisites --> S1[SQLite lookup<br/>prereq text + parsed tree]
    R -- eligibility --> S2[Evaluate prereq tree<br/>yes / maybe / no]
    R -- open question --> V[Search<br/>vector / hybrid / hybrid_rerank]
    S1 --> T[Answer from code template]
    S2 --> T
    V -- score high enough --> C[Numbered context]
    V -- score too low --> IDK["I don't know"]
    C --> L[LLM<br/>answers only from context]
    L --> A[Answer + source links added by code]
    T --> A
```

Design choices:

1. **Logic questions are answered by code, not the LLM.** "Can I take C after A and B?" is an AND/OR question, not a similarity question. Prerequisite text is parsed into a boolean tree and evaluated with three values: yes, no, or unknown (for example, "instructor consent"). An early test showed a 7B model often dropped courses when restating prerequisite lists.
2. **Links are added by code.** The model can only cite context numbers like [1] and [2]. Code turns those into links, so the model cannot invent a URL.
3. **No match means no LLM call.** If the top search score is below 0.60, the assistant says "I don't know". The threshold comes from real scores: off-topic questions scored about 0.47, real questions usually above 0.68.
4. **Rule-based routing.** Course codes are found with regular expressions (`csci4041`, a bare `4041`, Chinese questions). Keywords pick one of four routes: prerequisites, eligibility, class times and instructors, or open search. Only open search uses the LLM. It costs nothing and is easy to test.
5. **Requirement pages are split by HTML section.** Each chunk starts with its heading path, such as "Specializations > Robotics > Fundamental technical elective courses".
6. **No framework.** No LangChain, no multi-agent setup. The flow is: route, look up or search, build context, at most one LLM call.
7. **Scheduler.** The LLM only turns the request into constraints. Conflict checks and the search for schedules are plain code (`src/scheduler.py`).

### Evaluation

The 100 questions are in [`eval/questions.jsonl`](eval/questions.jsonl): 20 each of prerequisites, eligibility, degree requirements, course content, and unanswerable questions. 14 are in Chinese. The questions were drafted with AI help, then each one was checked by hand against the official catalog text and department pages.

Metrics (all from the same run, 2026-12-09, temperature 0):

| Model | Search mode | Runs | Answer accuracy | Retrieval-only hit@5 | System source hit@5 | Correct "I don't know" | False "I don't know" |
|---|---|---|---|---|---|---|---|
| Groq openai/gpt-oss-20b | hybrid | 1 | 97.0% | 86.6% | 95.5% | 100% | 3.8% |
| Groq openai/gpt-oss-20b | hybrid_rerank | 1 | 97.0% | 94.0% | 95.5% | 100% | 3.8% |
| qwen2.5:7b (local) | vector | 3 | 96.0% ± 0.0 | 65.7% | 95.5% | 100% | 5.0% |
| qwen2.5:7b (local) | hybrid | 3 | 96.0% ± 0.0 | 86.6% | 95.5% | 100% | 5.0% |
| qwen2.5:7b (local) | hybrid_rerank | 3 | 96.0% ± 0.0 | 94.0% | 95.5% | 100% | 5.0% |

- **Answer accuracy:** the right course code and keywords appear in the answer.
- **System source hit@5 (95.5%):** the full system's top 5 sources include the right course.
- **Retrieval-only hit@5 (94.0% best):** the search step alone, without routing. Used to compare search modes.
- Groq was run once because of the free-tier token limit, so it has no standard deviation.

What the experiments showed:

- **Code beats search for logic questions.** With vector search alone, only 21 of 40 prerequisite and eligibility questions found the right course in the top 5. With the structured lookup, both models got all 40 right.
- **Better search did not change accuracy here.** Hybrid search raised retrieval hit@5 from 65.7% to 86.6%, and reranking to 94.0%. Most of that gain was on questions that use the structured path anyway. The live site uses hybrid: same accuracy as rerank, no extra 88 MB model, about 1.4 seconds faster per question.
- **Iteration.** Accuracy with the local model went from 80% to 96% over six rounds. Each round fixed a real cause found in the failed questions (routing bug, chunking, prompt language). Details are in [README.zh.md](README.zh.md). Old round results are in git history (commit `0f44b41`, folders `results/v1` to `results/v5`).

### Known limits

- Assumes the user is an undergraduate.
- Conditions like "instructor consent" give a "maybe" answer.
- Co-requisites are treated as prerequisites (cautious).
- The embedding model is English-only. Chinese open questions are translated by the LLM before search, which costs one extra LLM call.
- Sometimes says "I don't know" when the answer was in the context (3.8% to 5% of answerable questions).
- Data is a one-time snapshot of Spring 2027. The official catalog is the final word.

### Data sources

| Source | Used for |
|---|---|
| `courses.umn.edu` (public UMN class search API) | Course list, credits, descriptions, Spring 2027 class times |
| `umtc.catalog.prod.coursedog.com` | Official catalog pages, used as source links |
| `cse.umn.edu/cs/...` (4 pages) | CS degree requirements |

The catalog's JSON API needs a login, so it is not used. Instructor emails are not stored.

### Run it locally

Requires Python 3.12. Commands below are for PowerShell.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # then set LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
streamlit run app.py
```

For a free local model, install Ollama, run `ollama pull qwen2.5:7b`, and point `.env` at `http://localhost:11434/v1`. API keys go only in `.env` or Streamlit secrets, never in git.

The course database and search index are already in the repo, so no scraping is needed.

```powershell
python -m pytest -q                                   # tests, no network or LLM
python scripts/run_eval.py --mode hybrid --runs 3     # evaluation
```

### REST API (FastAPI)

The API uses the same code as the website. Start it locally:

```powershell
uvicorn api:app --reload
```

Interactive docs are at http://127.0.0.1:8000/docs.

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Status, course count, term |
| GET | `/courses?subject=CSCI&q=data` | Search the catalog |
| GET | `/courses/{code}` | Course details, prerequisites, courses it unlocks, sections this term |
| GET | `/courses/{code}/prereqs` | Prerequisite text and parsed and/or tree |
| POST | `/eligible` | Given completed courses, list courses you can take |
| POST | `/ask` | Ask a question; answer comes with sources |
| POST | `/schedule` | Build conflict-free weekly schedules |

Example:

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/schedule -ContentType application/json `
  -Body '{"text": "CSCI 4041 and 4061, no class on Friday, after 10am"}'
```

Course codes work with or without a space (`CSCI4041` or `CSCI 4041`). `/ask` needs an LLM configured in `.env`, except for prerequisite and eligibility questions, which code answers directly. `/schedule` parses `text` with rules only and never calls the LLM. Inputs are validated by Pydantic; bad input returns 422.

### Project layout

```
app.py          Streamlit entry point and sidebar
api.py          FastAPI app (REST API)
views/          Pages: chat, catalog, course, schedule, professors, eval
src/            Router, prerequisite parser, search, LLM client, scheduler
scripts/        Scraping, database and index building, evaluation
eval/           100 dev questions and 32 held-out questions
results/        Evaluation results (dev set at top level, held-out in results/heldout/)
tests/          74 unit tests
data/           courses.db, search index, sections.json
```
