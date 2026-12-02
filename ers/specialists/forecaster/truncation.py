"""In-progress stages: remaining duration y − e given y > e (T3.2.4, MD §7.2)."""

from __future__ import annotations

from collections.abc import Sequence

from ers.common.dist import Dist
from ers.schema import DurationDistribution, Provenance


def remaining(dd: DurationDistribution, elapsed_days: float, extra_provenance: Sequence[Provenance] = ()
              ) -> DurationDistribution:
    if elapsed_days <= 0:
        return dd
    rest = Dist.of(dd).truncate_below(elapsed_days)
    return rest.to_schema(list(dd.provenance) + list(extra_provenance), dd.calibration)
