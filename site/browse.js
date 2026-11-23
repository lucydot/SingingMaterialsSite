// Singing Materials: the Browse page. Search, filter by group, sort and page through every material;
// each name opens it on the Listen page. The state is kept in the URL (?q=&group=&sort=&dir=&page=)
// so a list can be shared. Search is in search.js.
"use strict";

const $ = (id) => document.getElementById(id);
const PER_PAGE = 50;
const SORT_NAMES = { relevance: "best match", name: "name", formula: "formula", mp_id: "mp-id", group: "group" };
const HEADINGS = { name: "Name", formula: "Formula", mp_id: "mp-id", group: "Group" };
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" }); // mp-149 before mp-1029
const KEYS = {
  name: (m) => SMSearch.label(m),
  formula: (m) => m.formula,
  mp_id: (m) => m.mp_id,
  group: (m) => groupsOf(m).map(shortGroup).join(", "),
};

// order of the group buttons (after "All"): element count, chemistry, structure, application
const GROUP_ORDER = [
  "Elements", "Binary compounds", "Ternary compounds", "Quaternary compounds", "Quinary compounds", "Compounds of 6+ elements",
  "Oxides", "Salts", "Minerals",
  "Layered materials", "Perovskites",
  "Semiconductors", "Thermoelectrics", "Energy storage", "Hard materials",
];

// a material's group is one name, or a list of them (materials.yml: group: [Minerals, Perovskites])
function groupsOf(m) {
  return [].concat(m.group);
}

// short group names, to save space on the buttons and in the table: "Binary compounds" -> "Binary"
function shortGroup(g) {
  return g.replace(/ (compounds|materials)$/i, "");
}

const st = { materials: [], groups: [], q: "", group: "", sort: "", dir: "asc", page: 1 };

// "best match" while searching, otherwise by name, unless a column was chosen
const sortKey = () => (st.sort === "relevance" && !st.q ? "name" : st.sort || (st.q ? "relevance" : "name"));

function readURL() {
  const p = new URLSearchParams(location.search);
  st.q = p.get("q") || "";
  st.group = st.groups.includes(p.get("group")) ? p.get("group") : "";
  st.sort = p.get("sort") in SORT_NAMES ? p.get("sort") : "";
  st.dir = p.get("dir") === "desc" ? "desc" : "asc";
  st.page = Math.max(1, parseInt(p.get("page"), 10) || 1);
}

function writeURL() {
  const p = new URLSearchParams();
  if (st.q) p.set("q", st.q);
  if (st.group) p.set("group", st.group);
  if (st.sort) p.set("sort", st.sort);
  if (st.dir === "desc") p.set("dir", "desc");
  if (st.page > 1) p.set("page", st.page);
  history.replaceState(null, "", p.size ? `?${p}` : location.pathname);
}

function results() {
  let rows = st.q ? SMSearch.search(st.materials, st.q) : st.materials.map((m) => ({ m, field: null, len: 0 }));
  if (st.group) rows = rows.filter((h) => groupsOf(h.m).includes(st.group));
  const key = KEYS[sortKey()];
  if (key) {
    const sign = st.dir === "desc" ? -1 : 1;
    rows = rows.slice().sort((a, b) => sign * collator.compare(key(a.m), key(b.m))
      || collator.compare(SMSearch.label(a.m), SMSearch.label(b.m)));
  }
  return rows;
}

function cell(className, ...children) {
  const td = document.createElement("td");
  td.setAttribute("role", "cell"); // phones restyle rows as blocks, which drops their table roles
  td.className = className;
  td.append(...children);
  return td;
}

function row(h) {
  const { m, field, len } = h;
  const link = document.createElement("a");
  link.href = `./?${new URLSearchParams({ m: m.mp_id })}`;
  if (m.name) link.append(SMSearch.markedText(m.name, field === "name" ? len : 0));
  else link.append(...SMSearch.formulaNodes(m.formula, field === "formula" ? len : 0));
  // the mp-id opens the material's Materials Project entry
  const id = document.createElement("a");
  id.className = "mp-id";
  id.href = `https://next-gen.materialsproject.org/materials/${encodeURIComponent(m.mp_id)}`;
  id.target = "_blank";
  id.rel = "noopener";
  id.title = "Open in Materials Project (new tab)";
  id.append(SMSearch.markedText(m.mp_id, field === "mp_id" ? len : 0));
  const hidden = document.createElement("span");
  hidden.className = "visually-hidden";
  hidden.textContent = " (Materials Project, opens in a new tab)";
  id.append(hidden);
  const tr = document.createElement("tr");
  tr.setAttribute("role", "row");
  tr.append(
    cell("name", link),
    // nameless materials already show the formula as their name
    cell("formula", ...(m.name ? SMSearch.formulaNodes(m.formula, field === "formula" ? len : 0) : [])),
    cell("mp", id),
    cell("group", groupsOf(m).map(shortGroup).join(", ")),
  );
  return tr;
}

