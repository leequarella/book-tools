"""A click-through photo picker that runs in the person's browser.

    python3 -m booktools picker <book folder> <items.tsv>

Picking from contact sheets means typing frame numbers into a chat, which is
slow and easy to get wrong. The picker shows the same photos as a page the
person clicks through instead, and saves every click straight into the book
folder, so Claude reads their decisions from a file.

items.tsv (tab-separated, with a header) lists what to show, in order:

    id       unique id for the photo (required)
    path     the photo file (required). Read-only: the picker never writes
             next to it, so it can point into the person's library.
    group    optional: photos with the same group sit together in one row
             (a burst, an event)
    section  optional: a chapter for navigation (a month, a trip)
    suggest  optional: keep or skip, Claude's suggestion. It is shown as a
             suggestion until the person confirms or flips it.
    note     optional: a few words on the photo or group, shown beside it

Decisions go to picks.tsv in the book folder, one line per click, newest
last (id, decision, path, time). The last line for an id is the decision, so
the file is never rewritten and an earlier answer is never lost. Closing the
tab loses nothing. The "Done" button stops the picker, which ends the command,
so Claude running it in the background hears when the person has finished.

Thumbnails are cached in <book>/cache/picker/, safe to delete.
"""
import csv, datetime, hashlib, html, io, json, os, sys, threading, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from PIL import Image, ImageOps

SIZES = {"s": 420, "l": 2000}
DECISIONS = ("keep", "skip")


