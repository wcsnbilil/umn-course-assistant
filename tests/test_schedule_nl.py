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


def test_english_casual_request():
    # 网站英文界面的示例句，和 Reddit 上常见的说法
    courses, p = parse_rules("CSCI 4041, 4061 and MATH 2243, Kluver if possible, no Friday classes, after 10am")
    assert courses == ["CSCI 4041", "CSCI 4061", "MATH 2243"]
    assert p.days_off == {"F"} and p.earliest == "10:00" and p.latest is None


def test_english_nothing_before_after():
    _, p = parse_rules("CSCI 4041, nothing before 10 am, nothing after 5pm, nothing on Fridays")
    assert p.earliest == "10:00" and p.latest == "17:00" and p.days_off == {"F"}
