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


def _wheel_over(page, selector, dy=400):
    box = page.locator(selector).first.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + min(box["height"] / 2, 300))
    before = page.evaluate("() => [scrollY, document.getElementById('fl-aside').scrollTop]")
    page.mouse.wheel(0, dy)
    page.wait_for_timeout(150)
    after = page.evaluate("() => [scrollY, document.getElementById('fl-aside').scrollTop]")
    return before, after


def test_wheel_over_the_empty_margin_scrolls_the_page(page):
    page.keyboard.press("Escape")
    page.evaluate("() => scrollTo(0, 0)")
    before, after = _wheel_over(page, "#fl-aside")
    assert after[0] - before[0] >= 300


def test_wheel_over_a_kept_card_scrolls_the_page_not_the_margin(page):
    page.evaluate("() => scrollTo(0, 0)")
    page.evaluate("formulalens.pin('s'); formulalens.pin('epsilon'); formulalens.pin('F')")
    assert page.evaluate("() => { const a = document.getElementById('fl-aside'); "
                         "return a.scrollHeight > a.clientHeight; }")              # more than fits
    before, after = _wheel_over(page, '#fl-aside .fl-card[data-card="s"]')
    assert after[0] - before[0] >= 300 and after[1] == before[1]
    page.keyboard.press("Escape")


def test_wheel_over_a_hover_card_scrolls_the_page(page):
    page.evaluate("() => scrollTo(0, 0)")
    page.locator('.fl-doc [data-fl="s"]').first.hover()
    page.wait_for_timeout(100)
    before, after = _wheel_over(page, "#fl-preview", dy=200)
    assert after[0] - before[0] >= 150
    page.mouse.move(1, 1)
    page.wait_for_timeout(300)
