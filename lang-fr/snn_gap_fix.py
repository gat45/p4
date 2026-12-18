"""Fix SNN gap mask - invalidation des spikes apres un gap.

Bug : orb_gap efface les cellules mais conserve fired et rates
(39 bits actifs, 0 spikes). Ce module simule la correction.

Reference : BLIND_SPOTS.md point 7.

Usage : python snn_gap_fix.py
"""
from __future__ import annotations

import numpy as np


class SnnState:
    """Etat SNN avec cellules, fired, rates."""

    def __init__(self, n_cells=200, n_rates=11):
        self.cells = np.zeros(n_cells, dtype=np.float32)
        self.fired = np.zeros(n_cells, dtype=bool)
        self.rates = np.zeros(n_rates, dtype=np.float32)
        self.n_active = 0

    def step(self, inputs):
        """Un pas SNN."""
        self.cells += inputs[:len(self.cells)] if len(inputs) >= len(self.cells) else 0
        self.fired = self.cells > 0.5
        self.rates = np.random.rand(len(self.rates)).astype(np.float32) * 0.5
        self.n_active = int(self.fired.sum())

    def gap_old(self):
        """Ancien comportement : efface les cellules mais garde fired et rates."""
        self.cells[:] = 0.0
        # BUG : fired et rates ne sont pas invalides
        # self.fired reste, self.rates reste

    def gap_fixed(self):
        """Comportement corrige : invalide aussi fired et rates."""
        self.cells[:] = 0.0
        self.fired[:] = False
        self.rates[:] = 0.0
        self.n_active = 0


def test_gap_fix():
    rng = np.random.default_rng(0)
    # Simuler un gap
    state = SnnState(200, 11)
    inputs = rng.standard_normal(200).astype(np.float32)
    state.step(inputs)
    print(f"Avant gap: active={state.n_active}, rates_sum={state.rates.sum():.3f}")

    # Ancien comportement
    state_old = SnnState(200, 11)
    state_old.cells = state.cells.copy()
    state_old.fired = state.fired.copy()
    state_old.rates = state.rates.copy()
    state_old.n_active = state.n_active
    state_old.gap_old()
    print(f"Apres gap (ancien): active={state_old.n_active}, rates_sum={state_old.rates.sum():.3f}, "
          f"fired_active={state_old.fired.sum()}")

    # Comportement corrige
    state_new = SnnState(200, 11)
    state_new.cells = state.cells.copy()
    state_new.fired = state.fired.copy()
    state_new.rates = state.rates.copy()
    state_new.n_active = state.n_active
    state_new.gap_fixed()
    print(f"Apres gap (corrige): active={state_new.n_active}, rates_sum={state_new.rates.sum():.3f}, "
          f"fired_active={state_new.fired.sum()}")

    assert state_old.fired.sum() > 0, "ancien bug : fired reste actif"
    assert state_new.fired.sum() == 0, "corrige : fired invalide"
    assert state_new.rates.sum() == 0, "corrige : rates invalide"
    assert state_new.n_active == 0, "corrige : n_active remis a 0"
    print("\nGap fix OK : fired et rates invalides apres gap")


if __name__ == "__main__":
    test_gap_fix()