"""Build the site's data from materials.yml and phonon_materials.json.

The materials are the hand-written ones in materials.yml (with names, groups and descriptions), then
every other material in phonon_materials.json (written by scripts/list_phonon_materials.py) that has a
phonon calculation by one of --methods (default: dfpt only, to keep the site small). These get a
systematic name from their formula (scripts/names.py), no description, and are grouped by their number
of elements.

Each material uses DFPT phonons where the Materials Project has them, otherwise pheasy (METHOD_PREFERENCE).
Missing DOS are downloaded in bulk, in batches, before any fitting.

For each material: fetch the phonon DOS (cached in cache/), fit peaks with SingingMaterials at each
temperature, and write site/data/materials/<mp_id>.json holding, per temperature, the Strudel code
(MP2Strudel's block, data embedded), the peaks and the chart data, plus the material's description.
Also writes site/data/index.json (the slim list the search runs over: mp-id, name, formula, group, and
the featured mp-ids) and site/data/methods.json (the sonification methods, taken from MP2Strudel's sonify.js).

Run from the repo root, with MP_API_KEY in a .env file (here or in a parent folder):

    python scripts/build_site_data.py                 # every material
    python scripts/build_site_data.py mp-66 mp-149    # only these (index.json still lists all built so far)
    python scripts/build_site_data.py --png           # also save fit plots to cache/plots/
    python scripts/build_site_data.py --index-only    # no fitting: rewrite index.json and copy descriptions
                                                      # from materials.yml into the built files
    python scripts/build_site_data.py --methods dfpt pheasy   # also every pheasy-only material (~26k)

A material that fails (e.g. no phonon data) is reported and skipped; the rest are still built.
"""

import argparse
import contextlib
import json
import os
import re
import sys
import traceback
from pathlib import Path
from unittest import mock

import numpy as np
import yaml

from pymatgen.core import Composition

from names import disambiguate, systematic_name  # scripts/names.py

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"  # <mp_id>_dos.json from SingingMaterials, peaks JSON, plots; git-ignored
OUT = ROOT / "site" / "data"
PHONON_LIST = ROOT / "phonon_materials.json"  # from scripts/list_phonon_materials.py
CHART_POINTS = 400  # DOS curve points per label
METHOD_PREFERENCE = ["dfpt", "pheasy", "phonopy"]  # first one the Materials Project has is used
FETCH_BATCH = 50  # DOS per bulk query
# group for materials not in materials.yml, by number of elements
GROUPS = {1: "Elements", 2: "Binary compounds", 3: "Ternary compounds", 4: "Quaternary compounds", 5: "Quinary compounds"}
GROUP_MANY = "Compounds of 6+ elements"  # none with DFPT data; some pheasy-only materials have up to 7

# sonification methods on the page: what the code ends with, and one line on what you hear
METHODS = {
    "chord": ("chord({x}).slow(2)", "every peak sounds together; taller peaks are louder, broader peaks have more vibrato."),
    "arp": ("arp({x})", "the peaks sound one after another, low to high; taller peaks are louder, sharper peaks ring longer."),
    "pluck": ("pluck({x})", "the chord struck once; taller peaks are louder, sharper peaks ring longer."),
    "spectrum": ("spectrum({x}).slow(2)", "each peak as a band of noise; taller peaks are louder, broader peaks have a wider bandwidth."),
}


def r(values, n):
    return [float(round(float(v), n)) for v in values]


def sig(values, n=4):
    """round to n significant figures (DOS values span many orders of magnitude at low temperature)."""
    return [float(f"{float(v):.{n}g}") for v in values]


