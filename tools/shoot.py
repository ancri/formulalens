"""Drive a built page in headless Chrome and save screenshots (a development aid).

    python tools/shoot.py page.html OUTDIR [--width 1440 --height 900]
        [--hover ID[@N]] [--click ID[@N]] [--card-click ID] [--scroll ID[@N]]

Steps run in the order given. ID is a symbol id (the data-fl attribute); @N picks the N-th
occurrence in the document (default 0). Each step writes OUTDIR/NN_step.png. The page's
console errors are printed at the end.
"""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("outdir")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    ap.add_argument("--full", action="store_true", help="first shot is the full page")
    ap.add_argument("--scale", type=float, default=2)
    steps = []
    for name in ("hover", "click", "card-click", "scroll", "hover-card"):
        ap.add_argument("--" + name, action="append", default=[],
                        type=lambda v, n=name: steps.append((n, v)) or v)
    args = ap.parse_args()
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chrome)
        page = browser.new_page(viewport={"width": args.width, "height": args.height}, device_scale_factor=args.scale)
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(Path(args.page).resolve().as_uri())
        page.wait_for_timeout(400)
        k = 0
        shot = out / ("%02d_load.png" % k)
        page.screenshot(path=str(shot), full_page=args.full)
        print(shot)
        for name, val in steps:
            k += 1
            sym, _, nth = val.partition("@")
            if nth.startswith("sec="):
                # first occurrence after the heading whose text starts with this prefix
                page.evaluate("""([sym, pre]) => {
                    const h = [...document.querySelectorAll('.fl-doc h1, .fl-doc h2, .fl-doc h3')]
                        .find(e => e.textContent.trim().startsWith(pre));
                    const el = [...document.querySelectorAll('.fl-doc [data-fl="' + sym + '"]')]
                        .find(e => h.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING);
                    document.querySelectorAll('[data-shoot]').forEach(e => e.removeAttribute('data-shoot'));
                    el.setAttribute('data-shoot', '1');
                }""", [sym, nth[4:]])
                sel, nth = '[data-shoot="1"]', 0
            else:
                sel, nth = '.fl-doc [data-fl="%s"]' % sym, int(nth or 0)
            if name in ("hover", "click", "scroll"):
                loc = page.locator(sel).nth(nth)
                loc.scroll_into_view_if_needed()
                page.mouse.wheel(0, 0)
                if name == "hover":
                    loc.hover()
                elif name == "click":
                    loc.click()
                else:
                    loc.evaluate("e => e.scrollIntoView({block: 'center'})")
            elif name == "card-click":
                page.locator('.fl-aside .fl-card [data-fl="%s"]' % sym).nth(nth).click()
            elif name == "hover-card":
                page.locator('.fl-card [data-fl="%s"]' % sym).nth(nth).hover()
            page.wait_for_timeout(250)
            shot = out / ("%02d_%s_%s.png" % (k, name, sym.replace("/", "_")))
            page.screenshot(path=str(shot))
            print(shot)
        browser.close()
    if errors:
        print("console errors:", *errors, sep="\n  ", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
