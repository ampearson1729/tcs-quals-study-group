#!/usr/bin/env python3
"""Regenerate the data-driven parts of index.html and check its links.

Usage (from the repository root):

    python3 scripts/build.py           # rewrite generated regions, then check
    python3 scripts/build.py --check   # write nothing; fail if index.html is
                                       # out of date or any check fails

Reads meetings.json and artifacts.json and rewrites only the text between
<!-- build:NAME --> and <!-- /build:NAME --> markers in index.html. Everything
outside the markers is hand-edited prose. Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
MEETINGS = ROOT / "meetings.json"
ARTIFACTS = ROOT / "artifacts.json"
ARTIFACT_DIR = ROOT / "artifacts"

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
SEP = " · "
# Label prefix -> (expansion for <abbr title>, badge class)
AREAS = {
    "RA": ("Randomized Algorithms", "badge-ra"),
    "CO": ("Combinatorial Optimization", "badge-co"),
}
ROLES = {"artifact", "source"}
STATUSES = {"verified", "needs_content_review", "unassigned"}  # only "verified" renders
FIRST_NAME = re.compile(r"^[A-Z][a-z]+$")
FORBIDDEN_PRESENTERS: set[str] = set()  # "Volunteers" allowed at the user's request (session 15)
# encodeURIComponent leaves exactly these unescaped (plus alphanumerics).
URI_COMPONENT_SAFE = "-_.!~*'()"

ROW_INDENT = " " * 14
LIST_INDENT = " " * 10


class BuildError(Exception):
    pass


# ---------------------------------------------------------------- helpers

def esc(s: str) -> str:
    """Escape text content."""
    return html.escape(s, quote=False)


def esc_attr(s: str) -> str:
    """Escape a double-quoted attribute value."""
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def pdf_href(entry: dict) -> str:
    """Relative URL for a PDF: encode the filename segment only."""
    href = "artifacts/" + quote(entry["filename"], safe=URI_COMPONENT_SAFE)
    if entry.get("page"):
        href += f"#page={entry['page']}"
    return href


def short_date(d: dt.date) -> str:
    return f"{MONTHS[d.month - 1]} {d.day}"


def time_tag(d: dt.date) -> str:
    return f'<time datetime="{d.isoformat()}">{short_date(d)}</time>'


def parse_date(value, where: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BuildError(f"{where}: date {value!r} is not YYYY-MM-DD")


def label_area(label: str):
    """Return (area, topic) for 'RA · Topic' / 'CO · Topic', else (None, label)."""
    for area in AREAS:
        prefix = area + SEP
        if label.startswith(prefix):
            return area, label[len(prefix):]
    return None, label


def lower_first(s: str) -> str:
    # Lower-case "Linear programming" but leave acronyms such as "LP duality".
    if len(s) > 1 and s[0].isupper() and s[1].islower():
        return s[0].lower() + s[1:]
    return s


def join_list(items: list[str]) -> str:
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


# ------------------------------------------------------------- validation

def load_meetings() -> list[dict]:
    data = json.loads(MEETINGS.read_text(encoding="utf-8"))
    meetings = data["meetings"]
    expected = 1
    previous_end = None
    for i, m in enumerate(meetings):
        where = f"meetings.json entry {i + 1}"
        if not m.get("title"):
            raise BuildError(f"{where}: missing title")
        m["_date"] = parse_date(m.get("date"), where)
        if m.get("number") is None:
            m["_end"] = parse_date(m.get("end_date"), where)
            if m["_end"] < m["_date"]:
                raise BuildError(f"{where}: break ends before it starts")
        else:
            if m["number"] != expected:
                raise BuildError(f"{where}: number {m['number']} should be {expected} (numbers must be sequential and unique)")
            expected += 1
            m["_end"] = m["_date"]
            for name in m.get("presenters", []):
                if name in FORBIDDEN_PRESENTERS or not FIRST_NAME.match(name):
                    raise BuildError(f"{where}: presenter {name!r} is not a single first name")
            for key in ("labels", "sources", "source_notes", "presenters"):
                if not isinstance(m.get(key, []), list):
                    raise BuildError(f"{where}: {key} must be a list")
            for src in m.get("sources", []):
                if isinstance(src, dict):
                    if not (src.get("text") and str(src.get("href", "")).startswith("https://")):
                        raise BuildError(f"{where}: a linked source needs text and an https href")
                elif not isinstance(src, str):
                    raise BuildError(f"{where}: each source must be text or {{text, href}}")
            if not m.get("labels"):
                raise BuildError(f"{where}: needs at least one subject label")
        if previous_end and m["_date"] <= previous_end:
            raise BuildError(f"{where}: dates must be in order and must not overlap the previous row")
        previous_end = m["_end"]
    return meetings


def exact_children(directory: Path) -> set[str]:
    return set(os.listdir(directory)) if directory.is_dir() else set()


def load_artifacts(session_numbers: set[int]) -> tuple[list[dict], list[str]]:
    data = json.loads(ARTIFACTS.read_text(encoding="utf-8"))
    on_disk = exact_children(ARTIFACT_DIR)
    warnings: list[str] = []
    seen: set[str] = set()
    for i, a in enumerate(data["files"]):
        name = a.get("filename")
        where = f"artifacts.json entry {i + 1} ({name or a.get('visible_name')!r})"
        if not name:
            raise BuildError(f"{where}: needs an exact filename")
        if "…" in name or "..." in name:
            raise BuildError(f"{where}: filename looks truncated; copy the real name from the folder")
        if name in seen:
            raise BuildError(f"{where}: duplicate filename")
        seen.add(name)
        if name not in on_disk:  # exact, case-sensitive match
            raise BuildError(f"{where}: artifacts/{name} does not exist (names and extension case must match exactly)")
        if a.get("role") not in ROLES:
            raise BuildError(f"{where}: role must be one of {sorted(ROLES)}")
        if a.get("status") not in STATUSES:
            raise BuildError(f"{where}: status must be one of {sorted(STATUSES)}")
        unknown = set(a.get("sessions", [])) - session_numbers
        if unknown:
            raise BuildError(f"{where}: unknown session numbers {sorted(unknown)}")
        if a.get("sessions") and not a.get("label"):
            raise BuildError(f"{where}: a label is required to link it from a session row")
        if a.get("general") and not a["general"].get("label"):
            raise BuildError(f"{where}: general.label is required")
        if a.get("quals_topics") and not a["quals_topics"].get("label"):
            raise BuildError(f"{where}: quals_topics.label is required")
        page = a.get("page")
        if page is not None and (not isinstance(page, int) or page < 1):
            raise BuildError(f"{where}: page must be a positive integer")
        if a["status"] != "verified":
            warnings.append(f"not rendered (status {a['status']}): {name}")
    for name in sorted(on_disk - seen):
        if name.lower().endswith(".pdf"):
            warnings.append(f"artifacts/{name} is not in artifacts.json (it will be published but not linked)")
    verified = [a for a in data["files"] if a["status"] == "verified"]
    return verified, warnings


# -------------------------------------------------------------- rendering

LECTURE_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b")


def load_lectures() -> dict:
    path = ROOT / "lectures.json"
    if not path.exists():
        return {}
    lectures = json.loads(path.read_text(encoding="utf-8"))["lectures"]
    for key, entry in lectures.items():
        if not str(entry.get("href", "")).startswith("https://"):
            raise BuildError(f"lectures.json {key}: href must be an absolute https URL")
    return lectures


LECTURES: dict = {}


def lecture_key(match) -> str:
    month, day, year = match.groups()
    return f"{int(month)}/{int(day)}/{year[-2:]}"


def link_lecture_dates(text: str) -> str:
    """Escape a source line, turning each lecture date into a link to its notes."""
    out, pos = [], 0
    for match in LECTURE_DATE.finditer(text):
        entry = LECTURES.get(lecture_key(match))
        if not entry:
            continue
        out.append(esc(text[pos:match.start()]))
        title = f'{entry["course"]}: {entry["topic"]} ({entry["kind"]})'
        out.append(f'<a href="{esc_attr(entry["href"])}" target="_blank" rel="noopener" title="{esc_attr(title)}">{esc(match.group(0))}</a>')
        pos = match.end()
    out.append(esc(text[pos:]))
    return "".join(out)


def link(entry: dict, label: str) -> str:
    # Files open in a new tab; noopener keeps the new tab from controlling this one.
    return f'<a href="{esc_attr(pdf_href(entry))}" target="_blank" rel="noopener">{esc(label)}</a>'


def links_list(items: list[str], indent: str) -> list[str]:
    out = [f'{indent}<ul class="links">']
    out += [f"{indent}  <li>{item}</li>" for item in items]
    out.append(f"{indent}</ul>")
    return out


def badge(label: str) -> str:
    area, topic = label_area(label)
    if area:
        title, cls = AREAS[area]
        inner = f'<abbr title="{title}">{area}</abbr>{SEP}{esc(topic)}'
        return f'<li class="badge {cls}">{inner}</li>'
    return f'<li class="badge">{esc(label)}</li>'


def render_break(m: dict) -> str:
    i, c = ROW_INDENT, ROW_INDENT + "  "
    return "\n".join([
        f'{i}<tr class="break">',
        f'{c}<th scope="row" class="num"><span aria-hidden="true">—</span><span class="visually-hidden">Break</span></th>',
        f'{c}<td class="date">{time_tag(m["_date"])} – {time_tag(m["_end"])}</td>',
        f'{c}<td class="empty">—</td>',
        f'{c}<td><p class="topic-title">{esc(m["title"])}</p></td>',
        f'{c}<td class="empty">—</td>',
        f'{c}<td class="empty">—</td>',
        f"{i}</tr>",
    ])


def render_session(m: dict, files: list[dict]) -> str:
    i, c, d = ROW_INDENT, ROW_INDENT + "  ", ROW_INDENT + "    "
    n = m["number"]
    rows = [
        f'{i}<tr id="session-{n}">',
        f'{c}<th scope="row" class="num"><span class="visually-hidden">Session </span>{n}</th>',
        f'{c}<td class="date">{time_tag(m["_date"])}</td>',
    ]

    if m.get("presenters"):
        rows.append(f'{c}<td class="presenters">')
        rows.append(f'{d}<ul class="names">' + "".join(f"<li>{esc(p)}</li>" for p in sorted(m["presenters"])) + "</ul>")
        rows.append(f"{c}</td>")
    else:
        rows.append(f'{c}<td class="presenters empty">Not specified</td>')

    rows.append(f'{c}<td class="topic">')
    rows.append(f'{d}<p class="topic-title">{esc(m["title"])}</p>')
    if m.get("description"):
        rows.append(f'{d}<p class="topic-desc">{esc(m["description"])}</p>')
    rows.append(f'{d}<ul class="badges" aria-label="Quals labels">' + "".join(badge(x) for x in m["labels"]) + "</ul>")
    rows.append(f"{c}</td>")

    mine = [a for a in files if n in a.get("sessions", [])]
    artifacts = [link(a, a["label"]) for a in mine if a["role"] == "artifact"]
    sources = [link(a, a["label"]) for a in mine if a["role"] == "source"]

    if artifacts:
        rows.append(f'{c}<td class="artifacts">')
        rows += links_list(artifacts, d)
        rows.append(f"{c}</td>")
    else:
        rows.append(f'{c}<td class="artifacts empty">Not added</td>')

    rows.append(f'{c}<td class="sources">')
    lines = m.get("sources", [])
    notes = m.get("source_notes", [])
    if not (lines or notes or sources):
        rows.append(f"{d}<p>Not specified</p>")
    for x in lines:
        if isinstance(x, dict):  # external citation, e.g. a textbook chapter
            rows.append(f'{d}<p><a href="{esc_attr(x["href"])}" target="_blank" rel="noopener">{esc(x["text"])}</a></p>')
        else:
            rows.append(f"{d}<p>{link_lecture_dates(x)}</p>")
    if sources:
        rows += links_list(sources, d)
    rows += [f'{d}<p class="note">{esc(x)}</p>' for x in notes]
    rows.append(f"{c}</td>")
    rows.append(f"{i}</tr>")
    return "\n".join(rows)


def session_refs(numbers: list[int]) -> str:
    word = "session" if len(numbers) == 1 else "sessions"
    refs = ", ".join(f'<a href="#session-{n}">{n}</a>' for n in numbers)
    return f"({word} {refs})"


def quals_mapping(sessions: list[dict]) -> dict[str, str]:
    topics: dict[str | None, dict[str, list[int]]] = {"RA": {}, "CO": {}, None: {}}
    for m in sessions:
        for label in m["labels"]:
            area, topic = label_area(label)
            nums = topics[area].setdefault(topic, [])
            if m["number"] not in nums:
                nums.append(m["number"])
    out = {}
    for area in ("RA", "CO"):
        parts = []
        for k, (topic, nums) in enumerate(topics[area].items()):
            name = esc(topic if k == 0 else lower_first(topic))
            parts.append(f"{name} {session_refs(nums)}")
        out[f"quals-{area.lower()}"] = (join_list(parts) + ".") if parts else "No sessions yet."
    supp = sorted({n for nums in topics[None].values() for n in nums})
    out["quals-supp"] = f" {session_refs(supp)}" if supp else ""
    return out


def render_regions(meetings: list[dict], files: list[dict]) -> dict[str, str]:
    sessions = [m for m in meetings if m["number"] is not None]
    rows = [render_break(m) if m["number"] is None else render_session(m, files) for m in meetings]
    general = []
    for a in files:
        g = a.get("general")
        if g:
            desc = f'<span class="resource-desc">{esc(g["description"])}</span>' if g.get("description") else ""
            general.append(f"{LIST_INDENT}<li>{link(a, g['label'])}{desc}</li>")
    scope = [link(a, a["quals_topics"]["label"]) for a in files if a.get("quals_topics")]

    n = len(sessions)
    regions = {
        "session-count": f"{n} session" + ("" if n == 1 else "s"),
        "schedule-rows": "\n" + "\n".join(rows) + "\n",
        "general-resources": "\n" + "\n".join(general) + ("\n" if general else ""),
        "quals-scope": join_list(scope) if scope else "not added",
    }
    regions.update(quals_mapping(sessions))
    return regions


def apply_regions(page: str, regions: dict[str, str]) -> str:
    for name, content in regions.items():
        pattern = re.compile(
            rf"(<!-- build:{re.escape(name)} -->)(.*?)(<!-- /build:{re.escape(name)} -->)", re.S
        )
        matches = pattern.findall(page)
        if len(matches) != 1:
            raise BuildError(f"index.html must contain exactly one build:{name} region (found {len(matches)})")
        page = pattern.sub(lambda mo: mo.group(1) + content + mo.group(3), page)
    return page


# ------------------------------------------------------------ link checks

class LinkCollector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.refs: list[tuple[int, str, str]] = []  # (line, attribute, value)

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key == "id" and value:
                self.ids.add(value)
            if key in ("href", "src"):
                self.refs.append((self.getpos()[0], key, value or ""))


def exists_exactly(relative: str) -> bool:
    """True if every path component exists with exactly this spelling and case."""
    here = ROOT
    for part in Path(relative).parts:
        if part in (".", ""):
            continue
        if part == ".." or part not in exact_children(here):
            return False
        here = here / part
    return here.is_file()


def check_links(page: str) -> tuple[list[str], dict[str, int]]:
    parser = LinkCollector()
    parser.feed(page)
    errors: list[str] = []
    stats = {"local": 0, "pdf": 0, "anchor": 0, "external": 0}
    for line, key, value in parser.refs:
        where = f"index.html:{line} {key}={value!r}"
        if value in ("", "#"):
            errors.append(f"{where}: placeholder link")
            continue
        if "…" in value:
            errors.append(f"{where}: contains an ellipsis")
            continue
        parts = urlsplit(value)
        if parts.scheme in ("http", "https", "mailto"):
            stats["external"] += 1
            continue
        if parts.scheme or parts.netloc:
            errors.append(f"{where}: use a path relative to index.html, not a {parts.scheme or 'network'} URL")
            continue
        if value.startswith("/"):
            errors.append(f"{where}: root-relative paths break under the GitHub Pages project path")
            continue
        if not parts.path:
            stats["anchor"] += 1
            if parts.fragment not in parser.ids:
                errors.append(f"{where}: no element has id {parts.fragment!r}")
            continue
        if " " in parts.path:
            errors.append(f"{where}: encode spaces as %20")
        target = unquote(parts.path)
        if not exists_exactly(target):
            errors.append(f"{where}: {target} does not exist (check spelling and case)")
            continue
        if target.startswith("artifacts/"):
            expected = "artifacts/" + quote(target[len("artifacts/"):], safe=URI_COMPONENT_SAFE)
            if parts.path != expected:
                errors.append(f"{where}: filename should be encoded as {expected!r}")
            if parts.fragment and not re.fullmatch(r"page=\d+", parts.fragment):
                errors.append(f"{where}: PDF fragments must look like #page=N")
        stats["local"] += 1
        if target.lower().endswith(".pdf"):
            stats["pdf"] += 1
    return errors, stats


# ------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="do not write; fail if index.html is stale or a check fails")
    args = ap.parse_args()

    try:
        meetings = load_meetings()
        numbers = {m["number"] for m in meetings if m["number"] is not None}
        files, warnings = load_artifacts(numbers)
        LECTURES.update(load_lectures())
        for m in meetings:
            for src in m.get("sources", []):
                if isinstance(src, str):
                    for match in LECTURE_DATE.finditer(src):
                        if lecture_key(match) not in LECTURES:
                            warnings.append(f"session {m['number']}: no notes link for lecture {match.group(0)}")
        current = INDEX.read_text(encoding="utf-8")
        rebuilt = apply_regions(current, render_regions(meetings, files))
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)

    if args.check:
        if rebuilt != current:
            print("error: index.html is out of date; run python3 scripts/build.py", file=sys.stderr)
            return 1
    elif rebuilt != current:
        INDEX.write_text(rebuilt, encoding="utf-8")
        print("updated index.html")
    else:
        print("index.html already up to date")

    errors, stats = check_links(rebuilt)
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    linked_files = sum(1 for a in files if a.get("sessions") or a.get("general") or a.get("quals_topics"))
    print(
        f"{len(numbers)} sessions · {linked_files} files linked · "
        f"{stats['pdf']} PDF hrefs, {stats['local'] - stats['pdf']} other local, "
        f"{stats['anchor']} in-page, {stats['external']} external · {len(errors)} problems"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
