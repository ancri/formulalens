"""Markdown with LaTeX math and a notation block -> one self-contained HTML page."""

from __future__ import annotations

import base64
import html
import json
import mimetypes
import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from urllib.parse import unquote

import yaml
from markdown_it import MarkdownIt
from markdown_it.common.utils import isWhiteSpace
from mdit_py_plugins.attrs import attrs_plugin
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.front_matter import front_matter_plugin

from . import __version__
from .notation import Diag, finalize, looks_like_prose, parse_macros, parse_notation
from .texscan import Matcher

KATEX_VERSION = "0.19.1"
KATEX_CDN = "https://cdn.jsdelivr.net/npm/katex@%s/dist" % KATEX_VERSION

# a short name with a sub/superscript (x_t, GDP_t, T_a, R^2) or a math command, in prose
_LOOSE_MATH = re.compile(
    r"(?<![\w\\])[A-Za-z]{1,4}[_^](?:\{[^{}\s]*\}|[A-Za-z0-9+\-])(?![\w{])"
    r"|\\(?:frac|sum|prod|hat|bar|tilde|sqrt|alpha|beta|gamma|delta|epsilon|varepsilon|theta|kappa"
    r"|lambda|mu|sigma|rho|tau|pi|phi|omega|le|ge|cdot|times|mathrm|mathbb)\b")
# a $...$ pair left in text, and contents that look like math rather than prices
_STRAY_MATH = re.compile(r"(?<!\$)\$(?!\$)([^$\n]{1,80}?)\$(?!\$)")
_MATHY = re.compile(r"\\[A-Za-z]|[_^]|^\s*[A-Za-z]{1,4}\s*$")


@dataclass
class Result:
    html: str
    diags: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    formulas: list = field(default_factory=list)     # (line, tex, display) for an external KaTeX check
    macros: dict = field(default_factory=dict)

    @property
    def errors(self):
        return [d for d in self.diags if d.level == "error"]


def _asset(name: str) -> str:
    return resources.files("formulalens").joinpath(name).read_text(encoding="utf-8")


def _asset_bytes(name: str) -> bytes:
    return resources.files("formulalens").joinpath(name).read_bytes()


def _slug(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text.lower()).strip()
    return re.sub(r"[\s_-]+", "-", s) or "section"


def _dashes(state):
    """'--' and '---' in prose become en and em dashes (markdown-it's replacements rule would
    also turn '(c)' into a copyright sign, which enumerations in reports do not want)."""
    def walk(children):
        for c in children or []:
            if c.type == "text" and "--" in c.content:
                c.content = c.content.replace("---", "—").replace("--", "–")
            if c.children:
                walk(c.children)

    for tok in state.tokens:
        if tok.type == "inline" and tok.children:
            walk(tok.children)


def _escaped(src: str, pos: int) -> bool:
    """True if the character at pos follows an odd number of backslashes."""
    n = 0
    while pos - n > 0 and src[pos - n - 1] == "\\":
        n += 1
    return n % 2 == 1


_OPEN_PREFIX = "([/—–“‘\"'"


def _skip_code_span(src: str, pos: int, limit: int) -> int | None:
    """If src[pos] opens a balanced backtick code span before limit, return index after it."""
    j = pos
    while j < limit and src[j] == "`":
        j += 1
    ticks = src[pos:j]
    k = j
    while True:
        k = src.find(ticks, k, limit)
        if k < 0:
            return None
        after = k + len(ticks)
        if (k == j or src[k - 1] != "`") and (after >= limit or src[after] != "`"):
            return after
        k = after


