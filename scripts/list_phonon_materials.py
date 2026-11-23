"""List every Materials Project material with phonon data, and write it to phonon_materials.json.

Run from the repo root, with MP_API_KEY in a .env file (here or in a parent folder):

    python scripts/list_phonon_materials.py

build_site_data.py reads this list (as well as the hand-written materials.yml) to decide what to build.
Each entry is {id, formula, sg, nelements, nsites, phonon_ids: {method: phonon calculation id}}; a material can
have more than one method (dfpt, pheasy, ...). Re-run it to pick up new Materials Project data.
"""

import json
import os
from pathlib import Path

from dotenv import find_dotenv, load_dotenv
from mp_api.client import MPRester

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "phonon_materials.json"


def main():
    load_dotenv(find_dotenv(usecwd=True))
    with MPRester(os.getenv("MP_API_KEY")) as mpr:
        docs = mpr.materials.summary.search(
            has_props=["phonon"],
            fields=["material_id", "formula_pretty", "symmetry", "nelements", "nsites", "phonon_IDs"],
        )

    entries = []
    for d in docs:
        ids = {method: str(pids[0]) for method, pids in (d.phonon_IDs or {}).items() if pids}
        if not ids:
            continue
        entries.append({
            "id": str(d.material_id),
            "formula": d.formula_pretty,
            "sg": d.symmetry.symbol if d.symmetry else None,
            "nelements": d.nelements,
            "nsites": d.nsites,
            "phonon_ids": dict(sorted(ids.items())),
        })
    entries.sort(key=lambda e: int(e["id"].split("-")[-1]))

    # one entry per line: small diffs when the list is refreshed
    OUT.write_text("[\n" + ",\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n]\n")

    counts = {}
    for e in entries:
        for method in e["phonon_ids"]:
            counts[method] = counts.get(method, 0) + 1
    print(f"wrote {OUT.relative_to(ROOT)}: {len(entries)} materials ("
          + ", ".join(f"{n} {m}" for m, n in sorted(counts.items())) + ")")


if __name__ == "__main__":
    main()
