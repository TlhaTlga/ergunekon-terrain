"""Kilit arazi adayları (terrain/analysis/keyterrain.py): tepe bulma."""
import numpy as np

from terrain.analysis.keyterrain import hill_tops


def hills(shape=(100, 100)):
    r, c = np.mgrid[0:shape[0], 0:shape[1]].astype(float)
    z = 100 + 80 * np.exp(-((r - 30) ** 2 + (c - 30) ** 2) / 200)       # büyük tepe: 180 m, (30, 30)
    z += 50 * np.exp(-((r - 70) ** 2 + (c - 75) ** 2) / 150)            # küçük tepe: 150 m, (70, 75)
    return z


def test_iki_tepeyi_yukseklik_sirasiyla_bulur():
    t = hill_tops(hills(), cell=10, radius_m=150, min_rise_m=20)
    assert [(a, b) for a, b, _, _ in t] == [(30, 30), (70, 75)]
    assert t[0][2] > t[1][2] and t[0][3] >= 20


def test_kucuk_kabarik_elenir():
    z = hills(); z[50, 10] += 5                                         # düzlükte 5 m'lik kabarıklık (ör. bir bina)
    assert (50, 10) not in [(a, b) for a, b, _, _ in hill_tops(z, cell=10, radius_m=150, min_rise_m=20)]


def test_duz_tepe_tek_aday():
    z = np.full((60, 60), 100.0); z[24:36, 24:36] = 150                  # düz tepeli plato (120 m): hepsi aynı yükseklik
    t = hill_tops(z, cell=10, radius_m=100, min_rise_m=20)
    assert len(t) == 1 and t[0][2] == 150
