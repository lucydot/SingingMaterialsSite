// Singing Materials: material search, shared by the Listen page (app.js) and the Browse page (browse.js).
// Runs in the browser over site/data/index.json: {featured: [mp_id…], materials: [{mp_id, name, formula, group}…]}.
"use strict";

window.SMSearch = (() => {
  const label = (m) => m.name || m.formula; // names are optional; fall back to the formula

  // element counts of a formula, e.g. "CaCO3" -> "C1Ca1O3" (sorted), or null if it isn't one.
  // Needs capital letters ("NaCl", not "nacl"), so element order only stops mattering for typed formulas.
  function formulaKey(s) {
    if (!/^([A-Z][a-z]?\d*)+$/.test(s)) return null;
    const counts = {};
    for (const [, el, n] of s.matchAll(/([A-Z][a-z]?)(\d*)/g)) counts[el] = (counts[el] || 0) + (n ? +n : 1);
    return Object.keys(counts).sort().map((el) => el + counts[el]).join("");
  }

  // lower-case fields and formula keys, worked out once per index
  const prepared = new WeakMap();
  function prepare(materials) {
    if (!prepared.has(materials)) {
      prepared.set(materials, materials.map((m) => ({
        m,
        id: m.mp_id.toLowerCase(),
        name: (m.name || "").toLowerCase(),
        words: (m.name || "").toLowerCase().split(/[\s()\-,]+/).filter(Boolean),
        formula: m.formula.toLowerCase(),
        key: formulaKey(m.formula),
      })));
    }
    return prepared.get(materials);
  }

  // how well one material matches; lower is better, null is no match.
  // `field` and `len` say which text matched and how much of its start, for highlighting.
  function score(p, q, qKey, qWords) {
    const id = /^\d+$/.test(q) ? "mp-" + q : q; // "149" finds mp-149
    if (p.id === id) return { rank: 0, field: "mp_id", len: id.length };
    if (p.formula === q || (qKey && p.key === qKey)) return { rank: 0, field: "formula", len: p.formula === q ? q.length : 0 };
    if (p.name === q) return { rank: 0, field: "name", len: q.length };
    if (p.name.startsWith(q)) return { rank: 1, field: "name", len: q.length };
    if (p.formula.startsWith(q)) return { rank: 1, field: "formula", len: q.length };
    if (id.startsWith("mp-") && p.id.startsWith(id)) return { rank: 2, field: "mp_id", len: id.length };
    // every typed word starts some word of the name: "gallium ars", "carbide silicon"
    if (qWords.length && qWords.every((w) => p.words.some((n) => n.startsWith(w)))) return { rank: 2, field: "name", len: 0 };
    return null;
  }

  // materials matching `query`, best first: [{m, field, len}]. An empty query matches nothing.
  function search(materials, query) {
    const raw = query.trim();
    const q = raw.toLowerCase();
    if (!q) return [];
    const qKey = formulaKey(raw.replace(/\s+/g, ""));
    const qWords = q.split(/[\s()\-,]+/).filter(Boolean);
    const hits = [];
    for (const p of prepare(materials)) {
      const s = score(p, q, qKey, qWords);
      if (s) hits.push({ ...s, m: p.m });
    }
    return hits.sort((a, b) => a.rank - b.rank || label(a.m).length - label(b.m).length || label(a.m).localeCompare(label(b.m)));
  }

  // a formula as nodes, with each count as a subscript: CaCO3 -> CaCO<sub>3</sub>.
  // `mark` characters from the start are wrapped in <mark> (the part that matched the search).
  function formulaNodes(formula, mark = 0) {
    const out = [];
    let i = 0;
    for (const [part] of formula.matchAll(/\d+|\D+/g)) {
      const node = /\d/.test(part) ? document.createElement("sub") : document.createDocumentFragment();
      append(node, part, Math.max(0, Math.min(mark - i, part.length)));
      out.push(node);
      i += part.length;
    }
    return out;
  }

  // text with its first `mark` characters in a <mark>
  function markedText(text, mark = 0) {
    const f = document.createDocumentFragment();
    append(f, text, Math.min(mark, text.length));
    return f;
  }

  function append(parent, text, mark) {
    if (mark > 0) {
      const m = document.createElement("mark");
      m.textContent = text.slice(0, mark);
      parent.append(m);
    }
    if (mark < text.length) parent.append(text.slice(mark));
  }

  return { search, label, formulaNodes, markedText };
})();
