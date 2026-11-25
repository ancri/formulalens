"""Parse ```notation and ```macros blocks.

A notation block declares one symbol per entry:

    y[j]: log of the gap between tea and room      <- SYMBOL[INDICES]: meaning
        = \\log(T_j - T_a)                          <- definition (LaTeX, or words with $math$)
        note: falls by $k$ every minute             <- shown, not a dependency
    T[j]: temperature of the tea
        data: thermometer readings                  <- raw data: the chain ends here
    index j: reading                                <- an index: hoverable, never a dependency
    # Readings                                      <- a group heading in the glossary
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .texscan import MATH_FONTS, TEXT_CMDS, Pattern, PatternError, make_pattern

FIELDS = {"=": "formula", "def": "formula", "formula": "formula", "data": "data", "src": "data",
          "source": "data", "note": "note", "notes": "note", "is": "meaning", "meaning": "meaning",
          "desc": "meaning", "id": "id"}


@dataclass
class Diag:
    level: str          # error | warning | info
    line: int           # 1-based line in the source file, 0 if not known
    msg: str

    def __str__(self):
        where = "line %d: " % self.line if self.line else ""
        return "%s: %s%s" % (self.level, where, self.msg)


@dataclass
class Symbol:
    tex: str
    indices: list = field(default_factory=list)
    meaning: str = ""
    formula: str | None = None
    data: str | None = None
    note: str | None = None
    is_index: bool = False
    id: str = ""
    line: int = 0
    group: str | None = None
    pattern: Pattern | None = None

    @property
    def formula_is_prose(self) -> bool:
        return self.formula is not None and looks_like_prose(self.formula)


_WORDS = re.compile(r"(?<![\\A-Za-z])[A-Za-z]{2,}(?:\s+[A-Za-z]{2,}){2,}")
_UNESCAPED_DOLLAR = re.compile(r"(?<!\\)(?:\\\\)*\$")
_TEXT_OR_FONT_CMD = re.compile(
    r"\\(?:" + "|".join(sorted({k.rstrip("*") for k in (*TEXT_CMDS, *MATH_FONTS)}, key=len, reverse=True))
    + r")\*?\s*\{"
)


def _escaped(s: str, pos: int) -> bool:
    """True if the character at pos follows an odd number of backslashes."""
    n = 0
    while pos - n > 0 and s[pos - n - 1] == "\\":
        n += 1
    return n % 2 == 1


def _strip_text_cmds(s: str) -> str:
    """Remove \\text{...}, \\textrm{...}, \\mathrm{...}, etc. (with balanced braces)."""
    out, pos = [], 0
    for m in _TEXT_OR_FONT_CMD.finditer(s):
        if m.start() < pos:
            continue
        out.append(s[pos:m.start()])
        try:
            _, pos = _braced(s, m.end() - 1)
        except ValueError:
            pos = m.end()
        out.append(" ")
    out.append(s[pos:])
    return "".join(out)


def looks_like_prose(s: str, known=()) -> bool:
    """'= the same as $V$ over ...' is words; '= \\max(\\min(z, q), 0)' is LaTeX."""
    if _UNESCAPED_DOLLAR.search(s):
        return True
    stripped = _strip_text_cmds(s)
    known = set(known)
    for m in _WORDS.finditer(stripped):
        words = [w for w in m.group().split() if w not in known]
        if len(words) >= 3 and sum(len(w) >= 3 for w in words) >= 2:
            return True
    return False


def make_id(tex: str) -> str:
    s = tex.replace("^+", "_plus").replace("^-", "_minus").replace("'", "_prime")
    s = re.sub(r"\\([A-Za-z]+)", r"_\1_", s)
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")
    return s or "sym"


def _split_top(s: str, sep: str):
    """Split at the first `sep` outside {..} and [..]."""
    depth = brack = 0
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "[" and depth == 0:
            brack += 1
        elif ch == "]" and depth == 0:
            brack -= 1
        elif ch == sep and depth == 0 and brack == 0:
            return s[:i], s[i + 1:]
        i += 1
    return s, None


def _split_indices(left: str):
    left = left.strip()
    if not left.endswith("]"):
        return left, []
    depth = 0
    for k in range(len(left) - 1, -1, -1):
        ch = left[k]
        if ch == "]":
            depth += 1
        elif ch == "[":
            depth -= 1
            if depth == 0:
                inner = left[k + 1:-1]
                return left[:k].strip(), [x.strip() for x in inner.split(",") if x.strip()]
    return left, []


_FIELD = re.compile(r"(=|[A-Za-z_]+:)\s?(.*)\Z", re.S)


def parse_notation(text: str, line0: int = 1, arity: dict | None = None):
    """Return (symbols, diags). `line0` is the file line of the block's first line."""
    symbols, diags = [], []
    cur, last_field, group = None, None, None

    def err(n, msg, level="error"):
        diags.append(Diag(level, line0 + n, msg))

    for n, raw in enumerate(text.splitlines()):
        line = raw.rstrip()
        s = line.strip()
        if not s or s.startswith("%") or s.startswith("//"):
            continue
        if line[0] not in " \t":
            last_field = None
            if s.startswith("#"):
                group = s.lstrip("#").strip() or None
                cur = None
                continue
            is_index = False
            m = re.match(r"index\s+(\S.*)\Z", s)
            if m:
                is_index, s = True, m.group(1)
            left, meaning = _split_top(s, ":")
            tex, indices = _split_indices(left)
            if tex.startswith("$") and tex.endswith("$") and len(tex) > 1:
                tex = tex.strip("$").strip()
            if not tex:
                err(n, "entry has no symbol before ':'")
                cur = None
                continue
            if _split_top(tex, "=")[1] is not None:
                err(n, "'%s': put the formula on its own indented line starting with '='" % s)
                tex = _split_top(tex, "=")[0].strip()
            cur = Symbol(tex=tex, indices=indices, meaning=(meaning or "").strip(),
                         is_index=is_index, line=line0 + n, group=group)
            symbols.append(cur)
            last_field = "meaning"
            continue
        if cur is None:
            err(n, "indented line outside an entry (entries start at column 0): %r" % s)
            continue
        m = _FIELD.match(s)
        key = None
        if m:
            k = m.group(1)
            key = "=" if k == "=" else k[:-1].lower()
            if key not in FIELDS:
                if re.match(r"[a-z_]+:", k):
                    err(n, "unknown field '%s' (known: '=', data:, note:); read as text" % k, "warning")
                key = None
        if key is None:                       # continuation of the previous field
            attr = last_field or "meaning"
            prev = getattr(cur, attr) or ""
            joiner = "\n" if attr == "formula" else " "
            setattr(cur, attr, (prev + joiner + s).strip() if prev else s)
            continue
        attr = FIELDS[key]
        value = m.group(2).strip()
        if attr == "id":
            cur.id = value
            continue
        if attr == "meaning" and cur.meaning:
            cur.meaning = (cur.meaning + " " + value).strip()
        elif key == "=" and last_field == "formula" and cur.formula:
            cur.formula = (cur.formula + "\n= " + value).strip()
        elif getattr(cur, attr):
            err(n, "'%s' given twice for %s" % (key, cur.tex))
        else:
            setattr(cur, attr, value)
        last_field = attr
    return symbols, diags


