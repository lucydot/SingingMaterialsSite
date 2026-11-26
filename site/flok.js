// Singing Materials helpers for Strudel in Flok (or strudel.cc). Not a standalone JS file:
// it uses Strudel's stack, seq and freq, so it only works once Strudel is running.
//
// In a Flok pane, run this block once (Ctrl+Enter):
//
//   import('https://www.singingmaterials.xyz/flok.js').then(() => load(66))
//   silence
//
// then play with the peaks it loads, in a separate block:
//
//   stack(arp(total), pluck(total))
//
// load(...) fetches one or more materials and makes their peaks available to every block:
//   load(66)                      diamond: C, total, and mp66 (mp66.C, mp66.total)
//   load(66, 3159)                two materials: mp66 and mp3159 hold each one's peaks; the plain
//                                 names (C, Al, Cd, Se, total) come from both, and where both have
//                                 one (total here) the last material's wins
//   load(66, 3159, '300K')        a temperature at the end applies to all: 'athermal' (default),
//                                 '300K' or '600K'
//   load('66@300K', '66@600K')    one material at two temperatures: mp66_300K, mp66_600K
// An mp-id can be 66, '66' or 'mp-66'. Each load replaces the names the last one made.

const BASE = "https://www.singingmaterials.xyz/data/materials/";
const ours = new Set(); // the globals load() set, so a new material can replace them

// ---- sounds, as in MP2Strudel's sonify.js (chord, arp, pluck) ----

const gain = (p, i) => 0.6 * p.D[i] / Math.sqrt(p.freq.length);
const ringTime = (p, i) => Math.min(2, Math.max(0.05, 0.04 * p.freq[i] / p.width[i]));
const wobble = (p, i) => 12 * Math.log2(1 + p.width[i] / (2 * p.freq[i]));

globalThis.chord = (p) => stack(...p.freq.map((f, i) =>
  freq(f).s("sine").gain(gain(p, i)).vib(4).vibmod(wobble(p, i))));

globalThis.arp = (p) => seq(...p.freq.map((f, i) =>
  freq(f).s("sine").gain(p.D[i]).decay(ringTime(p, i)).sustain(0)));

globalThis.pluck = (p) => stack(...p.freq.map((f, i) =>
  freq(f).s("triangle").gain(gain(p, i)).decay(ringTime(p, i)).sustain(0)));

// ---- data ----

const isTemp = (a) => a === "athermal" || /^\d+K$/.test(a);

// one material: '66', 'mp-66' or '66@300K' -> {name, peaks: {<element>..., total}}
async function fetchOne(arg, defaultTemp) {
  const [raw, temp = defaultTemp] = String(arg).split("@");
  const id = raw.startsWith("mp-") ? raw : "mp-" + raw;
  const r = await fetch(BASE + id + ".json");
  if (!r.ok) throw new Error(id + " not found (" + r.status + ")");
  const m = await r.json();
  const t = m.by_temp[temp];
  if (!t) throw new Error(id + " has no " + temp + "; try " + m.temps.join(", "));
  const peaks = { ...t.peaks, total: t.total ? t.total.peaks.total : Object.values(t.peaks)[0] };
  // mp66, or mp66_300K when a temperature was asked for with @
  const name = id.replace("-", "") + (String(arg).includes("@") ? "_" + temp : "");
  return { name, label: m.name + " " + id + " (" + temp + ")", peaks };
}

// load(66), load(66, 3159), load(66, 3159, '300K'), load('66@300K', '66@600K')
globalThis.load = async (...args) => {
  const temp = args.length > 1 && isTemp(String(args.at(-1))) ? args.pop() : "athermal";
  const mats = await Promise.all(args.map((a) => fetchOne(a, temp)));

  for (const k of ours) delete globalThis[k];
  ours.clear();
  const set = (k, v) => {
    if (k in globalThis) return console.warn("load: " + k + " is already a Strudel name, so it was skipped");
    globalThis[k] = v;
    ours.add(k);
  };
  // each material by mp-id (mp66.C, mp3159.total), then its elements and total as plain names:
  // a later material replaces an earlier one's C or total
  for (const m of mats) set(m.name, m.peaks);
  const flat = {};
  for (const m of mats) Object.assign(flat, m.peaks);
  for (const [k, p] of Object.entries(flat)) set(k, p);

  for (const m of mats) console.log("loaded " + m.label + " as " + m.name + ": " + Object.keys(m.peaks).join(", "));
  console.log("plain names (last material wins): " + Object.keys(flat).join(", "));
  return mats;
};
