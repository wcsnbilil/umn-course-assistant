"""先修和"能不能选"的回答由代码生成：不调用 LLM，也不需要检索索引。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import answer as answer_mod  # noqa: E402
from src import structured  # noqa: E402
from tests.test_structured import make_db  # noqa: E402


@pytest.fixture(autouse=True)
def fake_db_and_no_llm(monkeypatch):
    monkeypatch.setattr(structured, "_con", make_db())

    def no_llm(*args, **kwargs):
        raise AssertionError("这类问题不应该调用 LLM")

    monkeypatch.setattr(answer_mod, "chat", no_llm)


def test_prereq_answer_is_templated_and_cited():
    a = answer_mod.answer("What are the prerequisites for CSCI 4041?")
    assert a.route.intent == "prereq" and not a.used_llm
    assert a.text.startswith("Prerequisites for CSCI 4041 Algorithms [1]")
    assert "CSCI 2011" in a.text
    assert a.sources[0]["url"] == "https://example/4041"


def test_prereq_answer_chinese():
    a = answer_mod.answer("CSCI 4061 的先修是什么？")
    assert a.text.startswith("CSCI 4061 Operating Systems 的先修要求 [1]")


def test_eligible_target_answer():
    a = answer_mod.answer("I took CSCI 1933 and CSCI 2011. Can I take CSCI 4041?")
    assert a.route.intent == "eligible" and not a.used_llm
    assert "Yes, you can take" in a.text


def test_eligible_list_answer_chinese():
    a = answer_mod.answer("我修完了 CSCI 1933 和 CSCI 2011，可以选哪些 4 字头的 CSCI 课？")
    assert "CSCI 4041" in a.text and "可以选" in a.text
    assert "CSCI 4061" in a.text  # 需要老师同意 -> 列在"可能可以选"里


def test_clean_text_fixes_unicode_spaces_and_hyphens():
    assert answer_mod.clean_text("CSCI 5521 needs C‑ or better ") == "CSCI 5521 needs C- or better"


def test_eligible_question_first_order_is_not_judged_on_nothing():
    # 以前 "can I take X if I took Y" 把 Y 也当成想选的课，已修课为空，答 "Not yet"。
    a = answer_mod.answer("Can I take CSCI 4041 if I took CSCI 1933 and CSCI 2011?")
    assert a.route.intent == "eligible" and a.text.startswith("CSCI 4041: Yes, you can take")


def test_prereq_answer_lists_two_courses():
    a = answer_mod.answer("prereqs for CSCI 4041 and CSCI 4061?")
    assert "Prerequisites for CSCI 4041" in a.text and "Prerequisites for CSCI 4061" in a.text
    assert len(a.sources) == 2


def test_section_answer_from_schedule_data(monkeypatch):
    fake = {"term_name": "Spring 2027", "courses": {"CSCI 4041": [
        {"class_number": "1", "number": "002", "component": "DIS", "mode": "In Person", "instructors": ["TA Two"],
         "meetings": [{"days": ["F"], "start": "10:10", "end": "11:00", "location": "Room B"}]},
        {"class_number": "2", "number": "001", "component": "LEC", "mode": "In Person", "instructors": ["Prof One"],
         "meetings": [{"days": ["T", "R"], "start": "09:45", "end": "11:00", "location": "Room A"}]}]}}
    monkeypatch.setattr(answer_mod.sections, "load", lambda: fake)
    a = answer_mod.answer("Who teaches CSCI 4041?")
    assert a.route.intent == "section" and not a.used_llm
    assert a.text.splitlines()[1].startswith("- 001 LEC: TR 9:45 AM")  # 讲课排在前面
    assert "Prof One" in a.text
    # 问别的学期：不拿这学期的数据硬答
    assert "don't know" in answer_mod.answer("Who teaches CSCI 4041 in fall 2027?").text


def test_chinese_open_question_is_translated_before_search(monkeypatch):
    seen = {}

    def fake_chat(messages, **kw):
        if "Translate" in messages[0]["content"]:
            return "Which course teaches machine learning?"
        return "CSCI 5521 [1]"

    def fake_search(question, mode, codes, k=5):
        seen["q"] = question
        ctx = answer_mod._Context()
        ctx.add("CSCI 5521 ML", "https://example/5521", "machine learning")
        return ctx, []

    monkeypatch.setattr(answer_mod, "chat", fake_chat)
    monkeypatch.setattr(answer_mod, "_search_context", fake_search)
    a = answer_mod.answer("哪门课讲机器学习？")
    assert seen["q"] == "Which course teaches machine learning?" and a.used_llm


def test_translation_failure_falls_back_to_original(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(answer_mod, "chat", broken)
    assert answer_mod.search_query("哪门课讲机器学习？") == "哪门课讲机器学习？"
    assert answer_mod.search_query("Which course?") == "Which course?"
