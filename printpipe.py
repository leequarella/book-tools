"""Rendering, review sheets, checks and print files for photo books.

Nothing here knows what is on a page. Each book's own layout script writes
one HTML document per page and calls these functions to render it, assemble
review spreads, check the book, and write the files a printer takes. See
GUIDE.md for how a book is built with them.
"""
import glob, hashlib, json, math, os, pathlib, re, shutil, subprocess, tempfile
from urllib.parse import urlparse
from urllib.request import url2pathname
from PIL import Image, ImageChops, ImageCms, ImageDraw, ImageOps, ImageStat

CSS_PX = 96  # Chrome lays out at 96 px per inch.
PPI_FLOOR = 200  # Below this a photo starts to look soft on paper at reading distance.

_CHROME_PATHS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    *(os.path.join(os.environ[v], *rest) for v, *rest in (
        ("PROGRAMFILES", "Google", "Chrome", "Application", "chrome.exe"),
        ("PROGRAMFILES(X86)", "Google", "Chrome", "Application", "chrome.exe"),
        ("LOCALAPPDATA", "Google", "Chrome", "Application", "chrome.exe"),
        # Edge is Chromium and ships with every Windows install, so it's the
        # fallback there. It takes the same headless flags.
        ("PROGRAMFILES(X86)", "Microsoft", "Edge", "Application", "msedge.exe"),
        ("PROGRAMFILES", "Microsoft", "Edge", "Application", "msedge.exe"),
    ) if os.environ.get(v)),
    "google-chrome", "chromium", "chromium-browser",
]


def chrome():
    """Path to a Chrome or Chromium binary. BOOK_TOOLS_CHROME overrides."""
    env = os.environ.get("BOOK_TOOLS_CHROME")
    if env:
        return env
    for p in _CHROME_PATHS:
        if os.path.isabs(p) and os.path.exists(p):
            return p
        if not os.path.isabs(p) and shutil.which(p):
            return shutil.which(p)
    raise SystemExit("No Chrome, Chromium or Edge found. Install Google Chrome, or set "
                     "BOOK_TOOLS_CHROME to the browser binary. `python3 -m booktools doctor` checks this.")


def uri(path):
    """A file:// URL for a local path, for <img src> and CSS url() in page
    HTML. Built by hand ("file://" + path) it breaks on Windows paths and on
    folder names with spaces or apostrophes."""
    return pathlib.Path(path).resolve().as_uri()


def _path(url):
    return url2pathname(urlparse(url).path)


def _srgb():
    # Printers take sRGB and convert to their press profile themselves, and
    # headless Chrome renders sRGB but leaves it untagged, so every output
    # carries an explicit profile. lcms stamps the creation time into the
    # profile header (bytes 24-35); zeroing it, and the optional profile ID
    # (84-99) that would no longer match, makes identical builds identical
    # byte for byte, which is what lets uploads be tracked by hash.
    b = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    b[24:36] = bytes(12)
    b[84:100] = bytes(16)
    return bytes(b)


SRGB = _srgb()


def _fit(im, size):
    """Trim or extend an image to exactly size, repeating the last row or
    column into any shortfall so no edge is blank."""
    if im.size == size:
        return im
    w, h = min(im.width, size[0]), min(im.height, size[1])
    out = Image.new(im.mode, size)
    out.paste(im.crop((0, 0, w, h)), (0, 0))
    if w < size[0]:
        out.paste(im.crop((w - 1, 0, w, h)).resize((size[0] - w, h)), (w, 0))
    if h < size[1]:
        out.paste(out.crop((0, h - 1, size[0], h)).resize((size[0], size[1] - h)), (0, h))
    return out


def render(src_html, out_jpg, w_in, h_in, scale=1, quality=95, dpi=None):
    """Render one HTML page, w_in x h_in inches, to a JPEG of exactly
    round(w_in * 96 * scale) x round(h_in * 96 * scale) pixels.

    Chrome's window is sized in whole CSS pixels, so a page whose inches
    don't land on one renders a pixel or two off, and the extra row comes out
    blank past the page. A printer's preflight reads that as bleed too short,
    so the result is always fitted to the exact size."""
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
        f.write(src_html)
    png = out_jpg[:-4] + ".png"
    subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                    "--allow-file-access-from-files", f"--force-device-scale-factor={scale}",
                    f"--window-size={round(w_in * CSS_PX)},{round(h_in * CSS_PX)}",
                    f"--screenshot={png}", uri(f.name)],
                   check=True, capture_output=True)
    im = Image.open(png).convert("RGB")
    size = (round(w_in * CSS_PX * scale), round(h_in * CSS_PX * scale))
    if abs(im.width - size[0]) > 3 or abs(im.height - size[1]) > 3:
        raise SystemExit(f"Chrome rendered {im.size} for a page that should be {size}. "
                         "Something other than rounding is wrong: check the page's CSS size.")
    kw = {"dpi": (dpi, dpi)} if dpi else {}
    _fit(im, size).save(out_jpg, quality=quality, icc_profile=SRGB, **kw)
    os.remove(png)
    os.remove(f.name)


