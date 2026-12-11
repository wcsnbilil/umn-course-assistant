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
    # 两个课号问先修：两门都列出来
    r = route("prereqs of CSCI 4041 and CSCI 4061")
    assert r.intent == "prereq" and r.courses == ["CSCI 4041", "CSCI 4061"]


def test_eligible_question_first_then_completed():
    # 以前把两门都当成"想选的课"，已修课为空，直接答 "Not yet"（错的）
    r = route("can i take 4061 if i took 2021")
    assert r.intent == "eligible" and r.targets == ["CSCI 4061"] and r.completed == ["CSCI 2021"]
    r = route("Can I take CSCI 4211 after CSCI 2021?")
    assert r.targets == ["CSCI 4211"] and r.completed == ["CSCI 2021"]


def test_eligible_more_phrasings():
    assert route("I've done 1913 and 2011. Can I take 2041?").completed == ["CSCI 1913", "CSCI 2011"]
    r = route("我上了 1933 和 2011，能不能上 4041？")
    assert r.completed == ["CSCI 1933", "CSCI 2011"] and r.targets == ["CSCI 4041"]
    # "done" 按整词匹配
    assert route("abandoned 1933, can I take 4041?").intent != "eligible"


def test_no_completed_courses_falls_back_to_prereq():
    # 没说修过什么，不判断能不能选，改为给出先修要求
    r = route("can I take CSCI 4041 after graduating?")
    assert r.intent == "prereq" and r.courses == ["CSCI 4041"]


def test_prereq_phrasings():
    assert route("What do I need before taking CSCI 4131?").intent == "prereq"
    assert route("what should i take before 4211").courses == ["CSCI 4211"]


def test_section_route():
    assert route("Who teaches CSCI 4041?").intent == "section"
    assert route("CSCI 2021 的老师是谁？").intent == "section"
    assert route("When does the CSCI 4061 lecture meet?").intent == "section"
    # 没有课号不走 section
    assert route("Which professor is the best?").intent == "search"
