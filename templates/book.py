#!/usr/bin/env python3
"""Layout for this book. Reads book.tsv, builds review spreads, checks the
book, and on --print writes the files the printer takes.

    python3 book.py            # sync photos, previews, overview, checks
    python3 book.py --print    # also 300 dpi pages, body PDF and cover files
    python3 book.py --sync     # only refresh the book's photo copies

This is a starting point written by book-tools' new-book. It is this book's
own code: change the layouts and settings freely. Anything that doesn't
know what's on a page belongs in book-tools instead.
"""
import csv, glob, html, os, shutil, sys
import bookphotos, printpipe
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))

# ---- settings (decide these with the person before laying out pages) ------
TITLE = "Untitled"            # placeholder until the person gives one
VERSION = "v1"                # printed small on the colophon; bump per printing
TRIM_W, TRIM_H = 11.0, 8.5    # inches; from the interview
BLEED = 0.125                 # Mixam interior bleed
SAFE = 0.5                    # keep photos and text this far inside the trim
GUTTER = 0.5                  # Mixam's quiet area at the binding
DPI = 300
PAPER = "#fbfaf6"
INK = "#2b2a27"

# Where the person's exported JPGs live, and globs under it to search.
PHOTO_ROOT = os.path.expanduser("~/Pictures")
SEARCH = ["**/*.jpg", "**/*.jpeg", "**/*.JPG"]

# Cover (Mixam hardcover). SPINE comes from Mixam's order page for the
# final page count and paper, never from the template or an estimate.
SPINE = None
COVER_BLEED, HINGE = 0.8, 0.2
COVER_FRONT = None            # frame id for the front photo, or None
COVER_BACK = None             # frame id, or None for plain paper

# Facing-page rules (defaults; switch off if the person wants otherwise).
SECTIONS_OPEN_LEFT = True
PAIRS_FACE = True
BLANKS_ONLY_AT_ENDS = True
# --------------------------------------------------------------------------

PAGE_W, PAGE_H = TRIM_W + 2 * BLEED, TRIM_H + 2 * BLEED
# The folder layout (GUIDE.md, "Keeping the book folder clean"). Each
# folder has one lifetime, so what's safe to delete is never a judgment call.
PREVIEW = os.path.join(HERE, "preview")  # what the person reviews; rebuilt
FINAL = os.path.join(HERE, "final")      # exactly the files to upload; rebuilt
BUILD = os.path.join(HERE, "build")      # in-between files; rebuilt
CACHE = os.path.join(HERE, "cache")      # page renders; safe to delete, slow to refill
TMP = os.path.join(HERE, "tmp")          # scratch; empty at the end of a session
PRINT = os.path.join(BUILD, "print")


def read_pages():
    """book.tsv: one row per page, in reading order. Columns:
    layout   full | fit | text | blank
    frame    photo id (see bookphotos), empty for text and blank
    caption  text under a fit photo, or the words on a text page
    flags    comma-separated: section (opens a titled section),
             pair (faces the next page)"""
    with open(os.path.join(HERE, "book.tsv")) as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r.get("layout")]
    for r in rows:
        r["flags"] = {x.strip() for x in (r.get("flags") or "").split(",") if x.strip()}
    return rows


def photo(frame):
    return os.path.abspath(bookphotos.path(HERE, frame))


