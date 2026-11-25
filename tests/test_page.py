"""Drive the built example page in headless Chrome. Skipped without playwright or Chrome."""

import shutil
from pathlib import Path

import pytest

from formulalens.build import build_file

sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
CHROME = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
pytestmark = pytest.mark.skipif(CHROME is None, reason="no Chrome or Chromium")
EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "avellaneda_lee.md"


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    out = tmp_path_factory.mktemp("page") / "avellaneda_lee.html"
    res, _ = build_file(EXAMPLE, out)
    assert not res.errors
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME)
        pg = browser.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.goto(out.as_uri())
        pg.wait_for_timeout(300)
        pg.errors = errors
        yield pg
        browser.close()


def test_math_renders_without_errors(page):
    assert page.errors == []
    assert page.locator(".fl-math:not([data-done])").count() == 0
    assert page.locator(".fl-error, .katex-error").count() == 0
    assert page.locator('.fl-doc [data-fl="s"]').count() > 0


def test_hover_click_fold_escape(page):
    sym = page.locator('.fl-doc [data-fl="s"]').first
    sym.hover()
    page.wait_for_timeout(100)
    assert page.locator('#fl-preview .fl-card[data-card="s"]').is_visible()
    sym.click()
    assert page.locator('#fl-aside .fl-card[data-card="s"]').count() == 1
    assert page.locator("#fl-preview").is_hidden()
    # the centred mean is an input of s: clicking it in the card folds or unfolds its node
    node = page.locator('#fl-aside .fl-card[data-card="s"] .fl-root > .fl-body > .fl-kids > .fl-node[data-node="bar_m"]')
    before = "fl-open" in node.get_attribute("class")
    page.locator('#fl-aside .fl-card[data-card="s"] .fl-root > .fl-body > .fl-def [data-fl="bar_m"]').first.click()
    assert ("fl-open" in node.get_attribute("class")) != before
    sym.click()                                   # second click closes the card
    assert page.locator('#fl-aside .fl-card[data-card="s"]').count() == 0
    sym.click()
    page.keyboard.press("Escape")
    assert page.locator("#fl-aside .fl-card").count() == 0


def test_symbol_that_is_not_an_input_opens_in_place(page):
    # W has no formula; its meaning mentions X, which is not an input of W
    page.evaluate("formulalens.pin('W')")
    card = page.locator('#fl-aside .fl-card[data-card="W"]')
    card.locator('.fl-root > .fl-row [data-fl="X"]').click()
    extra = card.locator('.fl-extras > .fl-node[data-node="X"]')
    assert extra.count() == 1 and extra.is_visible()
    card.locator('.fl-root > .fl-row [data-fl="X"]').click()
    assert card.locator('.fl-extras').count() == 0
    page.keyboard.press("Escape")


def test_every_symbol_can_be_hit_at_its_centre(page):
    # KaTeX's layout boxes overlap glyphs; the page CSS must let the pointer through to them
    missed = page.evaluate("""() => {
      const out = [];
      for (const el of document.querySelectorAll('.fl-doc [data-fl]')) {
        el.scrollIntoView({block: 'center'});
        const r = el.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        const got = hit && hit.closest('[data-fl]');
        if (!got || (got !== el && !el.contains(got))) out.push(el.dataset.fl);
      }
      return out;
    }""")
    assert missed == []


CARD_BOX = """() => { const r = document.getElementById('fl-preview').getBoundingClientRect();
                      return {top: r.top, bottom: r.bottom, vh: innerHeight}; }"""


def test_card_that_grows_after_placement_stays_on_screen(page):
    loc = page.locator('.fl-doc [data-fl="s"]').nth(1)
    loc.evaluate("e => e.scrollIntoView({block: 'end'})")
    loc.hover()
    page.wait_for_timeout(100)
    page.evaluate("""() => { const d = document.createElement('div'); d.style.height = '300px';
                             document.querySelector('#fl-preview .fl-card').appendChild(d); }""")
    page.wait_for_timeout(150)
    c = page.evaluate(CARD_BOX)
    assert c["top"] >= 0 and c["bottom"] <= c["vh"]
    page.mouse.move(1, 1)
    page.wait_for_timeout(300)


