import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.pages import page_sections, section_chunks  # noqa: E402

HTML = """
<html><body><nav>menu</nav><main>
<h1>Upper division math</h1>
<p>Students must take an <a href="#">upper division math</a> course.</p>
<h2>Approved course options</h2>
<ul>
  <li>CSCI 4011 - 4 cr</li>
  <li>CSCI 5525 - 3 cr<ul><li>Needs instructor permission.</li></ul></li>
</ul>
<h2>Questions?</h2>
<p>Email the advising team.</p>
</main></body></html>
"""


def test_inline_link_does_not_split_sentence():
    sections = page_sections(HTML)
    assert sections[0] == ("Upper division math", ["Students must take an upper division math course."])


def test_nested_list_keeps_parent_and_child_once():
    blocks = page_sections(HTML)[1][1]
    assert blocks == ["CSCI 4011 - 4 cr", "CSCI 5525 - 3 cr", "Needs instructor permission."]


def test_stops_at_questions_heading():
    text = "\n".join(section_chunks("Page", HTML))
    assert "advising team" not in text
    assert "Page > Approved course options" in text