def cache_key(src_html):
    """A page renders again only when its HTML or a photo it uses changes."""
    photos = [_path(u) for u in re.findall(r"""(?:src=|url\()["']?(file:[^"')]+)""", src_html)]
    return hashlib.sha1((src_html + "".join(str(os.path.getmtime(p)) for p in photos))
                        .encode()).hexdigest()[:16]


def spreads(pages, out_dir, bg, quality=85):
    """One image per spread as a reader sees it, page 1 alone on the right:
    (blank, 1), (2, 3), (4, 5)... Old spread images are removed first, so a
    shorter book leaves nothing stale behind. Returns the spread paths."""
    os.makedirs(out_dir, exist_ok=True)
    for f in glob.glob(os.path.join(out_dir, "spread*.jpg")):
        os.remove(f)
    w, h = Image.open(pages[0]).size
    seq = [None] + list(pages)
    out = []
    for s in range(0, len(seq), 2):
        im = Image.new("RGB", (2 * w, h), bg)
        for side, p in enumerate(seq[s:s + 2]):
            if p:
                im.paste(Image.open(p), (side * w, 0))
        path = os.path.join(out_dir, f"spread{s // 2:02d}.jpg")
        im.save(path, quality=quality)
        out.append(path)
    return out


def overview(spread_paths, out_jpg, tile_w, cols=5, gap=10, bg="#888", margin=0, quality=80):
    """Every spread on one sheet, for the shape of the whole book."""
    w, h = Image.open(spread_paths[0]).size
    th = round(tile_w * h / w)
    rows = -(-len(spread_paths) // cols)
    sheet = Image.new("RGB", (cols * (tile_w + gap) + margin, rows * (th + gap) + margin), bg)
    for i, f in enumerate(spread_paths):
        t = Image.open(f)
        t.thumbnail((tile_w, th))
        sheet.paste(t, (margin + (i % cols) * (tile_w + gap), margin + (i // cols) * (th + gap)))
    sheet.save(out_jpg, quality=quality)


def review_pdf(spread_paths, out_pdf):
    """Every spread as one page of a PDF, in order, for the person to page
    through like the book: arrow keys in any PDF viewer, nothing to zoom or
    scroll. A sheet of all spreads at once needs zooming and panning to see
    anything, and a long book's sheet is too tall for a viewer to show."""
    w, h = Image.open(spread_paths[0]).size
    write_pdf(spread_paths, out_pdf, (w / CSS_PX, h / CSS_PX))
    return out_pdf


def side_by_side(paths, out_jpg, labels=None, height=1200, gap=40, bg="#777", quality=88):
    """Two or more options in one image, labelled A, B, C... by default.
    A choice is settled faster by looking at both at once than by flipping
    between files."""
    labels = labels or [chr(65 + i) for i in range(len(paths))]
    ims = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        ims.append(im.resize((round(im.width * height / im.height), height)))
    band = 60
    sheet = Image.new("RGB", (sum(i.width for i in ims) + gap * (len(ims) + 1), height + band + gap), bg)
    d = ImageDraw.Draw(sheet)
    x = gap
    for im, label in zip(ims, labels):
        sheet.paste(im, (x, band))
        d.text((x, 15), str(label), fill="white", font_size=36)
        x += im.width + gap
    sheet.save(out_jpg, quality=quality)
    return out_jpg


def extend_bleed(src, out_jpg, top, bottom, left=0, right=0, mode="mirror"):
    """Grow a photo by the given pixels on each side, for bleed it doesn't
    have. "mirror" reflects the photo's own edge into the new strip, which
    reads as a continuation where it wraps a hardcover's board. "stretch"
    repeats the last row instead, for when something sits right at the edge
    and a mirror would show it twice inside the cover. A plain fill gets
    flagged by preflight as bleed too short.

    Phones store many photos sideways with an EXIF rotation; the output has
    no EXIF, so the rotation is applied first or the photo lands sideways."""
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")

    def grow(im, before, after, vertical):
        w, h = im.size
        n = h if vertical else w
        size = (w, n + before + after) if vertical else (n + before + after, h)
        out = Image.new("RGB", size)
        out.paste(im, (0, before) if vertical else (before, 0))
        flip = Image.FLIP_TOP_BOTTOM if vertical else Image.FLIP_LEFT_RIGHT
        box = (lambda a, b: (0, a, w, b)) if vertical else (lambda a, b: (a, 0, b, h))
        at = (lambda y: (0, y)) if vertical else (lambda x: (x, 0))
        for k, src_box, dst in ((before, box(0, before), 0), (after, box(n - after, n), before + n)):
            if not k:
                continue
            if mode == "mirror":
                strip = im.crop(src_box).transpose(flip)
            else:
                edge = box(0, 1) if dst == 0 else box(n - 1, n)
                strip = im.crop(edge).resize((w, k) if vertical else (k, h))
            out.paste(strip, at(dst))
        return out

    out = grow(grow(im, top, bottom, True), left, right, False)
    out.save(out_jpg, quality=95, icc_profile=SRGB)
    return out_jpg


# ---- checks -----------------------------------------------------------------

def ppi(photo, printed_w_in, crop=None):
    """Effective pixels per inch of a photo printed printed_w_in wide.
    crop is (left, top, right, bottom) as fractions of the frame. Uses the
    width as displayed: a photo stored sideways (EXIF rotation 5 to 8) is
    as wide as its stored height."""
    im = Image.open(photo)
    w = im.height if im.getexif().get(274) in (5, 6, 7, 8) else im.width
    if crop:
        w *= crop[2] - crop[0]
    return w / printed_w_in


def _trees(a, i, j, memo):
    """Every way to build photos i..j-1, in order, from side-by-side and
    stacked pairs: (aspect, tree). A tree is a photo index or (kind, left,
    right) with kind "h" (side by side) or "v" (stacked)."""
    if (i, j) in memo:
        return memo[(i, j)]
    if j - i == 1:
        out = [(a[i], i)]
    else:
        out = []
        for k in range(i + 1, j):
            for la, lt in _trees(a, i, k, memo):
                for ra, rt in _trees(a, k, j, memo):
                    out.append((la + ra, ("h", lt, rt)))                  # heights match: aspects add
                    out.append((1 / (1 / la + 1 / ra), ("v", lt, rt)))   # widths match: inverses add
    memo[(i, j)] = out
    return out


def _tree_aspect(tree, a):
    if isinstance(tree, int):
        return a[tree]
    kind, l, r = tree
    la, ra = _tree_aspect(l, a), _tree_aspect(r, a)
    return la + ra if kind == "h" else 1 / (1 / la + 1 / ra)


def _place(tree, a, x, y, w, h, boxes):
    if isinstance(tree, int):
        boxes.append((tree, x, y, w, h))
        return
    kind, l, r = tree
    la, ra = _tree_aspect(l, a), _tree_aspect(r, a)
    if kind == "h":
        lw = w * la / (la + ra)
        _place(l, a, x, y, lw, h, boxes); _place(r, a, x + lw, y, w - lw, h, boxes)
    else:
        lh = h * (1 / la) / (1 / la + 1 / ra)
        _place(l, a, x, y, w, lh, boxes); _place(r, a, x, y + lh, w, h - lh, boxes)


def pack(aspects, W, H, gap, max_trim=0.15, pixels_wide=None):
    """Lay photos out in reading order as one solid rectangle inside a W x H
    box, built from photos side by side and stacked, nested any way: rows,
    columns, one big photo beside two stacked. Rows alone can't make a clean
    block from mixed counts: three photos come out two plus one, five come
    out two plus three, with a ragged edge or a photo stranded in white.

    aspects are width/height. When the block can fill the whole box by
    trimming each photo by at most max_trim, it does, so pages share one
    edge; otherwise photos stay whole and the block is centred. The gaps
    are cut out of each photo's slot, a sliver of trim. pixels_wide, if
    given (one per photo, rotation applied), steers small files away from
    big slots, where they'd print under PPI_FLOOR.

    Returns (score, [(index, x, y, w, h)]) in inches inside the box. score
    is the share of the box covered, less charges for trimming, for a photo
    far smaller than another, and for soft prints; compare it across ways
    of splitting photos into pages. Tries every arrangement, which is fast
    up to six photos and slows sharply past that."""
    a = list(aspects)
    best = (-1, [])
    for R, tree in _trees(a, 0, len(a), {}):
        stretch = (W / H) / R
        if 1 / (1 + max_trim) <= stretch <= 1 + max_trim:
            bw, bh = W, H
            score = 1 - 1.5 * abs(stretch - 1)
        else:
            bw, bh = (W, W / R) if R > W / H else (H * R, H)
            score = bw * bh / (W * H)
        boxes = []
        # Lay out the block grown by one gap, then inset every slot by half a
        # gap, so the outer edges land on the block's edges.
        x0, y0 = (W - bw) / 2, (H - bh) / 2
        _place(tree, a, x0 - gap / 2, y0 - gap / 2, bw + gap, bh + gap, boxes)
        boxes = [(i, x + gap / 2, y + gap / 2, w - gap, h - gap) for i, x, y, w, h in boxes]
        areas = [w * h for _, _, _, w, h in boxes]
        # A photo far smaller than another reads as a thumbnail beside it.
        score -= 0.3 * max(0.0, math.log(max(areas) / min(areas)) - math.log(3))
        if pixels_wide:
            score -= 0.4 * sum(1 for i, _, _, w, _ in boxes if pixels_wide[i] / w < PPI_FLOOR)
        if score > best[0]:
            best = (score, boxes)
    return best


def folio(number, text="", bleed=0.125, edge=0.4, bottom=0.4, sep=" \u00b7 ", cls="folio"):
    """A page number for one page's HTML, in the outside bottom corner: left
    on a left-hand (even) page, right on a right-hand (odd) page, where a
    thumb flicking through finds it. Optional text (a section or month
    name) sits next to it, the number always at the outer edge:
    "12 · March" on the left, "March · 13" on the right.

    edge and bottom are inches from the trim. Mixam's quiet area is 0.25 in
    from the outer edges, so the defaults keep clear of it with room to spare.
    Style it with a CSS rule for cls; the page must be position:relative."""
    import html as _html
    right = number % 2 == 1
    parts = [str(number)] + ([_html.escape(text)] if text else [])
    label = sep.join(reversed(parts) if right else parts)
    side = "right" if right else "left"
    return (f'<div class="{cls}" style="position:absolute;{side}:{bleed + edge}in;'
            f'bottom:{bleed + bottom}in;text-align:{side};white-space:nowrap">{label}</div>')


def check_sides(pages, sections_open_left=True, pairs_face=True, blanks_only_at_ends=True):
    """Check which side every page lands on. pages is a list of dicts in
    reading order, page 1 first; page 1 is a right-hand page, so odd pages
    are right and even pages are left. Keys a page may carry:

        opens_section: True   the first page of a titled section
        pair_with_next: True  this page and the next must face each other
        blank: True           a padding page

    Every cut or insert flips the side of everything after it, so this runs
    on every build: a problem is reported, never fixed silently with a blank.
    Returns a list of problem strings, empty when the book is fine. Each rule
    is a default the person can switch off for their book."""
    problems = []
    n = len(pages)
    for i, p in enumerate(pages, start=1):
        left = i % 2 == 0
        label = f"page {i}" + (f" ({p['name']})" if p.get("name") else "")
        if sections_open_left and p.get("opens_section") and not left:
            problems.append(f"{label} opens a section on a right-hand page")
        if pairs_face and p.get("pair_with_next"):
            if i == n:
                problems.append(f"{label} is paired with a next page that doesn't exist")
            elif not left:
                problems.append(f"{label} and page {i + 1} are a pair but split across a page turn")
        if blanks_only_at_ends and p.get("blank"):
            body = [j for j, q in enumerate(pages, start=1) if not q.get("blank")]
            if body and body[0] < i < body[-1]:
                problems.append(f"page {i} is a blank in the middle of the book")
    return problems


def compare(a, b, size=(400, 400)):
    """Mean difference between two images, 0 to 255, after scaling both to
    the same small size. Under about 3 is the same picture."""
    ia = Image.open(a).convert("RGB").resize(size)
    ib = Image.open(b).convert("RGB").resize(size)
    return sum(ImageStat.Stat(ImageChops.difference(ia, ib)).mean) / 3


def check_print_against_preview(pairs, limit=6):
    """pairs: (print_page, preview_page) paths. Print pages are rendered
    separately from previews, from the book's photos at that moment, so a
    photo that changed between the two renders, or a stale preview cache,
    can put a different picture in the print files than the one that was
    reviewed. Run before every upload. Returns problem strings."""
    return [f"{os.path.basename(p)} differs from its preview ({d:.1f}): re-render both and look"
            for p, v in pairs if (d := compare(p, v)) > limit]


def info_line(photo, fields=("shutter", "aperture", "iso", "focal")):
    """A small capture-info line from EXIF (1/250 · f/8 · ISO 400 · 300 mm).
    Read it from the original export, not a resized copy, which may have
    lost its EXIF. Fields that are missing or zero are left out: manual and
    adapted lenses report no aperture and a 0 mm focal length."""
    ex = Image.open(photo).getexif().get_ifd(0x8769)
    parts = []
    for f in fields:
        if f == "shutter" and ex.get(33434):
            t = float(ex[33434])
            parts.append(f"1/{round(1 / t)}" if 0 < t < 1 else f"{t:g}s")
        elif f == "aperture" and ex.get(33437) and float(ex[33437]) > 0:
            parts.append(f"f/{float(ex[33437]):g}")
        elif f == "iso" and ex.get(34855):
            parts.append(f"ISO {ex[34855]}")
        elif f == "focal" and ex.get(37386) and float(ex[37386]) > 0:
            parts.append(f"{round(float(ex[37386]))} mm")
    return " · ".join(parts)


# ---- print files ------------------------------------------------------------

def write_pdf(jpegs, path, size, bleed=None):
    """A minimal PDF: one page per JPEG, each drawn at the full page size
    (inches, bleed included), sRGB-tagged. bleed=(left, bottom, right, top)
    in inches adds a TrimBox inside it and a BleedBox at the page edge.
    Printers' preflight checks compare the page size against the trim, so
    a print file without the boxes reads as the wrong size."""
    objs = []

    def add(body):
        objs.append(body)
        return len(objs)

    catalog = add(None)
    pages_id = add(None)
    icc = add(b"<< /N 3 /Alternate /DeviceRGB /Length %d >>\nstream\n" % len(SRGB) + SRGB + b"\nendstream")
    kids = []
    pw, ph = size[0] * 72, size[1] * 72
    boxes = b""
    if bleed:
        l, bt, r, t = (v * 72 for v in bleed)
        boxes = b" /TrimBox [%.2f %.2f %.2f %.2f] /BleedBox [0 0 %.2f %.2f]" % (l, bt, pw - r, ph - t, pw, ph)
    for jp in jpegs:
        data = open(jp, "rb").read()
        im = Image.open(jp)
        img = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace [/ICCBased %d 0 R] "
                  b"/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n" % (im.width, im.height, icc, len(data))
                  + data + b"\nendstream")
        draw = b"q %.2f 0 0 %.2f 0 0 cm /Im0 Do Q" % (pw, ph)
        content = add(b"<< /Length %d >>\nstream\n" % len(draw) + draw + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.2f %.2f]" % (pages_id, pw, ph)
                        + boxes + b" /Resources << /XObject << /Im0 %d 0 R >> >> /Contents %d 0 R >>"
                        % (img, content)))
    objs[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id
    objs[pages_id - 1] = (b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids)
                          + b"] /Count %d >>" % len(kids))
    with open(path, "wb") as f:
        f.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for n, body in enumerate(objs, start=1):
            offsets.append(f.tell())
            f.write(b"%d 0 obj\n" % n + body + b"\nendobj\n")
        xref = f.tell()
        f.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
        for off in offsets:
            f.write(b"%010d 00000 n \n" % off)
        f.write(b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, catalog, xref))


