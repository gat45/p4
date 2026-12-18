import numpy as np
from .p4_claim_rootcause import counterexamples
from .d2_geometry_falsify import run,diagnostic

def test_claim_counterexamples():
    r=counterexamples()
    assert r["d2"]["loss"]<1e-12 and r["d2"]["rank"]>31
    assert r["d2"]["collapsed_loss"]>0 and r["d2"]["collapsed_gradient_norm"]==0
    q=r["quant"];a,b,c=q["logits"]
    assert q["weight_mse3"]<q["weight_mse2"] and a*b>0 and a*c<0
    assert r["soup"]["accuracies"]==[.75,.75,.5]
    assert r["confidence"][-1]["confidence"]>.999 and r["confidence"][-1]["prediction"]!=r["confidence"][-1]["truth"]

def test_spectral_definition_counterexample():
    r=run();a,b=r["orientation"]
    np.testing.assert_allclose(a["singular_values"],b["singular_values"])
    assert a["rho"]>1>b["rho"] and a["final_norm"]>a["initial_norm"]>b["final_norm"]
    assert r["switching"]["rho_C"]==r["switching"]["rho_D"]==0 and r["switching"]["product_rho"]>1

def test_relative_diagnostic():
    r=run()
    assert not r["zero"]["valid"] and not r["rank_one"]["valid"]
    assert r["flat"]["rank_fit_r2"] is None and abs(r["flat"]["rank_exponent"])<1e-12
    assert abs(r["scale_small"]["rank_exponent"]-r["scale_large"]["rank_exponent"])<1e-12
    for seed in range(16):
        q=[x["rank_exponent"] for x in r["scans"] if x["seed"]==seed]
        assert max(q)-min(q)<1e-10
    assert not diagnostic(np.array([[np.nan]]))["valid"]
