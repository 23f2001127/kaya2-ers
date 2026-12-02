"""Shared fixtures. Generated worlds are built once per test session (≈5 s each)."""

from __future__ import annotations

from pathlib import Path

import pytest

from ers.generator.world import generate_world


@pytest.fixture(scope="session")
def world7(tmp_path_factory) -> Path:
    return generate_world(7, tmp_path_factory.mktemp("world7"))


@pytest.fixture(scope="session")
def world42(tmp_path_factory) -> Path:
    return generate_world(42, tmp_path_factory.mktemp("world42"))


@pytest.fixture(scope="session")
def world_inputs(world42):
    """(project, items, activities, beliefs, forecaster, reliability, catalog) for seed 42."""
    from ers.common.io import read_json
    from ers.pipeline.beliefs import build_beliefs
    from ers.schema import Action, Activity, Item, Project
    from ers.specialists.forecaster.fit import fit_history as fit_fc
    from ers.specialists.reliability.model import fit_history as fit_rel
    p = Project.model_validate(read_json(world42 / "project.json"))
    items = [Item.model_validate(i) for i in read_json(world42 / "items.json")]
    acts = [Activity.model_validate(a) for a in read_json(world42 / "activities.json")]
    cat = [Action.model_validate(a) for a in read_json(world42 / "catalog" / "actions.json")]
    fm, rm = fit_fc(world42, persist=False), fit_rel(world42)
    beliefs, _ = build_beliefs(items, p.as_of, fm, rm)
    return p, items, acts, beliefs, fm, rm, cat