# Mixam hardcover photo books: single pages in reading order, 1/8 in bleed
# all round, page 1 a lone right page facing the front endpaper, page count
# in steps of 4. So the last page is a lone left page facing the back
# endpaper, and the ending has to be designed for that.
MIXAM_STEP = 4


def mixam_body(pages, out_pdf, page_w, page_h, dpi, bleed=0.125, pad_at="end"):
    """Interior PDF. page_w and page_h include bleed. If the count isn't a
    multiple of 4, blank pages pad it, at the end (after the designed last
    page) or at the front (before page 1). Better to design the count so
    neither happens. Returns the number of blanks added."""
    pad = -len(pages) % MIXAM_STEP
    body = list(pages)
    with tempfile.TemporaryDirectory() as d:
        if pad:
            blank = os.path.join(d, "blank.jpg")
            w, h = Image.open(pages[0]).size
            Image.new("RGB", (w, h), "white").save(blank, quality=95, dpi=(dpi, dpi), icc_profile=SRGB)
            body = [blank] * pad + body if pad_at == "front" else body + [blank] * pad
        write_pdf(body, out_pdf, (page_w, page_h),
                  bleed=(bleed, bleed, bleed, bleed) if bleed else None)
    return pad


def mixam_cover_split(cover_jpg, out_dir, dpi, trim_w, cb, hinge, spine, cover_h,
                      back_fill="mirror", front_fill="mirror", trim_boxes=True, work_dir=None):
    """Mixam's order page takes a hardcover's cover as three files, not a
    spread (a spread upload lands in the front slot): front and back each
    trim + cb bleed all round, with the hinge and part of the spine inside
    the spine-side bleed, and the spine with bleed top and bottom only.

    The spine-side bleed past the hinge would carry the spine's lettering
    twice, so it's filled with the panel's own background: "mirror" to
    reflect the panel, or an (r, g, b) colour. Mirror is the safe choice for
    a photo: a plain colour next to a photo gets flagged as bleed too short.

    The three PDFs go in out_dir. The JPEGs they're made from go in work_dir
    (out_dir if not given), so the upload folder can hold only the uploads.
    Returns the JPEG paths, for check_edges."""
    im = Image.open(cover_jpg)
    px = lambda v: round(v * dpi)
    panel = trim_w + hinge
    jpgs = []
    parts = {"back": (0, trim_w + 2 * cb, back_fill),
             "front": (cb + panel + spine + hinge - cb, trim_w + 2 * cb, front_fill),
             "spine": (cb + panel, spine, None)}
    for name, (x, width, fill) in parts.items():
        part = os.path.join(work_dir or out_dir, f"cover_{name}.jpg")
        jpgs.append(part)
        piece = im.crop((px(x), 0, px(x) + px(width), im.height))
        over = px(cb - hinge)
        if fill == "mirror":
            if name == "front":
                piece.paste(piece.crop((over, 0, 2 * over, piece.height)).transpose(Image.FLIP_LEFT_RIGHT), (0, 0))
            else:
                piece.paste(piece.crop((piece.width - 2 * over, 0, piece.width - over, piece.height))
                            .transpose(Image.FLIP_LEFT_RIGHT), (piece.width - over, 0))
        elif fill:
            box = (piece.width - over, 0, piece.width, piece.height) if name == "back" else (0, 0, over, piece.height)
            piece.paste(fill, box)
        piece.save(part, quality=95, dpi=(dpi, dpi), icc_profile=SRGB)
        box = None
        if trim_boxes:
            box = (0, cb, 0, cb) if name == "spine" else (cb, cb, cb, cb)
        write_pdf([part], os.path.join(out_dir, f"cover_{name}.pdf"), (width, cover_h), bleed=box)
    return jpgs


