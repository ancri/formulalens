import json
import re
from pathlib import Path

from formulalens.build import Builder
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


def test_payload_survives_html_comment_and_script_text():
    text = DOC.replace("y[i,t]: sips taken", "y[i,t]: sips taken <!-- x --> and </script> text")
    assert "sips" in payload(build(text))["symbols"]["y"]["meaning"]


def test_examples_build_without_errors_or_warnings():
    for path in sorted((Path(__file__).resolve().parent.parent / "examples").glob("*.md")):
        res = Builder(path.read_text(encoding="utf-8"), path).build()
        assert not [d for d in res.diags if d.level in ("error", "warning")], (path.name, res.diags)
