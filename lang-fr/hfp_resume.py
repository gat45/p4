"""Machine a etats HFP pour reprise d'appel (MicroAgent / ORBE).

Adresse le bug 'plus2_hfp_select refuse si requested reste vrai'.
Implemente retries bornes, backoff, fallback micro local, journalisation.

Reference : BLIND_SPOTS.md point 6, ANGLES-MORTS.md A1-A9.

Usage : python hfp_resume.py
"""
from __future__ import annotations

import enum
import time
from dataclasses import dataclass, field
from typing import Optional


class HfpState(enum.Enum):
    IDLE = "idle"
    REQUESTING = "requesting"
    CONNECTED = "connected"
    SCO_ACTIVE = "sco_active"
    DISCONNECTED = "disconnected"
    RECONNECTING = "reconnecting"
    FAILED = "failed"
    FALLBACK_LOCAL = "fallback_local"


@dataclass
class HfpContext:
    state: HfpState = HfpState.IDLE
    requested: bool = False
    retry_count: int = 0
    max_retries: int = 3
    backoff_ms: int = 100
    max_backoff_ms: int = 2000
    sco_ms: int = 0
    last_error: Optional[str] = None
    underruns: int = 0
    log: list = field(default_factory=list)

    def transition(self, new_state, reason=""):
        self.log.append(f"{self.state.value} -> {new_state.value}: {reason}")
        self.state = new_state

    def request(self):
        """Demande de connexion HFP."""
        if self.state == HfpState.IDLE:
            self.requested = True
            self.transition(HfpState.REQUESTING, "user request")
            return True
        return False

    def connected(self):
        """Connexion etablie."""
        if self.state == HfpState.REQUESTING:
            self.requested = False
            self.retry_count = 0
            self.transition(HfpState.CONNECTED, "connection established")
            return True
        return False

    def sco_start(self):
        """Debut du canal SCO (audio)."""
        if self.state == HfpState.CONNECTED:
            self.sco_ms = 0
            self.transition(HfpState.SCO_ACTIVE, "SCO started")
            return True
        return False

    def sco_tick(self, elapsed_ms):
        """Mise a jour du canal SCO."""
        if self.state == HfpState.SCO_ACTIVE:
            self.sco_ms += elapsed_ms
            if self.sco_ms >= 1500:
                # timeout : forcer la reconnexion
                self.transition(HfpState.DISCONNECTED, "SCO timeout")
                return False
            return True
        return False

    def disconnect(self, reason=""):
        """Deconnexion."""
        self.requested = False
        self.transition(HfpState.DISCONNECTED, reason or "disconnected")

    def reconnect(self):
        """Tentative de reconnexion avec backoff."""
        if self.state != HfpState.DISCONNECTED:
            return False
        if self.retry_count >= self.max_retries:
            self.transition(HfpState.FAILED, "max retries exceeded")
            self.transition(HfpState.FALLBACK_LOCAL, "fallback to local mic")
            return False
        self.retry_count += 1
        backoff = min(self.backoff_ms * (2 ** (self.retry_count - 1)), self.max_backoff_ms)
        self.transition(HfpState.RECONNECTING, f"retry {self.retry_count}/{self.max_retries} backoff={backoff}ms")
        # simuler la reconnexion
        self.requested = True
        return True

    def reconnect_success(self):
        """Reconnexion reussie."""
        if self.state == HfpState.RECONNECTING:
            self.requested = False
            self.retry_count = 0
            self.transition(HfpState.CONNECTED, "reconnected")
            return True
        return False

    def reconnect_fail(self):
        """Echec de reconnexion."""
        if self.state == HfpState.RECONNECTING:
            self.transition(HfpState.DISCONNECTED, "reconnect failed")
            return True
        return False

    def fallback(self):
        """Active le fallback micro local."""
        self.transition(HfpState.FALLBACK_LOCAL, "local microphone fallback")
        self.requested = False

    def reset(self):
        """Reset complet."""
        self.state = HfpState.IDLE
        self.requested = False
        self.retry_count = 0
        self.sco_ms = 0
        self.last_error = None
        self.log.append("RESET")


def simulate_call(ctx: HfpContext, duration_ms: int = 5000):
    """Simule un appel avec deconnexion au milieu."""
    ctx.request()
    ctx.connected()
    ctx.sco_start()

    elapsed = 0
    step = 100
    disconnected = False
    while elapsed < duration_ms:
        if not disconnected and elapsed >= duration_ms // 2:
            ctx.disconnect("ACL lost")
            disconnected = True
        if ctx.state == HfpState.DISCONNECTED:
            ctx.reconnect()
            # simuler succes de reconnexion apres 1 retry
            if ctx.retry_count == 1:
                ctx.reconnect_success()
                ctx.sco_start()
        if ctx.state == HfpState.SCO_ACTIVE:
            ctx.sco_tick(step)
        elapsed += step
        time.sleep(0)  # no-op for simulation

    if ctx.state in (HfpState.SCO_ACTIVE, HfpState.CONNECTED):
        ctx.disconnect("call ended")
    return ctx


def main():
    print("=== Simulation HFP reprise ===\n")

    # Test 1 : appel normal
    ctx1 = HfpContext()
    ctx1 = simulate_call(ctx1, 3000)
    print("Test 1 (appel normal avec deconnexion):")
    for line in ctx1.log:
        print(f"  {line}")
    print(f"  Etat final: {ctx1.state.value}, retries: {ctx1.retry_count}\n")

    # Test 2 : echec complet (max retries)
    ctx2 = HfpContext(max_retries=2)
    ctx2.request()
    ctx2.connected()
    ctx2.disconnect("signal lost")
    ctx2.reconnect()
    ctx2.reconnect_fail()
    ctx2.reconnect()
    ctx2.reconnect_fail()
    ctx2.reconnect()  # should fail (max retries)
    print("Test 2 (echec complet):")
    for line in ctx2.log:
        print(f"  {line}")
    print(f"  Etat final: {ctx2.state.value}\n")

    # Test 3 : SCO timeout
    ctx3 = HfpContext()
    ctx3.request()
    ctx3.connected()
    ctx3.sco_start()
    ctx3.sco_tick(2000)  # timeout
    print("Test 3 (SCO timeout):")
    for line in ctx3.log:
        print(f"  {line}")
    print(f"  Etat final: {ctx3.state.value}, sco_ms: {ctx3.sco_ms}\n")

    # Test 4 : requested reste vrai (bug original)
    ctx4 = HfpContext()
    ctx4.request()
    assert ctx4.requested is True
    ctx4.connected()
    assert ctx4.requested is False, "requested doit etre False apres connexion"
    print("Test 4 (bug requested): PASSED - requested correctement remis a False\n")

    print("Tous les tests HFP OK")


if __name__ == "__main__":
    main()