def _math_inline_dollar(allow_space: bool, allow_digits: bool, allow_double: bool):
    """The inline rule of mdit-py-plugins' dollarmath (0.7.0), with its look-behinds kept inside
    the source, bounded by state.posMax, skipping code spans, and refusing to pair a currency '$'
    with an opening '$' preceded by '(' or '/' or across a Markdown link."""

    def rule(state, silent):
        src, start, limit = state.src, state.pos, state.posMax
        if start >= limit or src[start] != "$":
            return False
        if not allow_space and (start + 1 >= limit or isWhiteSpace(ord(src[start + 1]))):
            return False
        if not allow_digits and start > 0 and src[start - 1].isdigit():
            return False
        if _escaped(src, start) or start + 1 >= limit:
            return False
        is_double = allow_double and src[start + 1] == "$"
        pos = start + 1 + is_double
        while True:
            end = src.find("$", pos, limit)
            if end < 0:
                return False
            if not is_double:
                tick = src.find("`", pos, end)
                if tick >= 0 and not _escaped(src, tick):
                    after = _skip_code_span(src, tick, limit)
                    if after is not None:
                        pos = after
                        continue
            if _escaped(src, end):
                pos = end + 1
                continue
            if is_double:
                if end + 1 >= limit:
                    return False
                if src[end + 1] != "$":
                    pos = end + 1
                    continue
                end += 1
            break
        if not allow_space and isWhiteSpace(ord(src[end - 1])):
            return False
        if not allow_digits and end + 1 < limit and src[end + 1].isdigit():
            return False
        if not is_double:
            if "](" in src[start + 1:end]:
                return False
            if (src[end - 1] in _OPEN_PREFIX and end + 1 < limit
                    and (src[end + 1].isalpha() or src[end + 1] == "\\")):
                return False
        text = src[start + 2:end - 1] if is_double else src[start + 1:end]
        if not text:
            return False
        if not silent:
            token = state.push("math_inline_double" if is_double else "math_inline", "math", 0)
            token.content = text
            token.markup = "$$" if is_double else "$"
        state.pos = end + 1
        return True

    return rule


_DOLLAR_EQNO_REV = re.compile(r"^\s*\)([^)$\r\n]+?)\(\s*\${2}")


def _math_block_dollar(allow_labels: bool = True, allow_blank_lines: bool = True):
    """Block $$...$$ rule: rejects single lines with multiple $$...$$ spans (so inline rules handle
    '$$x$$ and $$y$$'), honours silent=True, and can interrupt a paragraph."""

    def rule(state, startLine, endLine, silent):
        if state.sCount[startLine] - state.blkIndent >= 4:
            return False
        startPos = state.bMarks[startLine] + state.tShift[startLine]
        end = state.eMarks[startLine]
        if startPos + 2 > end or state.src[startPos:startPos + 2] != "$$":
            return False
        nextLine, label, have_end = startLine, None, False
        line_text = state.src[startPos:end]
        stripped = line_text.strip()
        if len(stripped) > 3:
            if stripped.endswith("$$"):
                if "$$" in stripped[2:-2]:
                    return False
                have_end = True
                end = end - 2 - (len(line_text) - len(line_text.rstrip()))
            else:
                trailing_close = "$$" in line_text[2:]
                if allow_labels:
                    eqno = _DOLLAR_EQNO_REV.match(line_text[::-1])
                    if eqno:
                        if "$$" in line_text[2:len(line_text) - eqno.end()]:
                            return False
                        have_end = True
                        label = eqno.group(1)[::-1]
                        end = end - eqno.end()
                    elif trailing_close:
                        return False
                elif trailing_close:
                    return False
        if not have_end:
            while True:
                nextLine += 1
                if nextLine >= endLine:
                    break
                s = state.bMarks[nextLine] + state.tShift[nextLine]
                end = state.eMarks[nextLine]
                lt = state.src[s:end]
                if lt.strip().endswith("$$"):
                    have_end = True
                    end = end - 2 - (len(lt) - len(lt.rstrip()))
                    break
                if lt.strip() == "" and not allow_blank_lines:
                    break
                if allow_labels:
                    eqno = _DOLLAR_EQNO_REV.match(lt[::-1])
                    if eqno:
                        have_end = True
                        label = eqno.group(1)[::-1]
                        end = end - eqno.end()
                        break
        if not have_end:
            return False
        if silent:
            return True
        state.line = nextLine + 1
        token = state.push("math_block_label" if label else "math_block", "math", 0)
        token.block = True
        if startLine == nextLine:
            content = state.src[startPos + 2:end]
        else:
            parts = [state.src[startPos + 2:state.eMarks[startLine]], "\n"]
            for ln in range(startLine + 1, nextLine):
                parts.append(state.src[state.bMarks[ln]:state.eMarks[ln]])
                parts.append("\n")
            parts.append(state.src[state.bMarks[nextLine]:end])
            content = "".join(parts)
        token.content = content
        token.markup = "$$"
        token.map = [startLine, state.line]
        if label:
            token.info = re.sub(r"\s+", "-", label)
        return True

    return rule


# one item of Pandoc's attribute list, {#id .class key=value}: a bare value holds any character
# but a space or '}', and quoted parts may hold those too
_ATTR_NAME = r"[A-Za-z][\w:.-]*"
_ATTR_ITEM = re.compile(r"#(%s)|\.(%s)|(%s)=((?:\"[^\"]*\"|'[^']*'|[^\s}\"'])+)" % ((_ATTR_NAME,) * 3))


