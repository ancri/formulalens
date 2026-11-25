"""Hover symbols of a page shown inside a frame taller than the window (as some viewers embed
HTML), and report cards that are not fully on screen.

    python tools/frame.py page.html OUTDIR [--per 20] [--height 20000]

Writes OUTDIR/frame.html (the wrapper) and prints each card that sticks out of the window,
in window coordinates. A development aid.
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SYM = """(k) => {
  const el = document.querySelectorAll('.fl-doc [data-fl]')[k];
  const r = el.getBoundingClientRect();
  return {sym: el.dataset.fl, x: r.left + r.width / 2, y: r.top + r.height / 2, top: r.top};
}"""
CARD = """() => {
  const p = document.getElementById('fl-preview');
  if (p.hidden) return null;
  const r = p.getBoundingClientRect();
  return {top: r.top, bottom: r.bottom};
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("outdir")
    ap.add_argument("--per", type=int, default=20)
    ap.add_argument("--height", type=int, default=20000, help="frame height in px")
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    args = ap.parse_args()
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    wrapper = out / "frame.html"
    wrapper.write_text('<!DOCTYPE html><html><body style="margin:0"><iframe src="%s" style="border:0;'
                       'display:block;width:100%%;height:%dpx"></iframe></body></html>'
                       % (Path(args.page).resolve().as_uri(), args.height))
    bad = checked = 0
    worst = 0.0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=args.chrome)
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.goto(wrapper.as_uri())
        pg.wait_for_timeout(600)
        fr = pg.frames[1]
        n = fr.locator(".fl-doc [data-fl]").count()
        for k in range(0, n, max(1, n // args.per)):
            for where in (60, 450):                       # symbol 60 px above the bottom, then mid-window
                pg.mouse.move(1, 1)
                pg.wait_for_timeout(260)
                s = fr.evaluate(SYM, k)
                if s["y"] > args.height - 900:
                    continue
                pg.evaluate("(y) => window.scrollTo(0, y)", max(0, s["y"] - (900 - where)))
                pg.wait_for_timeout(50)
                scroll = pg.evaluate("() => window.scrollY")
                pg.mouse.move(s["x"], s["y"] - scroll)
                pg.wait_for_timeout(300)                  # placement corrects itself a frame later
                c = fr.evaluate(CARD)
                checked += 1
                if c is None:
                    continue
                top, bottom = c["top"] - scroll, c["bottom"] - scroll
                # closest fully visible position: top 14 px above the symbol, inside 8..892
                h = bottom - top
                ideal = 8 if h > 884 else min(max(s["top"] - scroll - 14, 8), 892 - h)
                worst = max(worst, abs(top - ideal))
                if abs(top - ideal) > 3:
                    print("  off by %.0f: %s symbol top %.0f, card %.0f..%.0f (h %.0f), ideal top %.0f" % (top - ideal, s["sym"], s["top"] - scroll, top, bottom, h, ideal))
                if top < -0.5 or bottom > 900.5:
                    bad += 1
                    print("%-10s symbol at %3d px: card %5.0f..%5.0f of 900" % (s["sym"], s["y"] - scroll, top, bottom))
        b.close()
    print("%d hovers in a %d px frame, %d cards not fully on screen, farthest from the closest "
          "visible position: %.0f px" % (checked, args.height, bad, worst))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
