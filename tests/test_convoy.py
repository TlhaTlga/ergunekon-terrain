"""Kol modeli testleri (terrain/analysis/convoy.py)."""
import math

import numpy as np

from terrain.analysis.convoy import column_length, column_visible_seconds, convoy, visible_intervals


def test_kol_uzunlugu():
    assert column_length(20, 7, 50) == 1090          # 20 × 7 + 19 × 50
    assert column_length(1, 7, 50) == 7              # tek araç: boşluk yok


def test_gorunur_araliklar_birlesir():
    steps = np.array([2.0, 2.0, 3.0, 1.0, 4.0])
    vis = np.array([True, True, False, True, True])
    assert visible_intervals(steps, vis) == [(0.0, 4.0), (7.0, 12.0)]


def test_kol_gorunurlugu_birlesim():
    assert column_visible_seconds([(0, 10)], 3, 4) == 18            # [0,10] [4,14] [8,18] → [0,18]
    assert column_visible_seconds([(0, 10)], 3, 20) == 30           # çakışma yok: 3 × 10
    # [0,10] [30,40] kaydırmaları: [12,22] [24,34] [42,52] [54,64] → [24,34]∪[30,40] = [24,40]
    assert column_visible_seconds([(0, 10), (30, 40)], 3, 12) == 56
    assert column_visible_seconds([], 5, 3) == 0


def test_kol_sureleri():
    # 2.000 m, 400 sn → ortalama 5 m/sn. 20 araç, 7 m + 50 m: τ = 57 / 5 = 11,4 sn
    c = convoy(400.0, 2000.0, 20, 7.0, 50.0, [(100.0, 130.0)])
    assert math.isclose(c.tau_s, 11.4)
    assert math.isclose(c.tail_s, 400 + 19 * 11.4)
    assert math.isclose(c.occupy_s, 1090 / 5)                       # uzunluk / ortalama hız
    assert math.isclose(c.occupy_s, c.tail_s - c.head_s + 7 / 5)    # kuyruk gecikmesi + son aracın kendi boyu
    assert c.visible_head_s == 30
    assert math.isclose(c.visible_column_s, 30 + 19 * 11.4)          # 30 sn > τ: aralıklar zincir gibi çakışır


def test_tek_arac_kol_degil():
    c = convoy(400.0, 2000.0, 1, 7.0, 50.0, [(0.0, 50.0)])
    assert c.tail_s == c.head_s and c.visible_column_s == c.visible_head_s == 50


def test_mola_ve_ek_pay():
    # 5 saatlik yürüyüş, 2 saatte bir 10 dk mola → 2 mola (2. ve 4. saatte) = 20 dk. 20 araç → ek pay 1 dk.
    c = convoy(5 * 3600.0, 100_000.0, 20, 7.0, 50.0, halt={"her_dk": 120, "sure_dk": 10}, extal_per_25_min=1)
    assert c.halts_s == 1200 and c.extal_s == 60
    assert math.isclose(c.head_s, 5 * 3600 + 1200)
    assert math.isclose(c.tail_s, c.head_s + 19 * c.tau_s + 60)
    assert math.isclose(c.occupy_s, 1090 / (100_000 / 18000) + 60)           # uzunluk / ortalama hız + ek pay


def test_yuruyus_cizelgesi():
    from terrain.analysis.convoy import march_table
    # Düz rota: 300 adım × 10 m = 3000 m, her adım 1 sn (10 m/sn). CP her 1000 m'de.
    pts = np.column_stack([np.zeros(301), np.arange(301)])
    rows = march_table(pts, np.ones(300), 10.0, n=20, vehicle_m=7, gap_m=50,
                       halt={"her_dk": 2, "sure_dk": 10})
    assert [r["name"] for r in rows] == ["SP", "CP1", "CP2", "RP"]
    assert [r["move_s"] for r in rows] == [0, 100, 200, 300]
    # 2 dk'da bir 10 dk mola. 100 sn: henüz mola yok. 200 sn: 120. sn'deki mola geçti (+600).
    # RP 300 sn: 120 ve 240'taki iki mola (+1200). (Tam varış anındaki mola sayılmaz: halt_seconds kuralı.)
    assert [r["head_s"] for r in rows] == [0, 100, 800, 1500]
    tau = 57 / 10                                          # (7 + 50) m / 10 m/sn
    assert all(abs(r["tail_s"] - r["head_s"] - 19 * tau) < 1e-9 for r in rows)


def test_cizelge_cp_adim_ortasinda():
    from terrain.analysis.convoy import march_table
    # İki adım: 0 → 600 m (60 sn), 600 → 1500 m (30 sn). CP1 = 1000 m ikinci adımın 400/900'ünde.
    pts = np.array([[0, 0], [0, 60], [0, 150]])
    rows = march_table(pts, np.array([60.0, 30.0]), 10.0, n=1, vehicle_m=7, gap_m=50)
    cp = rows[1]
    assert cp["name"] == "CP1" and cp["i"] == 1 and abs(cp["f"] - 4 / 9) < 1e-12
    assert abs(cp["move_s"] - (60 + 30 * 4 / 9)) < 1e-9 and cp["pass_s"] == 0


def test_akordeon_sabit_hizda_kol_esnemez():
    from terrain.analysis.convoy import accordion
    # Düz, sabit hızlı (10 m/sn) 3 km rota: IDM dengesi tam aralıkta → kol basit modelle aynı davranmalı.
    pts = np.column_stack([np.zeros(301), np.arange(301)])
    r = accordion(pts, np.ones(300), 10.0, n=10, vehicle_m=7, gap_m=50)
    assert abs(r["head_s"] - 300) < 1.0                       # baş: 300 sn (adım ızgarası 0,5 sn)
    assert abs(r["tail_s"] - (300 + 9 * 5.7)) < 1.5           # kuyruk: + (n − 1)·τ, τ = 57 / 10
    assert abs(r["min_gap_m"] - 50) < 1.0                     # aralık korunuyor


def test_akordeon_yavas_bolum_kuyrugu_geciktirir():
    from terrain.analysis.convoy import accordion
    # Ortada 500 m'lik yavaş bölüm (10 → 3 m/sn): aralıklar daralır, kuyruk basit modelden geç varır.
    sp = np.where((np.arange(300) >= 100) & (np.arange(300) < 150), 10 / 3, 1.0)
    pts = np.column_stack([np.zeros(301), np.arange(301)])
    r = accordion(pts, sp, 10.0, n=20, vehicle_m=7, gap_m=50)
    simple_tail = sp.sum() + 19 * r["tau"]
    assert r["min_gap_m"] < 30                                # yavaş bölümde aralık belirgin daralıyor
    assert r["tail_s"] > simple_tail                          # akordeon: kuyruk gecikiyor
