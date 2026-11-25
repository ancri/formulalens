"""formulalens command line: build, check, guide."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from importlib import resources
from pathlib import Path

from . import __version__
from .build import Builder, build_file
from .notation import Diag


def katex_errors(res, macros):
    """Render every formula with the bundled KaTeX under node; [] if node is not installed."""
    node = shutil.which("node")
    if not node:
        return None
    katex_js = resources.files("formulalens").joinpath("vendor/katex/katex.min.js")
    script = resources.files("formulalens").joinpath("katex_check.js")
    with resources.as_file(katex_js) as kj, resources.as_file(script) as sc, \
            tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"formulas": res.formulas, "macros": macros}, f)
        f.flush()
        out = subprocess.run([node, str(sc), str(kj), f.name], capture_output=True, text=True, timeout=120)
    Path(f.name).unlink(missing_ok=True)
    if out.returncode != 0:
        return [Diag("warning", 0, "KaTeX check failed to run: %s" % out.stderr.strip()[:300])]
    seen, diags = set(), []
    for line, msg in json.loads(out.stdout or "[]"):
        if (line, msg) not in seen:
            seen.add((line, msg))
            diags.append(Diag("error", line, "KaTeX: " + " ".join(msg.split())))
    return diags


def report(diags, path, verbose):
    order = {"error": 0, "warning": 1, "info": 2}
    shown = [d for d in diags if verbose or d.level != "info"]
    for d in sorted(shown, key=lambda d: (d.line or 10**9, order[d.level])):
        loc = "%s:%d" % (path, d.line) if d.line else str(path)
        print("%s: %s: %s" % (loc, d.level, d.msg), file=sys.stderr)
    hidden = len(diags) - len(shown)
    n_err = sum(d.level == "error" for d in diags)
    n_warn = sum(d.level == "warning" for d in diags)
    tail = " (%d note%s hidden; -v shows %s)" % (hidden, "" if hidden == 1 else "s",
                                                  "it" if hidden == 1 else "them") if hidden else ""
    print("%s: %d errors, %d warnings%s" % (path, n_err, n_warn, tail), file=sys.stderr)
    return n_err


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="formulalens",
        description="Markdown + LaTeX reports in which every symbol of every formula shows its "
                    "definition, back to the data, when you hover it.")
    ap.add_argument("--version", action="version", version="formulalens " + __version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write the HTML page next to the source (or to -o)")
    b.add_argument("source")
    b.add_argument("-o", "--output", help="output path (default: SOURCE with .html)")
    b.add_argument("--cdn", action="store_true", help="load KaTeX from a CDN instead of embedding it")
    b.add_argument("--link-images", action="store_true", help="link images instead of embedding them")
    b.add_argument("--no-katex-check", action="store_true", help="skip rendering every formula under node")
    b.add_argument("-v", "--verbose", action="store_true", help="also print notes")
    b.add_argument("--strict", action="store_true", help="exit 1 when there are errors")
    c = sub.add_parser("check", help="report problems without writing anything")
    c.add_argument("source")
    c.add_argument("--no-katex-check", action="store_true")
    c.add_argument("-v", "--verbose", action="store_true", help="also print notes")
    sub.add_parser("guide", help="print the authoring guide (short; meant for people and LLMs)")
    args = ap.parse_args(argv)

    if args.cmd == "guide":
        sys.stdout.write(resources.files("formulalens").joinpath("guide.md").read_text(encoding="utf-8"))
        return 0

    src = Path(args.source)
    if not src.is_file():
        print("formulalens: no such file: %s" % src, file=sys.stderr)
        return 2
    if args.cmd == "check":
        res = Builder(src.read_text(encoding="utf-8"), src).build()
    else:
        try:
            res, out = build_file(src, args.output, cdn=args.cdn, embed_images=not args.link_images)
        except ValueError as e:
            print("formulalens: %s" % e, file=sys.stderr)
            return 2
    diags = list(res.diags)
    if not args.no_katex_check:
        extra = katex_errors(res, res.macros)
        if extra is None:
            diags.append(Diag("info", 0, "node not found: formulas were not test-rendered with KaTeX"))
        else:
            diags += extra
    n_err = report(diags, src, args.verbose)
    if args.cmd == "build":
        st = res.stats
        print("wrote %s: %d symbols, %d formulas, %d symbol links"
              % (out, st["symbols"], st["formulas"], st["links"]), file=sys.stderr)
        return 1 if (args.strict and n_err) else 0
    return 1 if n_err else 0
