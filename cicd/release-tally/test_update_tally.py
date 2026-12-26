import datetime

import pytest
from update_tally import UnlabeledError, build_month, clean_title, merge_months, months_to_update


@pytest.mark.parametrize(
    "title, expected",
    [
        ("fix(ai): count landed units once", "Count landed units once"),
        ("fix (export): stop the crash", "Stop the crash"),
        ("feat/launch menu", "Launch menu"),
        ("Fix map download (#9231)", "Fix map download"),
        ("invokeLater rework", "invokeLater rework"),
        ("Note: maps moved", "Note: maps moved"),
    ],
)
def test_clean_title(title, expected):
    assert clean_title(title) == expected


def test_sections_come_in_page_order_with_fixes_folded():
    month = build_month(
        "2026-12",
        [
            {"number": 4, "title": "Smooth scrolling", "labels": {"UI", "S"}},
            {"number": 3, "title": "fix(ai): buy units", "labels": {"AI", "Fix"}},
            {"number": 2, "title": "feat(ui): unit groups", "labels": {"UI", "Feature"}},
            {"number": 1, "title": "perf(ai): think faster", "labels": {"AI", "Performance", "Highlight"}},
        ],
    )
    assert month["name"] == "December 2026"
    assert [(s["name"], s["folded"], s["count"]) for s in month["sections"]] == [
        ("Highlights", False, 1),
        ("New", False, 1),
        ("Fixes", True, 1),
        ("Other changes", True, 1),
    ]


def test_internal_changes_are_left_out_unless_highlighted():
    month = build_month(
        "2026-12",
        [
            {"number": 2, "title": "build: bundle Java 25", "labels": {"Internal", "Highlight"}},
            {"number": 1, "title": "test: seed the dice", "labels": {"Internal"}},
        ],
    )
    assert [s["name"] for s in month["sections"]] == ["Highlights"]


def test_groups_follow_page_order_and_a_pr_is_listed_once_under_its_most_specific_area():
    month = build_month(
        "2026-12",
        [
            {"number": 3, "title": "fix: a", "labels": {"Fix"}},
            {"number": 2, "title": "fix: b", "labels": {"Fix", "UI", "Maps"}},
            {"number": 1, "title": "fix: c", "labels": {"Fix", "Game Rules"}},
        ],
    )
    assert month["sections"][0]["groups"] == [
        {"heading": "Gameplay & Rules", "changes": [{"title": "C", "number": 1}]},
        {"heading": "Maps & Map-Making", "changes": [{"title": "B", "number": 2}]},
        {"heading": "Other", "changes": [{"title": "A", "number": 3}]},
    ]


def test_refuses_a_month_that_is_mostly_unlabeled():
    prs = [{"number": n, "title": "fix: a", "labels": set()} for n in range(6)]
    with pytest.raises(UnlabeledError, match="6 of 6"):
        build_month("2026-12", prs)


def test_refuses_a_month_that_only_dependabot_has_labeled():
    prs = [{"number": n, "title": "Bump a", "labels": {"dependencies", "java"}} for n in range(6)]
    with pytest.raises(UnlabeledError, match="6 of 6"):
        build_month("2026-08", prs)


def test_accepts_a_month_that_starts_with_a_few_unlabeled_prs():
    prs = [{"number": n, "title": "Update servers.yml", "labels": set()} for n in range(5)]
    assert build_month("2026-12", prs)["sections"][0]["count"] == 5


def test_updates_two_latest_months_and_missing_ones():
    existing = {"2026-07", "2026-08", "2026-09"}
    assert months_to_update(existing, datetime.date(2026, 9, 30)) == ["2026-09", "2026-08", "2026-06"]


def test_merge_keeps_hand_edited_months_and_drops_empty_ones():
    old = {"month": "2026-07", "name": "Edited", "sections": [{"name": "New"}]}
    new = {"month": "2026-08", "name": "August 2026", "sections": [{"name": "New"}]}
    empty = {"month": "2026-09", "name": "September 2026", "sections": []}
    assert merge_months([old], [empty, new]) == [new, old]
