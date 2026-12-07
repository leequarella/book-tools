# book-tools

Build a printed photo book by talking to Claude. Claude writes the layout,
renders review spreads, checks the book and makes the files the printer
takes (Mixam hardcover for now).

## Setup

Paste this to Claude Code, with the folder you cloned this into:

> Install book-tools from <folder>: run `python3 -m pip install -e <folder>`,
> then `python3 -m booktools doctor`, and fix anything it reports.

You need a Mac (or Linux) with Python 3 and Google Chrome.

## Start a book

> Start a new photo book in ~/Books/<name> with book-tools.

Claude runs `python3 -m booktools new-book`, then open Claude in that folder
for everything after. The folder's `CLAUDE.md` loads [GUIDE.md](GUIDE.md),
which is how Claude knows the process.