def method_snippets(sonify_path):
    """{method: code} from sonify.js: each method's definition plus the helpers it uses, in file order.
    sonify.js is split into blocks at blank lines; blocks that are only comments (examples) are skipped.
    Definitions are `const name = ...` (helpers) or `function name(...)` (methods)."""
    blocks = [b.strip("\n") for b in re.split(r"\n\s*\n", sonify_path.read_text())]
    defined = {}  # name -> block index
    for i, b in enumerate(blocks):
        for name in re.findall(r"^(?:const (\w+)\s*=|function (\w+)\s*\()", b, flags=re.MULTILINE):
            defined[name[0] or name[1]] = i

    def needs(name, seen):
        i = defined[name]
        if i in seen:
            return
        seen.add(i)
        body = re.sub(r"//.*", "", blocks[i])  # names mentioned in comments are not dependencies
        for other, j in defined.items():
            if j != i and re.search(rf"\b{other}\b", body):
                needs(other, seen)

    out = {}
    for method in METHODS:
        seen = set()
        needs(method, seen)
        out[method] = "\n\n".join(blocks[i] for i in sorted(seen))
    return out


def chart_data(fits):
    """DOS curve (downsampled) and fitted peaks for each label, in physical units."""
    f_max = max(float(f["frequencies"][-1]) for f in fits.values()) / 1e12
    # end the x axis where every label's DOS has died away, not at the end of MP's grid
    last = 0.0
    for f in fits.values():
        d = np.asarray(f["densities"])
        if d.max() > 0:
            last = max(last, float(f["frequencies"][np.nonzero(d > 1e-3 * d.max())[0][-1]]) / 1e12)
    x_max = min(f_max, last * 1.04 + 0.2)
    edges = np.linspace(0.0, x_max, CHART_POINTS + 1)
    x = (edges[:-1] + edges[1:]) / 2

    labels = {}
    for label, f in fits.items():
        f_thz = np.asarray(f["frequencies"]) / 1e12
        d = np.asarray(f["densities"])
        # max in each bin, so the curve's peaks stay as tall as the fitted peaks drawn over it
        idx = np.clip(np.searchsorted(edges, f_thz) - 1, 0, CHART_POINTS - 1)
        d = np.clip(d, 0, None)
        y = np.interp(x, f_thz, d, left=0.0, right=0.0)  # for bins narrower than MP's grid, which hold no point
        inside = f_thz <= x_max
        np.maximum.at(y, idx[inside], d[inside])
        labels[label] = {
            "dos": sig(y),
            "peaks": [
                {"freq_THz": c, "dos": h, "fwhm_THz": w, "modes": m}
                for c, h, w, m in zip(
                    r(np.asarray(f["centres"]) / 1e12, 3),
                    sig(f["dos"]),
                    r(np.asarray(f["fwhms"]) / 1e12, 3),
                    sig(f["modes"], 3),
                )
            ],
        }
    return {"x_THz": r(x, 3), "labels": labels}


def pitch_warnings(fits, peaks):
    """one line per peak that sounds outside human hearing (~20 Hz to 20 kHz)."""
    out = []
    for label, f in fits.items():
        for centre, hz in zip(f["centres"], peaks[label]["freq"]):
            where = "below" if hz < 20 else "above" if hz > 20000 else None
            if where:
                out.append(f"{label} peak at {centre / 1e12:.2f} THz -> {hz} Hz ({where} human hearing)")
    return out