def finalize(symbols, arity: dict | None = None):
    """Give every symbol an id and a pattern; report clashes. Returns diags."""
    diags = []
    seen_ids, seen_keys = {}, {}
    index_bases = set()
    for s in symbols:
        try:
            s.pattern = make_pattern(s.id or "x", s.tex, arity)
        except PatternError as e:
            diags.append(Diag("error", s.line, "'%s': %s" % (s.tex, e)))
            s.pattern = None
            continue
        if s.is_index:
            index_bases.add(s.pattern.base)
    for s in symbols:
        if s.pattern is None:
            continue
        base_id = s.id or make_id(s.tex)
        sid, k = base_id, 2
        while sid in seen_ids:
            sid = "%s_%d" % (base_id, k)
            k += 1
        if s.id and sid != s.id:
            diags.append(Diag("error", s.line, "id '%s' is already used (line %d)" % (s.id, seen_ids[s.id].line)))
        s.id = sid
        s.pattern.sym_id = sid
        seen_ids[sid] = s
        key = s.pattern.key()
        if key in seen_keys:
            o = seen_keys[key]
            diags.append(Diag("error", s.line, "'%s' is declared twice (also line %d); one glyph must "
                              "mean one thing: rename one, or give it a fixed sub/superscript" % (s.tex, o.line)))
        else:
            seen_keys[key] = s
        if (not s.indices and s.pattern.sub and len(s.pattern.sub) >= 2
                and all(x in index_bases for x in s.pattern.sub)):
            diags.append(Diag("warning", s.line, "'%s': a subscript written in the symbol is part of its "
                              "name, so this only matches '%s' exactly; for indices write %s[%s]"
                              % (s.tex, s.tex, s.pattern.base_src, ",".join(s.pattern.sub))))
        if s.formula is None and s.data is None and not s.is_index and not s.meaning:
            diags.append(Diag("warning", s.line, "'%s' has no meaning, formula or data" % s.tex))
    return diags


