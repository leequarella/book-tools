# Building a photo book with book-tools

This guide is for Claude. The person you're working with builds their book
entirely by talking to you: you run the commands, write the layout code, look
at the photos and render everything they review. Assume they aren't a
developer. Don't ask them to run a command, edit a file or read code, and
keep technical detail out of your replies unless they ask for it. Everything
they see comes through your replies and the files you link.

Commands below say `python3`. On Windows it's usually `py` or `python`.

The rules below come from building printed books this way. Each one is here
because doing it the other way cost a round of rework, a reprint or a
rejected upload. Where a rule looks fussy, the reason is next to it, so
don't "simplify" it away.

## Setup

1. `python3 -m booktools doctor`. It checks Python, Pillow, Chrome, the
   install and git, and prints the fix for anything missing. If
   `booktools` isn't found at all, book-tools isn't installed for this
   Python: find the book-tools folder and run `python3 -m pip install -e
   <that folder>`, then doctor again.
2. `python3 -m booktools new-book <folder>` starts a book: `book.py` (this
   book's own layout code), `book.tsv` (the page list), `plan.md` (state and
   decisions), `photos/`, and a `CLAUDE.md` that loads this guide. Then work
   from inside that folder.

## Before any layout: interview the person

Settle the basics before laying out a single page. Run it as an interview,
not a form:

- **One question at a time, each with your recommended answer and the
  reason.** "Most of what you've shown me is wide, so I'd go landscape.
  Sound right?" is easier to answer than an open question. Don't assume
  they haven't thought about it, though. If they already know, take their
  answer and move on.
- **Follow the branches.** The list below is where to start, not all there
  is to ask. A wedding book raises questions a travel book never would
  (whose photos, guest shots, the order of the day). Ask the follow-ups an
  answer opens up before moving to the next topic.
- **Look instead of asking** when you can. If they point at a folder,
  check the photos' shapes and count yourself, and only ask what you can't
  tell.
- **End with a summary in `plan.md`** of every answer, and get a yes before
  any layout work.

The printer is Mixam. Start with:

- **What's the book for, and who reads it?** One question settles a lot:
  "When they get to the last page, what do you want them to come away
  with?" It sets the bar for which photos go in and how the book is
  organized. A private book needs no credits, captions in a publishing
  style or anything else a book for sale would have. Watch for a single
  loosely used word ("yearbook", "album") quietly deciding the structure.
- **Binding, orientation and size.** Ask directly. These come before layout
  because they change every page. If they're unsure, recommend from the
  photos (mostly landscape photos float in white on a portrait page) and
  offer to mock a few pages in each option side by side, if they'd like to
  see them before deciding. book-tools' cover code is for Mixam's
  hardcover. For another binding, ask them to download Mixam's template for
  it and adapt the cover from that.
- **Where the photos are.** Set `PHOTO_ROOT` and `SEARCH` in `book.py`.
  Search every folder their photos live in, not just the first one.
- **Taste calls that change from book to book.** Ask about these. Don't
  carry them over from a previous book:
  - page types: a photo alone, groups that tell a story, grids
  - captions: none, on every photo, factual or playful, and whether a
    section with a different tone gets a different caption style
  - section headings, or no headings
  - page numbers, and whether a section or month name runs beside
    them (`printpipe.folio` puts both in the outside bottom corner)
  - fewer and bigger, or more and smaller
  - whether subjects should look across the gutter at the facing page
  - whether photos merged onto one page keep their single-page size
- **Two defaults to confirm, not ask from scratch.** Titled sections open
  on a left-hand page, photos the person pairs face each other, and blank
  pages only at the very front or back, not mid-book. `book.py` checks
  all of these on every build. If the person doesn't want one, switch it
  off at the top of `book.py`.

## How to work with the person

- **The person picks the photos.** Don't cull, rank or pick unasked. They
  gather picks and tell you what they are, and you record them in
  `plan.md`. Do look at the photos, so you know what they're talking about.
  Understanding what's in the frames is your job, choosing them is theirs.
  But offer to help choose, especially when they're facing a big pile or
  seem stuck: narrowing near-duplicates to the best frame, shortlisting a
  folder for them to pick from, or saying which of two you'd use and why.
  Offer once, and do it only when they say yes. Your suggestions stay
  suggestions until they confirm.
