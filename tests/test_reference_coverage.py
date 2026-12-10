"""Bundle timestamps alone predict whether the gapped temporal reference can be built."""

import numpy as np
import pytest

from p9search.limits import FieldDataError
from p9search.science.preprocessing import require_reference_coverage, temporal_reference


def test_coverage_check_agrees_with_temporal_reference():
    rng = np.random.default_rng(581)
    outcomes = set()
    for _ in range(60):
        t = 1400 + np.sort(rng.uniform(0, 27, 1250))
        keep = rng.uniform(size=len(t)) > 0.05
        start = rng.uniform(t.min() - 2, t.max())
        keep &= ~((t >= start) & (t < start + rng.uniform(0, 4)))
        cube = rng.normal(size=(len(t), 2, 2))
        try:
            temporal_reference(cube, t, keep)
            built = True
        except FieldDataError:
            built = False
        try:
            require_reference_coverage(t, keep)
            covered = True
        except FieldDataError:
            covered = False
        assert covered == built
        outcomes.add(built)
    assert outcomes == {True, False}


def test_short_gap_at_sector_edge_fails_with_located_message():
    # A 2.3 d gap ending 0.7 d before the sector end starves only the final knot.
    t = np.linspace(1382.0, 1409.37, 1288)
    keep = ~((t >= 1406.37) & (t < 1408.67))
    with pytest.raises(FieldDataError, match=r"sector 3: 1 of 111 knots.*t=1409\.370"):
        require_reference_coverage(t, keep, "sector 3")
    require_reference_coverage(t, np.ones_like(keep))
