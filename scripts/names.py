"""Systematic names for materials that have no hand-written name in materials.yml, from the formula alone.

    NaCl -> sodium chloride        CaCO3 -> calcium carbonate       LiNbO3 -> lithium niobium oxide
    GaAs -> gallium arsenide       KBe2BO3F2 -> potassium beryllium borate fluoride
    ScSnAu -> scandium tin gold    Mg(OH)2 -> magnesium hydroxide

Rules, simplified from IUPAC: metals first, then non-metals, each in order of electronegativity.
Recognised oxyanions (carbonate, sulfate, ...) are named when they use up all the oxygen. The last
non-metal is an anion with an -ide name, as are strong anions (N, O, S, Se, Te, halogens) just before it;
everything else is named as the element. A material of metals only is a list of its elements. No multiplying prefixes (di-, tri-): the formula is shown
alongside, and polymorphs of one formula share a name.
"""

import re

from pymatgen.core import Composition

# British spellings, as used on the site
SPELLING = {"Cs": "caesium", "Al": "aluminium", "S": "sulfur"}

# -ide names for elements that can be the anion of a compound
IDE = {
    "H": "hydride", "B": "boride", "C": "carbide", "N": "nitride", "O": "oxide", "F": "fluoride",
    "Si": "silicide", "P": "phosphide", "S": "sulfide", "Cl": "chloride", "Ge": "germanide",
    "As": "arsenide", "Se": "selenide", "Br": "bromide", "Sb": "antimonide", "Te": "telluride",
    "I": "iodide", "Bi": "bismuthide",
}

# can be an anion alongside another, more electronegative one
STRONG_ANIONS = {"N", "O", "F", "S", "Cl", "Se", "Br", "Te", "I"}

# oxyanions:(central element, oxygens per central atom, name); a material uses one only if it accounts
# for all its oxygen. Checked in this order.
OXYANIONS = [
    ("H", 1, "hydroxide"),
    ("C", 3, "carbonate"), ("N", 3, "nitrate"), ("N", 2, "nitrite"),
    ("S", 4, "sulfate"), ("S", 3, "sulfite"), ("Se", 4, "selenate"), ("Se", 3, "selenite"),
    ("P", 4, "phosphate"), ("As", 4, "arsenate"), ("V", 4, "vanadate"),
    ("Si", 4, "silicate"), ("Ge", 4, "germanate"), ("B", 3, "borate"),
    ("Cl", 4, "perchlorate"), ("Cl", 3, "chlorate"), ("Br", 3, "bromate"), ("I", 3, "iodate"),
    ("Cr", 4, "chromate"), ("Mo", 4, "molybdate"), ("W", 4, "tungstate"), ("Mn", 4, "permanganate"),
]


def element_name(el):
    return SPELLING.get(el.symbol, el.long_name.lower())


def special_anion(comp):
    """peroxide, superoxide or azide in a binary with an alkali or alkaline-earth metal, from the ratio of
    anion atoms to metal atoms (Li2O2, BaO2, KO2, LiN3), or None."""
    if len(comp) != 2:
        return None
    metal, other = sorted(comp.elements, key=lambda e: e.X)
    if not (metal.is_alkali or metal.is_alkaline):
        return None
    charge = 1 if metal.is_alkali else 2
    per_charge = comp[other] / (comp[metal] * charge)  # anion atoms per unit of metal charge
    names = {("O", 1): "peroxide", ("O", 2): "superoxide", ("N", 3): "azide"}
    for (sym, n), name in names.items():
        if other.symbol == sym and abs(per_charge - n) < 1e-6:
            return f"{element_name(metal)} {name}"
    return None


def systematic_name(formula):
    comp = Composition(formula).reduced_composition
    if special := special_anion(comp):
        return special
    amounts = {el.symbol: amt for el, amt in comp.items()}
    # metals first, then the elements that can be anions, each by electronegativity (so RuP2 is a phosphide)
    els = sorted(comp.elements, key=lambda e: (e.symbol in IDE, e.X, e.Z))
    if len(els) == 1:
        return element_name(els[0])

    oxyanion = None
    if "O" in amounts:
        for centre, n_o, name in OXYANIONS:
            if centre in amounts and abs(amounts["O"] - n_o * amounts[centre]) < 1e-6:
                # the centre must not be the only other element (e.g. CO3 alone is not a carbonate salt)
                if len(amounts) > 2:
                    oxyanion = (centre, name)
                    break
    rest = [e for e in els if not (oxyanion and e.symbol in (oxyanion[0], "O"))]

    # anions: the last element if it can be one, then any strong anions just before it (BiTeI is a
    # telluride iodide, but in ZnSiP2 and KBiO2 silicon and bismuth are cations); at least one cation stays
    anions = []
    for e in reversed(rest):
        capable = e.symbol in IDE if not anions else e.symbol in STRONG_ANIONS
        if capable and len(rest) - len(anions) > 1:
            anions.insert(0, e)
        else:
            break
    cations = [e for e in rest if e not in anions]

    parts = [element_name(e) for e in cations]
    if oxyanion:
        parts.append(oxyanion[1])
    parts += [IDE[e.symbol] for e in anions]
    return " ".join(parts)


# common structures of AB binaries: (space group, atoms in the primitive cell) -> name. The cell size
# matters: 4H- and 6H-SiC share wurtzite's space group but are not wurtzite.
AB_PROTOTYPES = {
    ("F-43m", 2): "zinc blende", ("Fm-3m", 2): "rock salt", ("Pm-3m", 2): "caesium chloride",
    ("P6_3mc", 4): "wurtzite",
}
SUBSCRIPTS = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def pretty_sg(sg):
    """'P6_3/mmc' -> 'P6₃/mmc'."""
    return re.sub(r"_(\d)", lambda m: m.group(1).translate(SUBSCRIPTS), sg)


def structure_label(formula, sg, nsites):
    """a short description of a structure, e.g. 'rock salt' or 'hexagonal'."""
    from pymatgen.symmetry.groups import SpaceGroup

    comp = Composition(formula).reduced_composition
    if len(comp) == 2 and all(abs(a - 1) < 1e-6 for a in comp.values()) and (sg, nsites) in AB_PROTOTYPES:
        return AB_PROTOTYPES[(sg, nsites)]
    try:
        return SpaceGroup(sg).crystal_system
    except Exception:
        return pretty_sg(sg)


def disambiguate(materials):
    """add a structure to the names of generated materials (no `curated` key) that share a name with
    another material of the same formula: 'silicon' -> 'silicon (hexagonal)'. Hand-written names are kept.
    Where that is still not unique, the space group is added, then the number of atoms in the cell."""
    def clashes():
        by = {}
        for m in materials:
            by.setdefault((m["name"], m["formula"]), []).append(m)
        return [m for g in by.values() if len(g) > 1 for m in g if not m.get("curated") and m.get("sg")]

    extras = [
        lambda m: structure_label(m["formula"], m["sg"], m.get("nsites")),
        lambda m: pretty_sg(m["sg"]),
        lambda m: f"{m['nsites']} atoms" if m.get("nsites") else None,
    ]
    added = {}  # id -> labels so far
    for extra in extras:
        for m in clashes():
            label = extra(m)
            if label and label not in added.get(m["id"], []):
                added.setdefault(m["id"], []).append(label)
                base = m["name"].split(" (")[0]
                m["name"] = f"{base} ({', '.join(added[m['id']])})"


if __name__ == "__main__":
    import sys
    for f in sys.argv[1:]:
        print(f, "->", systematic_name(f))
