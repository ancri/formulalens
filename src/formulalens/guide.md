# Writing a formulalens document

A formulalens document is Markdown with LaTeX math, plus a `notation` block that declares
every symbol once. `formulalens build doc.md` writes `doc.html`, a single page. Hovering a
symbol in any formula shows its definition in the right margin, together with the
definitions it depends on, down to the raw data. Clicking the symbol keeps the card open.

## The document

- Markdown: `#` headings, lists, tables, `![caption](plot.png){width=80%}`, **bold**, `code`.
  An image alone in its paragraph is a figure, and its caption, math included, is printed
  under it. Readers magnify figures by hovering, sharply up to the image's own resolution, so
  save plots about 2000 pixels wide.
- Math: `$...$` inline, `$$...$$` on their own lines for display. Write LaTeX as for KaTeX:
  `\frac`, `\sum_{j=1}^{n}`, `\max`, `\hat k`, `\begin{aligned} ... \end{aligned}`.
- Optional front matter at the very top:

  ```
  ---
  title: When can I drink my tea?
  subtitle: Notes on a cooling cup
  date: 2026-11-25
  ---
  ```

- Macros, if you need them, in their own block:

  ````
  ```macros
  \newcommand{\Var}{\operatorname{Var}}
  ```
  ````

## The notation block

````
```notation
# Readings
index j: reading
t[j]: minutes since the tea was poured
    data: thermometer log, column `minutes`
T[j]: temperature of the tea, in °C
    data: thermometer log, column `celsius`
T_a: temperature of the room, in °C
    data: thermometer log, first line
y[j]: log of the gap between tea and room
    = \log(T_j - T_a)
\bar y: mean of $y$ over the readings
    = \frac{1}{6} \sum_{j=1}^{6} y_j
    note: the logs are taken before averaging
T_d: drinking temperature, in °C
    = the temperature at which the tea is pleasant to drink, 60 °C
```
````

Each entry starts at the left margin and has the form `SYMBOL[INDICES]: meaning`. The
indented lines under it are optional; an entry with only a meaning (a fitted coefficient,
a residual) is fine:

| line | what it holds |
|---|---|
| `= ...` | the definition: LaTeX without dollars, or words with `$math$` in them |
| `data: ...` | where a raw input comes from (free text: a table, a field, a vendor); the chain ends here |
| `note: ...` | anything else worth showing |

- `index j: reading` declares an index. Indices are hoverable but never count as inputs.
  Declare every letter that only ever indexes or counts this way, summation variables included
  (`index k: minutes before the reading`).
- `# Heading` starts a group in the glossary table the block renders into.
  Write ```` ```notation hidden ```` to keep the table out of the page.
- Only the `=` line creates dependencies. Every declared symbol in it becomes a child in
  the card, so a chain reads `bar y -> y -> T, T_a -> data`. Math in the meaning or a note
  is linked too, but it is not an input.
- The block can sit anywhere in the document; one block or several.

## How symbols are found in formulas

You do not mark symbols in your formulas. Every declared symbol is found automatically, in
all math: paragraphs, lists, table cells, and other definitions. Math in prose must be
inside dollars; `x_t` typed without them prints as `x_t` and links nothing.

1. Write the symbol as it appears in formulas, without its indices, and list the indices in
   brackets. `T[i,t]` matches `T_{i,t}`, `T_{i,t-k}`, `T_t` and `T`.
2. A subscript or superscript written in the symbol is part of its name and must match:
   `T_a`, `T_{max}`, `x^+` and `\sigma_{eq}` match only themselves. This is also how two
   symbols share a letter: `T_a` (the room) and `T` (the tea) are different symbols.
3. Italic names of several letters work as written: `gdp`, `cpi`, `x1`. The longest
   declared name wins, so `gdp` is one symbol even if `g`, `d` and `p` are declared.
4. Words in `\mathrm{...}`, `\text{...}` or `\operatorname{...}` are never split into letters.
5. One glyph means one thing. If a letter has two meanings, rename one of them (`c` and
   `c_0`), or keep the other use out of math: write "*t* = 2.4" in text, not `$t$ = 2.4`.
6. Write `\max`, `\log`, `\mathbb{E}`, not `max`, `log`, `E`, unless `E` is a declared symbol.
7. Every letter in math needs an entry, standard notation too (`\alpha`, `\hat\beta`, `N`).
   A decoration makes a new symbol: `\hat\beta` needs its own entry next to `\beta`.
8. Inside a Markdown table cell, `|` ends the cell even inside math; write `\vert` or `\mid`.

## Check, then build

```
formulalens check doc.md     # problems with line numbers; exits 1 on errors
formulalens build doc.md     # writes doc.html, prints the same problems
```

Fix every error and warning. The usual ones:

- `'h' appears in math but is not declared`: declare it, or write it with `\text{}`.
- `'%' in math starts a TeX comment`: write `\%`.
- `'max' in math is read as italic letters`: write `\max`.
- `KaTeX: ...`: a LaTeX error in the formula on that line.
- `declared twice`: two entries with the same symbol; see rule 5.
- `'$ x$' is not read as math`: a space just inside a `$`, or a digit right outside one
  (`4$\times$`), leaves the dollars as text. Write `$x$`, and `$4\times$` or `4 $\times$`.

`formulalens check -v` also lists the chains that end without a `data:` line.
