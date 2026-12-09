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