def read_items(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    items, seen = [], set()
    for n, r in enumerate(rows, 2):
        i, p = (r.get("id") or "").strip(), (r.get("path") or "").strip()
        if not i or not p:
            sys.exit(f"{path} line {n}: every row needs an id and a path.")
        if i in seen:
            sys.exit(f"{path} line {n}: id {i} appears twice. Ids must be unique.")
        seen.add(i)
        s = (r.get("suggest") or "").strip().lower()
        items.append({"id": i, "path": os.path.expanduser(p),
                      "group": (r.get("group") or "").strip() or i,
                      "section": (r.get("section") or "").strip(),
                      "suggest": s if s in DECISIONS else "",
                      "note": (r.get("note") or "").strip()})
    return items


def read_picks(path):
    """The latest decision per id."""
    picks = {}
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("decision") in DECISIONS or r.get("decision") == "undecided":
                    picks[r["id"]] = r["decision"]
    return {k: v for k, v in picks.items() if v in DECISIONS}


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
            f.write("id\tdecision\tpath\ttime\n")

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
                data = [{k: i[k] for k in ("id", "group", "section", "suggest", "note")} for i in items]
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
                    i, dec = d.get("id"), d.get("decision")
                    if i in by_id and dec in DECISIONS + ("undecided",):
                        lines.append(f"{i}\t{dec}\t{by_id[i]['path']}\t{now}\n")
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
    print(f"Picker running at {url}\n{len(items)} photos from {items_path}\n"
          f"Decisions save to {picks_path}\nIt stops when the person clicks Done.", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    picks = read_picks(picks_path)
    kept = sum(1 for i in items if picks.get(i["id"]) == "keep")
    skipped = sum(1 for i in items if picks.get(i["id"]) == "skip")
    print(f"Picker stopped. Of {len(items)} photos: {kept} keep, {skipped} skip, "
          f"{len(items) - kept - skipped} undecided. Decisions are in {picks_path}")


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
.help { color:var(--dim); font-size:13px; padding:6px 0 10px }
#list { display:flex; flex-wrap:wrap; gap:18px 22px; align-items:flex-start }
/* Groups flow side by side, so a year of single shots isn't a year of rows. */
.group { padding:8px 10px 10px; background:#ffffff08; border-radius:8px; min-width:0 }
.gnote { color:var(--dim); font-size:12px; margin:0 0 6px; white-space:nowrap; overflow:hidden;
         text-overflow:ellipsis; max-width:var(--w, 212px) }
.gnote b { color:var(--ink); font-weight:500 }
.tiles { display:flex; flex-wrap:wrap; gap:10px }
.tile { position:relative; width:212px; height:212px; background:#111; border-radius:6px; cursor:pointer;
        display:flex; align-items:center; justify-content:center; outline:3px solid transparent; outline-offset:2px }
.tile img { max-width:100%; max-height:100%; display:block; border-radius:4px }
.tile .err { color:var(--dim); font-size:12px; padding:10px; text-align:center; word-break:break-all }
.tile.sug-keep { outline:2px dashed var(--sug) }
.tile.keep { outline:3px solid var(--keep) }
.tile.skip img { opacity:.22 }
.tile.sug-skip img { opacity:.38 }
.tile.focus { box-shadow:0 0 0 6px #fff3 }
.badge { position:absolute; top:6px; left:6px; font-size:11px; font-weight:600; padding:2px 6px;
         border-radius:4px; background:#000a; z-index:1 }
.badge:empty { display:none }
.tile.skip .badge { color:var(--dim) }
.tile.keep .badge { background:var(--keep); color:#10210f }
.tile.sug-keep .badge { color:var(--sug) }
.zoom { position:absolute; right:6px; bottom:6px; background:#000a; color:#fff; border:0; border-radius:4px;
        font-size:12px; padding:3px 7px; cursor:zoom-in; opacity:0 }
.tile:hover .zoom, .tile.focus .zoom { opacity:1 }
#big { position:fixed; inset:0; z-index:10; background:#000e; display:none; flex-direction:column;
       align-items:center; justify-content:center; gap:10px; padding:16px }
#big.on { display:flex }
#big img { max-width:96vw; max-height:84vh; object-fit:contain; outline:4px solid transparent; outline-offset:3px }
#big img.keep { outline-color:var(--keep) }
#big img.sug-keep { outline:3px dashed var(--sug) }
#big img.skip { opacity:.4 }
#big .bar { color:var(--dim); font-size:14px; text-align:center }
#big .bar b { color:var(--ink) }
.empty { color:var(--dim); padding:40px 0 }
</style></head><body>
<header>
  <h1>{{TITLE}}</h1>
  <select id="section"></select>
  <div class="seg" id="filter">
    <button data-f="all" class="on">All</button>
    <button data-f="sug">Claude's picks</button>
    <button data-f="notsug">Not Claude's picks</button>
    <button data-f="undecided">Undecided</button>
    <button data-f="kept">Kept</button>
  </div>
  <button class="btn" id="accept" title="Confirm Claude's suggestion on every undecided photo in this section">Accept Claude's picks here</button>
  <span class="spacer"></span>
  <span class="count" id="count"></span>
  <button class="btn done" id="done">Done</button>
</header>
<main>
  <div class="help">Click a photo to keep it, click again to skip it. Yellow dashed = Claude's suggestion, green = yours.
  Keys: arrows move, <b>K</b> keep, <b>X</b> skip, <b>U</b> undo to undecided, <b>Space</b> or <b>Enter</b> big view, <b>Esc</b> close.</div>
  <div id="list"></div>
</main>
<div id="big"><img alt=""><div class="bar"></div></div>
<script>
let items = [], picks = {}, section = "", filter = "all", focus = -1, shown = [], bigOn = false;
const $ = s => document.querySelector(s);

function state(it) {
  const d = picks[it.id];
  if (d) return d;
  return it.suggest ? "sug-" + it.suggest : "";
}
function eff(it) { return picks[it.id] || it.suggest || ""; }

function visible(it) {
  if (section && it.section !== section) return false;
  if (filter === "sug") return it.suggest === "keep";
  if (filter === "notsug") return it.suggest !== "keep";
  if (filter === "undecided") return !picks[it.id];
  if (filter === "kept") return eff(it) === "keep";
  return true;
}

async function save(list) {
  for (const d of list) { if (d.decision === "undecided") delete picks[d.id]; else picks[d.id] = d.decision; }
  render(false);
  try {
    const r = await fetch("/decide", {method:"POST", body: JSON.stringify({decisions: list})});
    if (!r.ok) throw 0;
  } catch (e) { alert("Couldn't save that click. Is the picker still running?"); }
}

function toggle(it) { save([{id: it.id, decision: eff(it) === "keep" ? "skip" : "keep"}]); }

function render(rebuild = true) {
  const kept = items.filter(i => picks[i.id] === "keep").length;
  const decided = Object.keys(picks).length;
  $("#count").textContent = `${kept} kept · ${decided} of ${items.length} decided`;
  if (!rebuild) {
    document.querySelectorAll(".tile").forEach(t => {
      const it = items[+t.dataset.i];
      t.className = "tile " + state(it) + (+t.dataset.n === focus ? " focus" : "");
      t.querySelector(".badge").textContent = badge(it);
    });
    if (bigOn) showBig(focus);
    return;
  }
  const list = $("#list"); list.innerHTML = ""; shown = [];
  let g = null, row = null, grp = null, gcount = 0;
  items.forEach((it, i) => {
    if (!visible(it)) return;
    if (it.group !== g) {
      g = it.group;
      const box = document.createElement("div"); box.className = "group";
      if (it.note || it.group !== it.id) {
        const p = document.createElement("p"); p.className = "gnote"; p.title = it.note;
        p.innerHTML = `<b></b> <span></span>`;
        p.querySelector("b").textContent = it.group;
        p.querySelector("span").textContent = it.note ? "· " + it.note : "";
        box.appendChild(p);
      }
      row = document.createElement("div"); row.className = "tiles";
      box.appendChild(row); list.appendChild(box); grp = box; gcount = 0;
    }
    const n = shown.length; shown.push(i);
    gcount++; grp.style.setProperty("--w", Math.min(gcount, 5) * 222 - 10 + "px");
    const t = document.createElement("div");
    t.className = "tile " + state(it); t.dataset.i = i; t.dataset.n = n; t.title = it.id;
    t.innerHTML = `<span class="badge"></span><img loading="lazy" alt=""><button class="zoom">view</button>`;
    t.querySelector(".badge").textContent = badge(it);
    const img = t.querySelector("img");
    img.src = "/img?s=s&id=" + encodeURIComponent(it.id);
    img.onerror = () => { img.remove(); const e = document.createElement("div"); e.className = "err";
                          e.textContent = "can't preview " + it.id; t.appendChild(e); };
    t.onclick = e => { focus = n; if (e.target.classList.contains("zoom")) showBig(n); else toggle(it); };
    row.appendChild(t);
  });
  if (!shown.length) list.innerHTML = `<p class="empty">Nothing here with this filter.</p>`;
  focus = Math.min(focus, shown.length - 1);
}

function badge(it) {
  const d = picks[it.id];
  if (d === "keep") return "kept";
  if (d === "skip") return "skipped";
  return it.suggest === "keep" ? "Claude" : "";
}

function setFocus(n) {
  if (!shown.length) return;
  focus = Math.max(0, Math.min(shown.length - 1, n));
  document.querySelectorAll(".tile.focus").forEach(t => t.classList.remove("focus"));
  const t = document.querySelector(`.tile[data-n="${focus}"]`);
  if (t) { t.classList.add("focus"); t.scrollIntoView({block: "nearest"}); }
  if (bigOn) showBig(focus);
}

function showBig(n) {
  if (n < 0 || n >= shown.length) return;
  bigOn = true; focus = n;
  const it = items[shown[n]], img = $("#big img");
  const want = "/img?s=l&id=" + encodeURIComponent(it.id);
  if (img.getAttribute("src") !== want) img.src = want;
  img.className = state(it);
  const d = picks[it.id] ? picks[it.id] : (it.suggest ? "Claude suggests " + it.suggest : "undecided");
  $("#big .bar").innerHTML = `<b></b> · <span></span><br><span class="nt"></span>`;
  $("#big .bar b").textContent = `${n + 1} / ${shown.length}  ${it.id}`;
  $("#big .bar span").textContent = d;
  $("#big .bar .nt").textContent = it.note;
  $("#big").classList.add("on");
}
function hideBig() { bigOn = false; $("#big").classList.remove("on"); setFocus(focus); }

function cols() {
  const ts = [...document.querySelectorAll(".tile")];
  if (!ts.length || focus < 0) return 1;
  const t = ts[focus] || ts[0];
  // how many tiles share this tile's row, for up/down
  return ts.filter(x => x.parentNode === t.parentNode && x.offsetTop === t.offsetTop).length;
}

document.addEventListener("keydown", e => {
  if (e.target.tagName === "SELECT") return;
  const it = focus >= 0 ? items[shown[focus]] : null;
  const k = e.key.toLowerCase();
  if (k === "escape") { if (bigOn) hideBig(); return; }
  if (k === "arrowright") { setFocus(focus + 1); e.preventDefault(); }
  else if (k === "arrowleft") { setFocus(focus - 1); e.preventDefault(); }
  else if (k === "arrowdown" && !bigOn) { setFocus(focus + cols()); e.preventDefault(); }
  else if (k === "arrowup" && !bigOn) { setFocus(focus - cols()); e.preventDefault(); }
  else if ((k === " " || k === "enter") && it) { bigOn ? hideBig() : showBig(focus); e.preventDefault(); }
  else if (k === "k" && it) save([{id: it.id, decision: "keep"}]);
  else if (k === "x" && it) save([{id: it.id, decision: "skip"}]);
  else if (k === "u" && it) save([{id: it.id, decision: "undecided"}]);
});
$("#big").onclick = e => { if (e.target.tagName !== "IMG") hideBig(); else { toggle(items[shown[focus]]); } };

$("#filter").onclick = e => {
  if (!e.target.dataset.f) return;
  filter = e.target.dataset.f;
  document.querySelectorAll("#filter button").forEach(b => b.classList.toggle("on", b === e.target));
  focus = -1; render(); window.scrollTo(0, 0);
};
$("#section").onchange = e => { section = e.target.value; focus = -1; render(); window.scrollTo(0, 0); };
$("#accept").onclick = () => {
  const todo = items.filter(it => (!section || it.section === section) && !picks[it.id] && it.suggest)
                    .map(it => ({id: it.id, decision: it.suggest}));
  if (!todo.length) return alert("Nothing undecided with a suggestion in this section.");
  if (confirm(`Confirm Claude's suggestion on ${todo.length} undecided photos${section ? " in " + section : ""}?`)) save(todo);
};
$("#done").onclick = async () => {
  if (!confirm("Finished for now? Your clicks are already saved. This closes the picker.")) return;
  await fetch("/done", {method: "POST", body: "{}"});
  document.body.innerHTML = `<main><p class="empty">Saved. You can close this tab and tell Claude you're done.</p></main>`;
};

fetch("/data").then(r => r.json()).then(d => {
  items = d.items; picks = d.picks;
  const secs = [...new Set(items.map(i => i.section).filter(Boolean))];
  const sel = $("#section");
  if (!secs.length) sel.style.display = "none";
  else {
    sel.innerHTML = `<option value="">All sections</option>` +
      secs.map(s => `<option></option>`).join("");
    [...sel.options].slice(1).forEach((o, k) => { o.value = secs[k]; o.textContent = secs[k]; });
    section = secs[0]; sel.value = section;
  }
  if (!items.some(i => i.suggest)) { $("#accept").style.display = "none";
    document.querySelectorAll('#filter [data-f="sug"], #filter [data-f="notsug"]').forEach(b => b.style.display = "none"); }
  render();
});
</script></body></html>
"""


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: python3 -m booktools picker <book folder> <items.tsv>")
    run(sys.argv[1], sys.argv[2])
