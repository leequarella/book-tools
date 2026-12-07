"""Each book keeps its own copy of every JPG it uses, in <book>/photos/, and
builds only from those copies.

Why: a build that reads straight from the photo library breaks or changes
silently when files move, get renamed or get re-edited for something else.
A copy changes only when sync says so, and says what it changed.

sync() refreshes the copies from the newest export of each frame and reports
what changed. A frame listed in photos/pins.txt is a book-only edit (a crop
for a page, a different grade than the library's version): sync never overwrites it,
and only reports when a newer export exists elsewhere.
"""
import csv, glob, os, shutil
from PIL import Image

MANIFEST, PINS = "manifest.tsv", "pins.txt"


def candidates(frame, root, search):
    """Every export of a frame across the search globs (relative to root)."""
    hits = []
    for pat in search:
        for p in glob.glob(os.path.join(root, pat), recursive=True):
            b = os.path.basename(p)
            # A frame id is any unique part of the export's filename: the
            # camera's file name (DSC_0040), or, where a camera's numbers
            # repeat, a longer piece that includes a date or other prefix
            # (20250614_DSC_0040). It matches after "_" or at the start.
            if (f"_{frame}-" in b or f"_{frame}." in b
                    or (b.startswith(frame) and b[len(frame):len(frame) + 1] in ("-", "_", ".", " "))):
                hits.append(p)
    return hits


def newest(frame, root, search):
    hits = candidates(frame, root, search)
    return max(hits, key=os.path.getmtime) if hits else None


def taken(path):
    """Capture time from EXIF, the one thing all exports of a frame share.
    Camera file numbers repeat (two cameras, a counter that rolled over or
    was reset, "(2)" copies), so a number alone doesn't identify a photo."""
    try:
        return Image.open(path).getexif().get_ifd(0x8769).get(36867)
    except Exception:
        return None


def _read(path):
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return {r["frame"]: r for r in csv.DictReader(f, delimiter="\t")}


def pins(book_dir):
    path = os.path.join(book_dir, "photos", PINS)
    if not os.path.exists(path):
        return set()
    return {l.split("#")[0].strip() for l in open(path) if l.split("#")[0].strip()}


def sync(book_dir, frames, root, search):
    """Copy in new or newer exports; return report lines."""
    photos = os.path.join(book_dir, "photos")
    os.makedirs(photos, exist_ok=True)
    man = _read(os.path.join(photos, MANIFEST))
    pinned = pins(book_dir)
    report = []
    for frame in dict.fromkeys(frames):
        src = newest(frame, root, search)
        row = man.get(frame)
        have = row and os.path.exists(os.path.join(photos, row["file"]))
        if frame in pinned:
            if not have:
                local = [b for b in os.listdir(photos)
                         if f"_{frame}-" in b or f"_{frame}." in b]
                if local:
                    man[frame] = {"frame": frame, "file": local[0], "source": "book edit",
                                  "source_mtime": str(os.path.getmtime(os.path.join(photos, local[0])))}
                    row, have = man[frame], True
            if not have:
                report.append(f"PINNED BUT MISSING {frame}: put the book edit in photos/")
            elif src and os.path.getmtime(src) > float(row["source_mtime"]):
                report.append(f"pinned {frame}: kept the book edit; newer export exists at "
                              f"{os.path.relpath(src, root)}")
            continue
        if not have:
            if not src:
                report.append(f"MISSING {frame}: no export found")
                continue
            hits = candidates(frame, root, search)
            if row:  # the copy is gone; get the same export back if it moved
                same = [h for h in hits if os.path.basename(h) == row["file"]]
                if same:
                    src = same[0]
            if len({taken(h) for h in hits}) > 1 and not (row and os.path.basename(src) == row["file"]):
                report.append(f"AMBIGUOUS {frame}: {len(hits)} exports with different capture "
                              f"times; took {os.path.relpath(src, root)}, check it")
        else:
            here = os.path.join(photos, row["file"])
            # Only ever replace a copy with a newer export of the same photo:
            # same capture time, newer file. A missing source never triggers
            # a switch; the copy is kept. When a library moves to another
            # drive, a number-only match pulls in unrelated photos.
            same = [h for h in candidates(frame, root, search) if taken(h) == taken(here)]
            src = max(same, key=os.path.getmtime) if same else None
            if not src:
                if not os.path.exists(os.path.join(root, row["source"])):
                    report.append(f"source gone for {frame}: kept the book's copy ({row['file']})")
                continue
            if os.path.getmtime(src) <= float(row["source_mtime"]):
                if os.path.relpath(src, root) != row["source"]:
                    row["source"] = os.path.relpath(src, root)  # same export, moved
                continue
        name = os.path.basename(src)
        if have and row["file"] != name:
            os.remove(os.path.join(photos, row["file"]))
        shutil.copy2(src, os.path.join(photos, name))
        man[frame] = {"frame": frame, "file": name, "source": os.path.relpath(src, root),
                      "source_mtime": str(os.path.getmtime(src))}
        report.append(f"{'updated' if have else 'added'} {frame} from {os.path.relpath(src, root)}")
    for frame in sorted(set(man) - set(frames)):
        report.append(f"unused {frame}: copy kept in photos/ ({man[frame]['file']})")
    with open(os.path.join(photos, MANIFEST), "w") as f:
        w = csv.DictWriter(f, ["frame", "file", "source", "source_mtime"], delimiter="\t")
        w.writeheader()
        for frame in sorted(man):
            w.writerow(man[frame])
    return report


def path(book_dir, frame):
    """The book's own copy of a frame."""
    row = _read(os.path.join(book_dir, "photos", MANIFEST)).get(frame)
    if not row:
        raise SystemExit(f"{frame} isn't in the book's photos. The sync couldn't find an export "
                         f"of it: check the photo id, and that the book's photo root and search "
                         f"patterns cover the folder it's in.")
    return os.path.join(book_dir, "photos", row["file"])