def strudel_code(mp2strudel, mp_id, formula, title, projection, settings, temp, peaks_path, peaks):
    """MP2Strudel's data block for one projection at one temperature, with a header saying what it is,
    and a shortcut const per label: the page plays e.g. chord(Ca) or chord(total)."""
    def show(v):
        return ", ".join(f"{k} {x}" for k, x in v.items()) if isinstance(v, dict) else str(v)

    name = mp2strudel.export_name(mp_id, formula, temp)
    header = [
        f"// Singing Materials phonon peaks · {title} {mp_id} ({mp2strudel.temp_tag(temp)})",
        f"// pitch: phonon frequencies transposed down {settings['octaves_down']} octaves (ratios kept)",
        f"// fit: {projection} projection, n_peaks {show(settings['n_peaks'])}, "
        f"smoothing {show(settings['smoothing_THz'])} THz, min frequency {settings['min_frequency_THz']} THz",
    ]
    block = mp2strudel.strudel_block([{"mp_id": mp_id, "formula": formula, "files": {temp: peaks_path}}])
    labels = [lab for lab in peaks if lab.isidentifier()]
    shortcuts = ["// shortcuts to each set of peaks"] + [f"const {lab} = {name}.{lab}" for lab in labels]
    if labels:
        ex = labels[0]
        shortcuts += [
            "",
            "// each shortcut holds one list entry per peak (lowest frequency first):",
            f"//   {ex}.freq    audible pitch of each peak (Hz)",
            f"//   {ex}.width   audible peak width, FWHM (Hz)",
            f"//   {ex}.D       peak DOS / tallest peak's DOS (0-1)",
        ]
    return "\n".join(header) + "\n\n" + block + "\n\n" + "\n".join(shortcuts)


def build_material(m, defaults, mp2strudel, png):
    """fit one material at each temperature; return its index entry."""
    from singingmaterials import frequency_mapping, mp_interface, peak_fitting

    s = {**defaults, **{k: v for k, v in m.items() if k in ("temps", "projection", "n_peaks", "smoothing", "min_frequency")}}
    temps = [None if t == "athermal" else t for t in s["temps"]]
    pitch_map = (1.0, frequency_mapping.phonon_to_audible_octaves(1e12, s["octaves_down"]))

    with contextlib.chdir(CACHE):  # SingingMaterials caches <mp_id>_dos.json in the working directory
        dos_dict = mp_interface.get_dos_raw_mp(m["id"])  # fetched by fetch_missing, so read from the cache
    formula = dos_dict["metadata"].get("formula") or m["formula"]
    if formula != m["formula"]:
        print(f"  warning: {m['id']} is {formula} on the Materials Project, not {m['formula']}")
    title = f"{m['name']}, {formula}" if m.get("name") else formula
    labels = list(peak_fitting._projections(dos_dict, s["projection"]))

    def settings_for(projection, labels):
        """fit settings for one projection. The total DOS ("all" on the page) uses a `total` key in a
        per-element n_peaks / smoothing dict if there is one, otherwise the default."""
        def pick(key):
            v = s[key]
            if projection == "total" and isinstance(v, dict):
                return v.get("total", defaults[key])
            return mp2strudel.settings_for_material(v, labels)
        return {
            "n_peaks": pick("n_peaks"),
            "smoothing_THz": pick("smoothing"),
            "min_frequency_THz": s["min_frequency"],
            "pitch_map": {"THz": pitch_map[0], "Hz": pitch_map[1]},
            "octaves_down": s["octaves_down"],
        }

    def fit(projection, labels, settings, temp, warnings):
        """fit one projection at one temperature: MP2Strudel's peaks and Strudel block, plus the chart data."""
        fits = peak_fitting.fit_dos_peaks(
            dos_dict=dos_dict,
            projection=projection,
            temperature=temp,
            n_peaks=settings["n_peaks"],
            smoothing=settings["smoothing_THz"],
            min_frequency=settings["min_frequency_THz"],
        )
        peaks = mp2strudel.peaks_to_json(fits, settings["octaves_down"])
        name = mp2strudel.export_name(m["id"], formula, temp)  # the const in the Strudel code
        # the element and total fits share the const name (the page shows one at a time), not the file
        stem = f"{name}_{projection}"
        peaks_path = CACHE / "peaks" / f"{stem}.json"  # strudel_block reads the peaks from this file
        peaks_path.write_text(json.dumps(peaks, indent=1, ensure_ascii=False))
        block = strudel_code(mp2strudel, m["id"], formula, title, projection, settings, temp, peaks_path, peaks)
        chart = chart_data(fits)
        for label, p in peaks.items():  # audible pitch of each peak, for the chart tooltip
            for peak, hz in zip(chart["labels"][label]["peaks"], p["freq"]):
                peak["audible_Hz"] = hz
        warnings.extend(pitch_warnings(fits, peaks))
        if png:
            mp2strudel.save_plot(fits, CACHE / "plots" / f"{stem}.png")
        return {"name": name, "strudel": block, "peaks": peaks, "chart": chart}

    settings = settings_for(s["projection"], labels)
    total_settings = settings_for("total", ["total"])
    by_temp, warnings = {}, {}
    for temp in temps:
        tag, w = mp2strudel.temp_tag(temp), []
        by_temp[tag] = fit(s["projection"], labels, settings, temp, w)
        by_temp[tag]["total"] = fit("total", ["total"], total_settings, temp, w)  # "all" on the page
        if w:
            warnings[tag] = w

    data = {
        "mp_id": m["id"],
        "name": m.get("name", ""),
        "formula": formula,
        "description": m.get("description", ""),
        "phonon_method": m["method"],
        "projection": s["projection"],
        "labels": labels,
        "settings": settings,
        "total_settings": total_settings,
        "temps": list(by_temp),
        "pitch_warnings": warnings,
        "by_temp": by_temp,
    }
    path = OUT / "materials" / f"{m['id']}.json"
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    n_warn = sum(len(v) for v in warnings.values())
    print(f"  wrote {path.relative_to(ROOT)} ({path.stat().st_size // 1024} kB, {m['method']}, labels {', '.join(labels)}"
          + (f", {n_warn} pitch warnings" if n_warn else "") + ")")
    return {"labels": labels, "temps": list(by_temp), "formula": formula}


