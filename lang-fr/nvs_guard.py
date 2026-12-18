"""Garde de concurrence NVS pour le world model ORBE.

Verification de phase juste avant ecriture + sauvegarde par proprietaire
+ confirmation de fin. Adresse le bug 'concurrence NVS non garantie'.

Reference : BLIND_SPOTS.md point 9.

Usage : python nvs_guard.py
"""
from __future__ import annotations

import enum
import time
from dataclasses import dataclass, field
from typing import Optional, Callable


class Phase(enum.Enum):
    IDLE = "idle"
    COMPUTE = "compute"
    AUDIO = "audio"
    TRANSFER = "transfer"


@dataclass
class NvsGuard:
    """Garde de concurrence pour les ecritures NVS."""

    owner: str = "world_model"
    current_phase: Phase = Phase.IDLE
    pending_writes: list = field(default_factory=list)
    write_log: list = field(default_factory=list)
    write_count: int = 0

    def set_phase(self, phase: Phase):
        """Change la phase courante."""
        self.current_phase = phase

    def can_write(self, requester: str) -> bool:
        """Verifie si une ecriture est autorisee.

        Conditions :
        1. La phase doit etre IDLE (pas de calcul/audio/transfert en cours).
        2. Le demandeur doit etre le proprietaire.
        """
        if self.current_phase != Phase.IDLE:
            self.write_log.append(
                f"REFUSED: {requester} tried to write in phase {self.current_phase.value}")
            return False
        if requester != self.owner:
            self.write_log.append(
                f"REFUSED: {requester} is not owner ({self.owner})")
            return False
        return True

    def write(self, requester: str, key: str, value, confirm: bool = True) -> bool:
        """Ecriture NVS avec garde de phase."""
        if not self.can_write(requester):
            return False
        # verification de phase juste avant l'ecriture (double-check)
        if self.current_phase != Phase.IDLE:
            self.write_log.append(f"ABORTED: phase changed to {self.current_phase.value} during write")
            return False
        # ecriture
        self.pending_writes.append((key, value))
        self.write_count += 1
        self.write_log.append(f"WRITE: {requester} -> {key}={value}")
        if confirm:
            self._confirm(key, value)
        return True

    def _confirm(self, key, value):
        """Confirmation de fin d'ecriture."""
        self.write_log.append(f"CONFIRMED: {key}={value}")

    def owner_write(self, key: str, value, confirm: bool = True) -> bool:
        """Ecriture par le proprietaire (raccourci)."""
        return self.write(self.owner, key, value, confirm)

    def status(self):
        return {
            "phase": self.current_phase.value,
            "owner": self.owner,
            "pending_writes": len(self.pending_writes),
            "write_count": self.write_count,
            "log_entries": len(self.write_log),
        }


def test_nvs_guard():
    guard = NvsGuard(owner="world_model")

    # Test 1 : ecriture en phase IDLE par le proprietaire
    assert guard.owner_write("world_state", {"phase": 0}) is True
    print("Test 1: ecriture IDLE par proprietaire -> OK")

    # Test 2 : ecriture refusee en phase COMPUTE
    guard.set_phase(Phase.COMPUTE)
    assert guard.owner_write("world_state", {"phase": 1}) is False
    print("Test 2: ecriture en COMPUTE refusee -> OK")

    # Test 3 : ecriture refusee par non-proprietaire
    guard.set_phase(Phase.IDLE)
    assert guard.write("other_module", "data", 42) is False
    print("Test 3: ecriture par non-proprietaire refusee -> OK")

    # Test 4 : double-check de phase pendant l'ecriture
    guard.set_phase(Phase.IDLE)
    # simuler un changement de phase pendant l'ecriture
    original_can_write = guard.can_write
    def flaky_can_write(requester):
        result = original_can_write(requester)
        # changer la phase apres le can_write mais avant l'ecriture
        guard.current_phase = Phase.AUDIO
        return result
    guard.can_write = flaky_can_write
    result = guard.write("world_model", "test", 1)
    assert result is False, "double-check doit refuser"
    guard.can_write = original_can_write
    print("Test 4: double-check de phase -> OK")

    # Test 5 : ecritures multiples en IDLE
    guard.set_phase(Phase.IDLE)
    for i in range(5):
        assert guard.owner_write(f"key_{i}", i) is True
    assert guard.write_count == 6  # 1 (test1) + 5
    print(f"Test 5: {guard.write_count} ecritures reussies en IDLE -> OK")

    print("\nNVS guard OK")


if __name__ == "__main__":
    test_nvs_guard()
    g = NvsGuard()
    g.set_phase(Phase.IDLE)
    g.owner_write("state", 42)
    print("\nStatus:", g.status())
    for line in g.write_log:
        print(f"  {line}")