"""A click-through photo picker that runs in the person's browser.

    python3 -m booktools picker <book folder> <items.tsv>

Picking from contact sheets means typing frame numbers into a chat, which is
slow and easy to get wrong. The picker shows the photos as a page the person
clicks through instead, and saves every click straight into the book folder,
so Claude reads their decisions from a file.

It works on moments, not frames. A moment is one tile: one thing that
happened, shown by its best frame. Choosing which moments go in the book and
choosing which frame shows each one are separate jobs, and mixing them makes
the person judge near-identical frames before they've seen the big picture.
So a tile from a burst carries a small stack count, and the person opens the
stack only when they want a different frame.

items.tsv (tab-separated, with a header) lists every frame, in order:

    id       unique id for the frame (required)
    path     the photo file (required). Read-only: the picker never writes
             next to it, so it can point into the person's library.
    section  optional: a chapter for navigation (a month, a trip, a day)
    moment   optional: frames with the same moment are one tile, the first
             listed leading. Without this column every frame is its own tile.
             A frame with a stack but no moment is an alternate: it appears
             only when that stack is opened.
    stack    optional: frames with the same stack are one burst. Opening the
             stack from a tile shows all of them, to swap a frame in or add
             one alongside (a moment may hold more than one frame).
    suggest  optional: keep or skip, Claude's suggestion. It shows as a
             suggestion until the person confirms or changes it. With no
             suggestions at all, the picker is a plain grid to click through.
    note     optional: a few words on the frame or moment, shown with it

Decisions go to picks.tsv in the book folder, one line per frame decision,
newest last (id, decision, path, time, moment). The last line for an id is
the decision, so the file is never rewritten and an earlier answer is never
lost. A swap is "keep this frame, skip that one". `moment` records which
tile a frame taken from a stack belongs to. Closing the tab loses nothing.
The "Done" button stops the picker, which ends the command, so Claude
running it in the background hears when the person has finished.

Thumbnails are cached in <book>/cache/picker/, safe to delete.
"""
import csv, datetime, hashlib, html, json, os, sys, threading, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from PIL import Image, ImageOps

SIZES = {"s": 420, "m": 900, "l": 2000}
DECISIONS = ("keep", "skip")
FIELDS = ("id", "section", "moment", "stack", "suggest", "note")


def read_items(path):
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        rows, has_moment = list(reader), "moment" in (reader.fieldnames or [])
    items, seen = [], set()
    for n, r in enumerate(rows, 2):
        i, p = (r.get("id") or "").strip(), (r.get("path") or "").strip()
        if not i or not p:
            sys.exit(f"{path} line {n}: every row needs an id and a path.")
        if i in seen:
            sys.exit(f"{path} line {n}: id {i} appears twice. Ids must be unique.")
        seen.add(i)
        s = (r.get("suggest") or "").strip().lower()
        stack = (r.get("stack") or "").strip()
        moment = (r.get("moment") or "").strip()
        if not has_moment:
            moment = i            # no moment column: every frame is its own tile
        elif not moment and not stack:
            moment = i            # a lone frame with no moment still needs a tile
        items.append({"id": i, "path": os.path.expanduser(p),
                      "section": (r.get("section") or "").strip(),
                      "moment": moment, "stack": stack,
                      "suggest": s if s in DECISIONS else "",
                      "note": (r.get("note") or "").strip()})
    return items


def read_picks(path):
    """The latest decision per id: {id: {"decision", "moment"}}."""
    picks = {}
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("decision") in DECISIONS + ("undecided",):
                    picks[r["id"]] = {"decision": r["decision"], "moment": r.get("moment") or ""}
    return {k: v for k, v in picks.items() if v["decision"] in DECISIONS}


def thumb(item, size, cache):
    """A JPEG of the photo, upright, at most SIZES[size] px. Cached by path,
    file time and size, so a re-edited photo gets a fresh thumbnail."""
    p = item["path"]
    st = os.stat(p)
    key = hashlib.sha1(f"{p}|{st.st_mtime_ns}|{size}".encode()).hexdigest()
    out = os.path.join(cache, key + ".jpg")
    if not os.path.exists(out):
        im = Image.open(p)
        px = SIZES[size]
        im.draft("RGB", (px, px))  # JPEGs decode at a fraction of full size: much faster
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((px, px))
        tmp = out + f".{threading.get_ident()}.tmp"
        im.save(tmp, "JPEG", quality=85)
        os.replace(tmp, out)
    with open(out, "rb") as f:
        return f.read()