# ------------------------------------------------------------------------------ macros

def _braced(s: str, i: int):
    """s[i] == '{': return (content, index after the closing brace)."""
    if i >= len(s) or s[i] != "{":
        raise ValueError("expected '{'")
    depth = 0
    for k in range(i, len(s)):
        ch = s[k]
        if ch == "{" and not _escaped(s, k):
            depth += 1
        elif ch == "}" and not _escaped(s, k):
            depth -= 1
            if depth == 0:
                return s[i + 1:k], k + 1
    raise ValueError("unbalanced braces")


def _bracketed(s: str, i: int):
    """s[i] == '[': return (content, index after the closing bracket)."""
    if i >= len(s) or s[i] != "[":
        raise ValueError("expected '['")
    depth = 0
    for k in range(i + 1, len(s)):
        ch = s[k]
        if ch == "{" and not _escaped(s, k):
            depth += 1
        elif ch == "}" and not _escaped(s, k):
            depth = max(0, depth - 1)
        elif ch == "]" and depth == 0 and not _escaped(s, k):
            return s[i + 1:k], k + 1
    raise ValueError("unbalanced brackets")


_NEWCMD = re.compile(r"\\(?:re)?newcommand\*?\s*(?:\{\s*\\([A-Za-z]+)\s*\}|\\([A-Za-z]+))\s*(?:\[(\d)\])?\s*")
_DEF = re.compile(r"\\def\s*\\([A-Za-z]+)\s*((?:#\d)*)\s*")
_DMO = re.compile(r"\\DeclareMathOperator(\*?)\s*\{\s*\\([A-Za-z]+)\s*\}\s*")
_TEX_COMMENT = re.compile(r"(?<!\\)((?:\\\\)*)%[^\n]*")


def parse_macros(text: str, line0: int = 1):
    """\\newcommand, \\def and \\DeclareMathOperator lines -> ({'\\\\Var': body}, {name: nargs}, diags)."""
    clean = _TEX_COMMENT.sub(r"\1", text)
    macros, arity, diags = {}, {}, []
    pos = 0
    while True:
        m = None
        for rx in (_NEWCMD, _DEF, _DMO):
            mm = rx.search(clean, pos)
            if mm and (m is None or mm.start() < m.start()):
                m = mm
        if m is None:
            break
        line = line0 + clean.count("\n", 0, m.start())
        try:
            if m.re is _NEWCMD:
                name, nargs = m.group(1) or m.group(2), int(m.group(3) or 0)
                body_pos = m.end()
                if m.group(3) is not None and body_pos < len(clean) and clean[body_pos] == "[":
                    _, body_pos = _bracketed(clean, body_pos)
                    while body_pos < len(clean) and clean[body_pos].isspace():
                        body_pos += 1
                    diags.append(Diag("warning", line, "macro '\\%s': optional default argument is not "
                                      "supported by KaTeX" % name))
                body, pos = _braced(clean, body_pos)
            elif m.re is _DEF:
                name, nargs = m.group(1), len(m.group(2)) // 2
                body, pos = _braced(clean, m.end())
            else:
                name, nargs = m.group(2), 0
                op, pos = _braced(clean, m.end())
                body = "\\operatorname%s{%s}" % (m.group(1), op)
        except (ValueError, IndexError):
            diags.append(Diag("error", line, "macro definition with unbalanced braces"))
            break
        macros["\\" + name] = body
        arity[name] = nargs
    if not macros and not diags and clean.strip():
        diags.append(Diag("warning", line0, "macros block has no \\newcommand, \\def or \\DeclareMathOperator"))
    return macros, arity, diags
