import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.router import route  # noqa: E402


def test_prereq_chinese_compact_code():
    r = route("csci4041的先修课是什么？")
    assert r.intent == "prereq" and r.courses == ["CSCI 4041"]


def test_prereq_english():
    r = route("What are the prerequisites for CSCI 5521?")
    assert r.intent == "prereq" and r.courses == ["CSCI 5521"]


def test_bare_number_inherits_subject():
    r = route("修完 MATH 1271 和 1272 能选什么？")
    assert r.intent == "eligible"
    assert r.completed == ["MATH 1271", "MATH 1272"]


def test_eligible_with_level():
    r = route("我修完了 csci1933 和 2011，可以选哪些4字头的课？")
    assert r.intent == "eligible"
    assert r.completed == ["CSCI 1933", "CSCI 2011"]
    assert r.level == "4" and r.targets == []


def test_eligible_with_target_english():
    r = route("I took CSCI 1933 and 2011. Can I take 4041?")
    assert r.intent == "eligible"
    assert r.completed == ["CSCI 1933", "CSCI 2011"]
    assert r.targets == ["CSCI 4041"]


def test_unknown_word_not_subject():
    r = route("I have taken 2041, what can I take at the 5000 level?")
    assert r.completed == ["CSCI 2041"] and r.level == "5"


def test_requirement_is_not_prereq():
    # 评测里发现的 bug："requirement" 不能触发先修路由
    assert route("Can CSCI 5525 be used for the upper division math-oriented requirement?").intent == "search"
    assert route("What is required before taking CSCI 2033?").intent == "prereq"


def test_search_default():
    assert route("Which courses cover machine learning?").intent == "search"
    # 两个课号问先修，不走 prereq（只支持一门课）
    assert route("prereqs of CSCI 4041 and CSCI 4061").intent == "search"
