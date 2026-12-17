# TCS Quals Study Group website

A static page with the study group's schedule, presenters, topics, and notes/practice PDFs. Plain HTML and CSS plus one small optional script. There's no framework, no build dependencies, and nothing to install.

## Files

| Path | Purpose |
|---|---|
| `index.html` | The public page. It contains the full schedule table, so it works without JavaScript. |
| `assets/styles.css` | Theme and responsive layout. |
| `assets/nav.js` | Optional: highlights the nav link for the section in view. |
| `artifacts/` | The PDFs, with their original filenames. |
| `meetings.json` | Canonical meeting data (dates, presenters, topics, labels, lecture dates). |
| `artifacts.json` | Which PDF goes where, with the evidence for each placement. |
| `scripts/build.py` | Regenerates the data-driven parts of `index.html` and checks every link. Python 3 standard library only. |
| `.nojekyll` | Tells GitHub Pages to serve the files as-is. |

## Preview locally

```sh
python3 -m http.server 8000
```

Then open <http://localhost:8000/>. To check the GitHub project subpath, run the server from the parent folder and open `http://localhost:8000/tcs-quals-study-group/`.

## Update the schedule

1. Edit `meetings.json`. Numbered sessions must run 1, 2, 3, … in date order. A break has `"number": null` plus `date` and `end_date`. An empty `presenters` list shows "Not specified". Labels starting `RA · ` or `CO · ` are exam areas; any other label is treated as supplementary.
2. Run `python3 scripts/build.py`. It rewrites only the text between `<!-- build:… -->` markers in `index.html` (the session count, table rows, quals mapping, and PDF lists) and then checks the links. Prose outside the markers is edited by hand.

## Add a PDF

1. Make sure the file is downloaded (not just an iCloud placeholder) and opens.
2. Copy it into `artifacts/` without renaming it. Run `rg --files artifacts` to confirm the exact name.
3. Read it, then add an entry to `artifacts.json`:
   - `role`: `artifact` for group-made notes, worksheets, and problem sets; `source` for lecture handouts and references.
   - `sessions`: the meeting numbers whose row should link it. Leave it empty if the file isn't tied to one meeting.
   - `general`: `{ "label": …, "description": … }` to list it under Source Material › General resources.
   - `status`: only `verified` entries are shown. Use `needs_content_review` or `unassigned` to keep a file in the manifest without linking it.
   - `page`: optional. It adds `#page=N` to the link; set it only after checking the page number in a viewer.
4. Run `python3 scripts/build.py`. It refuses filenames that don't match a file exactly (including case), truncated names, unknown session numbers, placeholder links, root-relative paths, and unencoded spaces.

Links are relative to `index.html` (for example `artifacts/Week%202.pdf`), with the filename encoded the same way as `encodeURIComponent`. That keeps them working under `https://USERNAME.github.io/tcs-quals-study-group/`.

## Before committing

```sh
python3 scripts/build.py --check
```

This writes nothing. It fails if `index.html` is out of date with the JSON files or if any local link is broken.

## Deploy with GitHub Pages

1. Create a repository named `tcs-quals-study-group` and push this folder to `main`.
2. In the repository, go to **Settings → Pages** and choose **Deploy from a branch**, branch **main**, folder **/(root)**. Save.
3. When the deployment finishes, open the Pages URL. Check the schedule and open at least one PDF from the live site.
4. For later updates, edit the files, run the build, commit, and push.

**Everything in this repository becomes public.** A GitHub Pages site and the PDFs it serves can be viewed by anyone, even if the repository is private. Only commit files the group is happy to publish. If access needs to be restricted, use access-controlled hosting instead.

Not in scope for this version: the whiteboard photos from the shared folder.
