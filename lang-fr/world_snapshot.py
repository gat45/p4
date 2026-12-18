"""World model atomique multi-horizon pour ORBE.

Snapshot atomique (lecture unique des 5 grandeurs), multi-horizon (100 ms / 1 s),
prediction conditionnee par action, journal de regret.

Reference : BLIND_SPOTS.md point 1, INTEGRATION_PLAN.md P0.

Usage : python world_snapshot.py --out artifacts/world_snapshot.json
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np


class WorldSnapshot:
    """Snapshot atomique des 5 ressources + phase."""

    FIELDS = ["heap_free", "dma_block", "psram_free", "cpu_us", "audio_underruns"]

    def __init__(self):
        self.data = {f: 0 for f in self.FIELDS}
        self.phase = 0  # 0=idle, 1=compute, 2=audio, 3=transfer
        self.timestamp_ms = 0
        self.horizon_100 = None  # prediction 100ms
        self.horizon_1000 = None  # prediction 1s

    def capture(self, heap_free, dma_block, psram_free, cpu_us, audio_underruns, phase):
        """Capture atomique : une seule lecture de toutes les grandeurs."""
        self.data = {
            "heap_free": int(heap_free),
            "dma_block": int(dma_block),
            "psram_free": int(psram_free),
            "cpu_us": int(cpu_us),
            "audio_underruns": int(audio_underruns),
        }
        self.phase = int(phase)
        self.timestamp_ms = int(time.time() * 1000)
        return dict(self.data)

    def predict(self, action, horizon_ms=100):
        """Prediction conditionnee par action.

        action: 0=repos, 1=compute, 2=audio, 3=transfer
        Retourne la prediction pour l'horizon donne.
        """
        # Modele simple : extrapolation lineaire + effet de l'action
        pred = dict(self.data)
        # Effet de l'action sur les ressources
        if action == 0:  # repos
            pred["cpu_us"] = max(0, pred["cpu_us"] - 100)
            pred["audio_underruns"] = max(0, pred["audio_underruns"])
        elif action == 1:  # compute
            pred["cpu_us"] = pred["cpu_us"] + 500
            pred["heap_free"] = max(0, pred["heap_free"] - 1024)
        elif action == 2:  # audio
            pred["audio_underruns"] = max(0, pred["audio_underruns"] - 1)
            pred["cpu_us"] = pred["cpu_us"] + 200
        elif action == 3:  # transfer
            pred["psram_free"] = max(0, pred["psram_free"] - 512)
            pred["cpu_us"] = pred["cpu_us"] + 300

        # Facteur d'horizon
        factor = horizon_ms / 100.0
        for k in ["cpu_us"]:
            pred[k] = int(pred[k] * factor)

        if horizon_ms <= 100:
            self.horizon_100 = pred
        else:
            self.horizon_1000 = pred
        return pred

    def regret(self, actual):
        """Calcule le regret : difference entre prediction et observation reelle."""
        if self.horizon_100 is None:
            return None
        pred = self.horizon_100
        reg = {}
        for k in self.FIELDS:
            reg[k] = abs(pred.get(k, 0) - actual.get(k, 0))
        reg["total"] = sum(reg.values())
        return reg

    def to_dict(self):
        return {
            "data": self.data,
            "phase": self.phase,
            "timestamp_ms": self.timestamp_ms,
            "horizon_100": self.horizon_100,
            "horizon_1000": self.horizon_1000,
        }


class WorldModelMultiHorizon:
    """World model avec multi-horizon (100ms / 1s) non fusionnes."""

    def __init__(self):
        self.snapshots = []  # historique
        self.current = WorldSnapshot()

    def observe(self, **kwargs):
        """Capture un snapshot atomique."""
        snap = WorldSnapshot()
        snap.capture(**kwargs)
        self.current = snap
        self.snapshots.append(snap)
        # garder les 100 derniers
        if len(self.snapshots) > 100:
            self.snapshots = self.snapshots[-100:]
        return snap

    def predict_100ms(self, action):
        return self.current.predict(action, 100)

    def predict_1s(self, action):
        return self.current.predict(action, 1000)

    def evaluate_regret(self, actual):
        return self.current.regret(actual)

    def summary(self):
        return {
            "n_snapshots": len(self.snapshots),
            "current": self.current.to_dict(),
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("artifacts/world_snapshot.json"))
    args = ap.parse_args()

    wm = WorldModelMultiHorizon()

    # Simulation : 10 observations
    rng = np.random.default_rng(0)
    for i in range(10):
        snap = wm.observe(
            heap_free=int(100000 + rng.integers(-1000, 1000)),
            dma_block=int(524288 + rng.integers(-10000, 10000)),
            psram_free=int(2000000 + rng.integers(-50000, 50000)),
            cpu_us=int(1000 + rng.integers(-200, 200)),
            audio_underruns=int(rng.integers(0, 3)),
            phase=int(rng.integers(0, 4)),
        )
        # prediction pour action compute
        p100 = wm.predict_100ms(1)
        p1s = wm.predict_1s(1)
        # regret
        actual = {
            "heap_free": snap.data["heap_free"] - 500,
            "dma_block": snap.data["dma_block"],
            "psram_free": snap.data["psram_free"] - 200,
            "cpu_us": snap.data["cpu_us"] + 300,
            "audio_underruns": snap.data["audio_underruns"],
        }
        reg = wm.evaluate_regret(actual)
        print(f"obs {i}: phase={snap.phase} regret_total={reg['total'] if reg else 'N/A'}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(wm.summary(), indent=2), encoding="utf-8")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()