import pytest

from formulalens.texscan import Matcher, PatternError, make_pattern, parse, src


def matcher(*decls, arity=None):
    pats = [make_pattern(i, t, arity) for i, t in decls]
    return Matcher(pats, arity)


def ids(m, tex):
    return [(o.sym_id, o.in_index) for o in m.scan(tex).occurrences]


@pytest.mark.parametrize("tex", [
    r"\frac{a}{b}", r"x_{i,t}^2", r"\hat\beta_{i}", r"\begin{aligned} a &= b \\ c &= d \end{aligned}",
    r"\left( x \right)", r"\sqrt[3]{x}", r"\text{if } x > 0", r"\kern3mu x", r"%comment" "\n" "x",
    r"\begin{array}{cc} a & b \end{array}", r"x'' + y'", r"{}_{i}x", r"\mathrm{Var}(a)",
    r"\begin{aligned} a &= b \\[4pt] c &= d \end{aligned}", r"\smash[t]{x}", r"\hspace*{1em} x",
    r"\rule[1pt]{1em}{2pt}", r"x = y \tag*{eq}", r"\operatorname*{arg\,max}_{x} f(x)",
    r"\sum\limits_{k=1}^{n} x_k",
])
def test_parse_round_trips(tex):
    assert "".join(src(n) for n in parse(tex)) == tex


def test_unmatched_math_passes_through_unchanged():
    m = matcher(("w", "w"))
    tex = r"\sum_{t=1}^{T} \frac{x_t}{\sigma} \cdot \mathrm{Var}(y)"
    assert m.scan(tex).tex == tex


def test_single_letter_with_indices():
    m = matcher(("x", "x"))
    r = m.scan(r"x_{i,t} + x_t^2")
    assert r.tex == r"\htmlData{fl=x}{x_{i,t}} + \htmlData{fl=x}{x_t^2}"


def test_italic_run_beats_letters():
    m = matcher(("g", "g"), ("d", "d"), ("p", "p"), ("t", "t"), ("gdp", "gdp"))
    assert ids(m, r"g\, gdp_{i,t}") == [("g", False), ("gdp", False), ("t", True)]
    assert ids(m, r"ggdp") == [("g", False), ("gdp", False)]
    assert ids(m, r"g + p") == [("g", False), ("p", False)]


def test_letters_inside_words_are_not_symbols():
    m = matcher(("a", "a"), ("r", "r"), ("e", "e"))
    r = m.scan(r"\mathrm{Var}(a) + \text{the rest} + \operatorname{sgn}(e)")
    assert [o.sym_id for o in r.occurrences] == ["a", "e"]


def test_fixed_subscript_beats_bare_letter():
    m = matcher(("T", "T"), ("Ta", "T_a"), ("sig", r"\sigma"), ("sigeq", r"\sigma_{eq}"))
    assert ids(m, r"T_a + T + \sigma_{eq} + \sigma") == [
        ("Ta", False), ("T", False), ("sigeq", False), ("sig", False)]


def test_fixed_subscript_is_not_scanned_and_free_one_is():
    m = matcher(("lam", r"\lambda"), ("X", "X"), ("Ta", "T_a"), ("t", "t"))
    # \lambda has no fixed subscript, so X in its subscript is an index position
    assert ids(m, r"\lambda_X") == [("lam", False), ("X", True)]
    # T_a: the subscript is the name; T_{a,t} still matches and t is not scanned
    assert ids(m, r"T_a + T_{a,t}") == [("Ta", False), ("Ta", False)]


def test_spellings_are_equivalent():
    m = matcher(("bh", r"\hat\beta"), ("rm", r"\sigma_{\text{room}}"), ("pp", "x^+"))
    assert ids(m, r"\hat{\beta}_{i,t} + \hat\beta") == [("bh", False), ("bh", False)]
    assert ids(m, r"\sigma_{\mathrm{room}} + \sigma_\text{room}") == [("rm", False), ("rm", False)]
    assert ids(m, r"x^{+}_{i,t}") == [("pp", False)]


def test_accent_only_matches_when_declared():
    m = matcher(("x", "x"), ("xbar", r"\bar x"))
    assert ids(m, r"X\, \bar x_{i,t} + x") == [("xbar", False), ("x", False)]
    m2 = matcher(("beta", r"\beta"))
    r = m2.scan(r"\hat\beta")
    assert r.tex == r"\hat{\htmlData{fl=beta}{\beta}}"
    assert (r"\hat\beta", False) in r.unknown


