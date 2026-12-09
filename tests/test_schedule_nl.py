from src.schedule_nl import parse_rules


def test_chinese_request():
    courses, p = parse_rules("我要上 CSCI 4041、4061 和 MATH 2243，周五不上课，10 点以后开始，下午5点前结束")
    assert courses == ["CSCI 4041", "CSCI 4061", "MATH 2243"]
    assert p.days_off == {"F"} and p.earliest == "10:00" and p.latest == "17:00"


def test_english_request():
    courses, p = parse_rules("CSCI 4041 and CSCI 4061, no class on Friday, after 9:30am, before 4pm")
    assert courses == ["CSCI 4041", "CSCI 4061"]
    assert p.days_off == {"F"} and p.earliest == "09:30" and p.latest == "16:00"


def test_day_off_only_in_same_clause():
    _, p = parse_rules("周一周三有课都行，周五不上课")
    assert p.days_off == {"F"}