def run(book, items_path, open_browser=True):
    book = os.path.abspath(os.path.expanduser(book))
    items = read_items(items_path)
    by_id = {i["id"]: i for i in items}
    picks_path = os.path.join(book, "picks.tsv")
    cache = os.path.join(book, "cache", "picker")
    os.makedirs(cache, exist_ok=True)
    lock = threading.Lock()
    if not os.path.exists(picks_path):
        with open(picks_path, "w", encoding="utf-8") as f:
            f.write("id\tdecision\tpath\ttime\tmoment\n")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, body, ctype, code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store" if ctype != "image/jpeg" else "max-age=3600")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/":
                title = html.escape(os.path.basename(book))
                return self.send(PAGE.replace("{{TITLE}}", title).encode(), "text/html; charset=utf-8")
            if u.path == "/data":
                with lock:
                    picks = read_picks(picks_path)
                data = [{k: i[k] for k in FIELDS} for i in items]
                return self.send(json.dumps({"items": data, "picks": picks}).encode(), "application/json")
            if u.path == "/img":
                item = by_id.get((q.get("id") or [""])[0])
                size = (q.get("s") or ["s"])[0]
                if not item or size not in SIZES:
                    return self.send(b"not found", "text/plain", 404)
                try:
                    return self.send(thumb(item, size, cache), "image/jpeg")
                except Exception as e:  # unreadable file (HEIC without a plugin, missing)
                    return self.send(f"can't open {os.path.basename(item['path'])}: {e}".encode(), "text/plain", 415)
            self.send(b"not found", "text/plain", 404)

        def do_POST(self):
            u = urlparse(self.path)
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if u.path == "/decide":
                now = datetime.datetime.now().isoformat(timespec="seconds")
                lines = []
                for d in body.get("decisions", []):
                    i, dec, m = d.get("id"), d.get("decision"), (d.get("moment") or "").replace("\t", " ")
                    if i in by_id and dec in DECISIONS + ("undecided",):
                        lines.append(f"{i}\t{dec}\t{by_id[i]['path']}\t{now}\t{m}\n")
                with lock:
                    with open(picks_path, "a", encoding="utf-8") as f:
                        f.writelines(lines)
                return self.send(json.dumps({"saved": len(lines)}).encode(), "application/json")
            if u.path == "/done":
                self.send(b"{}", "application/json")
                threading.Thread(target=server.shutdown, daemon=True).start()
                return
            self.send(b"not found", "text/plain", 404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    moments = len({i["moment"] for i in items if i["moment"]})
    print(f"Picker running at {url}\n{len(items)} frames, {moments} tiles, from {items_path}\n"
          f"Decisions save to {picks_path}\nIt stops when the person clicks Done.", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    print("Picker stopped. " + summary(items, read_picks(picks_path)) + f" Decisions are in {picks_path}")


def summary(items, picks):
    """Tiles in and out, counted the way the page counts them."""
    def eff(i):
        return picks[i["id"]]["decision"] if i["id"] in picks else i["suggest"]
    tiles = {}
    for i in items:
        if i["moment"]:
            tiles.setdefault(i["moment"], [])
    for i in items:
        m = i["moment"] or (picks.get(i["id"], {}).get("moment") or "")
        if m in tiles and eff(i) == "keep":
            tiles[m].append(i["id"])
    inn = sum(1 for v in tiles.values() if v)
    frames = sum(len(v) for v in tiles.values())
    return f"{inn} of {len(tiles)} tiles in the book, {frames} frames."


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Picker · {{TITLE}}</title>
<style>
:root { --bg:#1d1d1b; --panel:#262624; --line:#3a3936; --ink:#ecebe6; --dim:#9a988f;
        --keep:#5fbf6a; --sug:#d9b44a; }
* { box-sizing:border-box }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif }
header { position:sticky; top:0; z-index:5; background:var(--panel); border-bottom:1px solid var(--line);
         padding:10px 16px; display:flex; flex-wrap:wrap; gap:10px 18px; align-items:center }
header h1 { font-size:15px; margin:0; font-weight:600 }
.seg { display:flex; border:1px solid var(--line); border-radius:7px; overflow:hidden }
.seg button { background:none; color:var(--dim); border:0; padding:6px 11px; font:inherit; cursor:pointer }
.seg button + button { border-left:1px solid var(--line) }
.seg button.on { background:var(--line); color:var(--ink) }
select, .btn { background:var(--bg); color:var(--ink); border:1px solid var(--line); border-radius:7px;
               padding:6px 10px; font:inherit; cursor:pointer }
.btn:hover { border-color:var(--dim) }
.btn.done { background:var(--keep); color:#10210f; border-color:var(--keep); font-weight:600 }
.count { color:var(--dim); font-variant-numeric:tabular-nums }
.spacer { flex:1 }
main { padding:8px 16px 80px }
.help { color:var(--dim); font-size:13px; padding:6px 0 12px }
.help b { color:var(--ink); font-weight:500 }
h2 { font-size:14px; font-weight:600; color:var(--dim); margin:18px 0 8px; letter-spacing:.02em }
.grid { display:flex; flex-wrap:wrap; gap:14px }
.tile { position:relative; width:212px; cursor:pointer }
.ph { position:relative; width:212px; height:212px; background:#111; border-radius:6px; display:flex;
      align-items:center; justify-content:center; outline:3px solid transparent; outline-offset:2px }
.ph img { max-width:100%; max-height:100%; display:block; border-radius:4px }
.ph .pair { position:absolute; right:8px; top:8px; width:64px; height:64px; object-fit:cover;
            border:2px solid var(--bg); border-radius:4px }
.err { color:var(--dim); font-size:12px; padding:10px; text-align:center; word-break:break-all }
.cap { color:var(--dim); font-size:12px; margin-top:6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis }
.tile.sug-keep .ph { outline:2px dashed var(--sug) }
.tile.keep .ph { outline:3px solid var(--keep) }
.tile.skip img { opacity:.22 }
.tile.sug-skip img { opacity:.38 }
.tile.focus .ph { box-shadow:0 0 0 6px #fff3 }
.badge { position:absolute; top:6px; left:6px; font-size:11px; font-weight:600; padding:2px 6px;
         border-radius:4px; background:#000a; z-index:1 }
.badge:empty { display:none }
.tile.keep .badge { background:var(--keep); color:#10210f }
.tile.sug-keep .badge { color:var(--sug) }
.tile.skip .badge { color:var(--dim) }
.stackbtn { position:absolute; left:6px; bottom:6px; background:#000c; color:#fff; border:1px solid #fff5;
            border-radius:4px; font-size:12px; padding:2px 7px; cursor:pointer; z-index:1 }
.stackbtn:hover { border-color:#fff }
.zoom { position:absolute; right:6px; bottom:6px; background:#000a; color:#fff; border:0; border-radius:4px;
        font-size:12px; padding:3px 7px; cursor:zoom-in; opacity:0; z-index:1 }
.tile:hover .zoom, .tile.focus .zoom { opacity:1 }
.overlay { position:fixed; inset:0; z-index:10; background:#000e; display:none; overflow:auto; padding:20px }
.overlay.on { display:block }
#big { display:none; flex-direction:column; align-items:center; justify-content:center; gap:10px }
#big.on { display:flex }
#big img { max-width:96vw; max-height:80vh; object-fit:contain; outline:4px solid transparent; outline-offset:3px }
#big img.keep { outline-color:var(--keep) }
#big img.sug-keep { outline:3px dashed var(--sug) }
#big img.skip, #big img.sug-skip { opacity:.45 }
#big .bar .btn { font-size:13px; padding:3px 10px; margin-left:6px }
.bar { color:var(--dim); font-size:14px; text-align:center }
.bar b { color:var(--ink) }
#stack h3 { margin:0 0 4px; font-size:16px }
#stack .sub { color:var(--dim); font-size:13px; margin:0 0 16px }
#stack .frames { display:flex; flex-wrap:wrap; gap:16px }
.fr { width:300px }
.fr .ph { width:300px; height:300px; cursor:zoom-in }
.fr.in .ph { outline:3px solid var(--keep) }
.fr.other img { opacity:.5 }
.fr .acts { display:flex; gap:6px; margin-top:6px; align-items:center; font-size:12px; color:var(--dim) }
.fr .acts button { background:var(--panel); color:var(--ink); border:1px solid var(--line); border-radius:5px;
                   padding:3px 9px; font:inherit; font-size:12px; cursor:pointer }
.fr .acts button:hover { border-color:var(--dim) }
.close { position:fixed; top:14px; right:20px; z-index:11; font-size:14px }
.empty { color:var(--dim); padding:40px 0 }
</style></head><body>
<header>
  <h1>{{TITLE}}</h1>
  <select id="section"></select>
  <div class="seg" id="view"></div>
  <button class="btn" id="accept" title="Confirm Claude's suggestion on every tile you haven't decided in this section">Accept Claude's picks here</button>
  <span class="spacer"></span>
  <span class="count" id="count"></span>
  <button class="btn done" id="done">Done</button>
</header>
<main>
  <div class="help" id="help"></div>
  <div id="list"></div>
</main>
<div class="overlay" id="ov">
  <button class="btn close" id="close">Close (Esc)</button>
  <div id="big"><img alt=""><div class="bar"></div></div>
  <div id="stack"></div>
</div>
<script>
let items = [], byId = {}, picks = {}, tiles = [], stacks = {}, hasSug = false;
let section = "", view = "all", focus = -1, shown = [], mode = "", bigList = [], bigPos = 0, stackTile = null;
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

function eff(it) { return picks[it.id] ? picks[it.id].decision : it.suggest; }
// A tile's frames: its own rows, plus any stack alternate the person added to it.
function framesOf(t) {
  const extra = t.stack ? (stacks[t.stack] || []).filter(it => !it.moment && picks[it.id] && picks[it.id].moment === t.key) : [];
  return t.rows.concat(extra);
}
function kept(t) { return framesOf(t).filter(it => eff(it) === "keep"); }
function inBook(t) { return kept(t).length > 0; }
function decided(t) { return framesOf(t).some(it => picks[it.id]); }
function cover(t) { const k = kept(t); return k.length ? k : [t.rows[0]]; }
function state(t) {
  const i = inBook(t), d = decided(t);
  if (i) return d ? "keep" : (hasSug ? "sug-keep" : "keep");
  return d ? "skip" : (hasSug ? "sug-skip" : "");
}
function badge(t) {
  const s = state(t);
  return s === "keep" ? (kept(t).length > 1 ? `in ×${kept(t).length}` : "in") : s === "sug-keep" ? "Claude" : s === "skip" ? "out" : "";
}

function visible(t) {
  if (section && t.section !== section) return false;
  if (view === "in") return inBook(t);
  if (view === "out") return !inBook(t);
  if (view === "undecided") return !decided(t);
  return true;
}

async function save(list) {
  for (const d of list) {
    if (d.decision === "undecided") delete picks[d.id];
    else picks[d.id] = {decision: d.decision, moment: d.moment || ""};
  }
  refresh();
  try {
    const r = await fetch("/decide", {method: "POST", body: JSON.stringify({decisions: list})});
    if (!r.ok) throw 0;
  } catch (e) { alert("Couldn't save that click. Is the picker still running?"); }
}

// In or out, as the person's own decision. Putting in a suggested moment
// confirms Claude's frames for it; otherwise it takes the moment's lead frame.
function setIn(t, on) {
  if (on) {
    if (inBook(t)) { if (!decided(t)) save(kept(t).map(it => ({id: it.id, decision: "keep", moment: t.key}))); }
    else save([{id: t.rows[0].id, decision: "keep", moment: t.key}]);
  } else if (inBook(t) || !decided(t)) {
    const k = kept(t);
    save((k.length ? k : [t.rows[0]]).map(it => ({id: it.id, decision: "skip", moment: t.key})));
  }
}
// A click confirms a yellow suggestion first, so agreeing with Claude is
// one click, not out-and-back-in. After that it flips in and out.
function toggle(t) { setIn(t, state(t) === "sug-keep" ? true : !inBook(t)); }

function img(it, size, cls) {
  return `<img loading="lazy" alt="" ${cls ? `class="${cls}"` : ""} src="/img?s=${size}&id=${encodeURIComponent(it.id)}"
          onerror="this.outerHTML='<div class=err>can\\'t preview ${esc(it.id)}</div>'">`;
}

function tileHTML(t, n) {
  const c = cover(t), sz = t.stack ? (stacks[t.stack] || []).length : 0;
  return `<div class="tile ${state(t)}${n === focus ? " focus" : ""}" data-n="${n}" title="${esc(t.note || t.key)}">
    <div class="ph"><span class="badge">${badge(t)}</span>${img(c[0], "s")}${c[1] ? img(c[1], "s", "pair") : ""}
      ${sz > 1 ? `<button class="stackbtn" data-act="stack">stack of ${sz}</button>` : ""}
      <button class="zoom" data-act="big">view</button></div>
    <div class="cap">${esc(t.note)}</div></div>`;
}

function render() {
  const list = $("#list"); shown = [];
  let html = "", cur = null;
  tiles.forEach((t, k) => {
    if (!visible(t)) return;
    if (!section && t.section !== cur) {
      if (cur !== null) html += `</div>`;
      cur = t.section; html += `<h2>${esc(cur || "")}</h2><div class="grid">`;
    } else if (cur === null) { cur = t.section; html += `<div class="grid">`; }
    html += tileHTML(t, shown.length); shown.push(k);
  });
  if (cur !== null) html += `</div>`;
  list.innerHTML = shown.length ? html : `<p class="empty">Nothing here in this view.</p>`;
  if (focus >= shown.length) focus = shown.length - 1;
  counts();
}

// Re-draw tiles in place after a click, so the page doesn't jump.
function refresh() {
  document.querySelectorAll(".tile").forEach(el => {
    const n = +el.dataset.n, t = tiles[shown[n]];
    el.outerHTML = tileHTML(t, n);
  });
  counts();
  if (mode === "stack") openStack(stackTile);
  if (mode === "big") showBig();
}

function counts() {
  const ts = tiles.filter(t => !section || t.section === section);
  const inn = ts.filter(inBook), frames = inn.reduce((a, t) => a + kept(t).length, 0);
  $("#count").textContent = `${inn.length} of ${ts.length} moments in · ${frames} photos` +
    (hasSug ? ` · ${ts.filter(t => !decided(t)).length} not yet confirmed` : "");
}

function setFocus(n) {
  if (!shown.length) return;
  focus = Math.max(0, Math.min(shown.length - 1, n));
  document.querySelectorAll(".tile.focus").forEach(el => el.classList.remove("focus"));
  const el = document.querySelector(`.tile[data-n="${focus}"]`);
  if (el) { el.classList.add("focus"); el.scrollIntoView({block: "nearest"}); }
}

function openOverlay(m) { mode = m; $("#ov").classList.add("on"); $("#big").classList.toggle("on", m === "big");
  $("#stack").style.display = m === "stack" ? "block" : "none"; }
// A stack opened from the big view closes back to the big view, at the same photo.
let backToBig = null;
function closeOverlay() {
  if (mode === "big" && stackTile) { openStack(stackTile); return; }   // back to the stack it came from
  if (mode === "stack" && backToBig) {
    bigTiles = backToBig.tiles; bigPos = backToBig.pos; backToBig = null; stackTile = null; showBig(); return;
  }
  mode = ""; stackTile = null; $("#ov").classList.remove("on"); setFocus(focus);
}

// Big view walks either the visible tiles (bigTiles set: K/X put the moment
// in or out) or one stack's frames (bigTiles null: view only).
let bigTiles = null;
function bigFromTiles(n) { bigTiles = shown.map(k => tiles[k]); bigPos = n; stackTile = null; backToBig = null; showBig(); }
function stackFromBig() {
  const t = bigTiles[bigPos]; if (!t.stack) return;
  backToBig = {tiles: bigTiles, pos: bigPos}; openStack(t);
}
function showBig() {
  openOverlay("big");
  if (bigTiles) bigList = bigTiles.map(t => cover(t)[0]);
  const it = bigList[bigPos]; if (!it) return;
  const im = $("#big img"), want = "/img?s=l&id=" + encodeURIComponent(it.id);
  if (im.getAttribute("src") !== want) im.src = want;
  if (bigTiles) {
    const t = bigTiles[bigPos], s = state(t);
    im.className = s;
    const label = {"keep": "in the book", "sug-keep": "Claude suggests in", "skip": "out", "sug-skip": "Claude suggests out"}[s] || "not decided";
    $("#big .bar").innerHTML = `<b>${bigPos + 1} / ${bigList.length}</b> · ${esc(label)}
      <button class="btn" data-b="in">In (1)</button> <button class="btn" data-b="out">Reject (R)</button>${t.stack ? ` <button class="btn" data-b="stack">View stack (S)</button>` : ""}<br>${esc(t.note)}`;
    focus = bigPos;
  } else {
    im.className = "";
    const d = picks[it.id] ? picks[it.id].decision : (it.suggest ? "Claude suggests " + it.suggest : "undecided");
    $("#big .bar").innerHTML = `<b>${bigPos + 1} / ${bigList.length} · ${esc(it.id)}</b> · ${esc(d)}<br>${esc(it.note)}`;
  }
}

function openStack(t) {
  stackTile = t; openOverlay("stack");
  const frames = t.stack ? stacks[t.stack] : t.rows, mine = new Set(kept(t).map(it => it.id));
  const owner = it => it.moment || (picks[it.id] && picks[it.id].moment) || "";
  $("#stack").innerHTML = `<h3>${esc(t.note || t.key)}</h3>
    <p class="sub">Green is in the book for this moment. <b>Use</b> swaps a frame in, <b>Add</b> puts it in alongside.
    Frames marked with another moment belong to a different tile from the same burst. Click a photo to see it big.</p>
    <div class="frames">${frames.map((it, k) => {
      const isIn = mine.has(it.id), other = owner(it) && owner(it) !== t.key;
      const sugg = it.suggest === "keep" && !picks[it.id] ? " · Claude's pick" : "";
      const acts = other ? `<span>another moment</span>`
        : isIn ? (mine.size > 1 ? `<button data-k="${k}" data-a="remove">Remove</button><span>in${sugg}</span>` : `<span>in${sugg}</span>`)
        : `<button data-k="${k}" data-a="use">Use</button><button data-k="${k}" data-a="add">Add</button><span>${sugg}</span>`;
      return `<div class="fr${isIn ? " in" : ""}${other ? " other" : ""}"><div class="ph" data-k="${k}">${img(it, "m")}</div>
        <div class="acts">${acts}</div></div>`; }).join("")}</div>`;
  $("#stack").onclick = e => {
    const k = e.target.closest("[data-k]"); if (!k) return;
    const it = frames[+k.dataset.k], a = e.target.dataset.a;
    if (a === "use") save([{id: it.id, decision: "keep", moment: t.key},
                           ...kept(t).filter(x => x.id !== it.id).map(x => ({id: x.id, decision: "skip", moment: t.key}))]);
    else if (a === "add") save([{id: it.id, decision: "keep", moment: t.key}]);
    else if (a === "remove") save([{id: it.id, decision: "skip", moment: t.key}]);
    else { bigTiles = null; bigList = frames; bigPos = +k.dataset.k; showBig(); }
  };
}

function cols() {
  const els = [...document.querySelectorAll(".tile")], t = els[focus];
  if (!t) return 1;
  return els.filter(x => x.parentNode === t.parentNode && x.offsetTop === t.offsetTop).length;
}

$("#list").onclick = e => {
  const el = e.target.closest(".tile"); if (!el) return;
  const n = +el.dataset.n, t = tiles[shown[n]]; focus = n;
  const act = e.target.dataset.act;
  if (act === "stack") openStack(t); else if (act === "big") bigFromTiles(n); else toggle(t);
};
$("#close").onclick = closeOverlay;
$("#big").onclick = e => {
  const b = e.target.dataset.b;
  if (b === "stack" && bigTiles) stackFromBig();
  else if (b && bigTiles) setIn(bigTiles[bigPos], b === "in");
  else if (e.target.tagName === "IMG") { if (bigTiles) toggle(bigTiles[bigPos]); }
  else if (!e.target.closest(".bar")) closeOverlay();
};

document.addEventListener("keydown", e => {
  if (e.target.tagName === "SELECT") return;
  const k = e.key.toLowerCase();
  if (k === "escape") { if (mode) closeOverlay(); return; }
  if (mode === "big") {
    if (k === "arrowright") { bigPos = Math.min(bigList.length - 1, bigPos + 1); showBig(); }
    else if (k === "arrowleft") { bigPos = Math.max(0, bigPos - 1); showBig(); }
    else if (k === " " || k === "enter") closeOverlay();
    // In the big view a decision moves on to the next photo, like culling in darktable.
    else if ((k === "1" || k === "r") && bigTiles) {
      setIn(bigTiles[bigPos], k === "1");
      if (bigPos < bigList.length - 1) { bigPos++; showBig(); }
    }
    else if (k === "s" && bigTiles) stackFromBig();
    else return;
    e.preventDefault(); return;
  }
  if (mode) return;
  const t = focus >= 0 ? tiles[shown[focus]] : null;
  if (k === "arrowright") { setFocus(focus + 1); e.preventDefault(); }
  else if (k === "arrowleft") { setFocus(focus - 1); e.preventDefault(); }
  else if (k === "arrowdown") { setFocus(focus + cols()); e.preventDefault(); }
  else if (k === "arrowup") { setFocus(focus - cols()); e.preventDefault(); }
  else if (!t) return;
  else if (k === " " || k === "enter") { bigFromTiles(focus); e.preventDefault(); }
  else if (k === "1") setIn(t, true);
  else if (k === "r") setIn(t, false);
  else if (k === "s" && t.stack) openStack(t);
});

$("#section").onchange = e => { section = e.target.value; focus = -1; render(); window.scrollTo(0, 0); };
$("#accept").onclick = () => {
  const todo = [];
  tiles.filter(t => (!section || t.section === section) && !decided(t))
       .forEach(t => t.rows.forEach(it => { if (it.suggest) todo.push({id: it.id, decision: it.suggest, moment: t.key}); }));
  if (!todo.length) return alert("Nothing unconfirmed with a suggestion here.");
  if (confirm(`Confirm Claude's suggestions on every unconfirmed moment${section ? " in " + section : ""}?`)) save(todo);
};
$("#done").onclick = async () => {
  if (!confirm("Finished for now? Your clicks are already saved. This closes the picker.")) return;
  await fetch("/done", {method: "POST", body: "{}"});
  document.body.innerHTML = `<main><p class="empty">Saved. You can close this tab and tell Claude you're done.</p></main>`;
};

fetch("/data").then(r => r.json()).then(d => {
  items = d.items; picks = d.picks; items.forEach(it => byId[it.id] = it);
  hasSug = items.some(i => i.suggest);
  const idx = {};
  items.forEach(it => {
    if (it.stack) (stacks[it.stack] = stacks[it.stack] || []).push(it);
    if (!it.moment) return;
    if (!(it.moment in idx)) { idx[it.moment] = tiles.length;
      tiles.push({key: it.moment, rows: [], stack: it.stack, section: it.section, note: ""}); }
    const t = tiles[idx[it.moment]]; t.rows.push(it); if (!t.note && it.note) t.note = it.note;
  });
  const views = hasSug ? [["all", "All moments"], ["in", "In the book"], ["out", "Left out"], ["undecided", "Not yet confirmed"]]
                       : [["all", "All"], ["in", "Picked"], ["out", "Not picked"]];
  $("#view").innerHTML = views.map(([v, l]) => `<button data-v="${v}" class="${v === view ? "on" : ""}">${l}</button>`).join("");
  $("#view").onclick = e => { if (!e.target.dataset.v) return; view = e.target.dataset.v;
    document.querySelectorAll("#view button").forEach(b => b.classList.toggle("on", b === e.target));
    focus = -1; render(); window.scrollTo(0, 0); };
  if (hasSug) { view = "in"; document.querySelectorAll("#view button").forEach(b => b.classList.toggle("on", b.dataset.v === "in")); }
  else $("#accept").style.display = "none";
  $("#help").innerHTML = (hasSug ? "Yellow dashed = Claude's suggestion, green = yours. " : "") +
    "Click a photo to put the moment in or take it out. <b>Stack of N</b> opens the burst to choose a different frame or add a second. " +
    "Keys (as in darktable): arrows move, <b>1</b> in, <b>R</b> reject, also in the big view. <b>S</b> stack (also in the big view), <b>Space</b> big view, <b>Esc</b> close.";
  const secs = [...new Set(tiles.map(t => t.section).filter(Boolean))], sel = $("#section");
  if (!secs.length) sel.style.display = "none";
  else {
    sel.innerHTML = `<option value="">All sections</option>` + secs.map(s => `<option>${esc(s)}</option>`).join("");
    section = secs[0]; sel.value = section;
  }
  render();
});
</script></body></html>
"""


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python3 -m booktools picker <book folder> <items.tsv>")
    run(sys.argv[1], sys.argv[2])
