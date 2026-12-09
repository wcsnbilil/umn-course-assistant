"""FastAPI 接口测试。用仓库里提交的 courses.db 和 sections.json，不调 LLM。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402

client = TestClient(api.app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok" and r.json()["courses"] > 0


def test_list_courses_filters_by_subject_and_query():
    rows = client.get("/courses", params={"subject": "CSCI", "q": "4041"}).json()
    assert [c["code"] for c in rows] == ["CSCI 4041"]


def test_course_detail_accepts_code_without_space():
    r = client.get("/courses/csci4041")
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == "CSCI 4041"
    assert body["prereq"]["text"]
    assert isinstance(body["sections"], list)


def test_unknown_course_is_404():
    assert client.get("/courses/CSCI9999").status_code == 404
    assert client.get("/courses/CSCI9999/prereqs").status_code == 404


def test_prereqs_have_tree():
    body = client.get("/courses/CSCI 4041/prereqs").json()
    assert body["tree"] is not None and body["readable"]


def test_eligible_groups():
    body = client.post("/eligible", json={"completed": ["CSCI 1133", "CSCI 1933", "CSCI 2011"]}).json()
    assert set(body) == {"eligible", "maybe", "not_eligible"}
    assert all(c["code"].startswith("CSCI 4") for c in body["eligible"])


def test_ask_prereq_is_answered_by_code_without_llm():
    body = client.post("/ask", json={"question": "What are the prerequisites for CSCI 4041?"}).json()
    assert body["intent"] == "prereq" and body["used_llm"] is False
    assert "CSCI 4041" in body["answer"] and body["sources"]


def test_ask_returns_503_when_llm_fails(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no model")
    monkeypatch.setattr(api, "answer", boom)
    assert client.post("/ask", json={"question": "hi"}).status_code == 503


def test_ask_rejects_bad_input():
    assert client.post("/ask", json={"question": ""}).status_code == 422
    assert client.post("/ask", json={"question": "x", "mode": "bad"}).status_code == 422


def test_schedule_from_text():
    body = client.post("/schedule", json={"text": "CSCI 4041 and 4061, no class on Friday"}).json()
    assert body["courses"] == ["CSCI 4041", "CSCI 4061"]
    assert body["prefs"]["days_off"] == ["F"] and body["schedules"]
    for s in body["schedules"]:
        for secs in s["picks"].values():
            assert all("F" not in m["days"] for sec in secs for m in sec["meetings"])


def test_schedule_validation_and_missing():
    assert client.post("/schedule", json={}).status_code == 422
    assert client.post("/schedule", json={"courses": ["CSCI 4041"], "earliest": "25:00"}).status_code == 422
    body = client.post("/schedule", json={"courses": ["CSCI 9999"]}).json()
    assert body["missing"] == ["CSCI 9999"] and body["schedules"] == [] and body["problems"]
