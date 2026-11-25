/* formulalens runtime: render the math, then show each symbol's definition in the margin.
   Hover a symbol: a preview card. Click it: the card stays (click again to close).
   In a card, clicking a symbol folds or unfolds its own definition. */
(function () {
  "use strict";
  var DATA = JSON.parse(document.getElementById("fl-data").textContent);
  var SYM = DATA.symbols, MACROS = DATA.macros || {};
  // seaborn's default ("deep") palette, one colour per kept card
  var PALETTE = ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3", "#937860", "#DA8BC3",
                 "#8C8C8C", "#CCB974", "#64B5CD"];
  var BUDGET = 26;          // rows a card fills before deeper levels start folded
  var aside = document.getElementById("fl-aside");
  var preview = document.getElementById("fl-preview");
  var doc = document.querySelector(".fl-doc");
  var pins = [], shown = null, hot = null, hl = null, hideTimer = 0;

  function each(list, f) { for (var i = 0; i < list.length; i++) f(list[i]); }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; }); }
  function h(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html != null) e.innerHTML = html;
    return e;
  }
  function mathEl(tex, src) {
    var e = h("span", "fl-math");
    e.textContent = tex;
    e.setAttribute("data-tex", src != null ? src : untex(tex));
    return e;
  }

  // the rendered tex with the builder's \htmlData{fl=ID}{...} links taken out again
  function untex(t) {
    var out = "", open = [], depth = 0, i = 0, key = "\\htmlData{fl=";
    while (i < t.length) {
      if (t.substr(i, key.length) === key) {
        i = t.indexOf("}{", i) + 2;
        open.push(depth++);
        continue;
      }
      var c = t.charAt(i);
      if (c === "\\") { out += t.substr(i, 2); i += 2; continue; }
      if (c === "{") depth++;
      else if (c === "}") {
        depth--;
        if (open.length && open[open.length - 1] === depth) { open.pop(); i++; continue; }
      }
      out += c;
      i++;
    }
    return out.replace(/^\\displaystyle\s*/, "");
  }
  function plain(html) {
    var d = document.createElement("div");
    d.innerHTML = html;
    each(d.querySelectorAll(".fl-math"), function (el) { el.textContent = source(el); });
    return d.textContent;
  }

  // ---------------------------------------------------------------- math

  function opts(display) {
    return {displayMode: display, throwOnError: false, strict: "ignore", output: "htmlAndMathml",
            trust: function (c) { return c.command === "\\htmlData"; }, macros: Object.assign({}, MACROS)};
  }

  function render(root) {
    each(root.querySelectorAll(".fl-math"), function (el) {
      if (el.hasAttribute("data-done")) return;
      var tex = el.textContent;
      try { katex.render(tex, el, opts(el.classList.contains("fl-display"))); }
      catch (e) { el.textContent = tex; el.classList.add("fl-error"); el.title = String((e && e.message) || e); }
      el.setAttribute("data-done", "");
    });
    each(root.querySelectorAll(".fl-card [data-fl]"), function (el) {
      var s = SYM[el.getAttribute("data-fl")];
      if (s && s.index) el.title = plain(s.meaning);
    });
  }

  // shrink a formula that is wider than its column, down to 70% of its size
  function fit(root) {
    each(root.querySelectorAll(".katex-display, .fl-def"), function (box) {
      var k = box.querySelector(".katex");
      if (!k || !box.clientWidth) return;
      k.style.fontSize = "";
      var need = box.scrollWidth, avail = box.clientWidth - 2;
      if (need <= avail + 1) return;
      var base = parseFloat(getComputedStyle(k).fontSize) / parseFloat(getComputedStyle(box).fontSize);
      k.style.fontSize = (base * Math.max(0.7, avail / need)).toFixed(3) + "em";
    });
  }

  // ---------------------------------------------------------------- cards

  // dependencies breadth first, each symbol once; later mentions become references
  function tree(rootId) {
    var seen = {}, root = {id: rootId, kids: [], ref: false}, queue = [root];
    seen[rootId] = true;
    while (queue.length) {
      var n = queue.shift(), deps = (SYM[n.id] && SYM[n.id].deps) || [];
      for (var i = 0; i < deps.length; i++) {
        var d = deps[i];
        if (!SYM[d] || SYM[d].index) continue;
        var k = {id: d, kids: [], ref: !!seen[d]};
        n.kids.push(k);
        if (!seen[d]) { seen[d] = true; queue.push(k); }
      }
    }
    // unfold level by level; a level that does not fit is unfolded as far as it fits, then stop
    root.open = true;
    var rows = 1 + bodyRows(rootId) + root.kids.length, level = root.kids;
    while (level.length) {
      var next = [], full = true;
      for (var j = 0; j < level.length; j++) {
        var m = level[j];
        if (m.ref) continue;
        var cost = bodyRows(m.id) + m.kids.length;
        if (rows + cost > BUDGET) { full = false; continue; }
        m.open = true;
        rows += cost;
        next = next.concat(m.kids);
      }
      if (!full) break;
      level = next;
    }
    return root;
  }

  function bodyRows(id) {
    var s = SYM[id], n = 0;
    if (s.def) n += /\\(d?frac|sum|prod|int)/.test(s.def) ? 2 : 1;
    else if (s.defHtml) n += 1;
    return n + (s.note ? 1 : 0) + (s.data ? 1 : 0);
  }

  function nodeEl(n, isRoot) {
    var s = SYM[n.id];
    var hasBody = !n.ref && !!(s.def || s.defHtml || s.note || s.data || n.kids.length);
    var box = h("div", "fl-node" + (isRoot ? " fl-root" : "") + (n.open ? " fl-open" : "") + (n.ref ? " fl-ref" : ""));
    box.setAttribute("data-node", n.id);
    var row = h("div", "fl-row");
    row.appendChild(h("span", "fl-caret", isRoot ? "" : n.ref ? "↑" : hasBody ? (n.open ? "▾" : "▸") : "·"));
    var sym = h("span", "fl-sym");
    sym.appendChild(mathEl(s.lhs, s.lhs));
    row.appendChild(sym);
    row.appendChild(h("span", "fl-mean", s.meaning || ""));
    if (s.index) row.appendChild(h("span", "fl-badge fl-badge-index", "index"));
    else if (s.data) row.appendChild(h("span", "fl-badge", "data"));
    if (n.ref) row.title = "defined above in this card";
    box.appendChild(row);
    if (hasBody) {
      var body = h("div", "fl-body");
      if (s.def) {
        var d = h("div", "fl-def");
        d.appendChild(mathEl("\\displaystyle " + s.def, s.defSrc));
        body.appendChild(d);
      } else if (s.defHtml) body.appendChild(h("div", "fl-def fl-prose", s.defHtml));
      if (s.note) body.appendChild(h("div", "fl-note", s.note));
      if (s.data) body.appendChild(h("div", "fl-src", '<span class="fl-badge">data</span> ' + s.data));
      if (n.kids.length) {
        var kids = h("div", "fl-kids");
        each(n.kids, function (k) { kids.appendChild(nodeEl(k, false)); });
        body.appendChild(kids);
      }
      box.appendChild(body);
    }
    return box;
  }

  function card(id) {
    var s = SYM[id], c = h("div", "fl-card");
    c.setAttribute("data-card", id);
    var bar = h("div", "fl-bar"), tip = h("span", "fl-tip");
    if (s.where && s.where.label) {
      tip.innerHTML = esc(s.where.kind) + ' in <a href="' + esc(s.where.href) + '" title="' + esc(s.where.title) + '">'
        + esc(s.where.label) + "</a>";
    }
    bar.appendChild(tip);
    bar.appendChild(h("span", "fl-pinhint", "click to keep"));
    var x = h("button", "fl-close", "×");
    x.title = "Close (Esc closes every card)";
    x.setAttribute("aria-label", "Close");
    bar.appendChild(x);
    c.appendChild(bar);
    c.appendChild(nodeEl(tree(id), true));
    if (s.uses && s.uses.length > 1) {
      var u = h("div", "fl-uses", "appears in");
      each(s.uses, function (x) {
        var a = h("a", null, esc(x[0]));
        a.href = x[1];
        a.title = x[2];
        u.appendChild(a);
      });
      c.appendChild(u);
    }
    render(c);
    return c;
  }

  function flash(el) { el.classList.remove("fl-flash"); void el.offsetWidth; el.classList.add("fl-flash"); }

  // ---------------------------------------------------------------- preview and pins

  function occ(id) { return doc.querySelectorAll('[data-fl="' + id + '"]'); }
  function pinOf(id) { for (var i = 0; i < pins.length; i++) if (pins[i].id === id) return pins[i]; return null; }
  function tint(hex, a) {
    var n = parseInt(hex.slice(1), 16);
    return "rgba(" + (n >> 16) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + a + ")";
  }

  // ---------------------------------------------------------------- placing the preview
  // The card goes as close to its symbol as it can while staying fully in view. "In view"
  // starts as the window, or the zoomed part of it after a pinch, and shrinks to what an
  // IntersectionObserver reports as actually visible, which covers a page shown inside a
  // frame taller than the screen.

  var anchorEl = null, bounds = null, tries = 0;
  var seer = window.IntersectionObserver
    ? new IntersectionObserver(seen, {threshold: [0, 0.25, 0.5, 0.75, 1]}) : null;

  function viewBox() {
    var vv = window.visualViewport;
    if (vv) return {top: vv.offsetTop, bottom: vv.offsetTop + vv.height,
                    left: vv.offsetLeft, right: vv.offsetLeft + vv.width};
    var de = document.documentElement;
    return {top: 0, bottom: de.clientHeight, left: 0, right: de.clientWidth};
  }

  function place(anchor) {
    anchorEl = anchor;
    bounds = viewBox();
    tries = 0;
    var w, left;
    if (getComputedStyle(aside).position === "sticky") {
      var a = aside.getBoundingClientRect();
      w = a.width;
      left = a.left;
    } else {
      w = Math.min(416, (bounds.right - bounds.left) * 0.92);
      left = bounds.right - w - 10;
    }
    left = Math.max(bounds.left + 6, Math.min(left, bounds.right - w - 6));
    preview.style.left = left + "px";
    preview.style.right = "auto";
    preview.style.width = w + "px";
    fit(preview);                // at the final width, before the height is measured
    settle();
    look();
  }

  // vertical position only; reruns when the card changes size or the page scrolls
  function settle() {
    if (!shown || !anchorEl) return;
    preview.style.maxHeight = Math.max(80, bounds.bottom - bounds.top - 16) + "px";
    var h = preview.offsetHeight, r = anchorEl.getBoundingClientRect();
    var top = Math.min(r.top - 14, bounds.bottom - 8 - h);
    preview.style.top = Math.max(bounds.top + 8, top) + "px";
  }

  function look() { if (seer && shown && anchorEl) { seer.unobserve(preview); seer.observe(preview); } }

  function seen(entries) {
    var e = entries[entries.length - 1];
    if (!shown || !anchorEl || preview.hidden || !e.isIntersecting || tries > 4) return;
    var b = e.boundingClientRect, v = e.intersectionRect, changed = false;
    if (v.bottom < b.bottom - 1 && v.bottom < bounds.bottom - 1) { bounds.bottom = v.bottom; changed = true; }
    if (v.top > b.top + 1 && v.top > bounds.top + 1) { bounds.top = v.top; changed = true; }
    if (changed) { tries++; settle(); look(); }
  }

  function follow() {
    if (!shown || !anchorEl) return;
    var v = viewBox(), r = anchorEl.getBoundingClientRect();
    if (!document.contains(anchorEl) || r.bottom < v.top || r.top > v.bottom) { setHot(null); hidePreview(); return; }
    place(anchorEl);
  }

  window.addEventListener("scroll", follow, {passive: true});
  window.addEventListener("resize", follow);
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", follow);
    window.visualViewport.addEventListener("scroll", follow);
  }
  if (window.ResizeObserver) new ResizeObserver(function () { settle(); look(); }).observe(preview);

  function showPreview(id, anchor) {
    clearTimeout(hideTimer);
    var p = pinOf(id);
    if (p) { hidePreview(); showInMargin(p.card); flash(p.card); return; }
    if (shown !== id) {
      if (shown) each(occ(shown), function (e) { e.classList.remove("fl-occ"); });
      preview.innerHTML = "";
      preview.hidden = false;
      preview.appendChild(card(id));
      shown = id;
      each(occ(id), function (e) { e.classList.add("fl-occ"); });
    }
    preview.hidden = false;
    aside.classList.add("fl-previewing");
    place(anchor);
  }

  function hidePreview() {
    clearTimeout(hideTimer);
    if (shown) each(occ(shown), function (e) { e.classList.remove("fl-occ"); });
    shown = null;
    anchorEl = null;
    if (seer) seer.unobserve(preview);
    preview.hidden = true;
    preview.innerHTML = "";
    aside.classList.remove("fl-previewing");
  }

  function scheduleHide() { clearTimeout(hideTimer); hideTimer = setTimeout(hidePreview, 220); }

  function pin(id) {
    if (pinOf(id)) return pinOf(id);
    var c = null;
    if (shown === id) { c = preview.firstChild; preview.removeChild(c); }
    hidePreview();
    c = c || card(id);
    var used = pins.map(function (p) { return p.color; });
    var color = PALETTE.filter(function (x) { return used.indexOf(x) < 0; })[0] || PALETTE[pins.length % PALETTE.length];
    c.style.setProperty("--fl-c", color);
    aside.appendChild(c);
    aside.classList.add("fl-has-cards");
    var p = {id: id, card: c, color: color};
    pins.push(p);
    each(occ(id), function (e) { e.classList.add("fl-pinned"); e.style.setProperty("--fl-tint", tint(color, 0.22)); });
    fit(c);
    showInMargin(c);
    return p;
  }

  // scroll the margin, and only the margin, so that a kept card is in view
  function showInMargin(c) {
    var top = c.offsetTop, bottom = top + c.offsetHeight, s = aside.scrollTop, h = aside.clientHeight;
    if (top < s) aside.scrollTop = top - 8;
    else if (bottom > s + h) aside.scrollTop = Math.min(top - 8, bottom - h + 8);
  }

  function unpin(id) {
    var p = pinOf(id);
    if (!p) return;
    pins.splice(pins.indexOf(p), 1);
    if (p.card.parentNode) p.card.parentNode.removeChild(p.card);
    each(occ(id), function (e) { e.classList.remove("fl-pinned"); e.style.removeProperty("--fl-tint"); });
    if (!pins.length) aside.classList.remove("fl-has-cards");
  }

  function togglePin(id) { if (pinOf(id)) unpin(id); else pin(id); }

  // ---------------------------------------------------------------- inside a card

  // the node for `sym` among the inputs of the node holding `from`
  function childNode(from, sym) {
    var host = from.closest(".fl-node");
    if (!host) return null;
    var sel = ':scope > .fl-body > .fl-kids:not(.fl-extras) > .fl-node[data-node="' + sym + '"]';
    return host.querySelector(sel);
  }
  function anyNode(c, sym) { return c.querySelector('.fl-node[data-node="' + sym + '"]:not(.fl-ref)'); }

  function reveal(node) {
    for (var p = node.parentElement.closest(".fl-node"); p; p = p.parentElement.closest(".fl-node")) {
      if (!p.classList.contains("fl-open")) { p.classList.add("fl-open"); setCaret(p); }
    }
    var row = node.querySelector(":scope > .fl-row");
    row.scrollIntoView({block: "nearest"});
    flash(row);
  }

  // a symbol that is not an input here (one in a note, say): show its definition in place
  function toggleExtra(from, sym) {
    var host = from.closest(".fl-node"), body = host.querySelector(":scope > .fl-body");
    if (!body) { body = h("div", "fl-body"); host.appendChild(body); host.classList.add("fl-open"); setCaret(host); }
    var box = body.querySelector(":scope > .fl-extras");
    var ex = box && box.querySelector(':scope > .fl-node[data-node="' + sym + '"]');
    if (ex) {
      box.removeChild(ex);
      if (!box.children.length) body.removeChild(box);
      if (!body.children.length) {
        host.removeChild(body);
        if (!host.classList.contains("fl-root")) host.classList.remove("fl-open");
        setCaret(host);
      }
    } else {
      if (!box) { box = h("div", "fl-kids fl-extras"); body.insertBefore(box, body.querySelector(":scope > .fl-kids")); }
      var el = nodeEl(tree(sym), false);
      if (el.querySelector(":scope > .fl-body")) el.classList.add("fl-open");
      setCaret(el);
      box.appendChild(el);
      render(el);
    }
    fit(host.closest(".fl-card"));
  }

  function cardClick(c, s) {
    var sym = s.getAttribute("data-fl");
    if (!SYM[sym] || SYM[sym].index) return;
    var kid = childNode(s, sym);
    if (kid) { toggleNode(kid); return; }
    var host = s.closest(".fl-node");
    if (host && host.querySelector(':scope > .fl-body > .fl-extras > .fl-node[data-node="' + sym + '"]')) {
      toggleExtra(s, sym);
      return;
    }
    var other = anyNode(c, sym);
    if (other && !other.classList.contains("fl-root")) reveal(other);
    else if (!other) toggleExtra(s, sym);
  }

  function setCaret(node) {
    var caret = node.querySelector(":scope > .fl-row > .fl-caret");
    if (caret && !node.classList.contains("fl-root") && !node.classList.contains("fl-ref"))
      caret.textContent = node.querySelector(":scope > .fl-body")
        ? (node.classList.contains("fl-open") ? "▾" : "▸") : "·";
  }

  function toggleNode(node) {
    var c = node.closest(".fl-card");
    if (node.classList.contains("fl-ref")) {
      var orig = anyNode(c, node.getAttribute("data-node"));
      if (orig) reveal(orig);
      return;
    }
    if (node.classList.contains("fl-root") || !node.querySelector(":scope > .fl-body")) return;
    node.classList.toggle("fl-open");
    setCaret(node);
    fit(c);
  }

  function cardHover(t) {
    if (hl) { hl.classList.remove("fl-hl"); hl = null; }
    if (!t) return;
    var sym = t.getAttribute("data-fl"), n = childNode(t, sym) || anyNode(t.closest(".fl-card"), sym);
    if (n && !n.classList.contains("fl-root")) { hl = n.querySelector(":scope > .fl-row"); hl.classList.add("fl-hl"); }
  }

  function setHot(t) {
    if (hot) hot.classList.remove("fl-hot");
    hot = t;
    if (t) t.classList.add("fl-hot");
  }

  // ---------------------------------------------------------------- events

  document.addEventListener("mouseover", function (e) {
    var t = e.target.closest && e.target.closest("[data-fl]");
    if (t && t.closest(".fl-card")) { cardHover(t); return; }
    if (t && doc.contains(t)) {
      if (t === hot) return;
      setHot(t);
      showPreview(t.getAttribute("data-fl"), t);
    }
  });

  document.addEventListener("mouseout", function (e) {
    var t = e.target.closest && e.target.closest("[data-fl]");
    if (!t) return;
    if (t.closest(".fl-card")) { cardHover(null); return; }
    if (doc.contains(t)) {
      if (e.relatedTarget && t.contains(e.relatedTarget)) return;
      if (t === hot) setHot(null);
      scheduleHide();
    }
  });

  preview.addEventListener("mouseenter", function () { clearTimeout(hideTimer); });
  preview.addEventListener("mouseleave", scheduleHide);

  // The wheel over a card never scrolls the page. It scrolls the cards when they hold more than
  // fits, and stops at their ends: the kept cards when they are taller than the margin, then
  // over all of the margin, so that the gaps between cards passing under the pointer do not
  // hand the wheel to the page; a hover card when it is taller than the window. Over a card
  // that fits it does nothing. Over the empty part of the margin it scrolls the page.
  // (CSS overscroll-behavior: contain would stop the ends too, but in Chrome it also keeps the
  // wheel from the page over a margin that has nothing to scroll.)
  // Sideways scrolls (wide formulas), Shift+wheel and Ctrl+wheel (a pinch) are left as they are.
  function wheelOverCards(e) {
    if (e.ctrlKey || e.shiftKey || !e.deltaY) return;
    var box = e.currentTarget, spare = box.scrollHeight - box.clientHeight;
    if (spare < 1 ? e.target.closest && e.target.closest(".fl-card")
                  : e.deltaY < 0 ? box.scrollTop < 1 : box.scrollTop > spare - 1) e.preventDefault();
  }
  aside.addEventListener("wheel", wheelOverCards, {passive: false});
  preview.addEventListener("wheel", wheelOverCards, {passive: false});

  document.addEventListener("click", function (e) {
    var t = e.target;
    if (!t.closest) return;
    var c = t.closest(".fl-card");
    if (t.closest(".fl-close") && c) { unpin(c.getAttribute("data-card")); return; }
    if (t.closest("a")) return;
    var s = t.closest("[data-fl]"), row = t.closest(".fl-row");
    if (c && (s || row)) {
      if (c.parentNode === preview) c = pin(c.getAttribute("data-card")).card;
      if (s) cardClick(c, s);
      else toggleNode(row.parentNode);
      e.preventDefault();
      return;
    }
    if (s && doc.contains(s)) { togglePin(s.getAttribute("data-fl")); e.preventDefault(); }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    if (full) { closeFull(); return; }           // a figure shown whole closes first
    hidePreview();
    pins.slice().forEach(function (p) { unpin(p.id); });
  });

  var resizeTimer = 0;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { fit(document); }, 150);
  });

  // ---------------------------------------------------------------- figures
  // Hover a figure: the margin shows the part of it under the pointer, magnified, and a frame
  // on the figure marks that part; + and - change the magnification. Click a figure: it fills
  // the window until a click or Esc. Where the margin is a drawer (a narrow window) there is
  // no room beside the figure for the magnifier, and a figure only opens on a click.

  var lens = h("div", "fl-lens"), lensPic = document.createElement("img"), lensTag = h("div", "fl-lens-tag");
  var frame = h("div", "fl-frame"), lensFig = null, lensAt = null, lensZoom = 0, lensRaf = 0, full = null;
  lens.hidden = frame.hidden = true;
  lensPic.alt = "";
  lens.appendChild(lensPic);
  lens.appendChild(lensTag);
  document.body.appendChild(frame);
  document.body.appendChild(lens);
  each(doc.querySelectorAll("img"), function (img) { if (!img.closest("a")) img.classList.add("fl-fig"); });

  function figureAt(t) {
    var img = t && t.closest ? t.closest("img.fl-fig") : null;
    return img && doc.contains(img) ? img : null;
  }

  function box(el, x, y, w, ht) {
    el.style.left = x + "px";
    el.style.top = y + "px";
    el.style.width = w + "px";
    el.style.height = ht + "px";
  }

  // the image's own resolution against its size on the page, kept between 2x and 2.5x
  function zoomOf(img, r) { return lensZoom || Math.max(2, Math.min(2.5, (img.naturalWidth || r.width) / r.width)); }

  function showLens(img, x, y) {
    var r = img.getBoundingClientRect();
    if (getComputedStyle(aside).position !== "sticky" || r.width < 40 || r.height < 20) { hideLens(); return; }
    var a = aside.getBoundingClientRect(), v = viewBox(), z = zoomOf(img, r), tag = 20;
    var lw = Math.min(a.width, r.width * z, Math.max(80, v.right - v.left - 12));
    var lh = Math.min(Math.max(40, v.bottom - v.top - 16 - tag), Math.max(r.height, 0.75 * a.width), r.height * z);
    var fw = lw / z, fh = lh / z;                                 // the part of the figure shown
    var fx = Math.max(r.left, Math.min(x - fw / 2, r.right - fw));
    var fy = Math.max(r.top, Math.min(y - fh / 2, r.bottom - fh));
    if (lensFig !== img) {
      lensFig = img;
      lensPic.src = img.currentSrc || img.src;
      hidePreview();
      setHot(null);
    }
    // level with the figure, which keeps it still while the pointer moves; the line under the
    // view says how to change it
    lh += tag;
    var left = Math.max(v.left + 6, Math.min(a.left, v.right - lw - 6));
    box(lens, left, Math.max(v.top + 8, Math.min(r.top + (r.height - lh) / 2, v.bottom - 8 - lh)), lw, lh);
    box(frame, fx, fy, fw, fh);
    lensPic.style.width = r.width * z + "px";
    lensPic.style.height = r.height * z + "px";
    lensPic.style.transform = "translate(" + (r.left - fx) * z + "px," + (r.top - fy) * z + "px)";
    lensTag.textContent = (Math.round(z * 10) / 10) + "×  ·  + and − zoom  ·  click: whole figure";
    lens.hidden = frame.hidden = false;
    aside.classList.add("fl-previewing");
  }

  function hideLens() {
    lensAt = null;
    if (!lensFig) return;
    lensFig = null;
    lens.hidden = frame.hidden = true;
    if (!shown) aside.classList.remove("fl-previewing");
  }

  document.addEventListener("mousemove", function (e) {
    var img = full ? null : figureAt(e.target);
    if (!img) { hideLens(); return; }
    lensAt = {x: e.clientX, y: e.clientY, img: img};
    if (!lensRaf) lensRaf = requestAnimationFrame(function () {
      lensRaf = 0;
      if (lensAt) showLens(lensAt.img, lensAt.x, lensAt.y);
    });
  });
  document.addEventListener("mouseout", function (e) { if (!e.relatedTarget) hideLens(); });
  window.addEventListener("scroll", function () {
    if (!lensFig || !lensAt) return;            // the page moved under a pointer that did not
    var img = figureAt(document.elementFromPoint(lensAt.x, lensAt.y));
    if (img) { lensAt.img = img; showLens(img, lensAt.x, lensAt.y); } else hideLens();
  }, {passive: true});

  document.addEventListener("keydown", function (e) {
    if (!lensFig || !lensAt || e.ctrlKey || e.metaKey || e.altKey) return;
    var k = e.key === "+" || e.key === "=" ? 1.25 : e.key === "-" || e.key === "_" ? 0.8 : 0;
    if (!k) return;
    lensZoom = Math.max(1.25, Math.min(8, zoomOf(lensFig, lensFig.getBoundingClientRect()) * k));
    showLens(lensFig, lensAt.x, lensAt.y);
    e.preventDefault();
  });

  function openFull(img) {
    hideLens();
    hidePreview();
    setHot(null);
    full = h("div", "fl-full");
    full.setAttribute("role", "dialog");
    full.setAttribute("aria-label", img.alt || "Figure");
    var pic = document.createElement("img");
    pic.src = img.currentSrc || img.src;
    pic.alt = img.alt;
    full.appendChild(pic);
    var fig = img.closest("figure"), fc = fig && fig.querySelector("figcaption");
    if (fc) {
      var cap = full.appendChild(h("div", "fl-full-cap", fc.innerHTML));
      each(cap.querySelectorAll("[id]"), function (el) { el.removeAttribute("id"); });
    }
    var x = full.appendChild(h("button", "fl-full-close", "×"));
    x.title = "Close (Esc)";
    x.setAttribute("aria-label", "Close");
    full.flImg = img;
    full.addEventListener("wheel", function (e) { if (!e.ctrlKey) e.preventDefault(); }, {passive: false});
    document.body.appendChild(full);
    fitFull();
  }

  function fitFull() {
    if (!full) return;
    layFull(viewBox());
    // in a frame taller than the window, fit the figure to the part of the frame on screen
    if (window.IntersectionObserver) {
      var io = new IntersectionObserver(function (es) {
        io.disconnect();
        var b = viewBox(), v = es[es.length - 1].intersectionRect;
        if (full && v.height > 80 && (v.top > b.top + 1 || v.bottom < b.bottom - 1))
          layFull({left: b.left, right: b.right, top: Math.max(b.top, v.top), bottom: Math.min(b.bottom, v.bottom)});
      });
      io.observe(full);
    }
  }

  // as large as the visible part of the window allows, up to twice the image's own size
  function layFull(b) {
    var img = full.flImg, pic = full.firstChild, cap = full.querySelector(".fl-full-cap");
    var pad = 24, bw = b.right - b.left, bh = b.bottom - b.top, ch = 0;
    if (cap) {
      cap.style.left = b.left + pad + "px";
      cap.style.width = bw - 2 * pad + "px";
      ch = cap.offsetHeight + 12;
    }
    var nw = img.naturalWidth || img.offsetWidth, nh = img.naturalHeight || img.offsetHeight;
    if (!nw || !nh) return;
    var s = Math.max(0.05, Math.min((bw - 2 * pad) / nw, (bh - 2 * pad - ch) / nh, 2));
    var w = nw * s, ht = nh * s, top = b.top + Math.max(pad, (bh - ht - ch) / 2);
    box(pic, b.left + (bw - w) / 2, top, w, ht);
    if (cap) cap.style.top = top + ht + 12 + "px";
    var x = full.querySelector(".fl-full-close");
    x.style.left = b.right - 48 + "px";
    x.style.top = b.top + 6 + "px";
  }

  function closeFull() {
    if (!full) return;
    full.parentNode.removeChild(full);
    full = null;
  }

  document.addEventListener("click", function (e) {
    if (full) {
      if (e.target.closest && e.target.closest(".fl-full-cap a")) return;
      if (full.contains(e.target)) closeFull();
      return;
    }
    var img = figureAt(e.target);
    if (img) openFull(img);
  });
  window.addEventListener("resize", function () { hideLens(); fitFull(); });
  if (window.visualViewport) window.visualViewport.addEventListener("resize", function () { hideLens(); fitFull(); });

  if (doc.querySelector("img.fl-fig")) {
    var hint = aside.querySelector(".fl-hint");
    if (hint) hint.appendChild(document.createTextNode(" Hover a figure to see it magnified here; + and − "
      + "change the magnification. Click it to see the whole figure as large as the window allows."));
  }

  // ---------------------------------------------------------------- copy and paste
  // A selection that touches a formula or a link is copied as plain text: each formula as its
  // LaTeX source between dollars (a display formula as a $$ block), a link to another page as
  // [text](url), list items with their markers, table cells separated by tabs. The HTML
  // flavour keeps the formatting, with the same LaTeX in place of the rendered formulas.

  function mathOf(node) {
    var el = node && (node.nodeType === 1 ? node : node.parentNode);
    return el && el.closest ? el.closest(".fl-math") : null;
  }

  function source(el) {
    var tex = el.getAttribute("data-tex");
    if (tex == null) {
      var a = el.querySelector("annotation");
      tex = a ? untex(a.textContent) : untex(el.textContent);
    }
    return tex.trim();
  }

  function cleaned(range, forText) {
    var r = range.cloneRange(), m = mathOf(r.startContainer);
    if (m) r.setStartBefore(m);                 // part of a formula selected: take all of it
    m = mathOf(r.endContainer);
    if (m) r.setEndAfter(m);
    // copy what is on screen: leave out folded definitions and other hidden parts
    var root = r.commonAncestorContainer, skipped = [];
    if (root.nodeType !== 1) root = root.parentNode;
    each(root.querySelectorAll(".fl-body, .fl-hint, .fl-pinhint, [hidden]"), function (el) {
      if (!el.getClientRects().length) { el.setAttribute("data-fl-skip", ""); skipped.push(el); }
    });
    var frag = r.cloneContents();
    each(skipped, function (el) { el.removeAttribute("data-fl-skip"); });
    each(frag.querySelectorAll("[data-fl-skip]"), function (el) { el.parentNode.removeChild(el); });
    each(frag.querySelectorAll(".fl-close, .fl-pinhint, .fl-caret, .fl-hint, script, style"),
         function (el) { el.parentNode.removeChild(el); });
    each(frag.querySelectorAll(".fl-math"), function (el) {
      var tex = source(el), rep;
      if (el.classList.contains("fl-display")) {
        rep = document.createElement("p");
        rep.style.whiteSpace = "pre-wrap";
        rep.textContent = "$$\n" + tex + "\n$$";
      } else rep = document.createTextNode("$" + tex + "$");
      el.parentNode.replaceChild(rep, el);
    });
    each(frag.querySelectorAll(".katex"), function (el) { el.parentNode.removeChild(el); });
    each(frag.querySelectorAll("a[href]"), function (a) {
      var href = a.getAttribute("href"), outside = /^(https?:|mailto:|ftp:)/i.test(href);
      if (outside && !forText) return;
      var label = a.textContent;
      a.parentNode.replaceChild(document.createTextNode(
        outside && label.trim() !== href ? "[" + label + "](" + href + ")" : label), a);
    });
    if (forText) {
      each(frag.querySelectorAll("li"), function (li) {
        var first = li.firstChild;
        while (first && first.nodeType === 3 && !first.textContent.trim()) first = first.nextSibling;
        var target = first && first.tagName === "P" ? first : li;
        target.insertBefore(document.createTextNode(li.getAttribute("data-fl-mark") || "- "), target.firstChild);
      });
      each(frag.querySelectorAll(".fl-badge"), function (b) { b.textContent = "[" + b.textContent.toLowerCase() + "] "; });
      each(frag.querySelectorAll("img"), function (img) {
        var fig = img.closest("figure"), captioned = fig && fig.querySelector("figcaption");
        img.parentNode.replaceChild(document.createTextNode(
          captioned ? "[image]" : img.alt ? "[image: " + img.alt + "]" : ""), img);
      });
      // the page's styles would hide pieces of a card cut loose from their parent (a folded
      // body, say); without classes the copy is laid out by the browser's defaults only
      each(frag.querySelectorAll("[class], [hidden]"), function (el) {
        el.removeAttribute("class");
        el.removeAttribute("hidden");
      });
    }
    return frag;
  }

  function textOf(frag) {
    // let the browser lay the text out (paragraph breaks, table tabs), off screen
    var box = document.createElement("div");
    box.style.cssText = "position:fixed;left:-99999px;top:0;width:60em;white-space:normal";
    box.appendChild(frag);
    document.body.appendChild(box);
    var t = box.innerText;
    document.body.removeChild(box);
    return t.replace(/ /g, " ").replace(/​/g, "").replace(/[ \t]+\n/g, "\n")
            .replace(/\n{3,}/g, "\n\n").trim();
  }

  function copyText(range) { return textOf(cleaned(range, true)); }

  document.addEventListener("copy", function (e) {
    var sel = window.getSelection();
    if (!e.clipboardData || !sel || sel.isCollapsed || !sel.rangeCount) return;
    var range = sel.getRangeAt(0);
    if (!(mathOf(range.startContainer) || mathOf(range.endContainer)
          || range.cloneContents().querySelector(".fl-math, .katex, .fl-card, .fl-row, a[href]"))) return;
    var holder = document.createElement("div");
    holder.appendChild(cleaned(range, false));
    e.clipboardData.setData("text/plain", copyText(range));
    e.clipboardData.setData("text/html", holder.innerHTML);
    e.preventDefault();
  });

  // list markers for copied text: "- " or "3. ", indented by nesting depth
  function markLists() {
    each(doc.querySelectorAll("li"), function (li) {
      var depth = 0, list = li.parentElement, mark = "- ";
      for (var p = list; p && p !== doc; p = p.parentElement) if (p.tagName === "LI") depth++;
      if (list && list.tagName === "OL") {
        var k = parseInt(list.getAttribute("start") || "1", 10);
        for (var c = list.firstElementChild; c && c !== li; c = c.nextElementSibling) if (c.tagName === "LI") k++;
        mark = k + ". ";
      }
      li.setAttribute("data-fl-mark", new Array(depth * 3 + 1).join(" ") + mark);
    });
  }

  // ---------------------------------------------------------------- start

  markLists();
  try { render(document); }
  finally { document.documentElement.classList.remove("fl-loading"); }
  fit(document);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { fit(document); });

  // test hooks: ?pin=z,sigma opens cards on load (used for screenshots)
  var m = /[?&]pin=([^&#]+)/.exec(location.search);
  if (m) each(decodeURIComponent(m[1]).split(","), function (id) { if (SYM[id]) pin(id); });
  window.formulalens = {pin: pin, unpin: unpin, symbols: SYM, copyText: copyText, untex: untex};
})();
