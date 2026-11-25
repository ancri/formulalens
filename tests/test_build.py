import json
import re
from pathlib import Path

from formulalens.build import Builder
from formulalens.cli import katex_errors
from formulalens.notation import looks_like_prose, make_id, parse_macros, parse_notation


def build(text):
    return Builder(text).build()


def payload(res):
    m = re.search(r'<script type="application/json" id="fl-data">(.*?)</script>', res.html, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


DOC = r"""---
title: Test
---

## 1. Setup

The score is $c_{i,t} = -g_{i,t}$ with $g_{i,t} = T_{i,t} - \bar T_{i,t-1}$.

## 2. Use

$$
y_{i,t+1} = \beta\, c_{i,t} + \epsilon
$$

```notation
index i: cup
index t: minute
T[i,t]: temperature
    data: readings
\bar T[i,t]: recent average temperature
    = \frac{1}{20} \sum_{k=1}^{20} T_{i,t-k}
g[i,t]: gap to the recent average
    = T_{i,t} - \bar T_{i,t-1}
c[i,t]: cooling score
    = -g_{i,t}
    note: uses $g$ of the same minute
y[i,t]: sips taken
\beta: slope
\epsilon: residual
```
"""


def test_build_links_symbols_and_dependencies():
    res = build(DOC)
    assert not res.errors, res.diags
    syms = payload(res)["symbols"]
    assert syms["c"]["deps"] == ["g"]
    assert syms["g"]["deps"] == ["T", "bar_T"]
    assert syms["bar_T"]["deps"] == ["T"]
    assert syms["T"]["deps"] == [] and "readings" in syms["T"]["data"]
    # indices are declared too, so they are linked inside the subscript
    assert syms["c"]["def"] == r"c_{i,t} = -\htmlData{fl=g}{g_{\htmlData{fl=i}{i},\htmlData{fl=t}{t}}}"
    assert syms["c"]["where"]["label"] == "§1" and syms["c"]["where"]["kind"] == "defined"
    assert [u[0] for u in syms["c"]["uses"]] == ["§1", "§2"]
    assert "\\htmlData{fl=beta}{\\beta}" in res.html


def test_notes_do_not_create_dependencies():
    syms = payload(build(DOC))["symbols"]
    assert syms["c"]["deps"] == ["g"]          # the note mentions g again: still one input


def test_lint_messages():
    text = DOC.replace("$g_{i,t} = T_{i,t} - \\bar T_{i,t-1}$",
                       "$g_{i,t} = T_{i,t} - \\bar T_{i,t-1} + h$ and max(x) at 3%")
    msgs = [str(d) for d in build(text.replace("index t: minute", "index t: minute\nindex t: again")).diags]
    assert any("'h' appears in math" in m for m in msgs)
    assert any("declared twice" in m for m in msgs)


def test_comment_and_function_word_warnings():
    text = DOC.replace("$c_{i,t} = -g_{i,t}$", "$c_{i,t} = -\\max(g_{i,t}) + 3%$ and $log(g)$")
    msgs = [d.msg for d in build(text).diags]
    assert any("TeX comment" in m for m in msgs)
    assert any("'log' in math" in m for m in msgs)


def test_unused_and_chain_end():
    text = DOC.replace("\\epsilon: residual", "\\epsilon: residual\nq: never used")
    msgs = [d.msg for d in build(text).diags]
    assert any("'q' is declared but never used" in m for m in msgs)
    assert any("chains end without data" in m and "\\beta" in m for m in msgs)


def test_formula_with_its_own_lhs_is_not_doubled():
    text = DOC.replace("    = -g_{i,t}\n", "    = c_{i,t} = -g_{i,t}\n")
    syms = payload(build(text))["symbols"]
    assert re.sub(r"\\htmlData\{fl=[^}]*\}", "", syms["c"]["def"]).count("=") == 1


def test_prose_formula_and_heading_label():
    text = DOC.replace("y[i,t]: sips taken", "y[i,t]: sips taken\n    = the average of $g$ over the last five minutes")
    syms = payload(build(text))["symbols"]
    assert syms["y"]["def"] is None and "fl-math" in syms["y"]["defHtml"]
    assert syms["y"]["deps"] == ["g"]


def test_notation_parser_fields_and_errors():
    syms, diags = parse_notation(
        "# Group\n"
        "index i: cup\n"
        "T_{max}: hottest reading\n"
        "u[i,t]: bounded score\n"
        "    = \\log(1 + z^2)\n"
        "    note: continued\n"
        "      on two lines\n"
        "    daat: typo\n"
        "bad = 1: formula on the head line\n", line0=10)
    assert [s.tex for s in syms] == ["i", "T_{max}", "u", "bad"]
    u = syms[2]
    assert u.indices == ["i", "t"] and u.formula.startswith("\\log") and u.group == "Group"
    assert u.note == "continued on two lines daat: typo"
    assert any(d.level == "warning" and "daat" in d.msg and d.line == 17 for d in diags)
    assert any(d.level == "error" and "own indented line" in d.msg for d in diags)


def test_prose_detection():
    assert looks_like_prose("the same as $V$ over the last year")
    assert looks_like_prose("average of the readings over the last hour")
    assert not looks_like_prose(r"\log(1 + gdp_{i,t}^2)")
    assert not looks_like_prose(r"0.035\ (\textit{t}\ 4.1)")
    assert not looks_like_prose(r"x1_{i,t} - c\, gdp_{i,t}")


def test_ids():
    assert make_id(r"\hat\beta") == "hat_beta"
    assert make_id("T_{a}") == "T_a"
    assert make_id("x^+") == "x_plus"
    assert make_id(r"\bar x") == "bar_x"


def test_macros():
    m, a, d = parse_macros("\\newcommand{\\sgn}{\\operatorname{sgn}}\n\\newcommand\\abs[1]{\\left|#1\\right|}\n"
                           "\\DeclareMathOperator{\\corr}{corr}\n")
    assert m == {"\\sgn": "\\operatorname{sgn}", "\\abs": "\\left|#1\\right|", "\\corr": "\\operatorname{corr}"}
    assert a == {"sgn": 0, "abs": 1, "corr": 0} and not d


def test_index_only_symbols_and_loose_math_are_flagged():
    text = DOC.replace("\\epsilon: residual",
                       "\\epsilon: residual\nk: minutes back\nq: a quantile\n    = the top decile of g_t")
    text = text.replace("$c_{i,t} = -g_{i,t}$", "$c_{i,t} = -g_{i,t} + \\sum_{k=1}^{5} T_{i,t-k}$ and $q$")
    msgs = [d.msg for d in build(text).diags]
    assert any("'k' only appears in subscripts" in m for m in msgs)
    assert any("'g_t' looks like math outside" in m for m in msgs)
    assert not any("'T' only appears" in m for m in msgs)


def test_math_opening_an_inline_source_that_ends_in_a_digit():
    # mdit-py-plugins read src[-1], the last character, as the one before a $ at position 0:
    # these cells (one ends in a backslash), the list item and the heading kept their math as text
    text = DOC.replace("## 2. Use", "| row | n |\n|:--|--:|\n| $g$ rows 2008 | 1 |\n| $g$ 1 | 2 |\n"
                       "| $g$ and $c$ 3 | 3 |\n| $g$, ends in a backslash \\\\ | 4 |\n\n"
                       "- $T$ in 2008\n\n## $c$ in 2009\n\n## 2. Use")
    res = build(text)
    assert not [d for d in res.diags if d.level in ("error", "warning")], res.diags
    body = res.html.split("<h2", 1)[1].split('<script type="application/json"', 1)[0]
    for cell in ("$g$", "$c$", "$T$"):
        assert cell not in body, cell
    assert len(re.findall(r'<td style="text-align:left"><span class="fl-math"', body)) == 4
    assert re.search(r'<li><span class="fl-math"', body)


def test_dollar_rules_still_keep_prices_and_spaced_dollars_as_text():
    text = DOC.replace("## 2. Use", "It costs $5 and $6, or \\$x\\$ written out.\n\n"
                       "A 4$\\times$ rise, and $ g$ with a space.\n\n## 2. Use")
    res = build(text)
    body = res.html.split("<h2", 1)[1]
    assert "costs $5 and $6" in body and "$x$ written out" in body
    msgs = [d.msg for d in res.diags if d.level == "warning"]
    assert any("'$\\times$' is not read as math" in m for m in msgs), msgs
    assert any("'$ g$' is not read as math" in m for m in msgs), msgs
    assert not any("$5" in m or "$x$" in m for m in msgs), msgs


def test_footnotes_stay_out_of_symbol_fields():
    # markdown-it appends the footnote list to every render that sees it
    text = DOC.replace("## 2. Use", "A note.[^1]\n\n[^1]: The footnote.\n\n## 2. Use")
    res = build(text)
    syms = payload(res)["symbols"]
    assert all("footnote" not in syms[k]["meaning"] for k in syms)
    assert all("footnote" not in syms[k]["note"] for k in syms)
    assert res.html.count('class="footnotes"') == 1


def test_image_attributes_are_read_as_pandoc_reads_them():
    # mdit-py-plugins' attrs rule (Djot's grammar) left {width=80%} in the text
    text = DOC.replace("## 2. Use", "![The gap $g$ by minute](gap.png){#fig:gap .wide width=80%}\n\n"
                       "Inline ![a cup](cup.png){height=20 title='a \"cup\"'} in a sentence.\n\n## 2. Use")
    res = Builder(text, embed_images=False).build()
    assert not [d for d in res.diags if d.level in ("error", "warning")], res.diags
    body = res.html.split("<h2", 2)[1]
    assert "{" not in re.sub(r'<span class="fl-math".*?</span>', "", body)
    assert '<img src="gap.png" alt="The gap g by minute" id="fig:gap" class="wide" style="width:80%">' in body
    assert '<img src="cup.png" alt="a cup" style="height:20px" title="a &quot;cup&quot;">' in body


def test_an_image_alone_in_its_paragraph_is_a_figure_with_its_caption():
    text = DOC.replace("## 2. Use", "![The gap $g$ by minute](gap.png){width=80%}\n\n"
                       "![](bare.png)\n\nSee ![a cup](cup.png) here.\n\n## 2. Use")
    res = Builder(text, embed_images=False).build()
    body = res.html.split("<h2", 2)[1]
    assert body.count("<figure") == 1 and body.count("<figcaption>") == 1
    cap = re.search(r"<figcaption>(.*?)</figcaption>", body, re.S).group(1)
    assert cap.startswith("The gap ") and "\\htmlData{fl=g}{g}" in cap and cap.endswith(" by minute")
    assert '<p><img src="bare.png"' in body and "See <img" in body      # no caption, or not alone
    assert re.search(r'<figcaption>The gap <span class="fl-math" id="fl-m\d+"', body)   # document math


def test_attributes_after_an_image_that_cannot_be_read_are_flagged():
    text = DOC.replace("## 2. Use", "![The gap](gap.png){width = 80%}\n\n## 2. Use")
    msgs = [d.msg for d in Builder(text, embed_images=False).build().diags if d.level == "warning"]
    assert any("'{width = 80%}' after an image is not read" in m for m in msgs), msgs


def test_payload_survives_html_comment_and_script_text():
    text = DOC.replace("y[i,t]: sips taken", "y[i,t]: sips taken <!-- x --> and </script> text")
    assert "sips" in payload(build(text))["symbols"]["y"]["meaning"]


def test_examples_build_without_errors_or_warnings():
    for path in sorted((Path(__file__).resolve().parent.parent / "examples").glob("*.md")):
        res = Builder(path.read_text(encoding="utf-8"), path).build()
        assert not [d for d in res.diags if d.level in ("error", "warning")], (path.name, res.diags)
        ke = katex_errors(res, res.macros)
        if ke is not None:
            assert not ke, (path.name, ke)


def test_where_links_distinguish_definitions_from_mentions_and_inequalities():
    al = Path(__file__).resolve().parent.parent / "examples" / "avellaneda_lee.md"
    res = Builder(al.read_text(encoding="utf-8"), al).build()
    syms = payload(res)["symbols"]
    # beta is never defined by '=', so its where link points to §2 (first used), not a §3 table mention
    assert syms["beta"]["where"]["kind"] == "first used" and syms["beta"]["where"]["label"] == "§2"
    # kappa is defined in eq. (21) (\kappa_i = -252 \log b_i), not eq. (12) (\kappa_i > 0)
    kappa_mid = syms["kappa"]["where"]["href"].lstrip("#")
    m = re.search(rf'id="{kappa_mid}"[^>]*data-tex="([^"]*)"', res.html)
    assert syms["kappa"]["where"]["kind"] == "defined" and m and r"\kappa_i = -252" in m.group(1)
    # bare mentions and comma-list endpoints are 'first used', not 'defined'
    for sid in ("N", "M", "J", "S", "bar_s_bc", "bar_s_sc"):
        assert syms[sid]["where"]["kind"] == "first used", (sid, syms[sid]["where"])


def test_katex_check_catches_inline_display_only_and_field_errors():
    text = (
        "---\n"
        "title: Broken $\\badtitle$ title\n"
        "---\n\n"
        "Inline $\\begin{align} x &= 1 \\end{align}$ and $x = 1 \\tag{1}$.\n\n"
        "```notation\n"
        "x: bad meaning $\\badmeaning$\n"
        "    = \\begin{align} y &= 1 \\end{align}\n"
        "    note: bad note $\\badnote$\n"
        "    data: bad data $\\baddata$\n"
        "z: prose\n"
        "    = prose with $\\badprose$ and $log(y)$\n"
        "y: raw input\n"
        "    data: measurements\n"
        "```\n"
    )
    res = build(text)
    # notation-field texscan warnings carry the entry's line number, not line 0
    log_diags = [d for d in res.diags if "'log' in math" in d.msg]
    assert len(log_diags) == 1 and log_diags[0].line > 0
    ke = katex_errors(res, res.macros)
    if ke is not None:
        msgs = [(d.line, d.msg) for d in ke]
        assert any(ln == 1 and "\\badtitle" in m for ln, m in msgs), msgs
        assert any(ln == 5 and "display mode" in m for ln, m in msgs), msgs
        assert any(ln == 5 and "\\tag" in m for ln, m in msgs), msgs
        assert any(ln == 8 and "display mode" in m for ln, m in msgs), msgs
        assert any(ln == 8 and "\\badmeaning" in m for ln, m in msgs), msgs
        assert any(ln == 8 and "\\badnote" in m for ln, m in msgs), msgs
        assert any(ln == 8 and "\\baddata" in m for ln, m in msgs), msgs
        assert any(ln == 12 and "\\badprose" in m for ln, m in msgs), msgs


def test_non_math_katex_options_build_cleanly_under_katex():
    text = (
        "$$\n"
        "\\begin{aligned}\n"
        "x &= a \\\\[4pt]\n"
        "y &= \\smash[t]{b} + \\operatorname*{arg\\,max}_{t} (a + t) + \\hspace*{1em} a + \\rule[1pt]{1em}{2pt} \\tag*{eq}\n"
        "\\end{aligned}\n"
        "$$\n\n"
        "```notation\n"
        "index t: time\n"
        "a: first\n"
        "    data: raw\n"
        "b: second\n"
        "    data: raw\n"
        "x: lhs 1\n"
        "y: lhs 2\n"
        "```\n"
    )
    res = build(text)
    assert not [d for d in res.diags if d.level in ("error", "warning")], res.diags
    ke = katex_errors(res, res.macros)
    if ke is not None:
        assert not ke, ke


def test_primed_symbols_build_and_link_distinctly():
    text = (
        "Compare $x$, $x'$ and $x'_i$.\n\n"
        "```notation\n"
        "index i: item\n"
        "x[i]: original\n"
        "    data: raw\n"
        "x'[i]: transformed\n"
        "    = x_i + 1\n"
        "```\n"
    )
    res = build(text)
    assert not [d for d in res.diags if d.level in ("error", "warning")], res.diags
    syms = payload(res)["symbols"]
    assert syms["x_prime"]["lhs"] == "x'_{i}"
    assert syms["x_prime"]["deps"] == ["x"]
    ke = katex_errors(res, res.macros)
    if ke is not None:
        assert not ke, ke


def test_multiple_notation_blocks_render_only_their_own_symbols():
    text = (
        "## 1. First\n$x$\n\n```notation\nx: first\n```\n\n"
        "## 2. Second\n$y$\n\n```notation\ny: second\n```\n"
    )
    res = build(text)
    assert res.html.count('<table class="fl-glossary">') == 2
    assert res.html.count('id="fl-sym-x"') == 1
    assert res.html.count('id="fl-sym-y"') == 1


def test_sum_upper_limit_parameter_is_not_warned_as_index_only():
    text = (
        "The total is $S = \\sum_{j=1}^{K} x_j$.\n\n"
        "```notation\n"
        "index j: item\n"
        "K: number of items\n"
        "    = 10\n"
        "x[j]: value\n"
        "    data: raw\n"
        "S: total\n"
        "    = \\sum_{j=1}^{K} x_j\n"
        "```\n"
    )
    res = build(text)
    assert not [d for d in res.diags if d.level in ("error", "warning")], res.diags
    assert payload(res)["symbols"]["S"]["deps"] == ["K", "x"]


def test_recursive_formula_with_range_keeps_its_own_lhs():
    text = (
        "$P_t = P_{t-1}(1 + R_t)$.\n\n"
        "```notation\n"
        "index t: day\n"
        "R[t]: return\n"
        "    data: prices\n"
        "P[t]: price process\n"
        "    = P_{t-1} (1 + R_t), \\quad t = 1, \\dots, T\n"
        "T: horizon\n"
        "    = 10\n"
        "```\n"
    )
    syms = payload(build(text))["symbols"]
    assert syms["P"]["defSrc"].startswith("P_{t} = P_{t-1}")


def test_footnote_math_is_attributed_to_its_referencing_section():
    al = Path(__file__).resolve().parent.parent / "examples" / "avellaneda_lee.md"
    res = Builder(al.read_text(encoding="utf-8"), al).build()
    uses = [u[0] for u in payload(res)["symbols"]["N"]["uses"]]
    assert "Symbols" not in uses and "§2" in uses


def test_macros_escaped_backslash_optional_default_and_comments():
    m, a, d = parse_macros(
        "% \\newcommand{\\ignored}{z}\n"
        "\\newcommand{\\nl}{\\\\}\n"
        "\\newcommand{\\foo}[2][default]{#1 + #2}\n"
        "\\newcommand{\\ok}{y}\n"
    )
    assert "\\ignored" not in m
    assert m["\\nl"] == "\\\\" and m["\\foo"] == "#1 + #2" and m["\\ok"] == "y"
    assert a == {"nl": 0, "foo": 2, "ok": 0}
    assert any(x.level == "warning" and "optional default" in x.msg for x in d)
    assert not any(x.level == "error" for x in d)


def test_prose_detection_handles_escaped_dollar_text_cmds_and_known_runs():
    assert not looks_like_prose(r"\text{cost in \$} \cdot Q")
    assert not looks_like_prose(r"\textrm{net return of stock } i")
    assert not looks_like_prose(r"\textnormal{excess return over } r_f")
    assert not looks_like_prose("gdp cpi pce", known={"gdp", "cpi", "pce"})
    assert looks_like_prose("the same as $V$ over the last year")


def test_dollar_currency_links_code_spans_and_block_math_edges():
    text = (
        "Above $1 billion ($N$ stocks). A $5 fee ($c$ bps). Ratio $5/$k$.\n\n"
        "See [the $5 fee](https://example.com) ($k$) and `$` in code.\n\n"
        "$$x$$ and $$y$$\n\n"
        "The score is\n$$\nx = y + 1\n$$ (1)\n\n"
        "```notation\nN: n\nc: c\nk: k\nx: x\ny: y\n```\n"
    )
    res = build(text)
    body = res.html.split('<main class="fl-doc">', 1)[1].split('<table class="fl-glossary">', 1)[0]
    assert "Above $1 billion (<span class=\"fl-math\"" in body
    assert '<a href="https://example.com">the $5 fee</a>' in body
    assert "<code>$</code>" in body
    assert "\\tag{1}" in body and ") (1)" not in body
    ke = katex_errors(res, res.macros)
    if ke is not None:
        assert not ke, ke


def test_image_unquoting_schemes_style_escaping_and_caption_dashes_lint(tmp_path):
    (tmp_path / "my plot.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    text = (
        "![Trend -- $x$ and y_t](my%20plot.png){width='100px\" onerror=\"alert(1)'}\n\n"
        "![ext](HTTPS://example.com/a.png)\n\n"
        "![proto](//cdn.example.com/b.png)\n\n"
        "```notation\nx: x\n```\n"
    )
    res = Builder(text, tmp_path / "doc.md").build()
    msgs = [d.msg for d in res.diags if d.level == "warning"]
    assert not any("image not found" in m for m in msgs), msgs
    assert any("'y_t' looks like math outside" in m for m in msgs), msgs
    assert "data:image/png;base64," in res.html
    assert 'style="width:100px&quot; onerror=&quot;alert(1)"' in res.html
    assert "Trend – " in res.html


def test_heading_with_math_keeps_symbol_in_slug_and_label_and_chained_eq():
    text = (
        "## The $s$-score\n\n$s = a = b$.\n\n"
        "```notation\n"
        "a: first\n    data: raw\n"
        "b: second\n    data: raw\n"
        "s: score\n"
        "    = a\n"
        "    = b\n"
        "```\n"
    )
    res = build(text)
    assert not [d for d in res.diags if d.level in ("error", "warning")], res.diags
    assert '<h2 id="the-s-score">' in res.html
    syms = payload(res)["symbols"]
    assert syms["s"]["where"]["label"] == "The s-score"
    assert syms["s"]["deps"] == ["a", "b"]