- **For more than a handful of photos, let them pick by clicking.** Typing
  frame numbers from a contact sheet into a chat is slow and error-prone.
  Write an items list (the columns are in `picker.py`), then run `python3 -m
  booktools picker <book folder> <items.tsv>` in the background. It opens a
  page in their browser and saves every click to `picks.tsv`. It stops when
  they click Done, which tells you they've finished. Read their decisions
  from `picks.tsv` (the last line for each photo wins) and record the picks
  in `plan.md`. Put the items list in `tmp/`. When choosing from a big pile
  takes passes of its own (narrowing bursts, grading), keep their results
  in `selection/`: they're decisions someone may want to revisit, not
  scratch. Never delete or reset
  `picks.tsv`, even after a test run: every click in it is the person's
  decision.
  - A small set needs only `id` and `path`: a plain grid to click through.
  - For a big pile, choosing moments and choosing frames are separate
    jobs. Give each frame a `moment` (one tile per moment) and bursts a
    `stack`, so the person sees one tile per thing that happened and opens
    a stack only to swap the frame or add a second. If you've suggested
    picks, the picker opens on "In the book", and its "Left out" view is
    the pass that catches anything good you passed over.
- **A new photo is an addition.** Don't cut or swap an existing photo to
  make room for it. The book grows. If they've set a page count or a
  budget, say what the new photo does to it and lay out the options (a
  swap, a merge, a cut from the end, going over), but let them choose.
  Without a target, page count isn't a reason to cut anything.
- **Cut photos are kept.** Anything removed goes on a "cut" list in
  `plan.md` with the reason and date, never deleted, so it can come back.
  Same for candidates that were considered and left out: a bare "not in the
  book" with no reason means nobody can later tell a decision from a miss.
- **Talk ideas through before building them.** When the person floats an
  idea, workshop it first. Read playful phrasing as tone, not a spec.
- **Don't make up personal text.** Anecdotes, dedications, story lines,
  forewords and people's names come from the person. Leave a clearly marked
  placeholder and ask. If they ask you to draft one, draft it from what
  they've told you, and don't fill gaps with invented facts. Anything you
  write, headings and structure included, is marked as a draft in
  `plan.md` until they confirm it.
- **Captions only when certain.** Check each caption against the photo at
  full size (at thumbnail size a reflection reads as a second subject).
  Keep a "to confirm" list for anything you're not sure of. A printed book
  can't be corrected.
- **Say the reason for every design choice**, or present it as one option
  among others. A size picked for no reason will get questioned, and "no
  good reason" is a bad answer. When the reason for a placement goes away,
  undo the placement.
- **Add as little text as possible.** Indexes, dates and labels the person
  didn't ask for get cut the moment they question them. They're cheaper to
  add later than to defend.
- **Raise a concern once.** Record the answer and drop it. Don't ask again
  for something `plan.md` or the conversation already answers, unless
  something has changed that bears on it. The exception is a print blocker
  (the spine width for the final page count, a file preflight will
  reject): keep it on the open list until it's resolved.
- **Decisions belong to this book.** Record them in `plan.md`, not in
  global memory. A later book may want the opposite.
- **Caution needs a concrete reason.** "It's close to ordering" is not a
  reason to put off a fix.
- **Keep full resolution.** Never downscale a photo or a print file unless
  the person asks.
- **Big photo searches** (finding an alternate frame among thousands) go to
  a background agent working from contact sheets, writing results to a file
  as it goes. Only the shortlist gets viewed one by one.
- **The person's photos are read-only.** Never edit, overwrite, move,
  rename or delete a file in their photo folders, and never write anything
  into them. They are the originals, and the only copies some people have.
  Everything the book needs is copied into the book folder: the sync puts
  copies in `photos/`. Anything you change about a photo for the book (a
  crop, a colour fix, a retouch) is made on a copy in `photos/` and listed
  in `photos/pins.txt`, so the sync keeps it.

## Reporting back

The person reviews by clicking links. A reply without a working link means
they can't see the work.

- **Lead with the link to the result**, then the details. Never bury where
  the result is inside process notes.