def check_edges(jpg, tolerance=40):
    """Problems along an image's four edges: an outer row or column that is
    much brighter or darker than the one inside it, the sign of a blank strip
    or a render that came out short. Run on every cover file before upload."""
    im = Image.open(jpg).convert("L")
    w, h = im.size
    edges = {"top": ((0, 0, w, 1), (0, 1, w, 2)), "bottom": ((0, h - 1, w, h), (0, h - 2, w, h - 1)),
             "left": ((0, 0, 1, h), (1, 0, 2, h)), "right": ((w - 1, 0, w, h), (w - 2, 0, w - 1, h))}
    out = []
    for side, (outer, inner) in edges.items():
        a = ImageStat.Stat(im.crop(outer)).mean[0]
        b = ImageStat.Stat(im.crop(inner)).mean[0]
        if abs(a - b) > tolerance:
            out.append(f"{os.path.basename(jpg)}: {side} edge row is {a:.0f} against {b:.0f} inside it")
    return out


# ---- uploads ----------------------------------------------------------------

def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def record_upload(files, book_dir):
    """Remember exactly what was uploaded, so the next round can say which
    files changed. Every print run rewrites every file, so they all look new
    even when only one changed."""
    state = os.path.join(book_dir, "uploaded.json")
    json.dump({os.path.basename(f): _sha(f) for f in files}, open(state, "w"), indent=1)


def changed_since_upload(files, book_dir):
    """The files whose contents differ from what was last uploaded (all of
    them if nothing has been recorded)."""
    state = os.path.join(book_dir, "uploaded.json")
    if not os.path.exists(state):
        return list(files)
    last = json.load(open(state))
    return [f for f in files if last.get(os.path.basename(f)) != _sha(f)]