def all_materials(curated, methods):
    """materials.yml's entries, then every other material in phonon_materials.json with a calculation by
    one of `methods`. Each gets `method` (the preferred one the Materials Project has; None if it has no
    phonon data) and `phonon_id`."""
    listed = {e["id"]: e for e in json.loads(PHONON_LIST.read_text())} if PHONON_LIST.is_file() else {}
    if not listed:
        print(f"warning: no {PHONON_LIST.name}; run scripts/list_phonon_materials.py. Building materials.yml only.")

    def with_method(m, ids):
        method = next((k for k in METHOD_PREFERENCE if k in ids), None)
        return {**m, "method": method, "phonon_id": ids.get(method)}

    out = [with_method({**m, "curated": True}, listed.get(m["id"], {}).get("phonon_ids", {})) for m in curated]
    seen = {m["id"] for m in curated}
    # the Materials Project lists some structures twice; keep one material per (formula, space group, atoms
    # in the cell): the curated one, otherwise the lowest mp-id (the list is in mp-id order)
    structure = lambda e: (e["formula"], e["sg"], e.get("nsites"))
    structures = {structure(listed[i]) for i in seen if i in listed}
    for e in listed.values():
        if e["id"] in seen or not set(e["phonon_ids"]) & set(methods) or structure(e) in structures:
            continue
        structures.add(structure(e))
        group = GROUPS.get(e["nelements"], GROUP_MANY)
        name = systematic_name(e["formula"])
        out.append(with_method({"id": e["id"], "name": name, "formula": e["formula"], "sg": e["sg"],
                                "nsites": e.get("nsites"), "group": group}, e["phonon_ids"]))
    disambiguate(out)  # polymorphs: 'silicon' and 'silicon (hexagonal)'

    # every material is also in its element-count group (Elements, Binary compounds, ...), so those groups
    # are complete; materials.yml only needs the descriptive groups. `group` stays a string when single.
    for m in out:
        groups = [m["group"]] if isinstance(m["group"], str) else list(m["group"])
        count = GROUPS.get(len(Composition(m["formula"]).elements), GROUP_MANY)
        if count not in groups:
            groups.append(count)
        m["group"] = groups[0] if len(groups) == 1 else groups
    return out