def page_html(row, number):
    """One page, bleed included. Odd pages are right-hand pages."""
    right = number % 2 == 1
    inner, outer = BLEED + GUTTER + SAFE / 2, BLEED + SAFE
    left_m, right_m = (inner, outer) if right else (outer, inner)
    body = ""
    lay = row["layout"]
    if lay == "full":
        body = f'<div style="position:absolute;inset:0;background:url(\'{printpipe.uri(photo(row["frame"]))}\') center/cover"></div>'
    elif lay == "fit":
        cap = html.escape(row.get("caption") or "")
        body = (f'<div style="position:absolute;top:{BLEED + SAFE}in;bottom:{BLEED + SAFE + (0.4 if cap else 0)}in;'
                f'left:{left_m}in;right:{right_m}in;background:url(\'{printpipe.uri(photo(row["frame"]))}\') center/contain no-repeat"></div>'
                + (f'<div class="cap" style="position:absolute;bottom:{BLEED + SAFE}in;left:{left_m}in;right:{right_m}in">{cap}</div>'
                   if cap else ""))
    elif lay == "text":
        body = (f'<div style="position:absolute;top:0;bottom:0;left:{left_m}in;right:{right_m}in;display:flex;'
                f'align-items:center;justify-content:center;text-align:center" class="text">'
                f'{html.escape(row.get("caption") or "")}</div>')
    return f"""<!doctype html><meta charset=utf-8><style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
html, body {{ width:{PAGE_W}in; height:{PAGE_H}in; background:{PAPER}; position:relative; overflow:hidden; }}
.cap {{ font: 9pt "Avenir Next", "Segoe UI", "Helvetica Neue", Arial, sans-serif; color:{INK}; text-align:center; }}
.text {{ font: 20pt "Hoefler Text", Georgia, "Times New Roman", serif; color:{INK}; }}
</style>{body}"""


def render_pages(rows, scale, out_dir, quality):
    """Render every page through the per-page cache. Returns page paths."""
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    paths, fresh = [], 0
    for n, row in enumerate(rows, start=1):
        src = page_html(row, n)
        key = printpipe.cache_key(src)
        cached = os.path.join(CACHE, f"{key}_{scale:g}.jpg")
        if not os.path.exists(cached):
            printpipe.render(src, cached, PAGE_W, PAGE_H, scale, quality=quality,
                             dpi=round(printpipe.CSS_PX * scale))
            fresh += 1
        out = os.path.join(out_dir, f"page{n:03d}.jpg")
        shutil.copy(cached, out)
        paths.append(out)
    for old in glob.glob(os.path.join(out_dir, "page*.jpg")):
        if old not in paths:
            os.remove(old)
    print(f"{len(rows)} pages: {fresh} rendered, {len(rows) - fresh} from cache")
    return paths


def checks(rows):
    problems = printpipe.check_sides(
        [{"name": r.get("frame") or r["layout"], "opens_section": "section" in r["flags"],
          "pair_with_next": "pair" in r["flags"], "blank": r["layout"] == "blank"} for r in rows],
        SECTIONS_OPEN_LEFT, PAIRS_FACE, BLANKS_ONLY_AT_ENDS)
    for n, r in enumerate(rows, start=1):
        if r.get("frame"):
            width = PAGE_W if r["layout"] == "full" else TRIM_W - 2 * SAFE - GUTTER
            p = printpipe.ppi(photo(r["frame"]), width)
            if p < printpipe.PPI_FLOOR:
                problems.append(f"page {n} ({r['frame']}) prints at {p:.0f} ppi, under {printpipe.PPI_FLOOR}")
    if len(rows) % printpipe.MIXAM_STEP:
        problems.append(f"{len(rows)} pages is not a multiple of {printpipe.MIXAM_STEP}: "
                        f"Mixam will need {-len(rows) % printpipe.MIXAM_STEP} blank(s)")
    return problems


