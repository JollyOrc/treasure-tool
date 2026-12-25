"""US-2 | AC-1: the page a player sees after scanning."""
import html
import re

INLINE = re.compile(
    r"\[(?P<text>[^\]\n]+)\]\((?P<url>https?://[^\s()<>\"']+)\)"
    r"|\*\*(?=\S)(?P<bold>.+?)(?<=\S)\*\*"
    r"|(?<![\w*])\*(?=[^\s*])(?P<star>.+?)(?<=[^\s*])\*(?![\w*])"
    r"|(?<!\w)_(?=[^\s_])(?P<line>.+?)(?<=[^\s_])_(?!\w)", re.S)
ITEM = re.compile(r"[ \t]*(?:[-*+]|(\d{1,9})[.)])[ \t]+(.*)")
QUOTE = re.compile(r" {0,3}>[ \t]?(.*)")

TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow, noarchive">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title}</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ margin: 0; background: #f3ead7; color: #2b2118; font: 1.35rem/1.55 Georgia, "Times New Roman", serif; }}
main {{ max-width: 34rem; margin: 0 auto; padding: 2rem 1.4rem 4rem; overflow-wrap: break-word; }}
h1 {{ font-size: 2.1rem; line-height: 1.2; margin: 0 0 1.4rem; }}
blockquote {{ margin: 1rem 0; padding-left: 1rem; border-left: 4px solid #a08a68; }}
a {{ color: inherit; }}
@media (prefers-color-scheme: dark) {{ body {{ background: #1d1813; color: #eee3cf; }} }}
</style>
</head>
<body>
<main>{main}</main>
</body>
</html>
"""


def _inline(text: str) -> str:
    """The only way from a note's text to the page; everything is escaped."""
    out, end = [], 0
    for m in INLINE.finditer(text):
        out.append(html.escape(text[end:m.start()]))
        end = m.end()
        if m["url"]:
            out.append(f'<a href="{html.escape(m["url"])}" rel="noreferrer">{_inline(m["text"])}</a>')
        elif m["bold"]:
            out.append(f"<strong>{_inline(m['bold'])}</strong>")
        else:
            out.append(f"<em>{_inline(m['star'] or m['line'])}</em>")
    return "".join(out) + html.escape(text[end:])


def _paragraph(lines) -> str:
    return "<p>" + _inline("\n".join(s.strip() for s in lines)).replace("\n", "<br>") + "</p>"


def _kind(line: str) -> str:
    if QUOTE.match(line):
        return "quote"
    m = ITEM.match(line)
    return "text" if not m else "ol" if m[1] else "ul"


def _blocks(text: str) -> list:
    out, group, kind = [], [], None

    def close():
        if not group:
            return
        if kind == "quote":
            inner = "\n".join(QUOTE.match(s)[1] for s in group)
            out.append("<blockquote>" + "\n".join(_blocks(inner)) + "</blockquote>")
        elif kind == "text":
            out.append(_paragraph(group))
        else:
            first = ITEM.match(group[0])[1]
            start = f' start="{int(first)}"' if kind == "ol" and int(first) != 1 else ""
            items = "".join(f"<li>{_inline(ITEM.match(s)[2])}</li>" for s in group)
            out.append(f"<{kind}{start}>{items}</{kind}>")
        group.clear()

    for line in text.split("\n"):
        new = _kind(line) if line.strip() else None
        if new != kind:
            close()
        kind = new
        if new:
            group.append(line)
    close()
    return out


def render(short: str, long: str) -> str:
    title = html.escape(short)
    return TEMPLATE.format(title=title, main=f"<h1>{title}</h1>\n" + "\n".join(_blocks(long)))
