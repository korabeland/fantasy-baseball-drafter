"""Builds the online sample page: the same board, with Python running in the reader's browser.

Usage:
    python web/online/build.py
    python -m http.server --directory build/online    # then open http://localhost:8000

The page is written to build/online, which Git ignores. Python for the browser is Pyodide,
downloaded once from the npm registry and checked against the checksum below. To move to
another version, change both values to the ones that https://registry.npmjs.org/pyodide gives.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

PYODIDE = "314.0.8"
PYODIDE_SHA512 = "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="
# The worker counts the last three while they download. The first two load as scripts.
PYODIDE_FILES = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")

LARGEST_MB = 10

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
BUILD = ROOT / "build"
OUT = BUILD / "online"
PYTHON = f"pyodide-{PYODIDE}"

POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; worker-src 'self'; "
    "img-src 'self' data:; base-uri 'none'; form-action 'none'"
)
DESCRIPTION = "Try a fantasy baseball draft board on an invented league. No account, and none of the players are real."


def pyodide_package() -> Path:
    package = BUILD / f"{PYTHON}.tgz"
    if not package.exists():
        with urllib.request.urlopen(f"https://registry.npmjs.org/pyodide/-/{PYTHON}.tgz") as answer:
            package.write_bytes(answer.read())
    if base64.b64encode(hashlib.sha512(package.read_bytes()).digest()).decode() != PYODIDE_SHA512:
        package.unlink()
        sys.exit(f"Pyodide {PYODIDE} does not match its checksum, so nothing was built.")
    return package


def write_pyodide() -> None:
    (OUT / PYTHON).mkdir()
    with tarfile.open(pyodide_package()) as package:
        for name in PYODIDE_FILES:
            (OUT / PYTHON / name).write_bytes(package.extractfile(f"package/{name}").read())


def write_board() -> None:
    """Everything the bridge needs, laid out as in this repository."""
    with zipfile.ZipFile(OUT / "board.zip", "w", zipfile.ZIP_DEFLATED) as board:
        board.write(HERE / "bridge.py", "bridge.py")
        for pattern in ("config_loader.py", "agents/*.py", "models/*.py", "web/*.py"):
            for path in ROOT.glob(pattern):
                board.write(path, path.relative_to(ROOT).as_posix())
        for name in ("league_config", "derived_config", "ranked_players"):
            board.write(ROOT / "sample" / f"{name}.json", f"sample/{name}.json")


def write_page() -> float:
    """The board's own page, pointed at the browser's Python. Returns the first download in MB."""
    counted = sum(path.stat().st_size for path in (
        OUT / "board.zip", *(OUT / PYTHON / name for name in PYODIDE_FILES[2:])
    ))
    # GitHub Pages compresses what it sends, so this is what a reader's connection carries.
    megabytes = sum(
        len(gzip.compress(path.read_bytes(), 6)) for path in OUT.rglob("*") if path.is_file()
    ) / 1_000_000
    page = (ROOT / "web" / "static" / "index.html").read_text(encoding="utf-8")
    for was, now in (
        ('<meta charset="utf-8">',
         f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{POLICY}">'),
        ("<title>Draft board</title>",
         f'<title>Sample draft board</title>\n<meta name="description" content="{DESCRIPTION}">'),
        ('<script src="host.js" defer>',
         f'<script src="host.js" data-python="{PYTHON}" data-bytes="{counted}" data-megabytes="{megabytes:.0f}" defer>'),
    ):
        if page.count(was) != 1:
            sys.exit(f"web/static/index.html should have this exactly once: {was}")
        page = page.replace(was, now)
    (OUT / "index.html").write_text(page, encoding="utf-8")
    return megabytes


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(ROOT / "web" / "static", OUT)
    for name in ("host.js", "worker.js", "licenses.html", "python-license.txt"):
        shutil.copy(HERE / name, OUT / name)
    write_pyodide()
    write_board()
    megabytes = write_page()
    if megabytes > LARGEST_MB:
        sys.exit(f"A first visit would download {megabytes:.1f} MB. More than {LARGEST_MB} MB is too much for a phone.")
    print(f"Built {OUT.relative_to(ROOT).as_posix()}. A first visit downloads about {megabytes:.1f} MB.")


if __name__ == "__main__":
    main()
