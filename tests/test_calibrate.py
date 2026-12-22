"""
Kalibrasyon testleri (terrain/analysis/calibrate.py). Cevabı bilinen yapay parça tabloları kuruyoruz:
gerçek süreleri bilerek bozulmuş bir "dünya" üretip ayarın o bozulmayı geri bulup bulmadığına bakıyoruz.
"""
import numpy as np
import pytest

from terrain.analysis import calibrate as C
from terrain.sources.osm import ROAD_CLASSES


def vehicle_world(seed=0, factors=(1, 1.0, 1.5, 1.0, 0.8)):
    """
    20 araç izi, her biri 40 parça (her parça ~1 dk). Model hızı her yerde aynı, ama GERÇEKTE:
    bağlantı yolunda (2) araçlar 1,5 kat uzun sürüyor, toprak yolda (4) 0,8 kat.
    factors: sınıf başına gerçek/model süre oranı; başka bir "bölge" kurmak için değiştirilir.
    """
    rng = np.random.default_rng(seed)
    n_tr, n_seg = 20, 40
    track = np.repeat(np.arange(n_tr), n_seg)
    cls = rng.choice([1, 2, 3, 4], size=track.size)
    length = np.full(track.size, 500.0)                            # m
    v_model = np.array([0, 80, 60, 30, 20.0])[cls]                 # km/sa
    model_s = length * 3.6 / v_model
    real_s = model_s * np.array(factors)[cls] * rng.uniform(0.97, 1.03, track.size)
    seg = {"track": track, "length": length, "duration": real_s, "speed": length / real_s * 3.6,
           "road": np.ones(track.size), "road_cls": cls, "car_inv_road": 1 / v_model}
    kinds = {t: "arac" for t in range(n_tr)}
    return seg, kinds


def test_capraz_dogrulama_her_izi_bir_kez_test_eder():
    folds = C.track_folds(np.repeat(np.arange(23), 3), k=5)
    allids = np.concatenate(folds)
    assert sorted(allids) == list(range(23)) and len(allids) == 23   # her iz tam bir kez


def test_arac_sinif_carpanlarini_geri_bulur():
    seg, kinds = vehicle_world()
    mask, model_s = C.vehicle_masks(seg, kinds)
    k = C.fit_vehicle(seg, mask, model_s)
    assert k[2] == pytest.approx(1.5, abs=0.02)
    assert k[4] == pytest.approx(0.8, abs=0.02)
    assert k[1] == pytest.approx(1.0, abs=0.02)


def test_ayar_gorulmemis_izlerde_hatayi_azaltir():
    seg, kinds = vehicle_world()
    r = C.calibrate_vehicle(seg, kinds, {"1": 80, "2": 60, "3": 30, "4": 20})
    assert r["after_cv"]["median_abs_error"] < r["before"]["median_abs_error"]
    assert r["after_cv"]["median_abs_error"] < 0.03                # bozulma tamamen geri alındı
    assert r["suggested_road_speeds"][ROAD_CLASSES[2][0]]["suggested_kmh"] == pytest.approx(40, abs=1)   # sınıf 2 (osm.ROAD_CLASSES)


def test_yaya_tobler_katsayilarini_geri_bulur():
    rng = np.random.default_rng(1)
    n = 3000
    grade = rng.uniform(-0.3, 0.3, n)
    a, b, c = 5.0, 2.0, 0.10                                         # "gerçek dünyanın" katsayıları
    speed = a * np.exp(-b * np.abs(grade + c)) * np.exp(rng.normal(0, 0.05, n))
    length = np.full(n, 100.0)
    seg = {"track": np.repeat(np.arange(30), 100), "length": length, "duration": length * 3.6 / speed,
           "speed": speed, "grade": grade, "f": np.ones(n), "f_min": np.ones(n)}
    kinds = {t: "yaya" for t in range(30)}
    all_, moving = C.walking_masks(seg, kinds)
    fa, fb, fc = C.fit_walking(seg, all_, moving)
    assert fb == pytest.approx(b, abs=0.15)
    assert fc == pytest.approx(c, abs=0.02)
    assert fa == pytest.approx(a, rel=0.03)


def test_kisa_izler_sure_hatasina_girmez():
    track = np.array([0, 0, 1])
    real = np.array([400.0, 400.0, 300.0])                           # iz 0: 800 sn, iz 1: 300 sn (< 600)
    errs = C.track_errors(track, real, real * 1.1, np.ones(3, bool))
    assert list(errs) == [0] and errs[0] == pytest.approx(0.1)


# ---- Başka bölgede sınama (transfer) ----
SPEEDS = {"1": 80, "2": 60, "3": 30, "4": 20}


def test_ayni_kurali_baska_bolgede_ayar_ise_yarar():
    # İki "bölge" aynı bozulmaya sahip ama izleri farklı: birinde ayarlanan çarpanlar öbüründe de hatayı düşürmeli.
    src = C.calibrate_vehicle(*vehicle_world(seed=0), SPEEDS)
    r = C.evaluate_vehicle_transfer(*vehicle_world(seed=7), src)
    assert r["after_transfer"]["median_abs_error"] < 0.03 < r["before"]["median_abs_error"]


def test_farkli_kurali_bolgede_transfer_bunu_yakalar():
    # Öbür bölgede bağlantı yolu GERÇEKTEN model hızında (çarpan 1,0). Kaynak bölgenin 1,5'i oraya taşınırsa
    # hata BÜYÜMELİ: sınama, bölgeye özgü bir ayarı "genel" diye kabul etmemizi engeller.
    src = C.calibrate_vehicle(*vehicle_world(seed=0), SPEEDS)
    r = C.evaluate_vehicle_transfer(*vehicle_world(seed=7, factors=(1, 1.0, 1.0, 1.0, 1.0)), src)
    assert r["after_transfer"]["median_abs_error"] > r["before"]["median_abs_error"]


def test_transfer_genel_carpani_tasir():
    src = C.calibrate_vehicle(*vehicle_world(seed=0), SPEEDS)
    assert "time_factor_all" in src and 0.9 < src["time_factor_all"] < 1.3


def test_hareket_hakemi_duruslari_ayardan_cikarir():
    # Model hareket hızını doğru biliyor; ama gerçekte araçlar yolculuğun %30'unda ışıkta bekliyor.
    # Toplam süre hakemi bunu "model yavaş" diye okuyup çarpanı ~1,4'e çeker; hareket hakemi ~1,0'da bırakmalı.
    seg, kinds = vehicle_world(factors=(1, 1.0, 1.0, 1.0, 1.0))
    seg["moving"] = seg["duration"].copy()
    seg["duration"] = seg["duration"] / 0.7
    tot = C.calibrate_vehicle(seg, kinds, SPEEDS, target="toplam")
    mov = C.calibrate_vehicle(seg, kinds, SPEEDS, target="hareket")
    assert tot["time_factor_all"] == pytest.approx(1 / 0.7, abs=0.03)
    assert mov["time_factor_all"] == pytest.approx(1.0, abs=0.03)
    assert mov["before"]["median_abs_error"] < 0.03 < tot["before"]["median_abs_error"]
