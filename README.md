# formulalens

Write a report in Markdown with LaTeX math, declare each symbol once, and get one HTML page
in which every symbol of every formula explains itself. Hover a symbol and the right margin
shows its definition, the definitions those depend on, and so on down to the raw data.
Click it to keep the card while you read on; click again to close it.

![The minimal example: hovering a symbol shows its definition down to the data, a click keeps the card, and a link in a card jumps to where the symbol is defined](docs/demo.gif)

It is for formula-heavy research notes, where a reader meets $\hat\beta_t$ in section 4 and
wants to know what it is without scrolling back to section 1 and losing their place.

- The source is plain Markdown and `$...$` math, as LLMs already write it. You do not mark
  symbols in formulas; declared symbols are found automatically.
- The format fits in a two-page guide meant to be read by an LLM: `formulalens guide`.
- `formulalens check` reports undeclared letters, LaTeX errors and clashing symbols with line
  numbers, so a writer (person or model) can fix a document without looking at the page.
- The output is a single file with KaTeX, its fonts and the images embedded (about 0.7 MB
  plus images). It works offline and can be mailed.

## Examples

Ten well-known papers restated with formulalens (hosted at [andreicristea.com/tools/formulalens](https://andreicristea.com/tools/formulalens/)) — hover any symbol to see what it stands for:

- [Denoising Diffusion Probabilistic Models](https://andreicristea.com/tools/formulalens/ddpm/) (Ho, Jain and Abbeel, 2020)
- [Attention Is All You Need](https://andreicristea.com/tools/formulalens/attention-is-all-you-need/) (Vaswani et al., 2017)
- [Adam: A Method for Stochastic Optimization](https://andreicristea.com/tools/formulalens/adam/) (Kingma and Ba, 2014)
- [Auto-Encoding Variational Bayes](https://andreicristea.com/tools/formulalens/vae/) (Kingma and Welling, 2013)
- [Learning representations by back-propagating errors](https://andreicristea.com/tools/formulalens/backpropagation/) (Rumelhart, Hinton and Williams, 1986)
- [The Pricing of Options and Corporate Liabilities](https://andreicristea.com/tools/formulalens/black-scholes/) (Black and Scholes, 1973)
- [A New Approach to Linear Filtering and Prediction Problems](https://andreicristea.com/tools/formulalens/kalman-filter/) (Kalman, 1960)
- [A New Interpretation of Information Rate](https://andreicristea.com/tools/formulalens/kelly-criterion/) (Kelly, 1956)
- [A Mathematical Theory of Communication](https://andreicristea.com/tools/formulalens/shannon-communication/) (Shannon, 1948)
- [On the Electrodynamics of Moving Bodies](https://andreicristea.com/tools/formulalens/einstein-special-relativity/) (Einstein, 1905)

This repository also includes two local examples, each built with `formulalens build examples/NAME.md` into `examples/NAME.html`:

- `minimal.md`: a cup of tea cooling, from made-up readings to the minute it can be drunk.
  The smallest complete document.
- `avellaneda_lee.md`: the statistical arbitrage model of Avellaneda and Lee, restated with
  credit to the paper (see [Credits](#credits)). It has formulas only, no data.

![The Avellaneda–Lee example, with the card of the s-score open](docs/screenshot.png)

## Install

```sh
git clone https://github.com/ancri/formulalens
pip install ./formulalens
```

Python 3.10 or later. `node`, if it is on your PATH, is used to test-render every formula
with the bundled KaTeX during `check` and `build`; without it that one check is skipped.

## Use

```sh
formulalens guide                 # the authoring guide; give it to your LLM
formulalens check note.md         # problems, with line numbers; exits 1 on errors
formulalens build note.md         # writes note.html (-o elsewhere, --cdn for a small file)
```

## The format

````markdown
The gap to the room, $y_j = \log(T_j - T_a)$, falls by $k$ every minute, where ...

```notation
index j: reading
t[j]: minutes since the tea was poured
    data: made-up readings
T[j]: temperature of the tea, in °C
    data: made-up readings
T_a: temperature of the room, in °C
    data: made up, 21 °C
k: cooling rate, per minute
y[j]: log of the gap between tea and room
    = \log(T_j - T_a)
    note: falls by $k$ every minute
```
````

An entry is `SYMBOL[INDICES]: meaning`, optionally followed by `= definition`, `data: source`
and `note: ...`. The symbols in a definition are its inputs; that is what builds the chain
shown in a card. The rules for how symbols are found in formulas (multi-letter names such
as `gdp`, fixed subscripts such as `T_a`, decorations such as `\hat k`) are in the
[guide](src/formulalens/guide.md).

## In the page

| Do | What happens |
|---|---|
| Hover a symbol | its card opens in the margin, level with the symbol; its other occurrences are tinted |
| Click a symbol | the card stays, in its own colour, and so do the tints; click again to close |
| Click a symbol inside a card | folds or unfolds its definition; a symbol that is not an input opens in place |
| `↑` in a card | that symbol is already defined higher up; click to go there |
| *defined in §1* | jumps to the equation that defines it; the browser's Back returns |
| Hover a figure | the margin shows the part under the pointer, magnified, and a frame on the figure marks it; `+` and `-` change the magnification |
| Click a figure | shows it whole, as large as the window allows; a click or Esc closes it |
| Esc | closes every card (a figure shown whole closes first) |
| Scroll over a card | never moves the page. Scrolls the cards if they are taller than the window (the kept cards in the margin, or a hover card) and stops at their ends; over a card that fits, does nothing |
| Scroll over the empty margin | scrolls the page. Hovering a symbol whose card is kept brings that card into view |
| Copy a selection | formulas become their LaTeX source in `$...$` (`$$` blocks for display), links become `[text](url)`, table cells tab-separated |

The card always lands as close to its symbol as it can while fully on screen, also when the
page is pinch-zoomed or shown inside a frame. Below 1260 px of width the margin becomes a
drawer over the right edge of the page, and figures are not magnified on hover; a click still
shows them whole. The notation block also renders as a glossary table where it stands
(`notation hidden` drops it). An image alone in its paragraph is a figure, captioned with its
alt text, as in Pandoc; Pandoc's attributes after an image, such as `{width=80%}`, are read.

## How it works

The builder parses the Markdown with markdown-it-py, reads the notation block, and scans
every formula with a small LaTeX tokenizer. It groups tokens into atoms (a base with its
sub- and superscripts), matches them against the declared symbols, longest name first, and
wraps each match in KaTeX's `\htmlData{fl=ID}{...}`; everything else passes through
unchanged. A symbol's inputs are the symbols found in its `=` line, minus indices and minus
anything inside another symbol's subscript. In the browser, one small script renders the
math with KaTeX and builds the cards from a symbol table embedded in the page.

## Limits

- A symbol is one atom (`k`, `gdp`, `\hat k`, `T_a`); `\Delta T` cannot be declared as one.
- A glyph means one thing per document. The checker catches duplicate declarations, not
  a letter used for two things in the text; that one is on the writer.
- Inside a Markdown table cell, `|` ends the cell even inside math.

## Credits

The example, `examples/avellaneda_lee.md`, restates the model of Marco Avellaneda and
Jeong-Hyun Lee, *Statistical arbitrage in the U.S. equities market*, Quantitative Finance
10(7), 761–782, 2010; working paper
[SSRN 1153505](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1153505), 2008. The model,
its estimation and its parameter values are theirs; the write-up is ours.

## License

MIT. KaTeX (MIT, Khan Academy and contributors) is bundled in `src/formulalens/vendor/katex`.
