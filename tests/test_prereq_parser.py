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


# ---- 下面 5 条是 UMN 目录里的真实原文（2027 春季数据），解析结果已人工核对 ----

def test_real_csci4061_semicolon_is_top_level_and():
    text = ("2021 or EE 2361; CS upper div, CompE upper div., EE upper div., EE grad, ITI upper div., "
            "or dept. permission; no cr for grads in CSci.")
    r = parse_prereq(text, default_subject="CSCI")
    assert r.tree["op"] == "and"
    assert r.tree["args"][0] == {"op": "or", "args": [{"course": "CSCI 2021"}, {"course": "EE 2361"}]}
    assert courses_in(r.tree) == ["CSCI 2021", "EE 2361"]
    # 修了 2021 还要满足"高年级"等条件，代码判断不了 -> None（可能能选）
    assert evaluate(r.tree, {"CSCI 2021"}) is None
    assert evaluate(r.tree, set()) is False


def test_real_csci2033_subject_before_bracket():
    r = parse_prereq("CSCI [1103 OR 1113 OR 1133] & MATH [1271 OR 1371 OR 1571H]", default_subject="CSCI")
    assert to_text(r.tree) == "(CSCI 1103 OR CSCI 1113 OR CSCI 1133) AND (MATH 1271 OR MATH 1371 OR MATH 1571H)"
    assert r.warnings == []


def test_real_csci5304_lowercase_compact_codes():
    r = parse_prereq("csci2033 or math2142 or math2243 or math2373 or math4242", default_subject="CSCI")
    assert courses_in(r.tree) == ["CSCI 2033", "MATH 2142", "MATH 2243", "MATH 2373", "MATH 4242"]
    assert r.tree["op"] == "or"


def test_real_csci5105_bare_numbers_use_own_subject():
    r = parse_prereq("4061 or 5103 or instr consent", default_subject="CSCI")
    assert to_text(r.tree) == "CSCI 4061 OR CSCI 5103 OR instr consent"
    assert evaluate(r.tree, {"CSCI 4061"}) is True
    assert evaluate(r.tree, set()) is None


def test_real_math4653_recommended_is_not_required():
    r = parse_prereq("[2263 or 2374 or 2573]; [2283 or 2574 or 3283] recommended", default_subject="MATH")
    assert courses_in(r.tree) == ["MATH 2263", "MATH 2374", "MATH 2573"]
    assert evaluate(r.tree, {"MATH 2263"}) is True


def test_real_csci4271w_parenthetical_recommended():
    r = parse_prereq("CSCI 3081W (CSCI 4061 recommended but not required)", default_subject="CSCI")
    assert r.tree == {"course": "CSCI 3081W"}


def test_unparseable_text_is_unknown_not_eligible():
    # MATH 5445 原文。一个课号都没有，不能当成"没有先修"。
    r = parse_prereq("Linear algebra, differential equations", default_subject="MATH")
    assert r.tree is not None
    assert evaluate(r.tree, set()) is None


def test_unbalanced_parens_does_not_crash():
    r = parse_prereq("(CSCI 2021 or CSCI 2041")
    assert courses_in(r.tree) == ["CSCI 2021", "CSCI 2041"]
