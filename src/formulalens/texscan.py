r"""Find declared symbols in LaTeX math and wrap each occurrence for the page.

This is a scanner, not a TeX engine. It tokenizes math the way TeX reads it, groups the
tokens into atoms (a base plus its sub/superscripts), matches atoms against the declared
symbol patterns and wraps every match in KaTeX's ``\htmlData{fl=ID}{...}``, which the page
uses to find symbols under the mouse. Everything it does not wrap is passed through byte
for byte.

Matching rules, in the order an author meets them:

* a run of italic letters is split greedily into the longest declared names, so ``gdp`` is
  one symbol when ``gdp`` is declared, even though ``g``, ``d`` and ``p`` are too;
* ``\mathrm{..}``, ``\text{..}`` and other styled words are matched whole, never split;
* a pattern with a fixed subscript or superscript (``T_a``, ``\sigma_{eq}``, ``x^+``) beats
  the bare letter; otherwise scripts are indices and are scanned in their own right;
* symbols inside the subscript of another symbol are index positions: they are linked, but
  they are not dependencies of the formula.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

GREEK = frozenset("""alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa
varkappa lambda mu nu xi omicron pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi
omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega varGamma varDelta varTheta
varLambda varXi varPi varSigma varUpsilon varPhi varPsi varOmega ell digamma""".split())

ACCENTS = {"hat": "hat", "widehat": "hat", "tilde": "tilde", "widetilde": "tilde", "bar": "bar",
           "overline": "bar", "check": "check", "widecheck": "check", "breve": "breve",
           "acute": "acute", "grave": "grave", "dot": "dot", "ddot": "ddot", "dddot": "dddot",
           "vec": "vec", "overrightarrow": "vec", "mathring": "ring", "underline": "underline",
           "underbar": "underline"}

# math fonts: the argument is one styled symbol, matched whole (\mathit is plain italic)
MATH_FONTS = {"mathrm": "rm", "operatorname": "rm", "operatorname*": "rm", "mathup": "rm", "mathit": "it",
              "mathbf": "bf", "boldsymbol": "bf", "bm": "bf", "pmb": "bf", "mathbb": "bb",
              "mathcal": "cal", "mathfrak": "frak", "mathscr": "scr", "mathsf": "sf",
              "mathtt": "tt"}

# text-mode commands: words inside math, never split into letters
TEXT_CMDS = {"text": "rm", "textrm": "rm", "textnormal": "rm", "textup": "rm", "mbox": "rm",
             "textit": "textit", "emph": "textit", "textbf": "textbf", "textsf": "textsf",
             "texttt": "texttt"}

SPACING = frozenset(r"\, \; \: \! \> \  \quad \qquad \enspace \thinspace \medspace \thickspace "
                    r"\negthinspace \negmedspace \negthickspace \nobreakspace \space".split()) | {"\\ ", "~"}

# Arguments of commands whose arguments are not plain math groups:
#   m  math argument (scanned)          r  raw argument (copied verbatim)
#   o  optional [..] math argument      R  optional [..] raw argument (copied verbatim)
#   d  one delimiter token (copied verbatim)
#   k  a TeX dimension, as in \kern 3mu
ARGSPEC = {
    **{n: "mm" for n in "frac dfrac tfrac cfrac binom dbinom tbinom overset underset stackrel".split()},
    **{n: "m" for n in ("overbrace underbrace boxed phantom hphantom vphantom cancel bcancel xcancel "
                        "sout mathop mathbin mathrel mathord mathopen mathclose mathpunct mathinner "
                        "substack overleftarrow overleftrightarrow underleftarrow underrightarrow "
                        "underleftrightarrow overgroup undergroup utilde").split()},
    **{n: "om" for n in ("sqrt xrightarrow xleftarrow xleftrightarrow xRightarrow xLeftarrow "
                         "xLeftrightarrow xmapsto xhookrightarrow xhookleftarrow xlongequal").split()},
    "smash": "Rm", "rule": "Rrr",
    "color": "r", "textcolor": "rm", "colorbox": "rr", "fcolorbox": "rrr", "href": "rm", "url": "r",
    "htmlData": "rm", "htmlClass": "rm", "htmlId": "rm", "htmlStyle": "rm", "raisebox": "rm",
    "label": "r", "tag": "r", "ref": "r", "eqref": "r", "hspace": "r", "vspace": "r",
    "begin": "r", "end": "r",
    **{n: "d" for n in ("left right middle big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl "
                        "Biggr bigm Bigm biggm Biggm").split()},
    **{n: "k" for n in "kern mkern mskip hskip".split()},
}
# commands that take an optional trailing '*' before their arguments
STAR_CMDS = frozenset({"operatorname", "hspace", "vspace", "tag"})
# environments with a column-spec argument after their name
ARRAY_ENVS = frozenset({"array", "darray", "subarray", "alignat", "alignat*", "alignedat", "tabular"})

# italic runs that are almost certainly a function or an English word typed without \ or \text
FUNCTION_WORDS = frozenset("""max min log ln exp sin cos tan sup inf lim det arg sgn sign corr cov
var std sd mean median clip abs""".split())
# operators whose limits bind variables (\sum_{k=1}^{n}): undeclared letters there are not flagged
BIG_OPS = frozenset("""sum prod coprod int iint iiint oint bigcup bigcap bigoplus bigotimes bigodot
biguplus bigsqcup bigvee bigwedge max min sup inf lim liminf limsup argmax argmin operatorname*
mathop""".split())
INTEGRAL_OPS = frozenset({"int", "iint", "iiint", "oint"})
_BOUND_SEPS = frozenset({"=", "\\in", "\\to", "\\rightarrow", "\\subset", "\\subseteq",
                         "<", ">", "\\le", "\\leq", "\\ge", "\\geq", "\\ne", "\\neq"})
_BOUND_RESETS = frozenset({",", "\\\\"})
ENGLISH_WORDS = frozenset("""if and or for with where otherwise else then the of on all only when
is are not""".split())

_TOKEN = re.compile(r"""
     (?P<cs>\\[A-Za-z]+)
    |(?P<csym>\\.)
    |(?P<lb>\{)|(?P<rb>\})
    |(?P<sub>_)|(?P<sup>\^)|(?P<prime>')
    |(?P<letter>[A-Za-z])|(?P<digit>[0-9])
    |(?P<ws>\s+)
    |(?P<comment>%[^\n]*\n?)
    |(?P<other>.)
""", re.X | re.S)


# ------------------------------------------------------------------------------ parse tree

class Leaf:
    __slots__ = ("kind", "text", "scripts")

    def __init__(self, kind, text):
        self.kind, self.text, self.scripts = kind, text, []


class Group:
    """``{...}`` or an optional ``[...]`` argument."""
    __slots__ = ("items", "open", "close", "scripts")

    def __init__(self, items, open_="{", close="}"):
        self.items, self.open, self.close, self.scripts = items, open_, close, []


class Raw:
    """Source copied verbatim: a raw argument such as the name in ``\\begin{aligned}``."""
    __slots__ = ("text", "scripts")

    def __init__(self, text):
        self.text, self.scripts = text, []

    @property
    def content(self):
        t = self.text
        return t[1:-1] if t.startswith("{") and t.endswith("}") else t


class Cmd:
    """A control sequence with its arguments. ``parts`` holds (role, leading_ws, node)."""
    __slots__ = ("name", "parts", "scripts")

    def __init__(self, name):
        self.name, self.parts, self.scripts = name, [], []

    @property
    def word(self):
        return self.name[1:]

    def arg(self, k=0):
        args = [p[2] for p in self.parts if p[0] in "mr"]
        return args[k] if k < len(args) else None


def src(node) -> str:
    """Exact source of a node, scripts included."""
    return src_base(node) + src_scripts(node.scripts)


def src_base(node) -> str:
    if isinstance(node, Leaf):
        return node.text
    if isinstance(node, Raw):
        return node.text
    if isinstance(node, Group):
        return node.open + "".join(src(i) for i in node.items) + node.close
    return node.name + "".join(ws + src(n) for _, ws, n in node.parts)


def src_scripts(scripts) -> str:
    out = []
    for marker, ws, node in scripts:
        if marker in ("ws", "'", "lim"):
            out.append(ws)
        else:
            out.append(marker + ws + src(node))
    return "".join(out)


class _Parser:
    def __init__(self, tex: str, arity: dict | None = None):
        self.toks = [(m.lastgroup, m.group()) for m in _TOKEN.finditer(tex)]
        self.i = 0
        self.arity = arity or {}

    def _at(self, j=None):
        j = self.i if j is None else j
        return self.toks[j] if j < len(self.toks) else (None, "")

    def _skip_ws(self) -> str:
        out = []
        while self._at()[0] == "ws":
            out.append(self.toks[self.i][1])
            self.i += 1
        return "".join(out)

    def parse_seq(self, closer=None):
        items = []
        while self.i < len(self.toks):
            kind, text = self.toks[self.i]
            if closer == "}" and kind == "rb":
                break
            if closer == "]" and kind == "other" and text == "]":
                break
            if kind == "rb":                       # stray closing brace
                self.i += 1
                items.append(Leaf("other", text))
                continue
            if kind in ("sub", "sup", "prime"):   # a script with nothing before it
                node = Leaf("empty", "")
            else:
                node = self.parse_item()
            self._scripts(node)
            items.append(node)
        return items

    def _scripts(self, node):
        while True:
            j = self.i
            while self._at(j)[0] == "ws":
                j += 1
            kind, text = self._at(j)
            if kind == "cs" and text in ("\\limits", "\\nolimits") and isinstance(node, Cmd):
                for k in range(self.i, j):
                    node.scripts.append(("ws", self.toks[k][1], None))
                node.scripts.append(("lim", text, None))
                self.i = j + 1
                continue
            if kind not in ("sub", "sup", "prime"):
                return
            for k in range(self.i, j):
                node.scripts.append(("ws", self.toks[k][1], None))
            self.i = j + 1
            if kind == "prime":
                node.scripts.append(("'", text, None))
                continue
            ws, arg = self.parse_arg()
            node.scripts.append(("_" if kind == "sub" else "^", ws, arg))

    def parse_arg(self):
        ws = self._skip_ws()
        kind, text = self._at()
        if kind is None:
            return ws, Leaf("empty", "")
        if kind == "lb":
            return ws, self.parse_group()
        if kind == "cs":
            return ws, self.parse_item()
        self.i += 1
        return ws, Leaf(kind, text)

    def parse_group(self):
        self.i += 1
        items = self.parse_seq("}")
        close = ""
        if self._at()[0] == "rb":
            close = "}"
            self.i += 1
        return Group(items, "{", close)

    def parse_raw(self):
        kind, text = self._at()
        if kind is None:
            return Raw("")
        if kind != "lb":
            self.i += 1
            return Raw(text)
        depth, out = 0, []
        while self.i < len(self.toks):
            kind, text = self.toks[self.i]
            self.i += 1
            out.append(text)
            if kind == "lb":
                depth += 1
            elif kind == "rb":
                depth -= 1
                if depth == 0:
                    break
        return Raw("".join(out))

    def parse_opt_raw(self):
        depth, out = 0, []
        while self.i < len(self.toks):
            kind, text = self.toks[self.i]
            self.i += 1
            out.append(text)
            if kind == "lb":
                depth += 1
            elif kind == "rb":
                depth = max(0, depth - 1)
            elif kind == "other" and text == "]" and depth == 0:
                break
        return Raw("".join(out))

    def parse_dim(self):
        out = []
        while self._at()[0] == "ws":
            out.append(self.toks[self.i][1]); self.i += 1
        if self._at()[1] in ("+", "-"):
            out.append(self.toks[self.i][1]); self.i += 1
        while self._at()[0] == "digit" or self._at()[1] in (".", ","):
            out.append(self.toks[self.i][1]); self.i += 1
        while self._at()[0] == "ws":
            out.append(self.toks[self.i][1]); self.i += 1
        for _ in range(2):
            if self._at()[0] == "letter":
                out.append(self.toks[self.i][1]); self.i += 1
        return Raw("".join(out))

    def parse_item(self):
        kind, text = self._at()
        if kind == "lb":
            return self.parse_group()
        self.i += 1
        if kind == "csym" and text == "\\\\" and self._at() == ("other", "["):
            cmd = Cmd(text)
            cmd.parts.append(("R", "", self.parse_opt_raw()))
            return cmd
        if kind != "cs":
            return Leaf(kind, text)
        cmd = Cmd(text)
        word = text[1:]
        if word in STAR_CMDS and self._at()[1] == "*":
            cmd.name += "*"
            self.i += 1
        if word in ACCENTS or word in MATH_FONTS:
            spec = "m"
        elif word in TEXT_CMDS:
            spec = "r"
        elif word in ARGSPEC:
            spec = ARGSPEC[word]
        else:
            spec = "m" * self.arity.get(word, 0)
        for role in spec:
            if role == "o":
                j = self.i
                while self._at(j)[0] == "ws":
                    j += 1
                if self._at(j) == ("other", "["):
                    ws = "".join(t for _, t in self.toks[self.i:j])
                    self.i = j + 1
                    items = self.parse_seq("]")
                    close = ""
                    if self._at() == ("other", "]"):
                        close = "]"
                        self.i += 1
                    cmd.parts.append(("o", ws, Group(items, "[", close)))
                continue
            if role == "R":
                j = self.i
                while self._at(j)[0] == "ws":
                    j += 1
                if self._at(j) == ("other", "["):
                    ws = "".join(t for _, t in self.toks[self.i:j])
                    self.i = j
                    cmd.parts.append(("R", ws, self.parse_opt_raw()))
                continue
            ws = self._skip_ws()
            if role == "m":
                _, node = self.parse_arg()
            elif role == "r":
                node = self.parse_raw()
            elif role == "d":
                node = Leaf(*self._at()) if self._at()[0] else Leaf("empty", "")
                self.i += 1 if self._at()[0] else 0
            else:
                node = self.parse_dim()
            cmd.parts.append((role, ws, node))
        if word == "begin" and cmd.parts and cmd.parts[0][2].content.strip() in ARRAY_ENVS:
            j = self.i
            while self._at(j)[0] == "ws":
                j += 1
            if self._at(j)[0] == "lb":
                ws = "".join(t for _, t in self.toks[self.i:j])
                self.i = j
                cmd.parts.append(("r", ws, self.parse_raw()))
        return cmd


def parse(tex: str, arity: dict | None = None) -> list:
    p = _Parser(tex, arity)
    items = p.parse_seq()
    while p.i < len(p.toks):          # only stray ']' can stop the top level early
        items.append(Leaf(*p.toks[p.i]))
        p.i += 1
        items.extend(p.parse_seq())
    return items


# ------------------------------------------------------------------------------ canonical forms

def _norm_words(s: str) -> str:
    return " ".join(s.split())


def canon(node) -> str:
    return canon_base(node) + canon_scripts(node.scripts)


def canon_seq(items) -> str:
    return "".join(canon(i) for i in items)


def canon_scripts(scripts) -> str:
    out = []
    for marker, _, node in scripts:
        if marker in ("_", "^"):
            out.append(marker + "{" + canon(node) + "}")
        elif marker == "'":
            out.append("'")
    return "".join(out)


def canon_base(node) -> str:
    """Spelling-independent form: \\hat\\theta == \\hat{\\theta}, \\text{x} == \\mathrm{x}."""
    if isinstance(node, Leaf):
        if node.kind in ("ws", "comment", "empty"):
            return ""
        if node.kind == "csym" and node.text in SPACING:
            return ""
        if node.text == "~":
            return ""
        return node.text
    if isinstance(node, Raw):
        return _norm_words(node.content)
    if isinstance(node, Group):
        return canon_seq(node.items)
    word = node.word
    if node.name in SPACING:
        return ""
    arg = node.arg(0)
    if word in MATH_FONTS:
        inner = canon(arg) if arg is not None else ""
        return inner if MATH_FONTS[word] == "it" else "\\%s{%s}" % (MATH_FONTS[word], inner)
    if word in TEXT_CMDS:
        return "\\%s{%s}" % (TEXT_CMDS[word], _norm_words(arg.content) if arg is not None else "")
    if word in ACCENTS:
        return "\\%s{%s}" % (ACCENTS[word], canon(arg) if arg is not None else "")
    out = [node.name]
    for role, _, n in node.parts:
        out.append("{" + (canon(n) if role not in ("r", "R") else src(n)) + "}")
    return "".join(out)


def split_items(s: str) -> tuple:
    """Split a canonical script at top-level commas: 'i,s-j' -> ('i', 's-j')."""
    out, depth, cur = [], 0, []
    for ch in s:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return tuple(x for x in out if x != "")


# ------------------------------------------------------------------------------ patterns

_RUN = re.compile(r"[A-Za-z][A-Za-z0-9]*\Z")
_PRIMES = re.compile(r"(?:\\prime)+\Z")


def _extract_scripts(scripts):
    sub = sup = None
    primes = 0
    for marker, _, node in scripts:
        if marker == "_" and sub is None:
            sub = split_items(canon(node))
        elif marker == "'":
            primes += 1
        elif marker == "^" and sup is None:
            c = canon(node)
            if _PRIMES.match(c):
                primes += c.count("\\prime")
            else:
                sup = split_items(c)
    return sub, sup, primes


@dataclass
class Pattern:
    sym_id: str
    base: str                 # canonical base, e.g. 'gdp', '\\beta', '\\hat{\\beta}', '\\rm{Var}'
    sub: tuple | None = None  # fixed subscript items, part of the name
    sup: tuple | None = None  # fixed superscript items, part of the name
    base_src: str = ""        # how the base is written in the declaration
    sub_src: str | None = None
    sup_src: str | None = None
    primes: int = 0           # fixed prime count, part of the name (x', x'')

    @property
    def is_run(self) -> bool:
        return bool(_RUN.match(self.base))

    @property
    def specificity(self) -> tuple:
        return (
            (self.sub is not None) + (self.sup is not None) + bool(self.primes),
            len(self.sub or ()),
            len(self.sup or ()),
            self.primes,
        )

    def key(self):
        return (self.base, self.sub, self.sup, self.primes)

    def lhs(self, indices) -> str:
        """The symbol as a formula's left-hand side, indices included: T_{a,j}, V_{i,t}."""
        sub = ",".join([s for s in [self.sub_src] if s] + list(indices))
        out = self.base_src
        if self.primes and not self.sup_src:
            out += "'" * self.primes
        if sub:
            out += "_{" + sub + "}"
        if self.primes and self.sup_src:
            out += "'" * self.primes
        if self.sup_src:
            out += "^{" + self.sup_src + "}"
        return out


class PatternError(ValueError):
    pass


def make_pattern(sym_id: str, tex: str, arity: dict | None = None) -> Pattern:
    """Parse a declared symbol (``k``, ``\\hat k``, ``T_a``, ``gdp``) into a pattern."""
    items = [i for i in parse(tex, arity) if not (isinstance(i, Leaf) and i.kind == "ws")]
    if not items:
        raise PatternError("empty symbol")
    run = all(isinstance(i, Leaf) and i.kind in ("letter", "digit") for i in items)
    if run and items[0].kind == "letter" and all(not i.scripts for i in items[:-1]):
        base = "".join(i.text for i in items)
        base_src = base
        scripts = items[-1].scripts
    elif len(items) == 1 and isinstance(items[0], Cmd) and _letterlike(items[0]):
        base = canon_base(items[0])
        base_src = src_base(items[0])
        scripts = items[0].scripts
    else:
        raise PatternError(
            "a symbol must be one name: a letter or italic name (k, gdp, x1), a Greek letter, "
            "\\mathrm{..}/\\mathbf{..}, or an accent (\\hat k), with an optional fixed "
            "sub/superscript")
    sub = sup = None
    sub_src = sup_src = None
    primes = 0
    for marker, _, node in scripts:
        if marker == "_" and sub is None:
            sub, sub_src = split_items(canon(node)), _script_src(node)
        elif marker == "'":
            primes += 1
        elif marker == "^" and sup is None:
            c = canon(node)
            if _PRIMES.match(c):
                primes += c.count("\\prime")
            else:
                sup, sup_src = split_items(c), _script_src(node)
    return Pattern(sym_id, base, sub, sup, base_src, sub_src, sup_src, primes)


def _script_src(node) -> str:
    s = src(node)
    return s[1:-1] if isinstance(node, Group) and s.startswith("{") and s.endswith("}") else s


def _letterlike(node) -> bool:
    w = node.word
    return w in GREEK or w in ACCENTS or w in MATH_FONTS or w in TEXT_CMDS


# ------------------------------------------------------------------------------ scanning

@dataclass
class Occurrence:
    sym_id: str
    in_index: bool = False   # inside the subscript of another symbol: linked, not a dependency
    lhs: bool = False        # at top level, before the first '=' of its line: being defined
    bound: bool = False      # inside the limits of \sum, \max, ...


@dataclass
class ScanResult:
    tex: str
    occurrences: list = field(default_factory=list)
    unknown: list = field(default_factory=list)    # (identifier, in_index)
    warnings: list = field(default_factory=list)

    @property
    def ids(self):
        return [o.sym_id for o in self.occurrences]


class _State:
    def __init__(self):
        self.occ, self.unknown, self.warnings = [], [], []
        self.before_eq = True        # top-level position is before '=' on this clause
        self.depth = 0               # parenthesis depth at top level
        self.bound = 0               # inside the limits of \sum, \max, ...
        self.env_stack = []          # active \begin{...} environments at top level
        self.pending_lhs = []        # candidates confirmed only when '=' follows in this clause
        self.after_not = False       # previous non-ws token was \not (for \not=)


_EQ_SEPARATORS = {"\\\\", "\\qquad", "\\quad", "\\cr", "\\newline", "\\implies", "\\iff",
                  "\\Rightarrow", "\\Leftrightarrow"}
_RELATIONS = {"\\coloneqq", "\\equiv", "\\triangleq", "\\eqqcolon", "\\approx", "\\coloneq"}
_NONDEF_RELATIONS = {"<", ">", "\\le", "\\leq", "\\ge", "\\geq", "\\ne", "\\neq", "\\lt", "\\gt",
                     "\\ll", "\\gg", "\\in", "\\notin", "\\subset", "\\subseteq", "\\supset",
                     "\\supseteq", "\\sim", "\\simeq", "\\cong", "\\propto", "\\to", "\\rightarrow",
                     "\\mapsto", "\\mid"}
_EQ_ENVS = frozenset({"equation", "equation*", "align", "align*", "aligned", "alignat", "alignat*",
                      "alignedat", "gather", "gather*", "gathered", "split", "multline", "multline*",
                      "eqnarray", "eqnarray*"})
_OPEN = {"(", "[", "\\{", "\\langle", "\\lbrace", "\\lbrack", "\\lvert", "\\lVert"}
_CLOSE = {")", "]", "\\}", "\\rangle", "\\rbrace", "\\rbrack", "\\rvert", "\\rVert"}


def _at_eq_level(st: _State) -> bool:
    return all(e in _EQ_ENVS for e in st.env_stack)


def _confirm_lhs(st: _State):
    for o in st.pending_lhs:
        o.lhs = True
    st.pending_lhs.clear()
    st.before_eq = False


def wrap(sym_id: str, body: str) -> str:
    return "\\htmlData{fl=%s}{%s}" % (sym_id, body)


class Matcher:
    def __init__(self, patterns, arity: dict | None = None):
        self.by_base = defaultdict(list)
        for p in patterns:
            self.by_base[p.base].append(p)
        self.run_bases = {p.base for p in patterns if p.is_run}
        self.max_run = max((len(b) for b in self.run_bases), default=0)
        self.arity = arity or {}

    def scan(self, tex: str) -> ScanResult:
        st = _State()
        out = self._seq(parse(tex, self.arity), st, index=False, top=True)
        return ScanResult(out, st.occ, st.unknown, st.warnings)

    # -- matching

    def _match(self, base: str, scripts, allow_fixed=True):
        cands = self.by_base.get(base)
        if not cands:
            return None
        sub, sup, primes = _extract_scripts(scripts)
        best = None
        for p in cands:
            if p.sub is not None and (not allow_fixed or sub is None or sub[:len(p.sub)] != p.sub):
                continue
            if p.sup is not None and (not allow_fixed or sup is None or sup[:len(p.sup)] != p.sup):
                continue
            if p.primes and (not allow_fixed or primes != p.primes):
                continue
            if best is None or p.specificity > best.specificity:
                best = p
        return best

    def _record(self, st, pat, index, top):
        occ = Occurrence(pat.sym_id, index, False, st.bound > 0)
        st.occ.append(occ)
        if top and st.before_eq and st.depth == 0 and _at_eq_level(st):
            st.pending_lhs.append(occ)

    # -- emission

    def _seq(self, items, st, index, top=False):
        out, i, n = [], 0, len(items)
        while i < n:
            it = items[i]
            if isinstance(it, Leaf) and it.kind == "letter":
                if top:
                    st.after_not = False
                j = i + 1
                while (j < n and not items[j - 1].scripts and isinstance(items[j], Leaf)
                       and items[j].kind in ("letter", "digit")):
                    j += 1
                out.append(self._run(items[i:j], st, index, top))
                i = j
                continue
            if top:
                self._track_eq(it, st)
            out.append(self._item(it, st, index, top))
            i += 1
        return "".join(out)

    @staticmethod
    def _track_eq(it, st):
        """Follow '=' and clause separators at top level, confirming LHS symbols only when '=' follows."""
        if isinstance(it, Leaf) and it.kind == "ws":
            return
        was_not = st.after_not
        st.after_not = isinstance(it, Cmd) and it.name == "\\not"
        if isinstance(it, Cmd):
            w = it.word
            if w == "begin":
                env = it.arg(0).content.strip() if it.arg(0) is not None else ""
                st.env_stack.append(env)
                if _at_eq_level(st):
                    st.pending_lhs.clear()
                    st.before_eq, st.depth = True, 0
                return
            if w == "end":
                if st.env_stack:
                    st.env_stack.pop()
                return
        if not _at_eq_level(st):
            return
        if isinstance(it, Leaf):
            t = it.text
            if t in _OPEN:
                st.depth += 1
            elif t in _CLOSE:
                st.depth = max(0, st.depth - 1)
            elif t == "\\\\":
                st.pending_lhs.clear()
                st.before_eq, st.depth = True, 0
            elif st.depth == 0:
                if t == "=":
                    if was_not:
                        st.pending_lhs.clear()
                        st.before_eq = False
                    else:
                        _confirm_lhs(st)
                elif t == ",":
                    st.pending_lhs.clear()
                    st.before_eq = True
                elif t in _NONDEF_RELATIONS:
                    st.pending_lhs.clear()
                    st.before_eq = False
        elif isinstance(it, Cmd):
            w = it.word
            if w == "left":
                st.depth += 1
            elif w == "right":
                st.depth = max(0, st.depth - 1)
            elif ARGSPEC.get(w) == "d":
                d = it.parts[0][2].text if it.parts else ""
                st.depth += 1 if d in _OPEN else -1 if (d in _CLOSE and st.depth) else 0
            elif it.name == "\\\\":
                st.pending_lhs.clear()
                st.before_eq, st.depth = True, 0
            elif st.depth == 0:
                if it.name in _EQ_SEPARATORS:
                    st.pending_lhs.clear()
                    st.before_eq = True
                elif it.name in _RELATIONS:
                    _confirm_lhs(st)
                elif it.name in _NONDEF_RELATIONS:
                    st.pending_lhs.clear()
                    st.before_eq = False

    def _run(self, leaves, st, index, top):
        text = "".join(l.text for l in leaves)
        scripts = leaves[-1].scripts
        L = len(text)
        if text.isalpha() and L > 1 and text not in self.run_bases:
            low = text.lower()
            if low in FUNCTION_WORDS or low in ENGLISH_WORDS:
                hint = ("\\%s or \\operatorname{%s}" % (text, text) if low in FUNCTION_WORDS
                        else "\\text{%s}" % text)
                st.warnings.append("'%s' in math is read as italic letters; write %s" % (text, hint))
                return text + self._scripts(scripts, st, None, index, True)
        pieces, p = [], 0
        while p < L:
            found = None
            if text[p].isalpha():
                for q in range(min(L, p + self.max_run), p, -1):
                    if text[p:q] not in self.run_bases:
                        continue
                    pat = self._match(text[p:q], scripts if q == L else [], allow_fixed=(q == L))
                    if pat:
                        found = (q, pat)
                        break
            if found:
                pieces.append((p, found[0], found[1]))
                p = found[0]
            else:
                if pieces and pieces[-1][2] is None:
                    pieces[-1] = (pieces[-1][0], p + 1, None)
                else:
                    pieces.append((p, p + 1, None))
                p += 1
        out = []
        for a, b, pat in pieces:
            body = text[a:b]
            if pat is None:
                if any(ch.isalpha() for ch in body):
                    st.unknown.append((body, index or st.bound > 0))
            else:
                self._record(st, pat, index, top)      # before its scripts, to keep source order
            tail = self._scripts(scripts, st, pat, index, True) if b == L else ""
            out.append(body + tail if pat is None else wrap(pat.sym_id, body + tail))
        return "".join(out)

    def _scripts(self, scripts, st, pat, index, letter_base, big_op=False, integral=False):
        out = []
        for marker, ws, node in scripts:
            if marker in ("ws", "'", "lim"):
                out.append(ws)
                continue
            fixed = pat is not None and ((marker == "_" and pat.sub is not None)
                                         or (marker == "^" and pat.sup is not None))
            if fixed:
                out.append(marker + ws + src(node))
                continue
            if big_op and marker == "_":
                out.append(marker + ws + self._bound_arg(node, st, index, integral))
                continue
            sub_index = index or (marker == "_" and letter_base)
            out.append(marker + ws + self._arg(node, st, sub_index))
        return "".join(out)

    @staticmethod
    def _has_bound_sep(items) -> bool:
        for it in items:
            if isinstance(it, Leaf) and it.text in ("=",):
                return True
            if isinstance(it, Cmd) and it.name == "\\in":
                return True
        return False

    def _bound_seq(self, items, st, index):
        """Scan a big-operator subscript: bind variables before '=' / '\\in' / '\\to', leave limit
        expressions after them free (so 'K' in \\sum_{k=1}^{K} and 'N' in \\sum_{t=N-5}^{N-1} are
        free inputs while 'k' and 't' are bound)."""
        out, i, n = [], 0, len(items)
        in_bound = True
        while i < n:
            it = items[i]
            if isinstance(it, Cmd) and it.word == "substack":
                parts = [it.name]
                for role, ws, arg in it.parts:
                    if role == "m" and isinstance(arg, Group):
                        parts.append(ws + arg.open + self._bound_seq(arg.items, st, index) + arg.close)
                    else:
                        parts.append(ws + self._arg(arg, st, index) if role == "m" else ws + src(arg))
                out.append("".join(parts) + self._scripts(it.scripts, st, None, index, False))
                i += 1
                continue
            tok = it.text if isinstance(it, Leaf) else (it.name if isinstance(it, Cmd) else None)
            if tok in _BOUND_RESETS:
                in_bound = True
                out.append(self._item(it, st, index, False))
                i += 1
                continue
            if tok in _BOUND_SEPS:
                in_bound = False
                out.append(self._item(it, st, index, False))
                i += 1
                continue
            st.bound += in_bound
            try:
                if isinstance(it, Leaf) and it.kind == "letter":
                    j = i + 1
                    while (j < n and not items[j - 1].scripts and isinstance(items[j], Leaf)
                           and items[j].kind in ("letter", "digit")):
                        j += 1
                    out.append(self._run(items[i:j], st, index, False))
                    i = j
                else:
                    out.append(self._item(it, st, index, False))
                    i += 1
            finally:
                st.bound -= in_bound
        return "".join(out)

    def _bound_arg(self, node, st, index, integral):
        if isinstance(node, Group):
            if integral and not self._has_bound_sep(node.items):
                return self._item(node, st, index, False)
            return (node.open + self._bound_seq(node.items, st, index) + node.close
                    + self._scripts(node.scripts, st, None, index, False))
        if integral:
            return self._arg(node, st, index)
        st.bound += 1
        try:
            return self._arg(node, st, index)
        finally:
            st.bound -= 1

    def _arg(self, node, st, index):
        """Emit an argument; a bare token that gets wrapped needs braces to stay one argument."""
        if isinstance(node, Leaf) and node.kind == "letter":
            s = self._run([node], st, index, False)
        else:
            s = self._item(node, st, index, False)
        if not isinstance(node, Group) and s != src(node):
            s = "{" + s + "}"
        return s

    def _item(self, it, st, index, top):
        if isinstance(it, Leaf):
            if it.kind == "letter":
                return self._run([it], st, index, top)
            if it.kind == "comment":
                st.warnings.append("'%' in math starts a TeX comment and hides the rest of the "
                                   "line; write \\%")
            return it.text + self._scripts(it.scripts, st, None, index, False)
        if isinstance(it, Raw):
            return it.text + self._scripts(it.scripts, st, None, index, False)
        if isinstance(it, Group):
            return (it.open + self._seq(it.items, st, index) + it.close
                    + self._scripts(it.scripts, st, None, index, False))
        word = it.word
        big = word in BIG_OPS or it.name.lstrip("\\") in BIG_OPS
        integral = word in INTEGRAL_OPS
        if _letterlike(it):
            pat = self._match(canon_base(it), it.scripts)
            if pat:
                self._record(st, pat, index, top)
                tail = self._scripts(it.scripts, st, pat, index, not big, big_op=big, integral=integral)
                return wrap(pat.sym_id, src_base(it) + tail)
            if word in GREEK:
                st.unknown.append((it.name, index or st.bound > 0))
            if word in ACCENTS:
                # \hat\beta with only \beta declared: link the inner symbol, flag the decorated one
                st.unknown.append((src_base(it), index or st.bound > 0))
                inner = it.name + "".join(ws + (self._arg(n, st, index) if role == "m" else src(n))
                                          for role, ws, n in it.parts)
                return inner + self._scripts(it.scripts, st, None, index, True)
            tail = self._scripts(it.scripts, st, None, index, not big, big_op=big, integral=integral)
            return src_base(it) + tail
        out = [it.name]
        for role, ws, node in it.parts:
            if role == "m":
                out.append(ws + self._arg(node, st, index))
            elif role == "o":
                out.append(ws + node.open + self._seq(node.items, st, index) + node.close)
            else:
                out.append(ws + src(node))
        return "".join(out) + self._scripts(it.scripts, st, None, index, False, big_op=big, integral=integral)


def first_top_level_eq(tex: str) -> int:
    """Index of the first '=' outside braces, or -1."""
    depth = 0
    i = 0
    while i < len(tex):
        ch = tex[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "=" and depth == 0:
            return i
        i += 1
    return -1