def cover_html():
    panel = TRIM_W + HINGE
    w, h = 2 * panel + SPINE + 2 * COVER_BLEED, TRIM_H + 2 * COVER_BLEED

    def side(frame, x):
        if not frame:
            return ""
        # The photo is sized to the trim plus the interior bleed and mirrored
        # out to the full cover bleed, so what matters stays on the board's
        # face instead of wrapping out of sight.
        src = photo(frame)
        extra = round(Image.open(src).height * (COVER_BLEED - BLEED) / (TRIM_H + 2 * BLEED))
        out = os.path.join(BUILD, f"cover_{frame}.jpg")
        printpipe.extend_bleed(src, out, extra, extra)
        return (f'<div style="position:absolute;top:0;left:{x}in;width:{panel + COVER_BLEED}in;height:{h}in;'
                f'background:url(\'{printpipe.uri(out)}\') center/cover"></div>')

    return w, h, f"""<!doctype html><meta charset=utf-8><style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
html, body {{ width:{w}in; height:{h}in; background:{PAPER}; position:relative; }}
.spine {{ position:absolute; top:0; left:{COVER_BLEED + panel}in; width:{SPINE}in; height:{h}in; display:flex;
          align-items:center; justify-content:center; }}
.spine span {{ writing-mode:vertical-rl; font: 9pt "Avenir Next", "Segoe UI", Arial, sans-serif; letter-spacing:.3em;
               text-transform:uppercase; color:{INK}; }}
</style>{side(COVER_BACK, 0)}{side(COVER_FRONT, COVER_BLEED + panel + SPINE)}
<div class="spine"><span>{html.escape(TITLE)}</span></div>"""


def build_cover():
    if SPINE is None:
        sys.exit("SPINE is not set. Ask the person for the spine width Mixam's order page shows "
                 "for the final page count and paper, then set it at the top of book.py.")
    os.makedirs(FINAL, exist_ok=True)
    w, h, src = cover_html()
    jpg = os.path.join(BUILD, "cover.jpg")
    printpipe.render(src, jpg, w, h, DPI / printpipe.CSS_PX, quality=95, dpi=DPI)
    printpipe.render(src, os.path.join(PREVIEW, "_cover.jpg"), w, h, 1)
    jpgs = printpipe.mixam_cover_split(jpg, FINAL, DPI, TRIM_W, COVER_BLEED, HINGE, SPINE, h, work_dir=BUILD)
    return [e for f in jpgs for e in printpipe.check_edges(f)]


def main():
    rows = read_pages()
    frames = [r["frame"] for r in rows if r.get("frame")] + [f for f in (COVER_FRONT, COVER_BACK) if f]
    for line in bookphotos.sync(HERE, frames, PHOTO_ROOT, SEARCH):
        print(line)
    if "--sync" in sys.argv:
        return
    pages = render_pages(rows, 1, os.path.join(BUILD, "preview_pages"), 85)
    spreads = printpipe.spreads(pages, PREVIEW, "#d9d6cf")
    printpipe.overview(spreads, os.path.join(PREVIEW, "_all_spreads.jpg"), tile_w=360)
    problems = checks(rows)
    if "--print" in sys.argv:
        prints = render_pages(rows, DPI / printpipe.CSS_PX, PRINT, 95)
        problems += printpipe.check_print_against_preview(zip(prints, pages))
        os.makedirs(FINAL, exist_ok=True)
        body = os.path.join(FINAL, "body.pdf")
        pad = printpipe.mixam_body(prints, body, PAGE_W, PAGE_H, DPI, BLEED)
        if pad:
            problems.append(f"body padded with {pad} blank page(s) at the end")
        problems += build_cover()
        files = [body] + sorted(glob.glob(os.path.join(FINAL, "cover_*.pdf")))
        extra = set(glob.glob(os.path.join(FINAL, "*"))) - set(files)
        if extra:
            problems.append("final/ holds files that aren't uploads: " + ", ".join(sorted(os.path.basename(f) for f in extra)))
        changed = printpipe.changed_since_upload(files, HERE)
        print("print files:", *files, sep="\n  ")
        print("changed since last upload:", *(changed or ["nothing"]), sep="\n  ")
    leftover = os.listdir(TMP) if os.path.isdir(TMP) else []
    if leftover:
        problems.append(f"tmp/ holds {len(leftover)} file(s): delete them once what they were for is settled")
    print("review:", printpipe.uri(os.path.join(PREVIEW, "_all_spreads.jpg")))
    for p in problems:
        print("CHECK:", p)


if __name__ == "__main__":
    main()
