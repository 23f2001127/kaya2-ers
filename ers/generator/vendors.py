"""Synthetic vendor pool with hidden reliability truth (T2.3, MD §9.3 step 2)."""

from __future__ import annotations

import string

import numpy as np

from ers.generator.model import REGIONS, SYNTH, WORLD_CATEGORIES, FactoryT, VendorT
from ers.schema import EquipmentCategory as Cat

_OVERSEAS_HEAVY = {Cat.POWER_TRANSFORMER, Cat.UNIT_SUB_TRANSFORMER}


def make_vendors(rng: np.random.Generator) -> list[VendorT]:
    n = int(rng.integers(8, 16))
    letters = list(string.ascii_uppercase[:n])
    cats_of: dict[int, list[Cat]] = {i: [] for i in range(n)}

    # every category gets 2–3 vendors (so alternatives and bids exist); vendors carry 1–3 categories
    for cat in WORLD_CATEGORIES:
        k = int(rng.integers(2, 4))
        order = sorted(range(n), key=lambda i: (len(cats_of[i]), rng.random()))
        chosen = [i for i in order if len(cats_of[i]) < 3][:k]
        for i in chosen:
            cats_of[i].append(cat)
    for i in range(n):
        if not cats_of[i]:
            cats_of[i].append(WORLD_CATEGORIES[int(rng.integers(len(WORLD_CATEGORIES)))])
    # the planted demo story needs one power-transformer vendor that also makes unit-sub transformers
    pt = [i for i in range(n) if Cat.POWER_TRANSFORMER in cats_of[i]]
    if not any(Cat.UNIT_SUB_TRANSFORMER in cats_of[i] for i in pt):
        i = min(pt, key=lambda j: len(cats_of[j]))
        if len(cats_of[i]) >= 3:
            others = [c for c in cats_of[i] if c != Cat.POWER_TRANSFORMER]
            cats_of[i] = [Cat.POWER_TRANSFORMER, others[0]]
        cats_of[i].append(Cat.UNIT_SUB_TRANSFORMER)

    biases = rng.normal(0.10, 0.08, n)
    arche = ["typical"] * n
    forced = rng.permutation(n)[:3]
    biases[forced[0]], arche[forced[0]] = rng.uniform(-0.015, 0.015), "honest"
    biases[forced[1]], arche[forced[1]] = rng.uniform(0.23, 0.27), "strong_optimist"
    biases[forced[2]], arche[forced[2]] = rng.uniform(-0.12, -0.08), "padder"
    sigmas = rng.uniform(0.6, 1.6, n)
    n_late = max(1, round(0.2 * n))
    late = set(rng.permutation(n)[:n_late].tolist())
    new_vendors = set(rng.permutation(n)[: int(rng.integers(1, 3))].tolist())

    vendors = []
    for i in range(n):
        n_fac = int(rng.integers(1, 3))
        heavy = any(c in _OVERSEAS_HEAVY for c in cats_of[i])
        p_region = [0.3, 0.3, 0.4] if heavy else [0.6, 0.2, 0.2]
        facs = [FactoryT(f"ven_{letters[i].lower()}_F{k + 1}", str(rng.choice(REGIONS, p=p_region)))
                for k in range(n_fac)]
        vendors.append(VendorT(
            vendor_id=f"ven_{letters[i].lower()}",
            letter=letters[i],
            display_name=f"Vendor-{letters[i]} {SYNTH}",
            categories=sorted(cats_of[i], key=lambda c: WORLD_CATEGORIES.index(c)),
            factories=facs,
            bias=float(biases[i]),
            sigma=float(sigmas[i]),
            late_revealing=i in late,
            archetype=arche[i],
            manuf_effect={c.value: float(rng.normal(0.0, 0.1)) for c in cats_of[i]},
            history_weight=float(0.03 if i in new_vendors else rng.uniform(0.5, 1.5)),
        ))
    return vendors


def vendors_for(vendors: list[VendorT], cat: Cat) -> list[VendorT]:
    return [v for v in vendors if cat in v.categories]
