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
//   stack(arp(all), pluck(all))
//
// load(mpid, temp) fetches a material and makes `all` (the total DOS) and one name per element
// (e.g. Ba, Te) available to every block. mpid can be 66, '66' or 'mp-66'; temp is 'athermal'
// (default), '300K' or '600K'. Run load again (and then your sound block) to change material.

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

globalThis.load = async (mpid, temp = "athermal") => {
  const id = String(mpid).startsWith("mp-") ? String(mpid) : "mp-" + mpid;
  const r = await fetch(BASE + id + ".json");
  if (!r.ok) throw new Error(id + " not found (" + r.status + ")");
  const m = await r.json();
  const t = m.by_temp[temp];
  if (!t) throw new Error(id + " has no " + temp + "; try " + m.temps.join(", "));

  for (const k of ours) delete globalThis[k];
  ours.clear();
  const peaks = { ...t.peaks, all: t.total ? t.total.peaks.total : Object.values(t.peaks)[0] };
  for (const [k, p] of Object.entries(peaks)) {
    if (k in globalThis) { console.warn("load: " + k + " is already a Strudel name; use peaks." + k); continue; }
    globalThis[k] = p;
    ours.add(k);
  }
  globalThis.peaks = peaks;
  console.log("loaded " + m.name + " " + id + " (" + temp + "): " + Object.keys(peaks).join(", "));
  return peaks;
};
