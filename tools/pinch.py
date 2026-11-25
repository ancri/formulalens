"""Hover symbols with the page pinch-zoomed (visual viewport scaled) and report where the card lands.

    python tools/pinch.py page.html [--scale 1.5] [--per 20]

Uses Chrome's Emulation.setPageScaleFactor, which is what a trackpad pinch does on a Mac.
Reports cards that are not fully inside the visible area. A development aid.
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROBE = """([k, block]) => {
  const el = document.querySelectorAll('.fl-doc [data-fl]')[k];
  if (block === 'bottom-of-view') {
    // leave the zoomed view where it is and scroll the page so the symbol sits near its bottom
    const vv = window.visualViewport, r = el.getBoundingClientRect();
    window.scrollBy(0, r.top - (vv.offsetTop + vv.height - 40));
  } else el.scrollIntoView({block});
  return el.dataset.fl;
}"""
# the symbol's centre and the card, both in visual-viewport coordinates
STATE = """(k) => {
  const vv = window.visualViewport;
  const el = document.querySelectorAll('.fl-doc [data-fl]')[k];
  const r = el.getBoundingClientRect();
  const p = document.getElementById('fl-preview');
  const c = p.hidden ? null : p.getBoundingClientRect();
  return {vx: vv.offsetLeft, vy: vv.offsetTop, vw: vv.width, vh: vv.height, scale: vv.scale,
          sx: r.left + r.width / 2, sy: r.top + r.height / 2,
          card: c && {top: c.top, bottom: c.bottom, left: c.left, right: c.right}};
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("--scale", type=float, default=1.5)
    ap.add_argument("--per", type=int, default=20)
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    args = ap.parse_args()
    bad = checked = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=args.chrome)
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.goto(Path(args.page).resolve().as_uri())
        pg.wait_for_timeout(300)
        cdp = pg.context.new_cdp_session(pg)
        cdp.send("Emulation.setPageScaleFactor", {"pageScaleFactor": args.scale})
        pg.wait_for_timeout(200)
        n = pg.locator(".fl-doc [data-fl]").count()
        for k in range(0, n, max(1, n // args.per)):
            for block in ("center", "end", "bottom-of-view"):
                pg.mouse.move(1, 1)
                pg.wait_for_timeout(260)
                sym = pg.evaluate(PROBE, [k, block])
                s = pg.evaluate(STATE, k)
                if not (s["vx"] <= s["sx"] <= s["vx"] + s["vw"] and s["vy"] <= s["sy"] <= s["vy"] + s["vh"]):
                    continue                     # the symbol itself is outside the visible area
                # mouse coordinates are in visual-viewport space, scaled
                pg.mouse.move((s["sx"] - s["vx"]) * s["scale"], (s["sy"] - s["vy"]) * s["scale"])
                pg.wait_for_timeout(150)
                s = pg.evaluate(STATE, k)
                c = s["card"]
                checked += 1
                if c is None:
                    continue
                inside = (c["top"] >= s["vy"] - 0.5 and c["bottom"] <= s["vy"] + s["vh"] + 0.5
                          and c["left"] >= s["vx"] - 0.5 and c["right"] <= s["vx"] + s["vw"] + 0.5)
                if not inside:
                    bad += 1
                    print("%-10s %-6s visible y %4.0f..%4.0f x %4.0f..%4.0f, card y %4.0f..%4.0f x %4.0f..%4.0f"
                          % (sym, block, s["vy"], s["vy"] + s["vh"], s["vx"], s["vx"] + s["vw"],
                             c["top"], c["bottom"], c["left"], c["right"]))
        b.close()
    print("scale %.2f: %d hovers, %d cards not fully visible" % (args.scale, checked, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
