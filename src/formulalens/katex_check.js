// Render every formula with KaTeX and report the ones that fail: node katex_check.js KATEX_JS INPUT_JSON
const katex = require(process.argv[2]);
const input = JSON.parse(require("fs").readFileSync(process.argv[3], "utf8"));
const errors = [];
for (const [line, tex, display] of input.formulas) {
  try {
    katex.renderToString(tex, {displayMode: display !== false, throwOnError: true, strict: "ignore",
      trust: (c) => c.command === "\\htmlData", macros: Object.assign({}, input.macros)});
  } catch (e) {
    errors.push([line, String(e.message || e).replace(/^KaTeX parse error: /, "")]);
  }
}
process.stdout.write(JSON.stringify(errors));
