#!/usr/bin/env python3
"""
Keeps the month-by-month part of the release notes current: lists the changes
merged into the game, grouped by the labels its PR labeler sets, and writes them
to site/_data/release_tally.json for site/_includes/release_tally.html to render.
Run it from the root of the repository.

Only the current and the previous month are rewritten, so older ones can be
edited by hand; one that is deleted from the file is generated again. To correct
a recent entry, fix the title or labels of its PR.
"""
import datetime
import json
import os
import re
import subprocess
import sys

GAME_REPO = "triplea-game/triplea"
DATA_FILE = "site/_data/release_tally.json"

# Just after 2026-06.16.15640, the last version with hand-written notes.
TALLY_START = "2026-06-13T17:57:00Z"

# Area label -> heading, in page order. The areas come from the game repo's
# .github/pr-labeler/label_prs.py.
HEADINGS = {
    "Game Rules": "Gameplay & Rules",
    "AI": "AI",
    "Battle Calc": "Battle Calculator",
    "UI": "UI & Usability",
    "Maps": "Maps & Map-Making",
    "Network & Lobby": "Lobby, Network & Bots",
    "Saves & History": "Saves & History",
}
OTHER = "Other"

# A PR in several areas goes under the first of these: the more specific an area,
# the more it says about the change.
AREA_PRIORITY = [
    "Battle Calc", "AI", "Maps", "Saves & History", "Network & Lobby", "Game Rules", "UI",
]

TITLE_PREFIX = re.compile(
    r"(feat|feature|fix|perf|refactor|test|docs|style|build|ci|task|chore)\s*(\([^)]*\))?!?\s*[:/]\s*",
    re.IGNORECASE,
)


class UnlabeledError(Exception):
    """Raised instead of publishing PRs that the labeler hasn't been over yet."""


def clean_title(title: str) -> str:
    """'fix(ai): count units once (#12)' -> 'Count units once'"""
    text = re.sub(r"\s*\(#\d+\)$", "", title.strip())
    prefix = TITLE_PREFIX.match(text)
    text = text[prefix.end():] if prefix else text
    # Leaves a leading identifier such as 'invokeLater' alone.
    return text[0].upper() + text[1:] if re.match(r"[a-z]+\b", text) else text


def heading_of(labels: set) -> str:
    return next((HEADINGS[area] for area in AREA_PRIORITY if area in labels), OTHER)


def group_by_heading(prs: list) -> list:
    groups = []
    for heading in [*HEADINGS.values(), OTHER]:
        changes = [
            {"title": clean_title(pr["title"]), "number": pr["number"]}
            for pr in prs
            if heading_of(pr["labels"]) == heading
        ]
        if changes:
            groups.append({"heading": heading, "changes": changes})
    return groups


def build_month(month: str, prs: list) -> dict:
    """
    Sorts a month's PRs ('number', 'title', 'labels', newest first) into the
    sections shown on the page. Leaves out internal changes and empty sections.
    """
    unlabeled = [pr for pr in prs if not pr["labels"]]
    # A few PRs rightly have no labels, and early in a month they can be the majority.
    if len(unlabeled) > max(5, len(prs) / 2):
        raise UnlabeledError(
            f"{len(unlabeled)} of {len(prs)} PRs merged in {month} have no labels; "
            f"run the 'Label PRs' workflow in {GAME_REPO} first"
        )

    sections = {"Highlights": [], "New": [], "Faster": [], "Fixes": [], "Other changes": []}
    for pr in prs:
        if "Highlight" in pr["labels"]:
            sections["Highlights"].append(pr)
        elif "Internal" in pr["labels"]:
            continue
        elif "Feature" in pr["labels"]:
            sections["New"].append(pr)
        elif "Performance" in pr["labels"]:
            sections["Faster"].append(pr)
        elif "Fix" in pr["labels"]:
            sections["Fixes"].append(pr)
        else:
            sections["Other changes"].append(pr)

    return {
        "month": month,
        "name": datetime.date.fromisoformat(f"{month}-01").strftime("%B %Y"),
        "sections": [
            {
                "name": name,
                "folded": name in ("Fixes", "Other changes"),
                "count": len(section_prs),
                "groups": group_by_heading(section_prs),
            }
            for name, section_prs in sections.items()
            if section_prs
        ],
    }


def months_to_update(existing: set, today: datetime.date) -> list:
    """The current month, the previous one, and any the file doesn't have yet."""
    first = datetime.date.fromisoformat(TALLY_START[:10]).replace(day=1)
    months = []
    month = today.replace(day=1)
    while month >= first:
        name = month.strftime("%Y-%m")
        if len(months) < 2 or name not in existing:
            months.append(name)
        month = (month - datetime.timedelta(days=1)).replace(day=1)
    return months


def merge_months(existing: list, updated: list) -> list:
    """Newest first; months without anything to show are left out."""
    by_month = {month["month"]: month for month in [*existing, *updated]}
    return [
        by_month[name] for name in sorted(by_month, reverse=True) if by_month[name]["sections"]
    ]


def fetch_merged_prs(month: str) -> list:
    query = """query($search: String!, $after: String) {
      search(type: ISSUE, query: $search, first: 100, after: $after) {
        issueCount
        pageInfo { hasNextPage endCursor }
        nodes { ... on PullRequest {
          number title mergedAt labels(first: 100) { nodes { name } }
        } }
      }
    }"""
    first = datetime.date.fromisoformat(f"{month}-01")
    next_month = (first + datetime.timedelta(days=31)).replace(day=1)
    start = max(f"{first}T00:00:00Z", TALLY_START)
    end = f"{next_month - datetime.timedelta(days=1)}T23:59:59Z"
    search = f"repo:{GAME_REPO} is:pr is:merged base:main merged:{start}..{end}"
    nodes = []
    after = []
    while True:
        response = subprocess.run(
            ["gh", "api", "graphql", "-f", f"query={query}", "-f", f"search={search}", *after],
            check=True,
            stdout=subprocess.PIPE,
        )
        result = json.loads(response.stdout)["data"]["search"]
        # GitHub never returns more than 1000 results, and doesn't say so.
        if result["issueCount"] > 1000:
            raise RuntimeError(f"{month} has {result['issueCount']} PRs, more than a search returns")
        nodes += result["nodes"]
        if not result["pageInfo"]["hasNextPage"]:
            break
        after = ["-f", f"after={result['pageInfo']['endCursor']}"]
    nodes.sort(key=lambda pr: pr["mergedAt"], reverse=True)
    return [
        {
            "number": pr["number"],
            "title": pr["title"],
            "labels": {label["name"] for label in pr["labels"]["nodes"]},
        }
        for pr in nodes
    ]


def main():
    existing = []
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, encoding="utf-8") as f:
            existing = json.load(f)

    today = datetime.datetime.now(datetime.timezone.utc).date()
    try:
        updated = [
            build_month(month, fetch_merged_prs(month))
            for month in months_to_update({month["month"] for month in existing}, today)
        ]
    except UnlabeledError as e:
        print(f"Error: refusing to update: {e}", file=sys.stderr)
        sys.exit(1)

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(merge_months(existing, updated), f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"Updated {', '.join(month['month'] for month in updated)}")


if __name__ == "__main__":
    main()