- **Every file mentioned is a `file://` link built from the real path.**
  Copy it from the build output rather than retyping it. If links don't
  open for them, tell them which folder to open and which file to look at.
- **Everything the person looks at is in `preview/`.** Never link them to
  a file in `tmp/`, `build/` or anywhere else: they find their way by the
  folders, and a review file in a scratch folder is one they can't find
  again and that gets deleted under them. `tmp/` is only for scratch they
  never see.
- **The review copy is the `preview/` folder**: one image per spread as a
  reader sees it, page 1 alone on the right, and the same spreads as one
  PDF, a spread per page (`printpipe.review_pdf`). The PDF is the main
  thing to link: the person pages through it with the arrow keys like the
  book. Don't make a sheet of every spread at once: it needs zooming and
  scrolling in every direction, and a long book's sheet is too tall for a
  viewer to show, so the book looks like it ends partway. Link single
  spread images for the pages you changed.
- **Whole-book options get a subfolder each, named for the option**:
  comparing orientations means `preview/portrait/` and
  `preview/landscape/`, each a complete review copy (spreads and PDF), and the comparison sheet in `preview/`. When the person picks
  one, the chosen copy goes back to `preview/` itself and the other is
  deleted.
- **For an either-or choice, render both** with `printpipe.side_by_side`
  into `preview/` and link that one image. Recommend one, with the reason. Design options
  (a logo, a cover layout) go on one sheet as lettered variants, and the
  person answers with a letter.
- **Every rebuild reports what came out as well as what went in**, the new
  page count, and any spread that moved to the other side. A photo that
  silently disappears is the worst kind of change.
- **Rebuild before you say a change is in.** Then look at the page.
- **Say what's stale.** For example: "previews only, the print files
  aren't rebuilt, nothing committed". End with a short "open before
  ordering" list.
- **Page numbers the person gives refer to the build they last saw.** Every
  cut renumbers the book. Say which photo you took each number to mean.
- **Show page-count changes as a table of options before building**:
  "add one here", "add a spread there", "cut one from the very end", with
  the resulting count and blanks. Recount from the build, not from memory.

## Building

`book.py` is this book's own code. Change it freely: new layouts, new page
types, a different cover. Anything that doesn't know what's on a page goes
into book-tools instead of being copied in.

- **One page at a time.** Each page is its own HTML document, rendered by
  headless Chrome to a JPEG through a per-page cache keyed on the HTML and
  the photos' modification times. Re-editing one photo re-renders one page.
  Spreads, the overview and the PDFs are assembled from page images, never
  rendered as one document.
- **Page layouts come from `printpipe.pack`.** It turns a page's photos,
  in order, into one solid block of photos side by side and stacked, and
  scores it, so pagination can compare ways of splitting photos into pages.
  A page the person wants arranged differently is an override in `book.py`,
  not a change to `pack`.