def test_bare_arguments_get_braces_when_wrapped():
    m = matcher(("a", "a"), ("b", "b"), ("X", "X"))
    assert m.scan(r"\frac ab").tex == r"\frac {\htmlData{fl=a}{a}}{\htmlData{fl=b}{b}}"
    assert m.scan(r"y_X").tex == r"y_{\htmlData{fl=X}{X}}"


def test_raw_arguments_are_untouched():
    m = matcher(("a", "a"), ("c", "c"), ("l", "l"))
    tex = r"\begin{array}{lc} a \end{array} \color{red} \tag{a}"
    r = m.scan(tex)
    assert [o.sym_id for o in r.occurrences] == ["a"]


def test_index_symbols_in_subscripts_are_flagged():
    m = matcher(("x", "x"), ("i", "i"), ("t", "t"), ("k", "k"), ("X", "X"))
    occ = ids(m, r"x_{i,t-k} \le X_t")
    assert occ == [("x", False), ("i", True), ("t", True), ("k", True), ("X", False), ("t", True)]


def test_lhs_detection():
    m = matcher(("y", "y"), ("x1", "x1"), ("c", "c"), ("gdp", "gdp"), ("w", "w"), ("Ta", "T_a"))
    r = m.scan(r"y_{i,t} = x1_{i,t} - c\, gdp_{i,t}, \quad c = 0.5")
    assert [(o.sym_id, o.lhs) for o in r.occurrences] == [
        ("y", True), ("x1", False), ("c", False), ("gdp", False), ("c", True)]
    # a comma inside parentheses does not start a new left-hand side
    r = m.scan(r"w = \min(gdp, T_a)")
    assert [(o.sym_id, o.lhs) for o in r.occurrences] == [("w", True), ("gdp", False), ("Ta", False)]


def test_unknown_identifiers_and_warnings():
    m = matcher(("x", "x"))
    r = m.scan(r"x + y_t + \gamma + max(x)")
    assert ("y", False) in r.unknown and ("t", True) in r.unknown and (r"\gamma", False) in r.unknown
    assert any("max" in w for w in r.warnings)
    assert any("comment" in w for w in m.scan("3%").warnings)


def test_bad_patterns():
    with pytest.raises(PatternError):
        make_pattern("x", r"\Delta T")
    with pytest.raises(PatternError):
        make_pattern("x", r"\frac{a}{b}")


def test_lhs_builder():
    assert make_pattern("Ta", "T_a").lhs(["j"]) == "T_{a,j}"
    assert make_pattern("p", "x^+").lhs(["i", "t"]) == "x_{i,t}^{+}"
    assert make_pattern("bh", r"\hat\beta").lhs(["i", "t"]) == r"\hat\beta_{i,t}"
    assert make_pattern("x", "x").lhs([]) == "x"


def test_user_macro_arity():
    m = matcher(("x", "x"), arity={"abs": 1})
    assert m.scan(r"\abs x").tex == r"\abs {\htmlData{fl=x}{x}}"


def test_bound_variables_are_not_flagged_but_limits_are_inputs():
    m = matcher(("r", "r"), ("N", "N"))
    res = m.scan(r"\sum_{k=1}^{20} r_{t-k} + \sum_{t=N-5}^{N-1} r_t")
    assert all(in_index for _, in_index in res.unknown)          # k, t: only notes
    assert [(o.sym_id, o.in_index) for o in res.occurrences if o.sym_id == "N"] == [("N", False), ("N", False)]


def test_non_math_katex_options_and_operatorname_star_are_not_scanned():
    m = matcher(("a", "a"), ("b", "b"), ("e", "e"), ("m", "m"), ("p", "p"), ("t", "t"), ("x", "x"))
    r = m.scan(r"\begin{aligned} a &= b \\[4pt] x &= \smash[t]{b} + \hspace*{1em} a + \rule[1pt]{1em}{2pt} \tag*{eq} \end{aligned}")
    assert r"\\[4pt]" in r.tex
    assert r"\smash[t]{\htmlData{fl=b}{b}}" in r.tex
    assert r"\hspace*{1em}" in r.tex
    assert r"\rule[1pt]{1em}{2pt}" in r.tex
    assert r"\tag*{eq}" in r.tex
    assert not r.unknown and not r.warnings
    r2 = m.scan(r"\operatorname*{arg\,max}_{k} a_k + \operatorname*{argmax}_{t} (b + t)")
    assert r"\operatorname*{arg\,max}_{k}" in r2.tex
    assert r"\operatorname*{argmax}_{\htmlData{fl=t}{t}}" in r2.tex
    assert not r2.warnings
    assert r2.unknown == [("k", True), ("k", True)]              # k in limit and subscript -> index-only notes
    assert [(o.sym_id, o.bound) for o in r2.occurrences if o.sym_id == "t"] == [("t", True), ("t", False)]


