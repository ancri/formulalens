"""Select part of a built page, fire a copy, and print what the clipboard would get.

    python tools/copytest.py page.html "START TEXT" "END TEXT" [--html]

The selection runs from the first text node containing START TEXT to the end of the first
later text node containing END TEXT. Prints text/plain as the page's copy handler produced
it, or the browser's own plain text when the page leaves the copy alone. A development aid.
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

JS = """([a, b]) => {
  const walker = document.createTreeWalker(document.querySelector('.fl-doc'), NodeFilter.SHOW_TEXT);
  let start = null, end = null, n;
  while ((n = walker.nextNode())) {
    if (!start && n.textContent.includes(a)) start = n;
    else if (start && n.textContent.includes(b)) { end = n; break; }
  }
  if (!start || !end) return {error: 'text not found'};
  const r = document.createRange();
  r.setStart(start, start.textContent.indexOf(a));
  r.setEnd(end, end.textContent.indexOf(b) + b.length);
  const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r);
  const dt = new DataTransfer();
  const ev = new ClipboardEvent('copy', {clipboardData: dt, bubbles: true, cancelable: true});
  const handled = !document.dispatchEvent(ev);
  return {handled, plain: handled ? dt.getData('text/plain') : sel.toString(), html: dt.getData('text/html')};
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("start")
    ap.add_argument("end")
    ap.add_argument("--html", action="store_true")
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    args = ap.parse_args()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=args.chrome)
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.goto(Path(args.page).resolve().as_uri())
        pg.wait_for_timeout(300)
        res = pg.evaluate(JS, [args.start, args.end])
        b.close()
    if "error" in res:
        print(res["error"])
        return 1
    print("[copy handled by the page: %s]" % res["handled"])
    print(res["html"] if args.html else res["plain"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
