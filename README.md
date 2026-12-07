# book-tools

Make a printed photo book by talking to Claude. You pick the photos and
make the calls. Claude does the layout, shows you every page, and prepares
the files for the printer (Mixam).

To start, paste the link to this page into Claude and say what book you
want to make.

---

## For Claude: setting this up

The person who sent you this link wants to make a photo book. Assume they
aren't a developer. Don't ask them to type commands, edit files or read
code, and don't explain the technical steps unless they ask. Do everything
yourself, and only ask them for what only they can do: approving your
actions, clicking through an installer, choosing where things go, and every
decision about the book itself. Talk to them in plain words.

1. **Check you can run commands on their computer.** If you can't (you're
   in a chat with no access to their files), tell them plainly: this needs
   Claude Code, which can work with files on their computer. Help them get
   it, then have them paste this link again there. Stop here until then.
2. **Check for Python 3 and a browser to render with.** On Windows, Python
   is usually `py` or `python`, not `python3`. If Python is missing,
   install it (on Windows: `winget install Python.Python.3.12`, then open a
   new terminal so it's found). Google Chrome is best. On Windows, Microsoft
   Edge works if Chrome isn't there.
3. **Get book-tools onto their computer.** Clone this repository (or
   download it as a zip and unpack it) into a folder of its own that won't
   get moved or cleaned up, such as `book-tools` in their home folder. Tell
   them where it is and that it should stay there.
4. **Install it**: `<python> -m pip install -e <that folder>`.
5. **Check everything works**: `<python> -m booktools doctor`. Fix anything
   it marks FIX and run it again until it says everything is ready.
6. **Ask what the book is and where they'd like to keep it.** Suggest a
   folder for it (for example `Documents/Books/<name>`), then run
   `<python> -m booktools new-book <that folder>`.
7. **Read [GUIDE.md](GUIDE.md) and follow it from there.** It starts with an
   interview about the book. In later sessions, they should open Claude in
   the book's folder, where `CLAUDE.md` loads the guide.

To update book-tools later, pull the latest version into the same folder.
Nothing needs reinstalling.
