"""Settings loader (T0.4): config/settings.yaml + config/thresholds.yaml + environment."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = Path(os.environ.get("ERS_CONFIG_DIR", ROOT / "config"))


class _Cfg(BaseModel):
    model_config = ConfigDict(extra="allow")


class SimulationCfg(_Cfg):
    n_scenarios: int = 10_000
    float32: bool = True


class CopulaCfg(_Cfg):
    loadings: dict[str, float] = {"factory": 0.4, "commodity": 0.25, "logistics": 0.2}


class ShapleyCfg(_Cfg):
    permutations: int = 200
    scenarios: int = 2000
    antithetic: bool = True


class PlannerCfg(_Cfg):
    greedy_scenarios: int = 4000
    milp_scenarios: int = 300
    milp_time_limit_s: float = 60
    oos_scenarios: int = 10_000
    call_budget_per_day: int = 5
    evoi_answers: int = 16
    evoi_top_items: int = 15


class ForecasterCfg(_Cfg):
    split: list[float] = [0.6, 0.2, 0.2]
    mondrian_min_rows: int = 30
    levels: list[float] = [0.5, 0.8, 0.9]


class ReliabilityCfg(_Cfg):
    kappa0: float = 4.0
    a0: float = 2.0
    b0: float = 1.0
    tol: float = 0.05
    min_obs: int = 3


class LLMCfg(_Cfg):
    model_env: str = "ERS_LLM_MODEL"
    default_model: str = "claude-opus-5-5"
    max_tokens: int = 16000


class PathsCfg(_Cfg):
    db: str = "state/ers.db"
    generated: str = "data/generated"
    reports: str = "reports"


class Thresholds(_Cfg):
    extractor: float = 0.6
    forecaster: float = 0.5
    reliability: float = 0.5
    simulator: float = 0.5
    planner_close_call: float = 0.65
    award: float = 0.7
    extractor_link_min_top1: float = 0.6
    extractor_link_min_margin: float = 0.15
    reliability_disagreement_flag_z: float = 2.0
    reliability_disagreement_human_z: float = 3.0
    simulator_top_k_low_conf: int = 5
    simulator_belief_min_conf: float = 0.5


class Settings(_Cfg):
    simulation: SimulationCfg = SimulationCfg()
    copula: CopulaCfg = CopulaCfg()
    shapley: ShapleyCfg = ShapleyCfg()
    planner: PlannerCfg = PlannerCfg()
    forecaster: ForecasterCfg = ForecasterCfg()
    reliability: ReliabilityCfg = ReliabilityCfg()
    llm: LLMCfg = LLMCfg()
    paths: PathsCfg = PathsCfg()
    thresholds: Thresholds = Thresholds()

    @property
    def llm_model(self) -> str:
        return os.environ.get(self.llm.model_env) or self.llm.default_model

    @property
    def db_path(self) -> Path:
        return Path(os.environ.get("ERS_DB_PATH", self.paths.db))


def _load_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    data = _load_yaml(CONFIG_DIR / "settings.yaml")
    data["thresholds"] = _load_yaml(CONFIG_DIR / "thresholds.yaml")
    return Settings.model_validate(data)
