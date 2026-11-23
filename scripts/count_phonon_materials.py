"""Count how many Materials Project materials have phonon data, without downloading any of it.

Run from the repo root, with MP_API_KEY in a .env file (here or in a parent folder):

    python scripts/count_phonon_materials.py

The total counts distinct materials (the summary endpoint, filtered on has_props=phonon). The
per-method lines count phonon calculations (the phonon endpoint): a material calculated with two
methods appears in both, so the per-method lines can add up to more than the total.
"""

import os

from dotenv import find_dotenv, load_dotenv
from mp_api.client import MPRester

METHODS = ["dfpt", "phonopy", "pheasy"]


def main():
    load_dotenv(find_dotenv(usecwd=True))
    with MPRester(os.getenv("MP_API_KEY")) as mpr:
        materials = mpr.materials.summary.count({"has_props": "phonon", "deprecated": False})
        per_method = {m: mpr.materials.phonon.count({"phonon_method": m}) for m in METHODS}

    print(f"{materials} materials have phonon data")
    print("phonon calculations by method:")
    for method, n in per_method.items():
        print(f"  {method:8} {n}")
    print(f"  {'total':8} {sum(per_method.values())}")


if __name__ == "__main__":
    main()
