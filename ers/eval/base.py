"""ERS as it would run on a held-out project at `as_of`: the real pipeline on an in-memory store.

Visible files only (the pipeline never reads `_truth/`); documents go through S1 with the free rule extractor.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ers.pipeline import project as PRJ
from ers.pipeline import run as RUN
from ers.pipeline import state as ST
from ers.schema import PipelineResult
from ers.state.repo import Repo


@dataclass
class ERSRun:
    world: Path
    repo: Repo
    pid: str
    cfg: RUN.PipelineConfig
    inputs: RUN.ProjectInputs
    result: PipelineResult
    seconds: float


def ers_run(w: Path, profile: str = "fast", seed: int = 0, chases: bool = True) -> ERSRun:
    import time

    from ers.specialists.extractor.local import RuleLLM
    repo = Repo(":memory:")
    pid = ST.init_project(w, repo)
    cfg = PRJ.config(profile, seed)
    cfg.chases = chases
    t0 = time.perf_counter()
    env = RUN.run_pipeline(pid, repo=repo, config=cfg, llm=RuleLLM())
    secs = time.perf_counter() - t0
    inputs = RUN.project_inputs(repo, pid, cfg)
    return ERSRun(Path(w), repo, pid, cfg, inputs, env.result, secs)