def _image_attrs(state, silent):
    """{width=80%} after an image, read as Pandoc reads it. mdit-py-plugins' attrs rule follows
    Djot, where a bare value is letters and digits only and '%' opens a comment, so it gave up
    on these and the braces printed as text."""
    src, pos = state.src, state.pos
    if src[pos] != "{" or state.pending or not state.tokens or state.tokens[-1].type != "image":
        return False
    i, items = pos + 1, []
    while True:
        while i < len(src) and src[i] in " \t\n":
            i += 1
        if i >= len(src):
            return False
        if src[i] == "}":
            break
        m = _ATTR_ITEM.match(src, i)
        if not m:
            return False
        items.append(m)
        i = m.end()
    if not silent:
        tok, classes = state.tokens[-1], []
        for m in items:
            ident, cls, key, val = m.groups()
            if ident:
                tok.attrSet("id", ident)
            elif cls:
                classes.append(cls)
            elif key.lower() not in ("src", "alt") and not key.lower().startswith("on"):
                tok.attrSet(key, re.sub(r"\"([^\"]*)\"|'([^']*)'", lambda q: q.group(1) or q.group(2) or "", val))
        if classes:
            tok.attrSet("class", " ".join(classes))
    state.pos = i + 1
    return True


def _figures(state):
    """A paragraph that holds one image with a caption and nothing else is a figure, as in
    Pandoc: the image's alt text, math included, is printed under it."""
    toks = state.tokens
    for p, inline, close in zip(toks, toks[1:], toks[2:]):
        if (p.type == "paragraph_open" and not p.hidden and close.type == "paragraph_close"
                and inline.type == "inline" and inline.children and len(inline.children) == 1
                and inline.children[0].type == "image" and inline.children[0].children):
            p.meta["fl_figure"] = close.meta["fl_figure"] = True
            inline.children[0].meta["fl_caption"] = True


def _paragraph(renderer, tokens, idx, options, env):
    tok = tokens[idx]
    if tok.meta.get("fl_figure"):
        return '<figure class="fl-figure">\n' if tok.nesting == 1 else "</figure>\n"
    return renderer.renderToken(tokens, idx, options, env)