def test_card_stays_on_screen_inside_a_frame_taller_than_the_window(page, tmp_path):
    # some viewers embed a page in a frame as tall as the page: its own window is then the
    # whole page, and only what the browser reports as visible tells the card where to go
    wrapper = tmp_path / "frame.html"
    wrapper.write_text('<!DOCTYPE html><html><body style="margin:0"><iframe src="%s" style="border:0;'
                       'display:block;width:100%%;height:12000px"></iframe></body></html>' % page.url)
    pg = page.context.browser.new_page(viewport={"width": 1440, "height": 900})
    pg.goto(wrapper.as_uri())
    pg.wait_for_timeout(400)
    fr = pg.frames[1]
    n = fr.evaluate("() => document.querySelectorAll('.fl-doc [data-fl]').length")
    for k in range(0, n, max(1, n // 6)):
        s = fr.evaluate("""(k) => { const el = document.querySelectorAll('.fl-doc [data-fl]')[k];
                                    const r = el.getBoundingClientRect();
                                    return {x: r.left + r.width / 2, y: r.top + r.height / 2}; }""", k)
        pg.mouse.move(1, 1)
        pg.wait_for_timeout(260)
        pg.evaluate("(y) => window.scrollTo(0, y)", s["y"] - 840)       # symbol 60 px above the bottom
        scroll = pg.evaluate("() => window.scrollY")
        pg.mouse.move(s["x"], s["y"] - scroll)
        pg.wait_for_timeout(300)
        c = fr.evaluate(CARD_BOX)
        assert c["top"] - scroll >= 0 and c["bottom"] - scroll <= 900, (k, c, scroll)
    pg.close()


SELECT_AND_COPY = """([root, a, b]) => {
  const walker = document.createTreeWalker(document.querySelector(root), NodeFilter.SHOW_TEXT);
  let start = null, end = null, n;
  while ((n = walker.nextNode())) {
    if (!start && n.textContent.includes(a)) start = n;
    if (start && n.textContent.includes(b) && (n !== start || n.textContent.indexOf(b) > n.textContent.indexOf(a))) { end = n; break; }
  }
  const r = document.createRange();
  r.setStart(start, start.textContent.indexOf(a));
  r.setEnd(end, end.textContent.indexOf(b) + b.length);
  const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r);
  const dt = new DataTransfer();
  const handled = !document.dispatchEvent(new ClipboardEvent('copy', {clipboardData: dt, bubbles: true, cancelable: true}));
  sel.removeAllRanges();
  return {handled, plain: dt.getData('text/plain'), html: dt.getData('text/html')};
}"""


def copied(page, a, b, root=".fl-doc"):
    return page.evaluate(SELECT_AND_COPY, [root, a, b])


def test_copy_gives_formulas_as_latex_source(page):
    c = copied(page, "The universe is", "Standardising")
    assert c["handled"]
    text = c["plain"]
    assert text.startswith("The universe is the $N$ U.S. stocks with a market capitalisation above USD 1 billion")
    assert "For stock $i$, $S_{i,k}$ is the dividend-adjusted close $k$ trading days before" in text
    assert "$$\nR_{i,k} = \\frac{S_{i,k-1} - S_{i,k}}{S_{i,k}}, \\qquad k = 1, \\dots, M.\n$$" in text
    for flavour in (c["plain"], c["html"]):
        assert "htmlData" not in flavour and "​" not in flavour and "katex" not in flavour


def test_copy_of_part_of_a_formula_takes_the_whole_formula(page):
    # select a few rendered glyphs inside the display formula that defines F
    c = page.evaluate("""() => {
      const m = [...document.querySelectorAll('.fl-doc .fl-math')].find(e => e.dataset.tex.startsWith('F_{j,k} ='));
      const w = document.createTreeWalker(m.querySelector('.katex-html'), NodeFilter.SHOW_TEXT);
      const nodes = []; let n; while ((n = w.nextNode())) nodes.push(n);
      const r = document.createRange(); r.setStart(nodes[3], 0); r.setEnd(nodes[6], 1);
      const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r);
      const dt = new DataTransfer();
      document.dispatchEvent(new ClipboardEvent('copy', {clipboardData: dt, bubbles: true, cancelable: true}));
      sel.removeAllRanges();
      return dt.getData('text/plain');
    }""")
    assert c == "$$\nF_{j,k} = \\sum_{i=1}^{N} Q^{(j)}_i R_{i,k}, \\qquad j = 1, \\dots, J.\n$$"


def test_copy_keeps_links_and_table_cells(page):
    text = copied(page, "Source.", "2008.")["plain"]
    assert ("working paper [SSRN 1153505](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1153505), "
            "2008.") in text
    table = copied(page, "position", "short", root=".fl-doc table")["plain"]
    assert "position\ttrade\topen when\tclose when" in table
    assert ("long\tbuy one dollar of stock $i$, sell $\\beta_{i,j}$ dollars of each factor $j$\t"
            "$s_i < -\\bar s_{bo}$\t$s_i > -\\bar s_{sc}$") in table


def test_copy_from_a_card_uses_the_source_of_its_definitions(page):
    page.evaluate("formulalens.pin('sigma_eq')")
    c = copied(page, "equilibrium standard deviation of", "equal to", root="#fl-aside")
    assert "$\\sigma_{eq,i} = \\sqrt{\\frac{\\Var(\\zeta_i)}{1 - b_i^2}}$" in c["plain"]
    assert "htmlData" not in c["plain"] and "▾" not in c["plain"] and "×" not in c["plain"]
    page.keyboard.press("Escape")


def test_copy_from_a_card_leaves_out_folded_definitions(page):
    page.evaluate("formulalens.pin('s')")
    card = page.locator('#fl-aside .fl-card[data-card="s"]')
    x = card.locator('.fl-root > .fl-body > .fl-kids > .fl-node[data-node="X"]')
    if "fl-open" in x.get_attribute("class"):
        x.locator(":scope > .fl-row").click()                       # fold X
    text = copied(page, "s-score on the trade date", "centred across stocks", root="#fl-aside")["plain"]
    assert "residual process" in text                               # X's row is on screen
    assert "\\sum_{n'=1}^{n}" not in text                           # its folded definition is not
    page.keyboard.press("Escape")


def test_untex_removes_only_the_links(page):
    out = page.evaluate(r"""() => formulalens.untex(
        '\\displaystyle \\htmlData{fl=x}{x_{\\htmlData{fl=i}{i},t}} = \\frac{\\htmlData{fl=a}{a}}{\\{b\\}}')""")
    assert out == "x_{i,t} = \\frac{a}{\\{b\\}}"


def test_index_tooltips_in_cards_have_no_raw_htmldata(page):
    page.evaluate("formulalens.pin('R')")
    titles = page.locator('#fl-aside .fl-card[data-card="R"] [data-fl="i"], '
                          '#fl-aside .fl-card[data-card="R"] [data-fl="k"]').evaluate_all(
        "els => els.map(e => e.title)")
    assert titles and all(t and "htmlData" not in t for t in titles), titles
    page.keyboard.press("Escape")


SCROLLS = """() => [Math.round(scrollY), Math.round(document.getElementById('fl-aside').scrollTop),
                    Math.round(document.getElementById('fl-preview').scrollTop)]"""
SPARE = "(sel) => { const b = document.querySelector(sel); return b.scrollHeight - b.clientHeight; }"


def _settled(page):
    # the browser animates a wheel scroll; wait until it has stopped
    page.wait_for_timeout(120)
    last = page.evaluate(SCROLLS)
    for _ in range(30):
        page.wait_for_timeout(80)
        now = page.evaluate(SCROLLS)
        if now == last:
            break
        last = now
    return last


def _wheel_over(page, selector, dy=400, move=True):
    """[page, margin, hover card] scroll positions before and after one wheel turn over selector"""
    if move:
        box = page.locator(selector).first.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + min(box["height"] / 2, 300))
    before = _settled(page)
    page.mouse.wheel(0, dy)
    return before, _settled(page)


def test_wheel_over_the_empty_margin_scrolls_the_page(page):
    page.keyboard.press("Escape")
    page.evaluate("() => scrollTo(0, 0)")
    before, after = _wheel_over(page, "#fl-aside")
    assert after[0] - before[0] >= 300


def test_wheel_over_kept_cards_taller_than_the_margin_scrolls_them_and_not_the_page(page):
    page.evaluate("() => scrollTo(0, 600)")
    page.evaluate("formulalens.pin('s'); formulalens.pin('epsilon'); formulalens.pin('F')")
    try:
        spare = page.evaluate(SPARE, "#fl-aside")
        assert spare > 400                                               # more than fits
        page.evaluate("() => { document.getElementById('fl-aside').scrollTop = 0; }")
        before, after = _wheel_over(page, '#fl-aside .fl-card[data-card="s"]')
        assert after[0] == before[0] and after[1] - before[1] >= 300
        # at either end the wheel stops there; a new turn after a pause is not handed to the page
        for top, dy in ((0, -400), (spare, 400)):
            page.evaluate("(y) => { document.getElementById('fl-aside').scrollTop = y; }", top)
            page.wait_for_timeout(700)
            before, after = _wheel_over(page, '#fl-aside .fl-card[data-card="s"]', dy=dy, move=False)
            assert after == before, (top, dy, before, after)
    finally:
        page.keyboard.press("Escape")


def test_wheel_over_a_kept_card_that_fits_moves_nothing_and_below_it_the_page(page):
    page.evaluate("() => scrollTo(0, 600)")
    page.evaluate("formulalens.pin('W')")
    try:
        assert page.evaluate(SPARE, "#fl-aside") < 1
        for dy in (400, -400):
            before, after = _wheel_over(page, '#fl-aside .fl-card[data-card="W"]', dy=dy)
            assert after == before, (dy, before, after)
        card = page.locator('#fl-aside .fl-card[data-card="W"]').bounding_box()
        page.mouse.move(card["x"] + card["width"] / 2, card["y"] + card["height"] + 150)
        page.wait_for_timeout(700)
        before, after = _wheel_over(page, "#fl-aside", move=False)
        assert after[0] - before[0] >= 300
    finally:
        page.keyboard.press("Escape")


def test_wheel_over_a_hover_card_that_fits_moves_nothing(page):
    page.evaluate("() => scrollTo(0, 0)")
    page.locator('.fl-doc [data-fl="s"]').first.hover()
    page.wait_for_timeout(100)
    try:
        assert page.evaluate(SPARE, "#fl-preview") < 1
        before, after = _wheel_over(page, "#fl-preview", dy=200)
        assert after == before
        assert page.locator('#fl-preview .fl-card[data-card="s"]').is_visible()
    finally:
        page.mouse.move(1, 1)
        page.wait_for_timeout(300)


def test_wheel_over_a_hover_card_taller_than_the_window_scrolls_it_and_not_the_page(page):
    page.set_viewport_size({"width": 1440, "height": 380})
    try:
        sym = page.locator('.fl-doc [data-fl="s"]').nth(1)
        sym.evaluate("e => e.scrollIntoView({block: 'center'})")
        sym.hover()
        page.wait_for_timeout(100)
        spare = page.evaluate(SPARE, "#fl-preview")
        assert spare > 100                                               # the card does not fit
        before, after = _wheel_over(page, "#fl-preview", dy=200)
        assert after[0] == before[0] and after[2] - before[2] >= 150
        assert page.locator('#fl-preview .fl-card[data-card="s"]').is_visible()
        page.evaluate("(y) => { document.getElementById('fl-preview').scrollTop = y; }", spare)
        page.wait_for_timeout(700)
        before, after = _wheel_over(page, "#fl-preview", dy=200, move=False)
        assert after == before
    finally:
        page.mouse.move(1, 1)
        page.wait_for_timeout(300)
        page.set_viewport_size({"width": 1440, "height": 900})


FIG_DOC = r"""## 1. Cooling

The tea cools as $T_t = T_a + (T_0 - T_a) \exp(-k t)$.

![Readings of $T$ and the fitted curve](cooling.svg){width=90%}

A linked image, [![a cup](cooling.svg){width=60}](https://example.com), is not a figure.

```notation
index t: minute
T[t]: temperature of the tea
    data: made-up readings
T_a: temperature of the room
    data: made up
T_0: temperature at pouring
k: cooling rate
```
"""
# twice as wide as the column it is shown in: labels at either end, to tell what the lens shows
FIG_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="800" viewBox="0 0 1600 800">'
           '<rect width="1600" height="800" fill="#fff"/><rect width="800" height="400" fill="#4C72B0"/>'
           '<text x="1300" y="700" font-size="48">label</text></svg>')
