"""Check that the hover card lands fully inside the window, wherever the symbol sits.

    python tools/placement.py page.html [--sizes 1440x900,1180x800] [--per 40]

For each window size, scrolls a sample of symbols to the top, middle and bottom of the
window, hovers each, and reports the cards that stick out (right after the hover and again
600 ms later, which catches cards that grow after they were placed). A development aid.
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROBE = """([sel, k, block]) => {
  const el = document.querySelectorAll(sel)[k];
  el.scrollIntoView({block});
  const r = el.getBoundingClientRect();
  return {x: r.left + r.width / 2, y: r.top + r.height / 2, top: r.top, sym: el.dataset.fl};
}"""
RECT = """() => {
  const p = document.getElementById('fl-preview');
  if (p.hidden) return null;
  const r = p.getBoundingClientRect();
  return {top: r.top, bottom: r.bottom, height: r.height, vh: window.innerHeight};
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("--sizes", default="1440x900,1180x800")
    ap.add_argument("--per", type=int, default=40, help="symbols sampled per window size")
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    args = ap.parse_args()
    bad = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=args.chrome)
        for size in args.sizes.split(","):
            w, h = map(int, size.split("x"))
            pg = b.new_page(viewport={"width": w, "height": h})
            pg.goto(Path(args.page).resolve().as_uri())
            pg.wait_for_timeout(300)
            sel = ".fl-doc [data-fl]"
            n = pg.locator(sel).count()
            step = max(1, n // args.per)
            checked = 0
            for k in range(0, n, step):
                for block in ("start", "center", "end"):
                    pg.mouse.move(1, 1)
                    pg.wait_for_timeout(260)                 # let the previous card close
                    pt = pg.evaluate(PROBE, [sel, k, block])
                    pg.mouse.move(pt["x"], pt["y"])
                    first = pg.evaluate(RECT)
                    pg.wait_for_timeout(600)
                    later = pg.evaluate(RECT)
                    checked += 1
                    for when, r in (("at once", first), ("600 ms on", later)):
                        if r and (r["top"] < -0.5 or r["bottom"] > r["vh"] + 0.5):
                            bad += 1
                            print("%s %-10s %-6s symbol top %4.0f: card %4.0f..%4.0f of %d (%s)"
                                  % (size, pt["sym"], block, pt["top"], r["top"], r["bottom"], r["vh"], when))
            print("%s: %d hovers checked" % (size, checked))
            pg.close()
        b.close()
    print("%d cards outside the window" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