class Builder:
    def __init__(self, text: str, path: str | Path | None = None, *, cdn: bool = False,
                 embed_images: bool = True):
        self.text = text
        self.path = Path(path) if path else None
        self.base_dir = self.path.parent if self.path else Path.cwd()
        self.cdn, self.embed_images = cdn, embed_images
        self.diags: list[Diag] = []
        self.symbols, self.by_id = [], {}
        self.macros, self.arity = {}, {}
        self.matcher = Matcher([])
        self.meta = {}
        self.math_n = 0
        self.section = ("", "", "")             # (id, label, title)
        self.ctx = None                          # None = document; else ('field', sym, kind) / ('glossary',)
        self.first, self.defined, self.sections = {}, {}, {}
        self.defined_inline = {}
        self.math_section = {}                   # math id -> (section label, title)
        self.used_in_doc = set()
        self.doc_unknown = {}                    # ident -> [count, first line, index only]
        self.heading_ids = set()
        self.formulas = []
        self.sym_html = {}
        self.n_links = 0
        self.uses, self.plain_uses = {}, {}      # symbol -> occurrences; outside subscripts and limits
        self.block_symbols = {}                  # id(fence tok) -> symbols declared in that block
        self.fn_section = {}                     # footnote id -> section where it is referenced
        self._saved_section = None

    # ------------------------------------------------------------------ pipeline

    def build(self) -> Result:
        md = self._md()
        env = {}
        tokens = md.parse(self.text, env)
        self._annotate_lines(tokens)
        self._front_matter(tokens)
        self._collect_blocks(tokens)
        self._prepare_symbols(md, env)
        body = md.renderer.render(tokens, md.options, env)
        self._lint_text(tokens)
        self._lint()
        page = self._page(body)
        stats = {"symbols": len(self.symbols), "formulas": self.math_n, "links": self.n_links}
        return Result(page, self.diags, stats, self.formulas, self.macros)

    def _md(self):
        md = (MarkdownIt("commonmark", {"html": True, "typographer": True})
              .enable(["table", "strikethrough", "smartquotes"])
              .use(front_matter_plugin)
              .use(dollarmath_plugin, allow_labels=True, allow_space=False, allow_digits=False,
                   double_inline=True)
              .use(footnote_plugin)
              .use(attrs_plugin))
        md.inline.ruler.at("math_inline", _math_inline_dollar(allow_space=False, allow_digits=False,
                                                              allow_double=True))
        md.block.ruler.at("math_block", _math_block_dollar(allow_labels=True, allow_blank_lines=True),
                          {"alt": ["paragraph", "reference", "blockquote", "list"]})
        md.inline.ruler.before("attr", "fl_image_attrs", _image_attrs)
        md.core.ruler.push("fl_dashes", _dashes)
        md.core.ruler.push("fl_figures", _figures)
        self._default_fence = md.renderer.rules["fence"]
        self._default_fn_ref = md.renderer.rules["footnote_ref"]
        self._default_fn_open = md.renderer.rules["footnote_open"]
        self._default_fn_close = md.renderer.rules["footnote_close"]
        for name, fn in [("math_inline", self._r_math_inline), ("math_inline_double", self._r_math_double),
                         ("math_block", self._r_math_block), ("math_block_label", self._r_math_block),
                         ("fence", self._r_fence), ("heading_open", self._r_heading_open),
                         ("footnote_ref", self._r_footnote_ref), ("footnote_open", self._r_footnote_open),
                         ("footnote_close", self._r_footnote_close),
                         ("front_matter", lambda *a: "")]:
            md.add_render_rule(name, fn)
        # plain functions are bound to the renderer, so these receive it first
        md.add_render_rule("paragraph_open", _paragraph)
        md.add_render_rule("paragraph_close", _paragraph)
        md.add_render_rule("image", lambda renderer, *a: self._r_image(renderer, *a))
        return md

    @staticmethod
    def _annotate_lines(tokens):
        for tok in tokens:
            line = tok.map[0] + 1 if tok.map else 0
            tok.meta["line"] = line
            for c in tok.children or []:
                c.meta["line"] = line
                for g in c.children or []:          # an image's caption
                    g.meta["line"] = line

    def _front_matter(self, tokens):
        for tok in tokens:
            if tok.type == "front_matter":
                try:
                    meta = yaml.safe_load(tok.content) or {}
                    self.meta = meta if isinstance(meta, dict) else {}
                except yaml.YAMLError as e:
                    self.diags.append(Diag("error", 1, "front matter is not valid YAML: %s" % e))
                break
        macros = self.meta.get("macros") or {}
        if isinstance(macros, dict):
            for k, v in macros.items():
                name = str(k).lstrip("\\")
                self.macros["\\" + name] = str(v)
                self.arity[name] = max([int(d) for d in re.findall(r"#(\d)", str(v))] or [0])

    def _collect_blocks(self, tokens):
        blocks = []
        for tok in tokens:
            if tok.type != "fence":
                continue
            info = tok.info.split()
            lang = info[0] if info else ""
            line0 = tok.meta["line"] + 1
            if lang == "macros":
                m, a, d = parse_macros(tok.content, line0)
                self.macros.update(m)
                self.arity.update(a)
                self.diags += d
            elif lang == "notation":
                blocks.append((tok, line0))
        for tok, line0 in blocks:
            syms, d = parse_notation(tok.content, line0, self.arity)
            self.symbols += syms
            self.diags += d
            self.block_symbols[id(tok)] = syms
        self.diags += finalize(self.symbols, self.arity)
        self.symbols = [s for s in self.symbols if s.pattern is not None]
        for k, syms in self.block_symbols.items():
            self.block_symbols[k] = [s for s in syms if s.pattern is not None]
        self.by_id = {s.id: s for s in self.symbols}
        self.matcher = Matcher([s.pattern for s in self.symbols], self.arity)

    # ------------------------------------------------------------------ symbols

    @staticmethod
    def _field_env(env):
        """The document's env without its footnotes. markdown-it's footnote rule appends the
        footnote list to every render that sees it, so each symbol field would end with it."""
        return {k: v for k, v in env.items() if k != "footnotes"}

    def _is_prose_formula(self, s) -> bool:
        return s.formula is not None and looks_like_prose(s.formula, self.matcher.run_bases)

    def _has_own_lhs(self, formula: str, sym_id: str) -> bool:
        """True when `formula` opens with `sym_id = ...` (not a trailing '= 0' or 't = 1')."""
        depth = 0
        i, n = 0, len(formula)
        eq = -1
        while i < n:
            ch = formula[i]
            if ch == "\\":
                m = re.match(r"\\(?:quad|qquad|cr|newline|implies|iff|Rightarrow|Leftrightarrow)\b|\\\\",
                             formula[i:])
                if m and depth == 0:
                    return False
                if i + 1 < n and formula[i + 1].isalpha():
                    j = i + 2
                    while j < n and formula[j].isalpha():
                        j += 1
                    i = j
                else:
                    i += 2
                continue
            if ch in "{([":
                depth += 1
            elif ch in "})]":
                depth = max(0, depth - 1)
            elif depth == 0:
                if ch in ",+-<>":
                    return False
                if ch == "=":
                    eq = i
                    break
            i += 1
        if eq <= 0:
            return False
        left = self.matcher.scan(formula[:eq + 1])
        return ([o.sym_id for o in left.occurrences if o.lhs] == [sym_id]
                and not any(not in_idx for _, in_idx in left.unknown))

    def _prepare_symbols(self, md, env):
        for s in self.symbols:
            lhs = s.pattern.lhs(s.indices)
            info = {"lhs": lhs, "index": s.is_index, "deps": [], "def": None, "defSrc": None, "defHtml": None,
                    "meaning": "", "note": "", "data": "", "group": s.group or ""}
            self._deps = []
            is_prose = self._is_prose_formula(s)
            if s.formula is not None:
                self.ctx = ("field", s, "formula")
                if is_prose:
                    info["defHtml"] = md.renderInline(s.formula, self._field_env(env))
                else:
                    res = self._scan(s.formula, s.line)
                    full = self._has_own_lhs(s.formula, s.id)
                    info["def"] = res.tex if full else "%s = %s" % (lhs, res.tex)
                    info["defSrc"] = s.formula if full else "%s = %s" % (lhs, s.formula)
                    self.formulas.append((s.line, info["def"], False))
            self.formulas.append((s.line, lhs, False))
            for kind in ("formula", "meaning", "note", "data"):
                text = getattr(s, kind)
                if text and (kind != "formula" or is_prose):
                    self._loose_math(text, s.line, "the entry for %s" % s.tex)
            for kind in ("meaning", "note", "data"):
                text = getattr(s, kind)
                if text:
                    self.ctx = ("field", s, kind)
                    info[kind] = md.renderInline(text, self._field_env(env))
            self.ctx = None
            info["deps"] = list(dict.fromkeys(self._deps))
            self.sym_html[s.id] = info

    # ------------------------------------------------------------------ math

    def _scan(self, tex, line):
        res = self.matcher.scan(tex)
        ctx = self.ctx
        if not (ctx and ctx[0] == "glossary"):
            for o in res.occurrences:
                self.uses[o.sym_id] = self.uses.get(o.sym_id, 0) + 1
                if not (o.in_index or o.bound):
                    self.plain_uses[o.sym_id] = self.plain_uses.get(o.sym_id, 0) + 1
        for w in res.warnings:
            self.diags.append(Diag("warning", line, w))
        if ctx and ctx[0] == "field":
            sym, kind = ctx[1], ctx[2]
            for o in res.occurrences:
                if kind == "formula" and not o.in_index and not o.bound and o.sym_id != sym.id \
                        and not self.by_id[o.sym_id].is_index:
                    self._deps.append(o.sym_id)
            for ident, in_index in res.unknown:
                if not in_index:
                    self.diags.append(Diag("warning", line, "in the entry for %s: '%s' is not a "
                                           "declared symbol" % (sym.tex, ident)))
        return res

    def _math(self, tex, display, line, label=None):
        if not line and self.ctx:
            line = self.ctx[1].line if self.ctx[0] == "field" else 1
        res = self._scan(tex, line)
        out = res.tex + ("\\tag{%s}" % label if label else "")
        cls = "fl-math fl-display" if display else "fl-math"
        attrs = ""
        self.formulas.append((line, out, bool(display)))
        if self.ctx is None:
            self.math_n += 1
            mid = "fl-m%d" % self.math_n
            attrs = ' id="%s"' % mid
            self.math_section[mid] = (self.section[1], self.section[2])
            # 'x = 0.5' inline reports a value; only display math or a formula defines
            value_report = not display and re.fullmatch(r"[^=]*=\s*[-+]?\s*[\d.,]+\s*(\\%)?\s*", tex)
            self._note_doc(res, mid, line, "display" if display else ("" if value_report else "inline"))
        self.n_links += len(res.occurrences)
        tag = "div" if display == "block" else "span"
        # data-tex keeps the source as written, for copy and paste (the rendered tex carries links)
        return '<%s class="%s"%s data-tex="%s">%s</%s>' % (
            tag, cls, attrs, html.escape(tex.strip()), html.escape(out, quote=False), tag)

    def _note_doc(self, res, mid, line, defines):
        sec_id, label, title = self.section
        for o in res.occurrences:
            sid = o.sym_id
            self.used_in_doc.add(sid)
            self.first.setdefault(sid, mid)
            if o.lhs and defines == "display":
                self.defined.setdefault(sid, mid)
            elif o.lhs and defines == "inline":
                self.defined_inline.setdefault(sid, mid)
            secs = self.sections.setdefault(sid, [])
            if not any(x[0] == sec_id for x in secs):
                secs.append((sec_id, label, mid, title))
        for ident, in_index in res.unknown:
            u = self.doc_unknown.setdefault(ident, [0, line, True])
            u[0] += 1
            u[2] = u[2] and in_index

    def _r_math_inline(self, tokens, idx, options, env):
        return self._math(tokens[idx].content, False, tokens[idx].meta.get("line", 0))

    def _r_math_double(self, tokens, idx, options, env):
        return self._math(tokens[idx].content, True, tokens[idx].meta.get("line", 0))

    def _r_math_block(self, tokens, idx, options, env):
        tok = tokens[idx]
        label = tok.info.strip() if tok.type == "math_block_label" else None
        return self._math(tok.content, "block", tok.meta.get("line", 0), label) + "\n"

    # ------------------------------------------------------------------ other blocks

    def _r_heading_open(self, tokens, idx, options, env):
        tok = tokens[idx]
        inline = tokens[idx + 1] if idx + 1 < len(tokens) else None
        title = ""
        if inline is not None and inline.children:
            title = "".join(c.content for c in inline.children
                            if c.type in ("text", "code_inline", "math_inline", "math_inline_double"))
        elif inline is not None:
            title = inline.content
        title = title.strip()
        hid = tok.attrGet("id") or _slug(title)
        base, k = hid, 2
        while hid in self.heading_ids:
            hid = "%s-%d" % (base, k)
            k += 1
        self.heading_ids.add(hid)
        m = re.match(r"(?:Section\s+)?(\d+(?:\.\d+)*)\.?\s", title)
        label = "§" + m.group(1) if m else (title if len(title) <= 22 else title[:20].rstrip() + "…")
        if tok.tag in ("h1", "h2", "h3"):
            self.section = (hid, label, title)
        return '<%s id="%s">' % (tok.tag, html.escape(hid))

    def _r_footnote_ref(self, tokens, idx, options, env):
        fid = tokens[idx].meta.get("id")
        if fid is not None:
            self.fn_section.setdefault(fid, self.section)
        return self._default_fn_ref(tokens, idx, options, env)

    def _r_footnote_open(self, tokens, idx, options, env):
        self._saved_section = self.section
        fid = tokens[idx].meta.get("id")
        self.section = self.fn_section.get(fid, ("", "", ""))
        return self._default_fn_open(tokens, idx, options, env)

    def _r_footnote_close(self, tokens, idx, options, env):
        if self._saved_section is not None:
            self.section = self._saved_section
            self._saved_section = None
        return self._default_fn_close(tokens, idx, options, env)

    def _r_fence(self, tokens, idx, options, env):
        tok = tokens[idx]
        info = tok.info.split()
        lang = info[0] if info else ""
        if lang == "macros":
            return ""
        if lang == "notation":
            if "hidden" in info[1:]:
                return ""
            syms = self.block_symbols.get(id(tok), self.symbols)
            return self._glossary(syms) if syms else ""
        return self._default_fence(tokens, idx, options, env)

    def _glossary(self, symbols=None):
        rows, group = [], None
        for s in (self.symbols if symbols is None else symbols):
            info = self.sym_html[s.id]
            if s.group != group and s.group:
                rows.append('<tr class="fl-gl-group"><td colspan="3">%s</td></tr>' % html.escape(s.group))
            group = s.group
            badge = ('<span class="fl-badge fl-badge-index">index</span> ' if s.is_index else "")
            mean = badge + info["meaning"]
            parts = []
            if info["def"]:
                parts.append('<span class="fl-math" data-tex="%s">%s</span>'
                             % (html.escape(info["defSrc"]), html.escape(info["def"], quote=False)))
            elif info["defHtml"]:
                parts.append('<span class="fl-gl-prose">%s</span>' % info["defHtml"])
            if info["data"]:
                parts.append('<span class="fl-badge">data</span> %s' % info["data"])
            if info["note"]:
                parts.append('<span class="fl-gl-note">%s</span>' % info["note"])
            rows.append('<tr id="fl-sym-%s"><td class="fl-gl-sym"><span class="fl-math" data-tex="%s">%s</span></td>'
                        '<td class="fl-gl-mean">%s</td><td class="fl-gl-def">%s</td></tr>'
                        % (s.id, html.escape(info["lhs"]), html.escape(info["lhs"], quote=False), mean,
                           "<br>".join(parts)))
        return ('<table class="fl-glossary"><thead><tr><th>symbol</th><th>meaning</th>'
                '<th>definition</th></tr></thead><tbody>%s</tbody></table>\n' % "\n".join(rows))

    def _r_image(self, renderer, tokens, idx, options, env):
        tok = tokens[idx]
        src_ = tok.attrGet("src") or ""
        alt = "".join(c.content for c in (tok.children or []))
        style = []
        for k in ("width", "height"):
            v = tok.attrGet(k)
            if v:
                style.append("%s:%s" % (k, v if not str(v).isdigit() else str(v) + "px"))
        if self.embed_images and not re.match(r"(?:[a-z][a-z0-9+.-]*:|//)", src_, re.I):
            p = (self.base_dir / src_).resolve()
            if not p.is_file():
                p = (self.base_dir / unquote(src_)).resolve()
            if p.is_file():
                mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                src_ = "data:%s;base64,%s" % (mime, base64.b64encode(p.read_bytes()).decode())
            else:
                self.diags.append(Diag("warning", tok.meta.get("line", 0), "image not found: %s" % src_))
        title = tok.attrGet("title")
        named = "".join(' %s="%s"' % (k, html.escape(str(tok.attrGet(k)))) for k in ("id", "class")
                        if tok.attrGet(k))
        out = '<img src="%s" alt="%s"%s%s%s>' % (
            html.escape(src_), html.escape(alt), named,
            ' style="%s"' % html.escape(";".join(style)) if style else "",
            ' title="%s"' % html.escape(title) if title else "")
        if tok.meta.get("fl_caption"):
            out += "\n<figcaption>%s</figcaption>" % renderer.renderInline(tok.children, options, env)
        return out

    # ------------------------------------------------------------------ lint

    def _loose_math(self, text, line, where):
        """'GDP_t' or '\\alpha' typed in prose, outside dollars, prints as it was typed."""
        bare = re.sub(r"\$\$.*?\$\$|\$[^$]*\$|`[^`]*`", " ", text, flags=re.S)
        m = _LOOSE_MATH.search(bare)
        if m:
            self.diags.append(Diag("warning", line, "%s: '%s' looks like math outside $...$; it prints "
                                   "as typed and is not linked" % (where, m.group())))

    def _stray_math(self, tok, text, line):
        """'$ x$' or '2$\\times$' stays text under the dollar rules (no space just inside a $, no
        digit right outside one) and prints with its dollars. Skipped where the source escapes a
        dollar, since '\\$x\\$' is meant to print as typed."""
        if "\\$" in tok.content:
            return
        for m in _STRAY_MATH.finditer(text):
            if _MATHY.search(m.group(1)):
                self.diags.append(Diag("warning", line, "text: '%s' is not read as math: a space just inside "
                                       "a $, or a digit right outside one, keeps it as text, and it prints "
                                       "with its dollars" % m.group()))

    def _lint_text(self, tokens):
        for tok in tokens:
            if tok.type == "inline":
                line = tok.meta.get("line", 0)
                text = " ".join(c.content for c in tok.children or [] if c.type == "text")
                if text:
                    self._stray_math(tok, text, line)
                    self._loose_math(text, line, "text")
                kids = tok.children or []
                for c in kids:
                    if c.type == "image" and c.meta.get("fl_caption") and c.children:
                        cap = " ".join(g.content for g in c.children if g.type == "text")
                        if cap:
                            self._stray_math(tok, cap, line)
                            self._loose_math(cap, line, "text")
                for a, b in zip(kids, kids[1:]):
                    if a.type == "image" and b.type == "text" and b.content.startswith("{"):
                        typed = b.content.split("}")[0][:40] + "}"
                        self.diags.append(Diag("warning", line, "text: '%s' after an image is not read as "
                                               "attributes and prints as typed; write them as Pandoc does, "
                                               "e.g. {width=80%%}" % typed))

    def _lint(self):
        used_by_defs = {d for i in self.sym_html.values() for d in i["deps"]}
        for s in self.symbols:
            if not s.is_index and self.uses.get(s.id) and not self.plain_uses.get(s.id):
                self.diags.append(Diag("warning", s.line, "'%s' only appears in subscripts or in the limits "
                                       "of sums, where it never counts as an input; if it is an index, "
                                       "declare it as 'index %s: ...'" % (s.tex, s.tex)))
        for s in self.symbols:
            if s.id not in self.used_in_doc and s.id not in used_by_defs and not s.is_index:
                self.diags.append(Diag("warning", s.line, "'%s' is declared but never used" % s.tex))
        for ident, (count, line, index_only) in sorted(self.doc_unknown.items(), key=lambda kv: kv[1][1]):
            level = "info" if index_only else "warning"
            where = "only in subscripts, " if index_only else ""
            self.diags.append(Diag(level, line, "'%s' appears in math (%s%d×) but is not declared"
                                   % (ident, where, count)))
        ends = [s for s in self.symbols if not s.is_index and not self.sym_html[s.id]["deps"]
                and s.data is None and (s.formula is None or self._is_prose_formula(s))]
        if ends:
            self.diags.append(Diag("info", 0, "definition chains end without data: at " + ", ".join(
                "%s (line %d)" % (s.tex, s.line) for s in ends)))
        self._cycles()

    def _cycles(self):
        state = {}

        def visit(sid, path):
            state[sid] = 1
            for d in self.sym_html[sid]["deps"]:
                if state.get(d) == 1:
                    cyc = path[path.index(d):] + [d]
                    self.diags.append(Diag("warning", self.by_id[d].line, "definition cycle: " + " → ".join(
                        self.by_id[x].tex for x in cyc)))
                elif d not in state:
                    visit(d, path + [d])
            state[sid] = 2

        for s in self.symbols:
            if s.id not in state:
                visit(s.id, [s.id])

    # ------------------------------------------------------------------ page

    def _payload(self):
        out = {}
        for s in self.symbols:
            info = dict(self.sym_html[s.id])
            mid = self.defined.get(s.id) or self.defined_inline.get(s.id) or self.first.get(s.id)
            if mid:
                kind = "defined" if (s.id in self.defined or s.id in self.defined_inline) else "first used"
                label, title = self.math_section.get(mid, ("", ""))
                info["where"] = {"href": "#" + mid, "kind": kind, "label": label, "title": title}
            info["uses"] = [[lab, "#" + m, t] for _, lab, m, t in self.sections.get(s.id, []) if lab]
            info["tex"] = s.tex
            out[s.id] = info
        return {"symbols": out, "macros": self.macros, "version": __version__}

    def _katex_css(self):
        css = _asset("vendor/katex/katex.min.css")

        def font(m):
            data = base64.b64encode(_asset_bytes("vendor/katex/fonts/%s.woff2" % m.group(1))).decode()
            return 'src:url(data:font/woff2;base64,%s) format("woff2")' % data

        return re.sub(r'src:url\(fonts/([^)]+)\.woff2\) format\("woff2"\)(?:,url\([^)]*\) format\("[a-z]+"\))*',
                      font, css)

    def _page(self, body):
        title = str(self.meta.get("title") or "")
        head_title = re.sub(r"<[^>]+>|\$", "", title) or (self.path.stem if self.path else "formulalens")
        hdr = []
        if title:
            hdr.append('<h1 class="fl-title">%s</h1>' % self._inline(title))
        for key in ("subtitle", "author", "date"):
            if self.meta.get(key):
                hdr.append('<p class="fl-%s">%s</p>' % (key, self._inline(str(self.meta[key]))))
        header = '<header class="fl-header">%s</header>\n' % "\n".join(hdr) if hdr else ""
        data = json.dumps(self._payload(), ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\u0021--")
        if self.cdn:
            katex_css = '<link rel="stylesheet" href="%s/katex.min.css">' % KATEX_CDN
            katex_js = '<script src="%s/katex.min.js"></script>' % KATEX_CDN
        else:
            katex_css = "<style>%s</style>" % self._katex_css()
            katex_js = "<script>%s</script>" % _asset("vendor/katex/katex.min.js").replace("</script", "<\\/script")
        values = {"TITLE": html.escape(head_title), "VERSION": __version__, "KATEX_CSS": katex_css,
                  "CSS": _asset("assets/formulalens.css"), "HEADER": header, "BODY": body, "DATA": data,
                  "KATEX_JS": katex_js, "JS": _asset("assets/formulalens.js")}
        # one pass over the template only: text inserted from the document is never re-scanned
        return re.sub(r"@@([A-Z_]+)@@", lambda m: values[m.group(1)], _asset("assets/page.html"))

    def _inline(self, text):
        # front-matter strings: inline markdown with math, outside the document's bookkeeping
        md = self._md()
        saved = self.ctx
        self.ctx = ("glossary",)
        try:
            return md.renderInline(text)
        finally:
            self.ctx = saved


def build_file(path, out=None, **kw) -> tuple[Result, Path]:
    path = Path(path)
    res = Builder(path.read_text(encoding="utf-8"), path, **kw).build()
    out = Path(out) if out else path.with_suffix(".html")
    if out.resolve() == path.resolve():
        raise ValueError("output would overwrite the source: %s" % out)
    out.write_text(res.html, encoding="utf-8")
    return res, out
