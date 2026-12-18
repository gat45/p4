"""Demande bornee pour le world model ORBE.

Remplace la moyenne mobile (non bornee) par une borne prudente
(quantile 95 ou max observe) pour la demande en ressources.

Reference : BLIND_SPOTS.md point 8.

Usage : python world_demand.py
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np


class DemandEstimator:
    """Estimateur de demande avec borne prudente."""

    def __init__(self, history_size=100, quantile=0.95):
        self.history = []
        self.history_size = history_size
        self.quantile = quantile

    def observe(self, demand):
        """Observe une demande."""
        self.history.append(float(demand))
        if len(self.history) > self.history_size:
            self.history = self.history[-self.history_size:]

    def moving_average(self):
        """Moyenne mobile (ancien comportement, non borne)."""
        if not self.history:
            return 0.0
        return float(np.mean(self.history))

    def prudent_bound(self):
        """Borne prudente : quantile 95 ou max observe."""
        if not self.history:
            return 0.0
        q = float(np.quantile(self.history, self.quantile))
        mx = float(np.max(self.history))
        return max(q, mx * 0.9)  # au moins 90% du max

    def max_observed(self):
        """Max observe (borne stricte)."""
        if not self.history:
            return 0.0
        return float(np.max(self.history))

    def compare(self):
        """Compare les trois methodes."""
        return {
            "moving_average": self.moving_average(),
            "prudent_bound": self.prudent_bound(),
            "max_observed": self.max_observed(),
            "n_samples": len(self.history),
        }


def test_demand():
    rng = np.random.default_rng(0)
    # Simuler une demande avec un pic
    demands = list(rng.normal(50, 10, 90)) + [200.0]  # pic a 200
    est = DemandEstimator(history_size=100, quantile=0.95)
    for d in demands:
        est.observe(d)

    result = est.compare()
    print("Demande estimee :")
    for k, v in result.items():
        print(f"  {k}: {v:.2f}")

    # La borne prudente doit etre proche du max (200) pas de la moyenne (~55)
    assert result["prudent_bound"] > result["moving_average"], \
        "La borne prudente doit etre > moyenne mobile"
    assert result["prudent_bound"] >= 180, \
        "La borne prudente doit capturer le pic"
    print("\nDemande bornee OK : la borne prudente capture le pic")


if __name__ == "__main__":
    test_demand()