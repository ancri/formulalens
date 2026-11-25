"""Record the README's demo: a reader using the minimal example (a development aid).

    python tools/demo.py examples/minimal.html docs/demo.gif [--webm docs/demo.webm]

The script scrolls to the fit and keeps the card of the fitted pouring temperature. It then
keeps the card of the tea's temperature and follows that card's "appears in §1" link to the
equation that defines it. Frames are screenshots taken as the page runs, so the page's own
animations keep their speed. A drawn cursor shows where the pointer is, since headless
Chrome draws none. ffmpeg turns the frames into a looping GIF. Needs Chrome and ffmpeg.
"""

import argparse
import hashlib
import math
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

CURSOR = r"""() => {
  const c = document.createElement('div');
  c.innerHTML = '<svg width="24" height="24" viewBox="0 0 24 24"><path d="M2 1.5 L2 19 L6.6 14.8 '
    + 'L9.8 21.6 L12.6 20.4 L9.5 13.8 L15.6 13.8 Z" fill="#1a1a1a" stroke="#fff" stroke-width="1.5" '
    + 'stroke-linejoin="round"/></svg>';
  Object.assign(c.style, {position: 'fixed', left: '-40px', top: '-40px', zIndex: 99999,
                          pointerEvents: 'none', transform: 'translate(-2px, -1px)'});
  document.body.appendChild(c);
  const st = document.createElement('style');
  st.textContent = '.demo-ring { position: fixed; width: 30px; height: 30px; margin: -15px 0 0 -15px; '
    + 'border-radius: 50%; border: 2.5px solid rgba(221, 132, 82, .95); pointer-events: none; '
    + 'z-index: 99998; animation: demo-ring .5s ease-out forwards; } '
    + '@keyframes demo-ring { from { transform: scale(.3); opacity: 1; } to { transform: scale(1.5); opacity: 0; } }';
  document.head.appendChild(st);
  const cap = document.createElement('div');
  Object.assign(cap.style, {position: 'fixed', left: '36px', bottom: '22px', zIndex: 99997,
    pointerEvents: 'none', font: '500 17px/1.35 system-ui, sans-serif', color: '#fff',
    background: 'rgba(28, 28, 30, .86)', borderRadius: '7px', padding: '8px 14px',
    opacity: 0, transition: 'opacity .25s'});
  document.body.appendChild(cap);
  window.demoCaption = (s) => { if (s) cap.textContent = s; cap.style.opacity = s ? 1 : 0; };
  window.demoCursor = (x, y) => { c.style.left = x + 'px'; c.style.top = y + 'px'; };
  window.demoRing = (x, y) => {
    const r = document.createElement('div'); r.className = 'demo-ring';
    r.style.left = x + 'px'; r.style.top = y + 'px';
    document.body.appendChild(r); setTimeout(() => r.remove(), 700);
  };
}"""

CENTRE = """(sel) => { const el = document.querySelector(sel);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return {x: r.left + r.width / 2, y: r.top + r.height / 2, top: r.top, bottom: r.bottom}; }"""


def ease(f):
    return 0.5 - 0.5 * math.cos(math.pi * f)


class Recorder:
    def __init__(self, page, outdir, fps, captions=True):
        self.page, self.dir, self.step, self.captions = page, outdir, 1.0 / fps, captions
        self.frames = []                     # (png path, time taken)
        self.pos = None
        self.next = 0.0

    def shot(self):
        wait = self.next - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.next = time.monotonic() + self.step
        p = self.dir / ("f%04d.png" % len(self.frames))
        self.page.screenshot(path=str(p))
        self.frames.append((p, time.monotonic()))

    def hold(self, seconds):
        end = time.monotonic() + seconds
        self.shot()
        while self.next < end:
            self.shot()

    def caption(self, text):
        if self.captions:
            self.page.evaluate("(s) => demoCaption(s)", text)

    def cursor(self, x, y):
        self.page.evaluate("([x, y]) => demoCursor(x, y)", [x, y])
        self.pos = (x, y)

    def glide(self, x1, y1, seconds):
        """Move the drawn cursor only; the real pointer stays put, so nothing on the way reacts."""
        x0, y0 = self.pos
        n = max(2, round(seconds / self.step))
        for k in range(1, n + 1):
            f = ease(k / n)
            self.cursor(x0 + (x1 - x0) * f, y0 + (y1 - y0) * f)
            self.shot()

    def point(self, sel, seconds):
        c = self.page.evaluate(CENTRE, sel)
        if c is None:
            raise SystemExit("not on the page: " + sel)
        self.glide(c["x"], c["y"], seconds)
        self.page.mouse.move(c["x"], c["y"])
        return c

    def click(self, caption=None):
        x, y = self.pos
        self.page.evaluate("([x, y]) => demoRing(x, y)", [x, y])
        self.page.mouse.click(x, y)
        if caption:
            self.caption(caption)
        self.shot()

    def scroll(self, y1, seconds):
        y0 = self.page.evaluate("() => scrollY")
        n = max(2, round(seconds / self.step))
        for k in range(1, n + 1):
            self.page.evaluate("(y) => scrollTo(0, y)", y0 + (y1 - y0) * ease(k / n))
            self.shot()


