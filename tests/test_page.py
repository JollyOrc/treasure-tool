"""US-2 | AC-1: the page a player sees."""
import re
from html.parser import HTMLParser

from treasure.webpage import render


def body(long, short="Ring"):
    return re.search(r"<main>(.*)</main>", render(short, long), re.S).group(1)


def test_title_and_text():
    page = render("Süße Brühe", "Ätzend.")
    assert "<title>Süße Brühe</title>" in page and "<h1>Süße Brühe</h1>" in page and "<p>Ätzend.</p>" in page
    assert 'charset="utf-8"' in page and "width=device-width" in page and "noindex" in page
    assert "prefers-color-scheme: dark" in page


def test_paragraphs_and_line_breaks():
    assert "<p>One<br>two</p>\n<p>Three</p>" in body("One\ntwo\n\n\nThree")


def test_lists_quotes_bold_italics_links():
    b = body("Before\n- one\n- **two**\n\n1. first\n2. second\n\n> said\n> she\n\nAn *old* and _odd_ [map](https://t.test/a?b=1&c=2).")
    assert "<p>Before</p>" in b and "<ul><li>one</li><li><strong>two</strong></li></ul>" in b
    assert "<ol><li>first</li><li>second</li></ol>" in b
    assert "<blockquote><p>said<br>she</p></blockquote>" in b
    assert "<em>old</em> and <em>odd</em>" in b
    assert '<a href="https://t.test/a?b=1&amp;c=2" rel="noreferrer">map</a>' in b


def test_list_keeps_its_first_number():
    assert '<ol start="3"><li>third</li></ol>' in body("3. third")


def test_everything_else_stays_plain():
    for text in ("2 * 3 * 4", "snake_case_name", "a | b", "`code`", "5 > 3", "**open"):
        assert text.replace(">", "&gt;") in body(text)


def test_html_and_script_are_text():
    evil = '<script>alert(1)</script> <img src=x onerror=alert(1)> [x](javascript:alert(1)) [y](https://t.test/"onclick="alert(1))'
    page = render(evil, evil + "\n- " + evil + "\n\n> " + evil)
    tags = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            tags.append(tag)
            assert not any(k.startswith("on") for k, _ in attrs), attrs
            assert not any("javascript" in (v or "") for k, v in attrs if k == "href")
    P().feed(page)
    assert "script" not in tags and "img" not in tags
    assert "default-src 'none'" in page


def test_nothing_from_elsewhere():
    assert not re.search(r"https?://|src=|@import|url\(|<link", render("Ring", "Gold."))


def test_same_input_same_page():
    assert render("Ring", "Gold.") == render("Ring", "Gold.")
