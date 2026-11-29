"""Rebuild the projects parts of the profile from the repos tagged `portfolio`.

What it updates
    README.md                    the projects table between the projects:start and end markers,
                                 and the project names in the terminal image's alt text
    assets/terminal-<hash>.svg   the terminal image, with `ls ~/projects` listing the projects

The image gets a new name whenever its content changes. GitHub caches README images by URL,
so an image edited under the same name can keep showing the old version for a while.

Opting a repo in
    Add the topic `portfolio` to it (the gear next to About on the repo page).
    Its About description becomes "What it does".
    An optional one-line file `.github/headline.txt` becomes "The number that matters".
    Forks and archived repos are always left out.

Run locally
    GITHUB_TOKEN=... python scripts/update_profile.py --user vinayakkothari
    python scripts/update_profile.py --fixture tests/fixture.json   # no network
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
TEMPLATE = ROOT / "assets" / "terminal.template.svg"
ASSETS = ROOT / "assets"
TOPIC = "portfolio"
START = "<!-- projects:start"
END = "<!-- projects:end -->"
LINE_CHARS = 82  # what fits on one terminal line at 17px in a 900px wide image
COMMENT = "# a new one every week"
API = "https://api.github.com"


# --------------------------------------------------------------------------- data


def fetch(url: str, token: str | None) -> object:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "profile-updater"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.load(res)


def load_projects(user: str, token: str | None) -> list[dict]:
    repos: list[dict] = []
    page = 1
    while True:
        batch = fetch(f"{API}/users/{user}/repos?type=owner&per_page=100&page={page}", token)
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    picked = [r for r in repos if TOPIC in r.get("topics", [])
              and not r.get("fork") and not r.get("archived")]
    for r in picked:
        r["headline"] = headline(user, r["name"], token)
    return picked


def headline(user: str, repo: str, token: str | None) -> str:
    try:
        data = fetch(f"{API}/repos/{user}/{repo}/contents/.github/headline.txt", token)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ""
        raise
    return base64.b64decode(data["content"]).decode("utf-8").strip().splitlines()[0].strip()


def load_fixture(path: Path) -> list[dict]:
    repos = json.loads(path.read_text())
    return [r for r in repos if TOPIC in r.get("topics", [])
            and not r.get("fork") and not r.get("archived")]


def order(projects: list[dict]) -> list[dict]:
    """Newest first, so the latest work is what shows when the terminal line runs out."""
    return sorted(projects, key=lambda r: (r.get("created_at") or "", r["name"]), reverse=True)


# ------------------------------------------------------------------------ outputs


def table(projects: list[dict]) -> str:
    rows = ["| Project | What it does | The number that matters |", "| --- | --- | --- |"]
    for r in projects:
        desc = cell(r.get("description") or "")
        rows.append(f"| [**{r['name']}**]({r['html_url']}) | {desc} | {cell(r.get('headline', ''))} |")
    if not projects:
        rows.append("| | Nothing tagged `portfolio` yet | |")
    return "\n".join(rows)


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def project_dirs(projects: list[dict]) -> str:
    """The `ls ~/projects` output, as SVG tspans that fit on one terminal line."""
    names = [f"{r['name']}/" for r in projects]
    budget = LINE_CHARS - len(COMMENT) - 4
    shown: list[str] = []
    used = 0
    for i, n in enumerate(names):
        rest = len(names) - i - 1
        more = f"+{rest} more" if rest else ""
        need = len(n) + 4 + (len(more) + 4 if more else 0)
        if used + need > budget:
            shown.append(f"+{len(names) - i} more")
            break
        shown.append(n)
        used += len(n) + 4
    parts = []
    for item in shown:
        cls = "dim" if item.startswith("+") else "dir"
        parts.append(f'<tspan class="{cls}">{html.escape(item)}</tspan>')
    parts.append(f'<tspan class="dim">{COMMENT}</tspan>')
    return "    ".join(parts)


def names_list(projects: list[dict]) -> str:
    names = [r["name"] for r in projects]
    if not names:
        return "coming soon"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def render_svg(projects: list[dict]) -> str:
    svg = TEMPLATE.read_text()
    svg = re.sub(r"<!--.*?-->\n", "", svg, count=1)  # drop the template note
    return (svg.replace("{{PROJECT_DIRS}}", project_dirs(projects))
               .replace("{{PROJECT_LIST}}", html.escape(names_list(projects))))


def update(projects: list[dict]) -> bool:
    """Write the new README and image. Returns True if anything changed."""
    projects = order(projects)
    svg = render_svg(projects)
    digest = hashlib.sha256(svg.encode()).hexdigest()[:8]
    image = f"terminal-{digest}.svg"

    readme = README.read_text()
    start = readme.index(START)
    end = readme.index(END)
    marker_line = readme[start:readme.index("\n", start)]
    new = readme[:start] + marker_line + "\n" + table(projects) + "\n" + readme[end:]
    new = re.sub(r"assets/terminal[\w-]*\.svg", f"assets/{image}", new)
    new = re.sub(r"Projects: [^.]*\. Now:", f"Projects: {names_list(projects)}. Now:", new)

    changed = new != readme or not (ASSETS / image).exists()
    if changed:
        for old in ASSETS.glob("terminal*.svg"):
            if old.name not in (image, TEMPLATE.name):
                old.unlink()
        (ASSETS / image).write_text(svg)
        README.write_text(new)
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--user", default=os.environ.get("GITHUB_REPOSITORY_OWNER", "vinayakkothari"))
    ap.add_argument("--fixture", type=Path, help="read repos from a JSON file instead of the API")
    args = ap.parse_args()
    if args.fixture:
        projects = load_fixture(args.fixture)
    else:
        projects = load_projects(args.user, os.environ.get("GITHUB_TOKEN"))
    changed = update(projects)
    names = ", ".join(r["name"] for r in order(projects)) or "none"
    print(f"projects: {names}")
    print("updated README and terminal image" if changed else "already up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
