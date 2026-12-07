"""book-tools commands.

    python3 -m booktools doctor              check this machine can build a book
    python3 -m booktools new-book <folder>   start a book in a new folder

Both print what to do next, because the person usually isn't reading them:
Claude is, and acts on the output.
"""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GUIDE = os.path.join(HERE, "GUIDE.md")


def doctor():
    ok = True

    def report(good, what, fix=""):
        nonlocal ok
        ok &= good
        print(("ok    " if good else "FIX   ") + what + ("" if good else f"\n      -> {fix}"))

    report(sys.version_info >= (3, 9), f"Python {sys.version.split()[0]}",
           "Python 3.9 or newer is needed. Install a current Python 3 and reinstall book-tools with it.")
    try:
        import PIL
        report(True, f"Pillow {PIL.__version__}")
    except ImportError:
        report(False, "Pillow", f"{sys.executable} -m pip install -e {HERE}")
        return 1
    import printpipe
    try:
        path = printpipe.chrome()
        report(True, f"Chrome at {path}")
    except SystemExit as e:
        report(False, "Chrome", str(e))
        path = None
    if path:
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "t.jpg")
            try:
                printpipe.render("<body style='background:#c33'>", out, 1.03, 1.07, 300 / 96)
                from PIL import Image
                im = Image.open(out)
                report(im.size == (309, 321), f"render test page {im.size}",
                       "Chrome ran but the page came out the wrong size. Update Chrome and run doctor again.")
            except Exception as e:
                report(False, "render test page", f"Chrome failed to render: {e}")
    try:
        import bookphotos  # noqa: F401
        report(os.path.dirname(os.path.abspath(printpipe.__file__)) == HERE,
               f"book-tools importable from {HERE}",
               f"Another copy of printpipe is shadowing this one. {sys.executable} -m pip install -e {HERE}")
    except ImportError:
        report(False, "book-tools importable", f"{sys.executable} -m pip install -e {HERE}")
    report(bool(shutil.which("git")), "git", "Install git (on a Mac: xcode-select --install).")
    print("\nEverything is ready." if ok else "\nFix the lines marked FIX, then run doctor again.")
    return 0 if ok else 1


def new_book(folder):
    folder = os.path.abspath(os.path.expanduser(folder))
    if os.path.exists(folder) and os.listdir(folder):
        sys.exit(f"{folder} already exists and isn't empty. Pick a new folder name.")
    os.makedirs(os.path.join(folder, "photos"), exist_ok=True)
    t = os.path.join(HERE, "templates")
    shutil.copy(os.path.join(t, "book.py"), folder)
    shutil.copy(os.path.join(t, "plan.md"), folder)
    shutil.copy(os.path.join(t, "book.tsv"), folder)
    shutil.copy(os.path.join(t, "gitignore"), os.path.join(folder, ".gitignore"))
    with open(os.path.join(folder, "CLAUDE.md"), "w") as f:
        f.write(f"# This book\n\nBuilt with book-tools. Read the guide before doing anything:\n\n"
                f"@{GUIDE}\n\nThis book's state, decisions and open questions are in `plan.md`.\n")
    if shutil.which("git"):
        subprocess.run(["git", "init", "-q", folder], check=True)
    print(f"Started a book in {folder}\n"
          f"Next: open Claude in that folder (cd {folder} && claude). Its CLAUDE.md loads the guide,\n"
          f"and the guide starts with the questions to settle before any layout.")


def main(argv=sys.argv[1:]):
    if argv[:1] == ["doctor"]:
        sys.exit(doctor())
    if argv[:1] == ["new-book"] and len(argv) == 2:
        return new_book(argv[1])
    print(__doc__)
    sys.exit(2)


if __name__ == "__main__":
    main()
