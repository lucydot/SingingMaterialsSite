// Singing Materials helpers for Strudel in Flok. 
// For instructions, see https://www.singingmaterials.xyz/flok.txt

const BASE = "https://www.singingmaterials.xyz/data/materials/";
const ours = new Set(); 

const gain = (p, i) => 0.6 * p.D[i] / Math.sqrt(p.freq.length);
const ringTime = (p, i) => Math.min(2, Math.max(0.05, 0.04 * p.freq[i] / p.width[i]));
const wobble = (p, i) => 12 * Math.log2(1 + p.width[i] / (2 * p.freq[i]));

// the attack and release removes clicking between cycles.
globalThis.chord = (p) => stack(...p.freq.map((f, i) =>
  freq(f).s("sine").gain(gain(p, i)).vib(4).vibmod(wobble(p, i)).attack(0.3).release(0.3)));

globalThis.arp = (p) => seq(...p.freq.map((f, i) =>
  freq(f).s("sine").gain(p.D[i]).decay(ringTime(p, i)).sustain(0)));

globalThis.pluck = (p) => stack(...p.freq.map((f, i) =>
  freq(f).s("triangle").gain(gain(p, i)).decay(ringTime(p, i)).sustain(0)));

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
