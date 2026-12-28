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


def test_a_boxed_tag_with_a_dash_where_the_others_print_a_length_is_found():
    """VA San Diego: 76 pile cap tags print a pile length under the mark, three print a dash."""
    import fitz
    from rfi_checks import Page

    def sheet(blank):
        doc = fitz.open()
        page = doc.new_page(width=1200, height=800)
        for i in range(24):
            x, y = 60 + 90 * (i % 12), 100 + 200 * (i // 12)
            page.insert_text((x, y), "PC2", fontsize=8)
            page.insert_text((x + 40, y), "SMRF", fontsize=8)
            page.insert_text((x, y + 11), "-" if i < blank else "31'-0\"", fontsize=8)
            page.insert_text((x + 40, y + 11), "-1'-6\"", fontsize=8)  # the cap's top, never its length
        return doc

    row = Page("p", "d", 1, 1, "SF101A", discipline="structural", sheet_kind="plan")
    [f] = tag_lengths.findings([row], [], lambda d, n, doc=sheet(2): doc[n - 1])[0]
    assert f.check_type == "tag_missing_length" and len(f.evidence) == 2 and "22 PC tags" in f.question
    assert tag_lengths.findings([row], [], lambda d, n, doc=sheet(0): doc[n - 1])[0] == []
    assert tag_lengths.findings([row], [], lambda d, n, doc=sheet(6): doc[n - 1])[0] == []  # a dash is normal here
