"""Tests des modules ajoutes le 18 decembre 2026 (NVS, HFP, world model, SNN gap, corpus).

Les auto-tests `python <module>.py` existaient deja ; ces tests les couvrent
dans pytest pour qu'ils restent verifies a chaque execution de la suite.
"""
from __future__ import annotations

import random

import numpy as np

import corpus_french
import hfp_resume
import nvs_guard
import snn_gap_fix
import world_demand
import world_snapshot


# --- nvs_guard ---

def test_nvs_owner_write_in_idle():
    g = nvs_guard.NvsGuard(owner="world_model")
    assert g.owner_write("state", {"phase": 0}) is True
    assert g.write_count == 1
    assert "CONFIRMED: state=" in g.write_log[1]


def test_nvs_refused_outside_idle():
    g = nvs_guard.NvsGuard(owner="world_model")
    g.set_phase(nvs_guard.Phase.COMPUTE)
    assert g.owner_write("state", 1) is False
    g.set_phase(nvs_guard.Phase.AUDIO)
    assert g.owner_write("state", 1) is False
    assert g.write_count == 0


def test_nvs_refused_non_owner():
    g = nvs_guard.NvsGuard(owner="world_model")
    assert g.write("other", "k", 1) is False
    assert any("not owner" in line for line in g.write_log)


def test_nvs_double_check_phase_change():
    g = nvs_guard.NvsGuard(owner="world_model")
    original = g.can_write

    def flaky(requester):
        ok = original(requester)
        g.current_phase = nvs_guard.Phase.AUDIO
        return ok

    g.can_write = flaky
    assert g.write("world_model", "k", 1) is False
    assert g.write_count == 0


# --- hfp_resume ---

def test_hfp_connect_clears_requested():
    ctx = hfp_resume.HfpContext()
    assert ctx.request() is True
    assert ctx.requested is True
    assert ctx.connected() is True
    assert ctx.requested is False
    assert ctx.state is hfp_resume.HfpState.CONNECTED
    assert ctx.request() is False  # deja connecte


def test_hfp_sco_timeout_disconnects():
    ctx = hfp_resume.HfpContext()
    ctx.request()
    ctx.connected()
    assert ctx.sco_start() is True
    assert ctx.sco_tick(1400) is True
    assert ctx.sco_tick(200) is False
    assert ctx.state is hfp_resume.HfpState.DISCONNECTED


def test_hfp_retry_backoff_and_fallback():
    ctx = hfp_resume.HfpContext(max_retries=2, backoff_ms=100)
    ctx.request()
    ctx.connected()
    ctx.disconnect("lost")
    assert ctx.reconnect() is True
    assert ctx.retry_count == 1
    assert "backoff=100ms" in ctx.log[-1]
    ctx.reconnect_fail()
    assert ctx.reconnect() is True
    assert ctx.retry_count == 2
    assert "backoff=200ms" in ctx.log[-1]
    ctx.reconnect_fail()
    assert ctx.reconnect() is False
    assert ctx.state is hfp_resume.HfpState.FALLBACK_LOCAL


# --- world_snapshot ---

def _snap():
    return world_snapshot.WorldSnapshot()


def test_snapshot_capture_is_complete():
    snap = _snap()
    out = snap.capture(heap_free=1000, dma_block=2048, psram_free=4096,
                       cpu_us=300, audio_underruns=2, phase=1)
    assert out == snap.data
    assert set(snap.data) == set(world_snapshot.WorldSnapshot.FIELDS)
    assert snap.phase == 1


def test_snapshot_predict_separates_horizons():
    wm = world_snapshot.WorldModelMultiHorizon()
    wm.observe(heap_free=10000, dma_block=20000, psram_free=30000,
               cpu_us=100, audio_underruns=0, phase=0)
    p100 = wm.predict_100ms(1)
    p1s = wm.predict_1s(1)
    assert p100["cpu_us"] == 600          # 100 + 500 (action compute)
    assert p1s["cpu_us"] == 6000          # meme prediction x10
    assert wm.current.horizon_100 == p100
    assert wm.current.horizon_1000 == p1s


def test_snapshot_regret_sums_fields():
    snap = _snap()
    snap.capture(heap_free=1000, dma_block=2000, psram_free=3000,
                 cpu_us=100, audio_underruns=0, phase=0)
    pred = snap.predict(0, 100)
    actual = dict(pred)
    actual["heap_free"] -= 10
    actual["psram_free"] += 5
    reg = snap.regret(actual)
    assert reg["heap_free"] == 10
    assert reg["psram_free"] == 5
    assert reg["total"] == 15


# --- world_demand ---

def test_demand_prudent_bound_captures_spike():
    rng = np.random.default_rng(0)
    est = world_demand.DemandEstimator(history_size=100, quantile=0.95)
    for d in list(rng.normal(50, 10, 90)) + [200.0]:
        est.observe(d)
    res = est.compare()
    assert res["moving_average"] < 80
    assert res["prudent_bound"] >= 180      # capture le pic
    assert res["max_observed"] == 200.0
    assert res["n_samples"] == 91


def test_demand_empty_and_history_cap():
    est = world_demand.DemandEstimator(history_size=3)
    assert est.prudent_bound() == 0.0
    for d in (1.0, 2.0, 3.0, 4.0):
        est.observe(d)
    assert est.history == [2.0, 3.0, 4.0]


# --- snn_gap_fix ---

def test_snn_gap_fixed_clears_fired_and_rates():
    st = snn_gap_fix.SnnState(200, 11)
    st.step(np.ones(200, dtype=np.float32))
    assert st.fired.sum() > 0
    assert st.rates.sum() > 0
    st.gap_fixed()
    assert st.fired.sum() == 0
    assert st.rates.sum() == 0.0
    assert st.n_active == 0
    assert st.cells.sum() == 0.0


def test_snn_gap_old_keeps_stale_fired():
    st = snn_gap_fix.SnnState(200, 11)
    st.step(np.ones(200, dtype=np.float32))
    st.gap_old()
    assert st.cells.sum() == 0.0
    assert st.fired.sum() > 0      # bug documente : fired reste actif


# --- corpus_french ---

def test_corpus_generation_is_deterministic():
    a = corpus_french.generate_corpus(n=3, seed=0)
    b = corpus_french.generate_corpus(n=3, seed=0)
    assert a == b
    assert all(isinstance(s, str) and s.strip() for s in a)
    assert corpus_french.generate_corpus(n=3, seed=1) != a


def test_corpus_augment_and_dialogues():
    variants = corpus_french.augment_text("Le petit chat dort.", random.Random(0))
    assert variants[0] == "Le petit chat dort."
    assert "Le petit chat dort.".lower() in variants
    dialog = corpus_french.generate_dialogues(n=2, seed=1)
    assert len(dialog) == 2
    for d in dialog:
        lines = d.splitlines()
        assert lines[0].startswith("A: ")
        assert lines[1].startswith("B: ")