def cached_method(mp_id):
    """phonon method of the cached DOS, or None if there is none. Caches written before methods were
    recorded came from SingingMaterials, which only fetches DFPT."""
    path = CACHE / f"{mp_id}_dos.json"
    if not path.is_file():
        return None
    with open(path) as f:
        return json.load(f)["metadata"].get("phonon_method", "dfpt")


def fetch_missing(materials):
    """download the DOS of every material without one in the cache (or with one from another method),
    in bulk, and cache it as SingingMaterials does. Return the ids that could not be fetched."""
    from dotenv import find_dotenv, load_dotenv
    from emmet.core.mpid import AlphaID
    from emmet.core.phonon import PhononDOS
    from mp_api.client import MPRester
    from singingmaterials import mp_interface

    todo = [m for m in materials if m["method"] and cached_method(m["id"]) != m["method"]]
    if not todo:
        return set()
    print(f"downloading {len(todo)} phonon DOS in batches of {FETCH_BATCH}...")

    def save(m, dos):
        """cache via SingingMaterials' own conversion, handing it the DOS instead of letting it fetch."""
        if (CACHE / f"{m['id']}_dos.json").exists():
            (CACHE / f"{m['id']}_dos.json").unlink()  # from another method
        with contextlib.chdir(CACHE), mock.patch.object(mp_interface, "dos_data_from_mp_id", lambda _: dos):
            d = mp_interface.get_dos_raw_mp(m["id"])
        d["metadata"]["phonon_method"] = m["method"]
        with contextlib.chdir(CACHE):
            mp_interface.save_dos_json(d, Path(f"{m['id']}_dos.json"))

    failed = set()
    load_dotenv(find_dotenv(usecwd=True))
    with MPRester(os.getenv("MP_API_KEY")) as mpr:
        rester = mpr.materials.phonon
        for method in METHOD_PREFERENCE:
            batch_all = [m for m in todo if m["method"] == method]
            for start in range(0, len(batch_all), FETCH_BATCH):
                batch = batch_all[start:start + FETCH_BATCH]
                by_alpha = {str(AlphaID(m["phonon_id"].split("-")[-1], padlen=8)): m for m in batch}
                try:
                    # bulk query of the table that get_dos_from_phonon_id reads one row of (private API)
                    table, _ = rester._get_delta_table(
                        "materialsproject-parsed", "phonon/electronic-structure/dos/", label="ph_dos")
                    ids = ",".join(f"'{a}'" for a in by_alpha)
                    rows = rester._query_delta_single(
                        f"SELECT identifier, dos FROM {table} WHERE identifier IN ({ids}) AND phonon_method='{method}'",
                        label=table,
                    ).to_pylist(maps_as_pydicts="strict")
                    got = {str(r["identifier"]): r["dos"] for r in rows if r.get("dos") is not None}
                except Exception as e:  # fall back to one query per material
                    print(f"  bulk query failed ({e}); fetching this batch one at a time")
                    got = {}
                    for a, m in by_alpha.items():
                        with contextlib.suppress(Exception):
                            got[a] = rester.get_dos_from_phonon_id(m["phonon_id"], method)
                for a, m in by_alpha.items():
                    try:
                        dos = got[a]
                        save(m, dos if isinstance(dos, PhononDOS) else PhononDOS(**dos))
                    except Exception as e:
                        print(f"  {m['id']}: could not fetch {method} DOS ({type(e).__name__}: {e})")
                        failed.add(m["id"])
                print(f"  {method}: {min(start + FETCH_BATCH, len(batch_all))}/{len(batch_all)}")
    return failed


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mp_ids", nargs="*", help="only build these (default: all)")
    p.add_argument("--materials", type=Path, default=ROOT / "materials.yml")
    p.add_argument("--methods", nargs="+", default=["dfpt"], choices=METHOD_PREFERENCE,
                   help="add materials from phonon_materials.json that have one of these methods (default: dfpt). "
                        "materials.yml entries are always built, with whichever method they have.")
    p.add_argument("--mp2strudel", type=Path, default=ROOT.parent / "MP2Strudel", help="MP2Strudel folder")
    p.add_argument("--png", action="store_true", help="also save fit plots to cache/plots/")
    p.add_argument("--index-only", action="store_true", help="skip fitting; only rewrite index.json")
    args = p.parse_args()

    config = yaml.safe_load(args.materials.read_text())
    defaults, curated = config["defaults"], config["materials"]
    unknown = set(config.get("featured", [])) - {m["id"] for m in curated}
    if unknown:
        p.error(f"featured but not in {args.materials.name}: {', '.join(sorted(unknown))}")
    materials = all_materials(curated, args.methods)
    unknown = set(args.mp_ids) - {m["id"] for m in materials}
    if unknown:
        p.error(f"not in {args.materials.name} or {PHONON_LIST.name} (with --methods): {', '.join(sorted(unknown))}")

    for d in (CACHE / "peaks", CACHE / "plots", OUT / "materials"):
        d.mkdir(parents=True, exist_ok=True)

    failed, skip = [], set()
    if not args.index_only:
        sys.path.insert(0, str(args.mp2strudel.resolve()))
        import mp2strudel

        to_build = [m for m in materials if not args.mp_ids or m["id"] in args.mp_ids]
        for m in to_build:
            if not m["method"]:
                print(f"{m['id']} {m.get('name', m['formula'])}: no phonon data on the Materials Project, skipped")
                failed.append(m)
        unfetched = fetch_missing(to_build)
        failed += [m for m in to_build if m["id"] in unfetched]
        skip = {m["id"] for m in failed}

    for m in materials:
        if args.index_only or (args.mp_ids and m["id"] not in args.mp_ids) or m["id"] in skip:
            continue
        print(f"{m['id']} {m.get('name', m['formula'])}")
        try:
            build_material(m, defaults, mp2strudel, args.png)
        except Exception as e:
            print(f"  FAILED: {e}")
            if not isinstance(e, ValueError):
                traceback.print_exc()
            failed.append(m)

    # the index lists every material that has a built data file: materials.yml's in its order, then the
    # rest by mp-id. It is kept slim (no descriptions; no name where there is none) because the search
    # loads all of it; the description lives in each material's own file, refreshed here so editing
    # materials.yml needs no refit.
    index = []
    for m in materials:
        path = OUT / "materials" / f"{m['id']}.json"
        if not path.is_file():
            continue
        d = json.loads(path.read_text())
        changed = False
        for key in ("name", "description"):  # so renaming needs no refit
            if d.get(key, "") != m.get(key, ""):
                d[key] = m.get(key, "")
                changed = True
        if changed:
            path.write_text(json.dumps(d, separators=(",", ":"), ensure_ascii=False))
        entry = {"mp_id": m["id"], "name": m.get("name"), "formula": d["formula"], "group": m["group"]}
        index.append({k: v for k, v in entry.items() if v})
    built = {e["mp_id"] for e in index}
    featured = [i for i in config.get("featured", []) if i in built]
    out = {"featured": featured, "materials": index}
    (OUT / "index.json").write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))

    if not args.index_only:
        snippets = method_snippets(args.mp2strudel / "sonify.js")
        methods = [{"name": k, "play": play, "describe": describe, "code": snippets[k]} for k, (play, describe) in METHODS.items()]
        (OUT / "methods.json").write_text(json.dumps(methods, indent=1, ensure_ascii=False))

    print(f"\n{len(index)} of {len(materials)} materials on the site (site/data/index.json)")
    if failed:
        print(f"{len(failed)} failed this run: " + ", ".join(f"{m['id']} {m.get('name', m['formula'])}" for m in failed))
        print("If they have no phonon data, run scripts/check_materials.py --fix.")


if __name__ == "__main__":
    main()
