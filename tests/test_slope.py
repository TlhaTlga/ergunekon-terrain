"""
Eğim testleri. Fikir: cevabını kalemle hesaplayabileceğimiz yapay araziler kur, fonksiyonun aynı
cevabı verdiğini kontrol et. Gerçek veride "doğru mu?" sorusunu cevaplamak zordur; testler bu
güveni sağlar. Çalıştırmak için proje klasöründe:  pytest
"""
import numpy as np

from terrain.analysis.slope import aspect_degrees, hillshade, slope_degrees

CELL = 30.0


def ramp_east(rise_per_cell: float, n: int = 20) -> np.ndarray:
    """Doğuya doğru düzgün yükselen bir rampa: her sütunda rise_per_cell kadar daha yüksek."""
    return np.tile(np.arange(n) * rise_per_cell, (n, 1)).astype(np.float64)


def test_flat_is_zero():
    dem = np.full((10, 10), 500.0)
    assert np.allclose(slope_degrees(dem, CELL), 0.0)


def test_45_degree_ramp():
    # Her 30 metrede 30 metre yükselen rampa -> tan(eğim) = 1 -> 45 derece
    dem = ramp_east(CELL)
    s = slope_degrees(dem, CELL)
    assert np.allclose(s[1:-1, 1:-1], 45.0, atol=1e-4)   # kenarlar hariç (orada komşu kopyalandı)


def test_aspect_of_east_rising_ramp_faces_west():
    # Doğuya doğru yükselen yamaç batıya bakar (aşağı iniş batıya doğrudur) -> 270
    a = aspect_degrees(ramp_east(10.0), CELL)
    assert np.allclose(a[1:-1, 1:-1], 270.0, atol=1e-4)


def test_aspect_of_north_rising_ramp_faces_south():
    # Satırlar güneye doğru arttığı için, kuzeye doğru yükselen arazide satır arttıkça yükseklik azalır.
    n = 20
    dem = np.tile((n - np.arange(n))[:, None] * 10.0, (1, n))
    a = aspect_degrees(dem, CELL)
    assert np.allclose(a[1:-1, 1:-1], 180.0, atol=1e-4)


def test_flat_aspect_is_minus_one():
    assert np.all(aspect_degrees(np.zeros((5, 5)), CELL) == -1)


def test_hillshade_lit_vs_shadow():
    # Işık kuzeybatıdan geliyor: batıya bakan yamaç, doğuya bakan yamaçtan daha aydınlık olmalı.
    west_facing = hillshade(ramp_east(10.0), CELL)
    east_facing = hillshade(ramp_east(-10.0), CELL)
    assert west_facing[5, 5] > east_facing[5, 5]
    assert 0.0 <= east_facing.min() and west_facing.max() <= 1.0