def test_lhs_requires_equals_and_ignores_cases_matrices_and_continuations():
    m = matcher(("f", "f"), ("x", "x"), ("a", "a"), ("b", "b"), ("c", "c"), ("d", "d"), ("A", "A"), ("y", "y"))
    assert [o.sym_id for o in m.scan(r"a").occurrences if o.lhs] == []
    assert [o.sym_id for o in m.scan(r"a + b > c").occurrences if o.lhs] == []
    assert [o.sym_id for o in m.scan(r"a \not= b").occurrences if o.lhs] == []
    assert [o.sym_id for o in m.scan(r"y = 1, \dots, a").occurrences if o.lhs] == ["y"]
    assert [o.sym_id for o in m.scan(r"f(x) = \begin{cases} a & x = 1 \\ b & x = 2 \end{cases}").occurrences if o.lhs] == ["f"]
    assert [o.sym_id for o in m.scan(r"A = \begin{pmatrix} a & b \\ c & d \end{pmatrix}").occurrences if o.lhs] == ["A"]
    assert [o.sym_id for o in m.scan(r"\begin{aligned} y &= a + b \\ &\quad + c + d \end{aligned}").occurrences if o.lhs] == ["y"]
    assert [o.sym_id for o in m.scan(r"a > 0 \implies y = b").occurrences if o.lhs] == ["y"]


def test_primed_symbols_are_distinct_and_match_both_spellings():
    m = matcher(("x", "x"), ("xp", "x'"), ("xpp", "x''"), ("hxp", r"\hat x'"), ("i", "i"))
    assert ids(m, r"x + x' + x'' + x^\prime + x^{\prime\prime} + x'_i + x_i' + \hat x'_i") == [
        ("x", False), ("xp", False), ("xpp", False), ("xp", False), ("xpp", False),
        ("xp", False), ("i", True), ("xp", False), ("i", True), ("hxp", False), ("i", True)]
    assert make_pattern("xp", "x'").lhs(["i", "t"]) == "x'_{i,t}"
    assert make_pattern("xp", r"x^\prime").key() == make_pattern("xp", "x'").key()
    assert make_pattern("xpp", "x'^{+}").lhs(["i"]) == "x_{i}'^{+}"
    # when only x' is declared, bare x does not match it
    m_only = matcher(("xp", "x'"))
    r = m_only.scan("x + x'")
    assert r.ids == ["xp"] and ("x", False) in r.unknown
    # when only x is declared, x' still falls back to x (as with n' in sums)
    m_bare = matcher(("x", "x"))
    assert m_bare.scan("x'").ids == ["x"]


def test_fixed_subscript_specificity_is_order_independent():
    for order in ([("Ta", "T_a"), ("Tab", "T_{a,b}")], [("Tab", "T_{a,b}"), ("Ta", "T_a")]):
        m = matcher(*order)
        assert m.scan("T_{a,b} + T_a").ids == ["Tab", "Ta"]


def test_sum_limits_bind_dummy_variables_only_and_handle_limits_cmd():
    m = matcher(("x", "x"), ("K", "K"), ("a", "a"), ("b", "b"), ("S", "S"), ("u", "u"))
    r = m.scan(r"\sum\limits_{k=1}^{K} x_k + \sum_{\substack{k=1 \\ j \le K}} x_{k,j} + \max_{u \in S} u + \int_a^b x")
    assert all(in_index for ident, in_index in r.unknown if ident in ("k", "j"))
    # dummy u in subscript is bound, u in body is free; K, S, a, b are free limits/domains
    assert [(o.sym_id, o.bound) for o in r.occurrences if o.sym_id == "u"] == [("u", True), ("u", False)]
    assert [(o.sym_id, o.bound) for o in r.occurrences if o.sym_id in ("K", "S", "a", "b")] == [
        ("K", False), ("K", False), ("S", False), ("a", False), ("b", False)]
