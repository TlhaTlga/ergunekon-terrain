"""
Süre belirsizliği testleri (terrain/analysis/uncertainty.py). Cevabı bilinen iz hatalarından aralığın doğru
çıktığına, az izde aralık verilmediğine ve bölgelerin havuzlandığına bakıyoruz.
"""
import json

import numpy as np
import pytest

from terrain.analysis import uncertainty as U


def test_hata_yoksa_aralik_tek_noktadir():
    b = U.time_band([0.0] * 10)
    assert b["low"] == b["median"] == b["high"] == 1.0 and b["tracks"] == 10


def test_oran_hatanin_tersidir():
    # e = +1: model süreyi iki katı buluyor → gerçek/model = 0,5. e = −0,5: model yarısını buluyor → 2.
    b = U.time_band([1.0] * 5 + [-0.5] * 5, low_q=0.0, high_q=1.0)
    assert b["low"] == pytest.approx(0.5) and b["high"] == pytest.approx(2.0)


def test_izlerin_cogu_aralikta_kalir():
    rng = np.random.default_rng(0)
    e = rng.normal(0, 0.2, 400)
    b = U.time_band(e)
    ratio = 1 / (1 + e)
    inside = ((ratio >= b["low"]) & (ratio <= b["high"])).mean()
    assert inside == pytest.approx(0.8, abs=0.02)                 # %10–%90 dilimi: ~10'da 8


def test_az_izde_aralik_verilmez():
    assert U.time_band([0.1] * (U.MIN_TRACKS - 1)) is None


def test_bolgeler_havuzlanir_eksik_mod_null_kalir():
    v1 = {"calibration": {"vehicle_moving": {"errors_before": {str(i): 0.5 for i in range(6)}},
                          "walking": {"errors_before": {"0": 0.0}}}}
    v2 = {"calibration": {"vehicle_moving": {"errors_before": {str(i): -0.5 for i in range(6)}}}}
    out = U.build({"a": v1, "b": v2})
    assert out["modes"]["arac"]["band"]["tracks"] == 12
    assert out["modes"]["arac"]["bolgeler"] == {"a": 6, "b": 6}
    assert out["modes"]["yaya"]["band"] is None                    # 1 yaya izi: aralık yok


def test_bozuk_dosya_reddedilir(tmp_path):
    p = tmp_path / "b.json"
    p.write_text(json.dumps({"modes": {"arac": {"band": {"low": 1.5, "median": 1.0, "high": 2.0}}, "yaya": {"band": None}}}))
    with pytest.raises(ValueError):
        U.load_uncertainty(p)
