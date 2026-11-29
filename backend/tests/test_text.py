from ingestion.text import html_to_text


def test_decodes_escaped_html_and_strips_tags():
    raw = "&lt;h2&gt;About us&lt;/h2&gt;&lt;p&gt;We build &amp;amp; ship.&lt;/p&gt;"
    assert html_to_text(raw) == "About us\nWe build & ship."


def test_keeps_list_items_on_separate_lines():
    raw = "<ul><li>Python</li><li>SQL</li></ul>"
    assert html_to_text(raw) == "Python\nSQL"


def test_collapses_extra_spaces_and_blank_lines():
    raw = "<p>Hello&nbsp;&nbsp;   world</p><p></p><p></p><p>Bye</p>"
    assert html_to_text(raw) == "Hello world\n\nBye"


def test_empty_input_returns_empty_string():
    assert html_to_text(None) == ""
    assert html_to_text("") == ""
