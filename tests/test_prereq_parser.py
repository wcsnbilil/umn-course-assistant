"""先修解析器的测试。第一条是 CSCI 4041 在目录上的真实原文，其余是常见写法。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.prereq_parser import courses_in, evaluate, parse_prereq, to_text  # noqa: E402


def test_real_csci4041():
    text = "[(CSCI 1913 or CSCI 1933 or CSCI 1933H) and CSCI 2011] or Graduate Student Standing"
    r = parse_prereq(text)
    assert r.tree == {
        "op": "or",
        "args": [
            {"op": "and", "args": [
                {"op": "or", "args": [
                    {"course": "CSCI 1913"}, {"course": "CSCI 1933"}, {"course": "CSCI 1933H"}]},
                {"course": "CSCI 2011"},
            ]},
            {"other": "graduate student standing"},
        ],
    }
    assert evaluate(r.tree, {"CSCI 1933", "CSCI 2011"}) is True
    assert evaluate(r.tree, {"CSCI 1933"}) is False  # 本科生：研究生条件视为不满足


def test_bare_number_inherits_subject():
    r = parse_prereq("CSCI 2021 or 2041")
    assert r.tree == {"op": "or", "args": [{"course": "CSCI 2021"}, {"course": "CSCI 2041"}]}


def test_comma_list_with_or_is_or():
    r = parse_prereq("CSCI 1913, 1933, or 2041")
    assert r.tree["op"] == "or"
    assert courses_in(r.tree) == ["CSCI 1913", "CSCI 1933", "CSCI 2041"]


def test_comma_without_or_is_and():
    r = parse_prereq("Prereq: CSCI 2021, MATH 2243")
    assert r.tree == {"op": "and", "args": [{"course": "CSCI 2021"}, {"course": "MATH 2243"}]}


def test_and_binds_tighter_than_or():
    r = parse_prereq("CSCI 4041 and CSCI 2021 or CSCI 4011")
    assert to_text(r.tree) == "(CSCI 4041 AND CSCI 2021) OR CSCI 4011"


def test_consent_is_unknown():
    r = parse_prereq("CSCI 4041 or instructor consent")
    assert evaluate(r.tree, set()) is None
    assert evaluate(r.tree, {"CSCI 4041"}) is True


def test_grade_noise_dropped():
    r = parse_prereq("Minimum grade of C- in CSCI 2041")
    assert r.tree == {"course": "CSCI 2041"}
    assert r.warnings == []


def test_concurrent_flag():
    r = parse_prereq("MATH 1272; concurrent registration is allowed")
    assert r.concurrent_ok
    assert courses_in(r.tree) == ["MATH 1272"]


def test_empty():
    r = parse_prereq("")
    assert r.tree is None
    assert evaluate(r.tree, set()) is True


def test_unbalanced_parens_does_not_crash():
    r = parse_prereq("(CSCI 2021 or CSCI 2041")
    assert courses_in(r.tree) == ["CSCI 2021", "CSCI 2041"]