function pageButton(text, page, { current = false, className = "" } = {}) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = text;
  if (className) b.className = className;
  if (current) b.setAttribute("aria-current", "page");
  if (page === null) b.disabled = true;
  else b.addEventListener("click", () => {
    st.page = page;
    render();
    $("q").scrollIntoView({ block: "nearest" });
  });
  return b;
}

// page numbers: first, last, and two either side of this one, with gaps marked "…"
function pageList(page, pages) {
  const keep = new Set([1, pages, page - 2, page - 1, page, page + 1, page + 2]);
  const out = [];
  for (let n = 1; n <= pages; n++) {
    if (!keep.has(n)) continue;
    if (out.length && n - out[out.length - 1] > 1) out.push(null);
    out.push(n);
  }
  return out;
}

function renderPager(total, pages) {
  const first = (st.page - 1) * PER_PAGE;
  $("showing").textContent = total ? `${first + 1}–${Math.min(first + PER_PAGE, total)} of ${total}` : "";
  const items = [pageButton("‹ prev", st.page > 1 ? st.page - 1 : null)];
  for (const n of pageList(st.page, pages)) {
    if (n === null) {
      const gap = document.createElement("span");
      gap.className = "gap";
      gap.textContent = "…";
      items.push(gap);
    } else {
      const b = pageButton(String(n), n, { current: n === st.page, className: "num" });
      b.setAttribute("aria-label", `Page ${n}`);
      items.push(b);
    }
  }
  const of = document.createElement("span");
  of.className = "page-of";
  of.textContent = `page ${st.page} of ${pages}`;
  items.push(of, pageButton("next ›", st.page < pages ? st.page + 1 : null));
  $("pages").replaceChildren(...items);
  $("pager").hidden = pages <= 1 && !total;
  $("pages").hidden = pages <= 1;
}

function render() {
  const rows = results();
  const pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
  st.page = Math.min(st.page, pages);

  const n = rows.length;
  $("count").textContent = `${n} material${n === 1 ? "" : "s"}`;

  for (const b of $("groups").children) b.setAttribute("aria-pressed", b.value === st.group);

  const key = sortKey();
  for (const th of document.querySelectorAll(".materials th")) {
    const on = th.dataset.sort === key;
    if (on) th.setAttribute("aria-sort", st.dir === "desc" ? "descending" : "ascending");
    else th.removeAttribute("aria-sort");
    const button = th.querySelector("button");
    button.textContent = HEADINGS[th.dataset.sort];
    if (on) button.append(st.dir === "desc" ? " ↓" : " ↑");
  }
  const sorts = st.q ? Object.keys(SORT_NAMES) : Object.keys(KEYS);
  $("sort").replaceChildren(...sorts.map((k) => new Option(SORT_NAMES[k], k, false, k === key)));

  const shown = rows.slice((st.page - 1) * PER_PAGE, st.page * PER_PAGE);
  if (shown.length) {
    $("rows").replaceChildren(...shown.map(row));
  } else {
    const td = cell("empty", st.q ? `No materials match “${st.q}”.` : "No materials.");
    td.colSpan = 4;
    const tr = document.createElement("tr");
    tr.append(td);
    $("rows").replaceChildren(tr);
  }
  renderPager(n, pages);
  writeURL();
}

function buildGroups() {
  const chip = (text, value) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "chip";
    b.value = value;
    b.textContent = text;
    b.addEventListener("click", () => {
      st.group = value;
      st.page = 1;
      render();
    });
    return b;
  };
  $("groups").replaceChildren(chip("All", ""), ...st.groups.map((g) => chip(shortGroup(g), g)));
}

async function main() {
  try {
    const r = await fetch("data/index.json");
    if (!r.ok) throw new Error(`data/index.json: ${r.status}`);
    st.materials = (await r.json()).materials;
  } catch (e) {
    console.error(e);
    $("count").textContent = "Sorry, the materials couldn't be loaded.";
    return;
  }
  const rank = (g) => (GROUP_ORDER.includes(g) ? GROUP_ORDER.indexOf(g) : GROUP_ORDER.length);
  st.groups = [...new Set(st.materials.flatMap(groupsOf))]
    .sort((a, b) => rank(a) - rank(b) || collator.compare(a, b)); // groups not in GROUP_ORDER go last, A-Z
  readURL();
  buildGroups();
  $("q").value = st.q;

  $("q").addEventListener("input", (e) => {
    st.q = e.target.value.trim();
    st.page = 1;
    render();
  });
  $("sort").addEventListener("change", (e) => {
    st.sort = e.target.value;
    st.dir = "asc";
    st.page = 1;
    render();
  });
  for (const th of document.querySelectorAll(".materials th")) {
    th.querySelector("button").addEventListener("click", () => {
      // click the sorted column again to reverse it
      if (sortKey() === th.dataset.sort) st.dir = st.dir === "asc" ? "desc" : "asc";
      else [st.sort, st.dir] = [th.dataset.sort, "asc"];
      st.page = 1;
      render();
    });
  }
  render();
}

main();
