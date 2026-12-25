"""US-1 | AC-1 and AC-2: reading the notes, private text."""
import unicodedata

from treasure.notes import load


def read(folder, text, name="Potions.md"):
    (folder / name).write_text(text, encoding="utf-8")
    lib = load(folder)
    return lib.categories.get(name[:-3], []), [p.text for p in lib.problems]


def test_note_is_category_and_headings_are_entries(notes_dir):
    entries, problems = read(notes_dir, "# A blue potion #unique\nTastes of mint.\n\nHeals.\n## A red potion\nBurns.\n")
    assert [(e.short, e.long, e.unique) for e in entries] == [
        ("A blue potion", "Tastes of mint.\n\nHeals.", True),
        ("A red potion", "Burns.", False)]
    assert problems == []


def test_properties_are_skipped(notes_dir):
    entries, problems = read(notes_dir, "---\ntags: secret\n# not: heading\n---\n# Ring\nGold.\n")
    assert [(e.short, e.long, e.line) for e in entries] == [("Ring", "Gold.", 5)]
    assert problems == []


def test_text_before_first_heading_is_reported(notes_dir):
    entries, problems = read(notes_dir, "Hello\n# Ring\nGold.\n")
    assert len(entries) == 1 and "before the first heading" in problems[0]


def test_heading_without_text_is_reported_and_left_out(notes_dir):
    entries, problems = read(notes_dir, "# Ring\n\n# Sword\nSharp.\n")
    assert [e.short for e in entries] == ["Sword"] and "no text" in problems[0]


def test_heading_of_only_unique_is_reported(notes_dir):
    entries, problems = read(notes_dir, "# #unique\nText\n")
    assert entries == [] and len(problems) == 1


def test_similar_tag_is_not_unique(notes_dir):
    entries, _ = read(notes_dir, "# Ring #uniqueness\nGold.\n")
    assert not entries[0].unique


def test_hash_in_code_block_is_not_a_heading(notes_dir):
    for fence in ("```", "~~~"):
        entries, _ = read(notes_dir, f"# Scroll\n{fence}\n# rune\n{fence}\nEnd.\n# Two\nx\n")
        assert [e.short for e in entries] == ["Scroll", "Two"] and "# rune" in entries[0].long


def test_same_heading_twice_is_reported(notes_dir):
    entries, problems = read(notes_dir, "# Ring\nGold.\n# Ring\nTin.\n")
    assert len(entries) == 2 and "twice" in problems[0]


def test_identical_entry_counts_once(notes_dir):
    entries, problems = read(notes_dir, "# Ring\nGold.\n# Ring\nGold.\n")
    assert len(entries) == 1 and "twice" in problems[0]


def test_empty_note_folder_and_missing_folder(notes_dir):
    entries, problems = read(notes_dir, "")
    assert entries == [] and "no entries" in problems[0]
    empty = notes_dir / "empty"; empty.mkdir()
    assert load(empty).categories == {}
    lib = load(notes_dir / "missing")
    assert lib.categories == {} and "not found" in lib.problems[0].text


def test_umlauts_also_in_file_name(notes_dir):
    name = unicodedata.normalize("NFD", "Zaubertränke.md")
    (notes_dir / name).write_text("# Süße Brühe\nÄtzend.\n", encoding="utf-8")
    assert load(notes_dir).categories["Zaubertränke"][0].short == "Süße Brühe"


def test_not_utf8_is_reported_and_others_load(notes_dir):
    (notes_dir / "Bad.md").write_bytes("# Süß\nx".encode("latin-1"))
    entries, problems = read(notes_dir, "# Ring\nGold.\n")
    assert len(entries) == 1 and "UTF-8" in problems[0]


def test_windows_line_ends_and_bom(notes_dir):
    (notes_dir / "Potions.md").write_bytes(b"\xef\xbb\xbf# Ring\r\nGold.\r\n")
    e = load(notes_dir).categories["Potions"][0]
    assert (e.short, e.long) == ("Ring", "Gold.")


def test_notes_are_not_changed(notes_dir):
    raw = b"# Ring  \r\n%% x %% Gold.\n\n\n"
    p = notes_dir / "Potions.md"; p.write_bytes(raw); before = p.stat().st_mtime_ns
    load(notes_dir)
    assert p.read_bytes() == raw and p.stat().st_mtime_ns == before
    assert [x.name for x in notes_dir.iterdir()] == ["Potions.md"]


def test_comments_are_removed(notes_dir):
    entries, _ = read(notes_dir, "# Ring %%cursed%%\nGold. %% SECRET %% Heavy.\n%%\nSECRET\n# SECRET\n%%\nEnd. <!-- SECRET -->\n# Two\nx\n")
    assert [e.short for e in entries] == ["Ring", "Two"]
    assert "SECRET" not in entries[0].long and "End." in entries[0].long
    assert entries[1].line == 8


def test_unclosed_comment_holds_back_the_rest(notes_dir):
    for text in ("# A\nok\n# B\nx %% SECRET\n# C\ny\n",
                 "# A\nok\n# B\nx %% SECRET\n# C\n%% s %% y\n",
                 "# A\nok\n# B %% SECRET\nx\n# C\ny\n",
                 "# A\nok\n# B\nx <!-- SECRET\n# C\ny\n"):
        entries, problems = read(notes_dir, text)
        assert [e.short for e in entries] == ["A"], text
        assert any("never closed" in p for p in problems)


def test_links_become_plain_text(notes_dir):
    entries, _ = read(notes_dir, "# From [[Kari|the south]]\nBy [[NPCs/Kari]], [[Kari#Her secret]], [map](Places/Map.md), [web](https://example.test/x).\n")
    assert entries[0].short == "From the south"
    assert entries[0].long == "By Kari, Kari, map, [web](https://example.test/x)."


def test_formatting_is_removed_from_short_text(notes_dir):
    entries, _ = read(notes_dir, "# A **very** *old* ==ring==\nx\n")
    assert entries[0].short == "A very old ring"


def test_embeds_are_left_out_and_reported(notes_dir):
    entries, problems = read(notes_dir, "# Ring\nGold.\n![[ring.png]]\n![alt](a.png)\n")
    assert entries[0].long == "Gold." and "picture" in problems[0]