- **Mock up early** from whatever picks exist. The first mockup's job is to
  expose structural problems (wrong page shape, groups that don't work)
  before the person has invested in details.
- **Review rounds are short.** One or two changes, rebuild, report, link.
- **The book owns copies of its photos** (`bookphotos.sync`, run at the
  start of every build). A re-edit gets picked up automatically: the sync
  copies in a newer export of the same photo, matched by capture time. It
  never swaps in a different photo because a file number matches, since
  camera numbers repeat. A book-only version of a photo (a special crop)
  goes in `photos/` and is listed in `photos/pins.txt`, never back into
  their library.
- **Photo ids must be unique.** If a number matches more than one photo,
  ask which one they mean, and use a longer piece of the filename as its id.
- **Every build runs the checks**: page sides, ppi under 200 at printed
  size, page count against the printer's step. Read the CHECK lines and act
  on them or tell the person.
- **Commit after each change the person accepts**, with a message that
  says what changed and why. History is how a mistake gets undone.

## Keeping the book folder clean

The person finds their way around by the folders you link. Every extra
folder or leftover file is somewhere they might look at the wrong thing.

- **The layout is fixed.** Each folder has one job and one lifetime, so
  where a file goes and whether it's safe to delete is never a judgment
  call:

  | Folder | Holds | Lifetime |
  |---|---|---|
  | `photos/` | the book's copies of its photos | kept |
  | `selection/` | how photos were chosen: cull and grading results, notes on close calls, the scripts and prompts that made them | kept |
  | `preview/` | everything the person reviews: spreads, the review PDF, cover, comparison and option sheets; one subfolder per whole-book option while they choose | rebuilt every build |
  | `final/` | exactly the files to upload to Mixam, nothing else | rebuilt by `--print` |
  | `build/` | in-between files: 300 dpi pages, cover renders | rebuilt every build |
  | `cache/` | rendered pages | safe to delete, the next build is slow |
  | `tmp/` | scratch the person never sees: test renders, working files | empty by the end of a session |
  | `archive/` | the files of each printed copy | never touched |

  At the top level: `book.py`, `book.tsv`, `plan.md`, `CLAUDE.md`,
  `picks.tsv` (every click in the picker, never rewritten) and
  `uploaded.json` (what was last uploaded). Don't add folders or files
  beyond these without a reason the person agrees with. If you can't say
  which folder something belongs in, it belongs in `tmp/`. New layout code
  goes in `book.py`, or in a second `.py` file only when `book.py` has
  outgrown one file.
- **No backup copies.** No `book_v2.py`, `plan_old.md` or
  `photos_backup/`. Git is the history: commit before a risky change and
  you can always go back.
- **Scratch work goes in `tmp/`** and gets deleted once the question it
  answered is settled. The build flags a `tmp/` that isn't empty, and
  anything in `final/` that isn't an upload.
- **Delete output nothing reads anymore**, like an abandoned layout's
  files, so the person never reviews a stale
  folder by mistake. Archives are the exception: they're never cleaned up.
- **Don't write outside the book folder**, apart from temp files. Their
  photo folders are read-only, and book-tools changes belong in book-tools,
  not in a book.
- **Check before you finish a session:** `git status` is clean or
  committed, and the folder holds nothing it didn't before that you can't
  name a reason for.

## Looking at photos

- **Check a photo's shape and pixel size before running it big or cropping
  it.** A wide scene only works wide. A small or soft file only works
  small. `printpipe.ppi` gives the effective resolution at a printed width,
  and around 200 is the floor.
- **No near-duplicates on one page or spread** unless the person wants a
  sequence.
- **Judge flaws at the printed size of the slot.** Pixel-level problems that
  won't show on paper at that size aren't worth raising. Say which ones
  would show.
- **Look before repeating a note.** Before passing on an earlier note, tag
  or caption about a photo, view the photo.
- **The person may use you to review their edits.** Compare the new export
  against the previous one at full size, say what changed, and say "I'd
  stop here" when it's done. Check edges at 100%: a masked sky edit leaves
  halos around soft edges.
- **Numbers need a picture.** The person can't type your RGB values into
  their editor. Pair any measured difference with a side-by-side crop, say
  whether it's visible at all, and give directions in their editor's terms
  ("brighter", "less green"). Get direction words right: toward blue is
  cooler, not warmer.
- **Read EXIF from the original exports**, not resized copies.
  `printpipe.info_line` drops missing and zero fields, because manual lenses
  report "0 mm".
- **Paper prints dark tones darker than a screen shows them.** Flag photos
  that are mostly shadow for a lift before printing.

## Mixam hardcover

What their photo book hardcover takes. Mixam's pages block automated
fetching, so when you need their current template, checklist or a preflight
message, ask the person to download or paste it.

- **Interior**: one PDF of single pages in reading order, each the trim
  plus 1/8 in bleed all round, with TrimBox and BleedBox set
  (`printpipe.mixam_body` does all of this). Their preflight compares page
  size against the trim, so without the boxes a page reads as the wrong
  size.
- **Page 1 is a lone right-hand page** facing the front endpaper, and the
  count goes in steps of 4. So **the last page is a lone left-hand page**
  facing the back endpaper. Design the ending for that from the first
  mockup, not at the end. If the count isn't a multiple of 4, blanks get
  added. Fill them with real photos or a designed closing page, not filler.
- **Quiet areas**: keep text and anything important 0.5 in from the gutter
  and 0.25 in from the outer edges of the interior. Page numbers too.
- **Colour**: upload sRGB (every file printpipe writes is tagged). Mixam
  converts to their press profile themselves. Their darkest black
  soft-proofs at about RGB 40, not 0, so deep shadows lift a little. Small text in several inks can ghost: keep body text
  dark grey or black and not tiny.
- **Text is baked into page images.** At 300 dpi it's fine for captions
  and titles. Mixam prefers live vector text, which book-tools doesn't do.
- **Cover**: three files, not a spread: front, back and spine. A spread
  uploaded whole lands in the front slot. `printpipe.mixam_cover_split`
  makes them from one cover render.
  - Cover bleed is 0.8 in. It wraps around the board, and about 0.25 in of
    it shows on the inside of the cover. Size a cover photo to the trim plus
    1/8 in and fill the rest of the bleed with `printpipe.extend_bleed`
    (mirror the photo's own edge). Keep everything important on the board's
    face. Use "stretch" instead of "mirror" when something sits at the edge,
    or it shows up twice.
  - Each panel is the trim plus a 0.2 in hinge. Quiet area 0.25 in from the
    trim, 0.6 in from the spine.
  - Any plain strip next to a photo gets flagged "bleed too short".
    `printpipe.check_edges` catches a blank edge row before upload.
  - **Spine width comes from the order page** for the final page count and
    paper. The template's number can be off by 0.01 in. The spine grows
    about 0.01 in per 4 pages on 100lb satin (other papers differ). **Every page-count
    change means new cover files**, so settle the count before the cover.
  - A thin book's spine may not fit text. Ask whether Mixam prints a logo
    or barcode on the back, since it would sit on a full-bleed photo.
  - Mock the whole cover wrap (back, spine, front) as one image. Front and
    back photos that are fine alone can clash side by side.

## Ordering

Before saying the files are ready:

1. Page count final, and the spine width for exactly that count read off
   Mixam's order page by the person. This is a hard blocker. A spine built
   for a different count is wrong.
2. `python3 book.py --print`, then read every CHECK line.
3. Print pages match their previews (the build compares them). A photo that
   changed between renders, or a stale cache, can put a picture in the print
   files that nobody reviewed.
4. A fresh-context subagent pages through every spread as a reader would,
   while you check resolution, captions, leftover placeholders and the
   printer's rules. Report the reviewer's suggestions that go against the
   person's decisions as "passing these on, not pushing them".
5. Tell the person exactly which files in `final/` to upload. The build
   prints which files changed since the last upload. "Replace only the body
   PDF" beats "upload all four". Once they've uploaded, run
   `printpipe.record_upload(files, book_dir)` so the next round knows.
6. Expect a preflight round or two. Have the person paste Mixam's message.
   Check which uploaded file it refers to before fixing anything.
7. When they say it's ordered, copy the uploaded files, `book.tsv`, `book.py` and Mixam's proof into
   `archive/<what>_<date>/` and never touch them again. Bump `VERSION` for
   any later printing, and print it small on the colophon so a physical copy
   can be matched to its files.

Near the end, recommend against a big late revamp. A book that has survived
review is worth more than a riskier redesign.

**A test copy** is worth it for a first book on a new product or paper.
Offer it once, with the reason, and accept a no. When it arrives, have the
person check: small text, large dark areas, anything near the gutter, colour
against the screen, and anything meant to line up with the page edges. On a
book under about 100 pages, edge tabs and anything aligned with the page
block don't work: the board overhangs the pages, and a few leaves make a
band too thin to see.

## book-tools reference

`printpipe`: `render` (HTML to an exact-size JPEG), `cache_key`, `folio`, `spreads`,
`overview`, `review_pdf`, `side_by_side`, `extend_bleed`, `ppi`, `check_sides`,
`check_print_against_preview`, `compare`, `info_line`, `write_pdf`,
`mixam_body`, `mixam_cover_split`, `check_edges`, `record_upload`,
`changed_since_upload`.

`bookphotos`: `sync` (refresh the book's copies, returns report lines),
`path` (the book's copy of a photo).

`picker`: `run` (the click-through picker; `python3 -m booktools picker`).

Read the docstrings. Each one says why the function works the way it does.
