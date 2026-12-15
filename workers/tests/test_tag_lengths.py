"""A tag printed bare where its other copies carry a length (tag_lengths.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import tag_lengths  # noqa: E402


def _w(text, x=0.0, y=0.0):
    return (x, y, x + 30, y + 8, text)


def test_a_bare_copy_among_many_with_a_length_is_found():
    words = [_w("DP24B-96'-0\"", x=i * 50) for i in range(6)] + [_w("DP24B-90'", x=400), _w("DP24B", 618, 706)]
    [(mark, n, length, bare)] = tag_lengths.bare_tags(words)
    assert (mark, n, length) == ("DP24B", 7, "96'-0\"")
    assert bare == [_w("DP24B", 618, 706)]


def test_too_few_lengths_or_too_many_bare_copies_say_nothing():
    few = [_w("DP24B-96'-0\"")] * 4 + [_w("DP24B")]
    assert tag_lengths.bare_tags(few) == []
    many_bare = [_w("DP24B-96'-0\"")] * 6 + [_w("DP24B")] * 3  # a legend or a schedule, not a slip
    assert tag_lengths.bare_tags(many_bare) == []
    none_bare = [_w("DP24B-96'-0\"")] * 6
    assert tag_lengths.bare_tags(none_bare) == []


def test_near_grid_names_the_closest_crossing():
    assert tag_lengths.near_grid((610, 700), {"5": 500, "6": 620}, {"C": 650, "D": 760}) == "6/C"
    assert tag_lengths.near_grid((610, 700), {}, {"C": 650}) is None
