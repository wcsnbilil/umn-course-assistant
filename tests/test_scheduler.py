from src.scheduler import Prefs, bundles, solve


def sec(num, comp, days, start, end, prof="A Smith"):
    return {"class_number": num, "number": num, "component": comp, "mode": "In Person", "instructors": [prof],
            "meetings": [{"days": list(days), "start": start, "end": end, "location": ""}] if days else []}


DATA = {
    "CSCI 4041": [sec("001", "LEC", "MW", "09:45", "11:00", "Ann Kluver"), sec("002", "DIS", "F", "09:05", "09:55"),
                  sec("003", "DIS", "F", "10:10", "11:00"),
                  sec("010", "LEC", "TR", "13:00", "14:15", "Bob Lee"), sec("011", "DIS", "W", "16:00", "16:50")],
    "CSCI 4061": [sec("001", "LEC", "MW", "10:10", "11:25"), sec("010", "LEC", "TR", "09:45", "11:00")],
}


def test_bundles_pair_lecture_with_its_own_discussions():
    b = bundles(DATA["CSCI 4041"], Prefs())
    pairs = {tuple(s["number"] for s in x) for x in b}
    assert pairs == {("001", "002"), ("001", "003"), ("010", "011")}


def test_solve_has_no_conflicts():
    res, problems = solve(DATA, Prefs())
    assert not problems and res
    for s in res:
        nums = {c: [x["number"] for x in v] for c, v in s.picks.items()}
        # 4041 的 001 (MW 9:45-11:00) 和 4061 的 001 (MW 10:10) 冲突，不能同时出现
        assert not (nums["CSCI 4041"][0] == "001" and nums["CSCI 4061"][0] == "001")


def test_days_off_and_times_are_hard_constraints():
    res, _ = solve(DATA, Prefs(days_off={"F"}))
    assert all(s.picks["CSCI 4041"][0]["number"] == "010" for s in res)
    _, problems = solve(DATA, Prefs(earliest="12:00"))
    assert "CSCI 4061" in problems


def test_wanted_instructor_ranks_first():
    res, _ = solve(DATA, Prefs(want_instructors={"kluver"}))
    assert res[0].picks["CSCI 4041"][0]["instructors"] == ["Ann Kluver"]


def test_avoid_instructor():
    res, _ = solve(DATA, Prefs(avoid_instructors={"Kluver"}))
    assert all(s.picks["CSCI 4041"][0]["number"] == "010" for s in res)


def test_online_section_never_conflicts():
    data = {"X 1": [sec("001", "LEC", "", "", "")], "X 2": [sec("001", "LEC", "MW", "09:00", "10:00")]}
    res, problems = solve(data, Prefs(days_off={"M"} - {"M"}))
    assert not problems and len(res) == 1


def test_in_person_preferred_over_online():
    data = {"X 1": [sec("001", "LEC", "MW", "18:00", "20:05"), sec("003", "LEC", "", "", "")]}
    res, _ = solve(data, Prefs())
    assert res[0].picks["X 1"][0]["number"] == "001"
