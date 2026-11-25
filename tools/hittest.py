"""For every symbol occurrence in a built page, check that a pointer at its centre lands on it.

    python tools/hittest.py page.html [--chrome PATH]

Prints the occurrences whose centre point is covered by something else (a development aid).
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

JS = """() => {
  const out = {total: 0, missed: []};
  for (const el of document.querySelectorAll('.fl-doc [data-fl]')) {
    el.scrollIntoView({block: 'center'});
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) { out.missed.push([el.dataset.fl, 'zero size']); continue; }
    out.total++;
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    const got = hit && hit.closest('[data-fl]');
    if (!got || (got !== el && !el.contains(got)))
      out.missed.push([el.dataset.fl, (hit ? hit.className : 'none') + ' / ' + (got ? got.dataset.fl : '-')]);
  }
  return out;
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    args = ap.parse_args()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=args.chrome)
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.goto(Path(args.page).resolve().as_uri())
        pg.wait_for_timeout(300)
        res = pg.evaluate(JS)
        b.close()
    print("%d occurrences, %d whose centre is covered" % (res["total"], len(res["missed"])))
    seen = {}
    for sym, why in res["missed"]:
        seen.setdefault((sym, why), 0)
        seen[(sym, why)] += 1
    for (sym, why), n in sorted(seen.items()):
        print("  %-12s %3d x  hit: %s" % (sym, n, why))
    return 1 if res["missed"] else 0


if __name__ == "__main__":
    sys.exit(main())
