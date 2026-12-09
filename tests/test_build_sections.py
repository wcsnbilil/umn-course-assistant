from scripts.build_sections import convert_section, term_name


def test_convert_section_drops_email_and_maps_thursday():
    raw = {"class_number": 12345, "number": "001", "component": "LEC", "print": "Y",
           "instruction_mode": {"description": "In Person"},
           "instructors": [{"name": "Jane Doe", "email": "jd@umn.edu", "role": "PI", "print": "Y"},
                           {"name": "TA Person", "email": "ta@umn.edu", "role": "TA", "print": "Y"}],
           "meeting_patterns": [{"start_time": "9:45", "end_time": "11:00",
                                 "location": {"location_id": "x", "description": "Keller 3-210"},
                                 "days": [{"name": "Tuesday", "abbreviation": "t"}, {"name": "Thursday", "abbreviation": "th"}]}]}
    s = convert_section(raw)
    assert s["instructors"] == ["Jane Doe"]
    assert "email" not in str(s) and "umn.edu" not in str(s)
    assert s["meetings"] == [{"days": ["T", "R"], "start": "09:45", "end": "11:00", "location": "Keller 3-210"}]


def test_hidden_section_skipped():
    assert convert_section({"print": "N"}) is None


def test_term_name():
    assert term_name("1273") == "Spring 2027"