LENS = """() => {
  const q = s => document.querySelector(s), box = el => { const r = el.getBoundingClientRect();
    return {left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height}; };
  const lens = q('.fl-lens'), pic = q('.fl-lens img');
  const m = /translate\\(([-\\d.e]+)px, ?([-\\d.e]+)px\\)/.exec(pic.style.transform);
  return {shown: !lens.hidden, lens: box(lens), frame: box(q('.fl-frame')), fig: box(q('.fl-doc img.fl-fig')),
          aside: box(q('#fl-aside')), picW: parseFloat(pic.style.width), tx: m && +m[1], ty: m && +m[2],
          zoom: parseFloat(q('.fl-lens-tag').textContent), vh: innerHeight};
}"""


@pytest.fixture()
def figpage(page, tmp_path):
    (tmp_path / "cooling.svg").write_text(FIG_SVG)
    (tmp_path / "fig.md").write_text(FIG_DOC)
    res, out = build_file(tmp_path / "fig.md")
    assert not res.errors and not [d for d in res.diags if d.level == "warning"], res.diags
    pg = page.context.browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(out.as_uri())
    pg.wait_for_timeout(300)
    yield pg
    assert errors == []
    pg.close()


def test_hovering_a_figure_magnifies_the_part_under_the_pointer_in_the_margin(figpage):
    pg = figpage
    assert pg.locator(".fl-doc img.fl-fig").count() == 1            # the linked image is left alone
    assert "Hover a figure" in pg.locator(".fl-hint").inner_text()
    fig = pg.locator(".fl-doc img.fl-fig").bounding_box()
    pg.mouse.move(fig["x"] + fig["width"] * 0.8, fig["y"] + fig["height"] * 0.8)
    pg.wait_for_timeout(100)
    s = pg.evaluate(LENS)
    assert s["shown"] and abs(s["lens"]["left"] - s["aside"]["left"]) < 1
    assert 0 <= s["lens"]["top"] and s["lens"]["bottom"] <= s["vh"]
    f, fr = s["fig"], s["frame"]
    z = s["picW"] / f["width"]
    assert 1.9 < z < 2.6 and abs(z - s["zoom"]) < 0.06             # the svg is 1600 px wide
    assert f["left"] <= fr["left"] and fr["right"] <= f["right"] + 0.5 and fr["bottom"] <= f["bottom"] + 0.5
    # the lens shows what the frame covers, magnified
    assert abs(s["tx"] + (fr["left"] - f["left"]) * z) < 1 and abs(s["ty"] + (fr["top"] - f["top"]) * z) < 1
    assert abs(fr["width"] * z - s["lens"]["width"]) < 1
    pg.keyboard.press("+")
    assert abs(pg.evaluate(LENS)["picW"] / f["width"] - z * 1.25) < 0.01
    pg.mouse.move(2, 2)
    pg.wait_for_timeout(100)
    assert not pg.evaluate(LENS)["shown"]