def run(page, rec, vh):
    hat_t0 = '.fl-doc .fl-display [data-fl="hat_T_0"]'
    t_head = '.fl-doc table th [data-fl="T"]'
    page.evaluate(CURSOR)
    page.mouse.move(4, 4)                                    # parked over nothing
    rec.cursor(560, vh * 0.62)
    rec.caption("Every symbol in every formula explains itself.")
    rec.hold(1.8)                                            # the top of the page
    head = page.evaluate(CENTRE, t_head)
    rec.scroll(page.evaluate("() => scrollY") + head["top"] - 70, 1.4)
    rec.hold(0.3)
    rec.point(hat_t0, 0.9)
    rec.caption("Hover a symbol: its definition, down to the data.")
    rec.hold(1.4)                                            # hovering shows the card
    rec.click("Click: the card stays while you read on.")
    rec.hold(2.6)                                            # kept: read the chain
    rec.point(t_head, 0.9)
    rec.hold(0.4)
    rec.click("Click another: the cards stack.")
    rec.hold(1.6)
    rec.point('#fl-aside .fl-card[data-card="T"] .fl-uses a', 1.0)
    rec.caption("Follow a link to where the symbol is defined.")
    rec.hold(0.7)
    rec.click()                                              # to where T is defined
    rec.hold(3.2)


def frames_list(frames, last, path):
    """An ffconcat list with each frame's duration; identical neighbours are merged."""
    merged = []
    for (p, t), nxt in zip(frames, frames[1:] + [(None, None)]):
        d = (nxt[1] - t) if nxt[1] is not None else last
        digest = hashlib.sha1(p.read_bytes()).hexdigest()
        if merged and merged[-1][2] == digest:
            merged[-1][1] += d
        else:
            merged.append([p, d, digest])
    lines = ["ffconcat version 1.0"]
    for p, d, _ in merged:
        lines += ["file '%s'" % p.name, "duration %.3f" % d]
    lines.append("file '%s'" % merged[-1][0].name)           # the concat demuxer needs the last one twice
    path.write_text("\n".join(lines) + "\n")
    return len(merged), sum(d for _, d, _ in merged)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("gif")
    ap.add_argument("--webm", help="also write a WebM video here")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--scale", type=float, default=1.0, help="device pixels per CSS pixel")
    ap.add_argument("--out-width", type=int, default=960, help="width of the GIF in pixels")
    ap.add_argument("--fps", type=float, default=12, help="frames per second while things move")
    ap.add_argument("--colors", type=int, default=128)
    ap.add_argument("--no-captions", action="store_true", help="leave out the captions")
    ap.add_argument("--keep", help="keep the frames in this directory")
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    args = ap.parse_args()
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is not on PATH")
    tmp = Path(args.keep) if args.keep else Path(tempfile.mkdtemp(prefix="fl-demo-"))
    tmp.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chrome)
        page = browser.new_page(viewport={"width": args.width, "height": args.height},
                                device_scale_factor=args.scale)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(Path(args.page).resolve().as_uri())
        page.wait_for_timeout(500)
        rec = Recorder(page, tmp, args.fps, captions=not args.no_captions)
        run(page, rec, args.height)
        browser.close()
    if errors:
        print("page errors:", *errors, sep="\n  ", file=sys.stderr)
        return 1
    n, total = frames_list(rec.frames, 1.0, tmp / "frames.txt")
    src = ["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(tmp / "frames.txt")]
    gif = ("scale=%d:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=%d:stats_mode=full[p];"
           "[b][p]paletteuse=dither=none:diff_mode=rectangle" % (args.out_width, args.colors))
    subprocess.run(src + ["-filter_complex", gif, "-fps_mode", "vfr", "-loop", "0", args.gif], check=True)
    print("%s: %d frames, %.1f s, %.0f kB" % (args.gif, n, total, Path(args.gif).stat().st_size / 1024))
    if args.webm:
        subprocess.run(src + ["-vf", "scale=%d:-2:flags=lanczos,format=yuv420p" % args.out_width,
                              "-fps_mode", "vfr", "-c:v", "libvpx-vp9", "-crf", "36", "-b:v", "0", args.webm],
                       check=True)
        print("%s: %.0f kB" % (args.webm, Path(args.webm).stat().st_size / 1024))
    if not args.keep:
        shutil.rmtree(tmp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
