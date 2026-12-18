"""Tests du selecteur de quantification sous budget."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from precision_lab.selector import select_profile

TABLE = {
    "Q8": {"bytes": 340340, "ppl": 29.2858, "experimental": False},
    "INT3": {"bytes": 144756, "ppl": 33.9417, "experimental": True},
    "MIXED": {"bytes": 136500, "ppl": 34.9350, "experimental": True},
    "TERN": {"bytes": 104052, "ppl": 50.5735, "experimental": True},
}


def test_default_without_opt_in():
    r = select_profile(TABLE, 100000, 10.0, allow_experimental=False)
    assert r["selected"] == "Q8" and r["is_default"]


def test_selects_best_fitting_when_allowed():
    r = select_profile(TABLE, 140000, 1.25, allow_experimental=True)
    assert r["selected"] == "MIXED" and r["bytes"] == 136500
    assert "suggestion" in r["deployment"]


def test_ppl_guard_and_budget():
    # ratio 1.17 : INT3 (1.159) passe, MIXED (1.193) non.
    r = select_profile(TABLE, 150000, 1.17, allow_experimental=True)
    assert r["selected"] == "INT3"
    # ratio 1.20 : MIXED (1.193) passe aussi et est plus petit.
    r = select_profile(TABLE, 150000, 1.20, allow_experimental=True)
    assert r["selected"] == "MIXED"
    r = select_profile(TABLE, 50000, 10.0, allow_experimental=True)
    assert r["selected"] == "Q8"
    r = select_profile(TABLE, 400000, 1.05, allow_experimental=True)
    assert r["selected"] == "Q8"


def test_invalid_inputs():
    with pytest.raises(ValueError):
        select_profile({}, 1000)
    with pytest.raises(ValueError):
        select_profile(TABLE, 0)
    with pytest.raises(ValueError):
        select_profile(TABLE, 1000, 0.5)
    with pytest.raises(ValueError):
        select_profile(TABLE, 1000, 100.0)
