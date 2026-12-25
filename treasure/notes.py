"""Reads treasure notes. Never writes to them."""
import dataclasses
import hashlib
import pathlib
import re
import unicodedata

HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
PROPERTIES = re.compile(r"---[ \t]*\n.*?\n---[ \t]*(?=\n|$)", re.S)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
UNIQUE = re.compile(r"(?<!\S)#unique(?![\w/-])", re.I)
COMMENTS = (re.compile(r"%%.*?%%", re.S), re.compile(r"<!--.*?-->", re.S))
EMBED = re.compile(r"!\[\[[^\]\n]*\]\]|!\[[^\]\n]*\]\([^)\n]*\)")
WIKILINK = re.compile(r"\[\[([^\]\n|]*)(?:\|([^\]\n]*))?\]\]")
LINK = re.compile(r"\[([^\]\n]*)\]\(([^)\n]*)\)")
ASKS = re.compile(r"""^label[ \t]*:[ \t]*["']?ask["']?[ \t]*$""", re.I | re.M)
VALUE = re.compile(r"\s*[-*+][ \t]+(?:(\d{1,6})[ \t]*[×x](?:[ \t]+|$))?(.*)")
EMPHASIS = re.compile(r"(\*\*|__|==|~~|\*|_|`)(?=\S)(.+?)(?<=\S)\1")


@dataclasses.dataclass(frozen=True)
class Entry:
    category: str
    short: str
    long: str
    unique: bool
    line: int

    @property
    def fingerprint(self) -> str:
        """Same treasure, same fingerprint; any change of text gives another."""
        parts = "\0".join((self.category, self.short, self.long))
        return hashlib.sha256(parts.encode()).hexdigest()


@dataclasses.dataclass(frozen=True)
class Problem:
    note: str
    line: int
    text: str


@dataclasses.dataclass
class Library:
    categories: dict
    problems: list
    values: dict = dataclasses.field(default_factory=dict)  # name -> [(weight, text)]


def load(folder) -> Library:
    """US-1 | AC-1: every note in the folder is a category."""
    folder, lib = pathlib.Path(folder), Library({}, [])
    if not folder.is_dir():
        lib.problems.append(Problem("", 0, f"Treasure folder not found: {folder}"))
        return lib
    for path in sorted(folder.glob("*.md")):
        if path.name.startswith("."):
            continue
        name = unicodedata.normalize("NFC", path.stem)
        try:
            text = path.read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            lib.problems.append(Problem(name, 0, "The note is not UTF-8 text and was skipped"))
            continue
        except OSError as e:
            lib.problems.append(Problem(name, 0, f"The note could not be read: {e.strerror}"))
            continue
        if asks_for_label(text):
            lib.values[name], problems = parse_values(name, text)
        else:
            lib.categories[name], problems = parse(name, text)
        lib.problems += problems
    return lib


def _blank(text: str) -> str:
    """Keeps line numbers right when text is taken out."""
    return "\n" * text.count("\n")


def _without_private(text: str):
    """US-1 | AC-2: removes properties and comments.

    Returns the text and whether it was cut at a comment that is never closed.
    With an odd number of %% nobody can tell which text is private, so
    everything from the first %% on is held back.
    """
    if m := PROPERTIES.match(text):
        text = _blank(m.group()) + text[m.end():]
    cut = len(text)
    if text.count("%%") % 2:
        cut = text.index("%%")
    kept = COMMENTS[0].sub(lambda m: _blank(m.group()), text[:cut])
    kept = COMMENTS[1].sub(lambda m: _blank(m.group()), kept)
    is_cut = cut < len(text)
    if "<!--" in kept:
        kept, is_cut = kept[:kept.index("<!--")], True
    return kept, is_cut


def _plain_links(text: str, keep_web: bool) -> str:
    """US-1 | AC-2: links to notes become plain text; web links may stay."""
    def wiki(m):
        target, _, heading = m.group(1).partition("#")
        return m.group(2) or target.rsplit("/", 1)[-1].removesuffix(".md") or heading

    def link(m):
        web = re.match(r"https?://", m.group(2))
        return m.group() if web and keep_web else m.group(1)
    return LINK.sub(link, WIKILINK.sub(wiki, text))


def asks_for_label(text: str) -> bool:
    """US-3 | AC-1: a value note says "label: ask" in its properties."""
    m = PROPERTIES.match(text.replace("\r\n", "\n"))
    return bool(m and ASKS.search(m.group()))


def parse_values(category: str, text: str):
    """US-3 | AC-1: one value per list line. Returns ([(weight, text)], problems)."""
    text, held = _without_private(text.replace("\r\n", "\n"))
    lines, values, problems = text.split("\n"), [], []
    if held:
        problems.append(Problem(category, len(lines), "A comment is never closed. This line and everything below it is held back"))
        lines.pop()
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        m = VALUE.fullmatch(line)
        value = _plain_links(EMBED.sub("", m[2]), keep_web=True).strip() if m else ""
        weight = int(m[1] or 1) if m else 0
        if value and weight:
            values.append((weight, value))
        else:
            problems.append(Problem(category, number, "This line is not a value like “- 3 × Worth 50 GP.”"))
    if not values and not problems:
        problems.append(Problem(category, 0, "The note has no values that can be used"))
    return values, problems


def parse(category: str, text: str):
    """US-1 | AC-1: splits one note into entries. Returns (entries, problems)."""
    text, held = _without_private(text.replace("\r\n", "\n"))
    blocks, before, fence, problems = [], [], None, []
    for number, line in enumerate(text.split("\n"), 1):
        f = FENCE.match(line)
        if fence:
            if f and f.group(1).startswith(fence) and not line.strip(" `~"):
                fence = None
        elif f:
            fence = f.group(1)
        h = None if fence or f else HEADING.match(line)
        if h:
            blocks.append((number, h.group(1), []))
        elif blocks:
            blocks[-1][2].append(line)
        else:
            before.append(line)

    def report(line, message):
        problems.append(Problem(category, line, message))

    if any(s.strip() for s in before):
        report(1, "Text before the first heading belongs to no entry")
    if held:
        line = blocks.pop()[0] if blocks else 1
        report(line, "A comment is never closed. This entry and everything below it is held back")
    entries, seen = [], {}
    for line, heading, body in blocks:
        unique = bool(UNIQUE.search(heading))
        raw = "\n".join(body)
        if EMBED.search(heading + raw):
            report(line, "A picture or embedded note was left out")
        short = _plain_links(EMBED.sub("", UNIQUE.sub("", heading)), keep_web=False)
        while (bare := EMPHASIS.sub(r"\2", short)) != short:
            short = bare
        short = unicodedata.normalize("NFC", " ".join(short.split()))
        long = _plain_links(EMBED.sub("", raw), keep_web=True).strip()
        if not short:
            report(line, "The heading has no words for the label")
            continue
        if not long:
            report(line, f"“{short}” has no text below it")
            continue
        entry = Entry(category, short, long, unique, line)
        if short in seen:
            report(line, f"“{short}” is there twice")
            if entry.fingerprint in seen[short]:
                continue
        seen.setdefault(short, set()).add(entry.fingerprint)
        entries.append(entry)
    if not entries and not problems:
        report(0, "The note has no entries that can be used")
    return entries, problems
