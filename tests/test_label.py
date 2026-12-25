"""US-1 | AC-4: the label."""
import re

import pytest
import zxingcpp

from treasure import label


SHORT = "https://t.example/"                    # 18 characters, the longest for the small code
LONG = "https://games.example.org/finds/1/"   # 34 characters, the longest of all


def test_codes_are_random_and_ten_long():
    codes = {label.new_code() for _ in range(2000)}
    assert len(codes) == 2000 and all(re.fullmatch(r"[A-HJ-NP-Z2-9]{10}", c) for c in codes)


@pytest.mark.parametrize("base", ["http://t.de/", SHORT, "https://tt.example/", LONG])
def test_qr_reads_back_exactly(base):
    for _ in range(40):
        url = base + label.new_code()
        im = label.draw("Silver ring", url)
        assert im.size == (232, 96)
        found = zxingcpp.read_barcodes(im.resize((928, 384), 0).convert("L"))
        assert [f.text for f in found] == [url]


@pytest.mark.parametrize("base", [SHORT, LONG])
@pytest.mark.parametrize("text", ["Ring", "Süße Ölflasche", "Silver ring, warm to the touch",
                                  "A small wooden box that rattles at night"])
def test_text_stays_clear_of_code_and_edges(text, base):
    assert label.problem(text, base) is None
    im = label.draw(text, base + "ABCDEFGHJK").convert("L")
    dark = [(x, y) for x in range(232) for y in range(96) if im.getpixel((x, y)) == 0]
    left = label.code_x(base)
    code = [p for p in dark if p[0] >= left]
    words = [p for p in dark if p[0] < left]
    assert words and min(x for x, _ in words) >= 15
    assert max(x for x, _ in words) < left - 11, "4 empty squares left of the code"
    assert min(y for _, y in words) >= 1 and max(y for _, y in words) <= 94
    margin = (96 - 3 * label.squares(base)) // 2
    assert min(y for _, y in code) >= margin and max(y for _, y in code) <= 96 - margin
    assert max(x for x, _ in code) <= 225


def test_size_of_the_code():
    assert len(SHORT) == 18 and label.squares(SHORT) == 25 and len(LONG) == 34 and label.squares(LONG) == 29


def test_shorter_text_is_larger():
    sizes = [label.fit(t)[0] for t in ("Ring", "Silver ring, warm", "Silver ring, warm to the touch of a hand")]
    assert sizes == sorted(sizes, reverse=True) and len(set(sizes)) == 3


def test_problem_names_what_cannot_be_printed():
    assert label.problem("Ring") is None
    assert "too long" in label.problem("word " * 60)
    assert "too long" in label.problem("Donaudampfschifffahrtsgesellschaftskapitän")
    assert "🔥" in label.problem("Fire 🔥")


def test_smallest_size_is_six_points():
    assert label.MIN_SIZE * 72 / 203 >= 6


def test_addresses():
    for good in (SHORT, LONG, "http://t.example:8080/", "https://t.example/Finds_1/"):
        label.check_address(good)
    for bad in (LONG[:-1] + "2/", "HTTPS://T.EXAMPLE/", "https://t.example", "t.example/", "https://t.example/a//",
                "https://t.example/a b/", "https://t.example/?x/", "https://user@t.example/"):
        with pytest.raises(ValueError):
            label.check_address(bad)