def test_clicking_a_figure_shows_it_whole_until_esc_which_keeps_the_cards(figpage):
    pg = figpage
    pg.evaluate("formulalens.pin('k')")
    pg.locator(".fl-doc img.fl-fig").click()
    full = pg.evaluate("""() => { const f = document.querySelector('.fl-full'); if (!f) return null;
      const r = f.querySelector('img').getBoundingClientRect();
      return {w: r.width, top: r.top, bottom: r.bottom, cap: f.querySelector('.fl-full-cap').textContent}; }""")
    assert full and full["w"] > 1000 and 0 <= full["top"] and full["bottom"] <= 900
    assert full["cap"].startswith("Readings of") and "fitted curve" in full["cap"]
    pg.keyboard.press("Escape")
    assert pg.locator(".fl-full").count() == 0
    assert pg.locator('#fl-aside .fl-card[data-card="k"]').count() == 1
    pg.locator(".fl-doc img.fl-fig").click()
    pg.mouse.click(5, 5)                                            # a click anywhere closes it too
    assert pg.locator(".fl-full").count() == 0


def test_extra_leaf_caret_loose_list_copy_and_fullscreen_caption_link(page, tmp_path):
    doc = r"""## 1. Demo

- First loose item about $a$ and $b$.

  Second paragraph of first item.

- Second loose item about $b$.

![Figure with [link](https://example.com) and $a$](fig.svg){width=90%}

```notation
a: mentions $b$
b: plain leaf parameter
```
"""
    (tmp_path / "fig.svg").write_text(FIG_SVG)
    (tmp_path / "demo.md").write_text(doc)
    res, out = build_file(tmp_path / "demo.md")
    assert not res.errors and not [d for d in res.diags if d.level == "warning"], res.diags
    pg = page.context.browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(out.as_uri())
    pg.wait_for_timeout(200)
    try:
        # Opening a leaf symbol as an extra keeps its caret '·', and closing removes empty .fl-body
        pg.evaluate("formulalens.pin('a')")
        card = pg.locator('#fl-aside .fl-card[data-card="a"]')
        card.locator('.fl-root > .fl-row [data-fl="b"]').click()
        extra = card.locator('.fl-extras > .fl-node[data-node="b"]')
        assert extra.count() == 1
        assert extra.locator(":scope > .fl-row > .fl-caret").inner_text() == "·"
        card.locator('.fl-root > .fl-row [data-fl="b"]').click()
        assert card.locator(".fl-root > .fl-body").count() == 0
        pg.keyboard.press("Escape")

        # Loose list copy keeps marker inline with the paragraph text, not on a line by itself
        c = copied(pg, "First loose item", "Second loose item")
        assert "- First loose item about $a$ and $b$." in c["plain"]
        assert "- Second loose item" in c["plain"]

        # Clicking a link inside a fullscreen caption does not swallow the link by closing fullscreen
        pg.locator(".fl-doc img.fl-fig").click()
        assert pg.locator(".fl-full").count() == 1
        prevented = pg.evaluate("""() => {
          const a = document.querySelector('.fl-full-cap a');
          a.addEventListener('click', e => e.preventDefault(), {once: true});
          a.click();
          return document.querySelectorAll('.fl-full').length;
        }""")
        assert prevented == 1
        pg.keyboard.press("Escape")
        assert pg.locator(".fl-full").count() == 0
        assert errors == []
    finally:
        pg.close()
