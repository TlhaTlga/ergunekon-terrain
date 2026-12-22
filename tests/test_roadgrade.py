"""
Yol eğimi testleri (terrain/analysis/roadgrade.py). Cevabı bilinen yapay araziler: eğik düzlem,
eş yükselti eğrisi boyunca giden yol, yamaçta zikzak (serpantin) çizen yol.
"""
import math

import numpy as np
import pytest

from terrain.analysis import roadgrade as RG
from terrain.analysis.mobility import vehicle_speed

CELL = 30.0
X0, Y0 = 0.0, 3000.0          # ızgaranın sol üst köşesi (UTM metre gibi)


def plane(h=100, w=100, east_deg=0.0):
    """Doğuya doğru `east_deg` derece yükselen düz bir yamaç. Hücre merkezlerinde z hesaplanır."""
    xs = X0 + (np.arange(w) + 0.5) * CELL
    z = np.tan(np.radians(east_deg)) * xs
    return np.tile(z, (h, 1)).astype(np.float32)


def test_densify_esit_aralik_ve_uclar():
    pts, s = RG.densify(np.array([[0.0, 0.0], [100.0, 0.0]]), step=10)
    assert s[0] == 0 and s[-1] == pytest.approx(100)
    assert np.allclose(np.diff(s), 10)
    assert pts[-1] == pytest.approx([100, 0])


def test_bilinear_duz_yuzeyde_tam():
    dem = plane(east_deg=20)
    x = np.array([500.0, 1234.5])
    z = RG.sample_bilinear(dem, X0, Y0, CELL, x, np.array([2000.0, 1500.0]))
    assert z == pytest.approx(np.tan(np.radians(20)) * x, rel=1e-5)


def test_yamaci_dumduz_tirmanan_yol_yamac_egimini_bulur():
    dem = plane(east_deg=15)
    xy = np.array([[300.0, 1500.0], [2700.0, 1500.0]])        # doğuya: en dik yön
    pts, s = RG.densify(xy)
    g = RG.line_grade_deg(s, RG.sample_bilinear(dem, X0, Y0, CELL, pts[:, 0], pts[:, 1]))
    assert np.median(g) == pytest.approx(15, abs=0.2)


def test_es_yukselti_boyunca_giden_yol_duz():
    dem = plane(east_deg=25)                                  # dik yamaç...
    xy = np.array([[1500.0, 300.0], [1500.0, 2700.0]])        # ...ama yol kuzey-güney: eş yükselti eğrisi
    pts, s = RG.densify(xy)
    g = RG.line_grade_deg(s, RG.sample_bilinear(dem, X0, Y0, CELL, pts[:, 0], pts[:, 1]))
    assert np.max(g) < 0.5


def test_serpantin_yolun_egimi_yamactan_cok_daha_az():
    dem = plane(east_deg=25)
    zig = [[300.0 + 200 * k, 300.0 if k % 2 == 0 else 2700.0] for k in range(12)]   # yamaçta zikzak
    pts, s = RG.densify(np.array(zig))
    g = RG.line_grade_deg(s, RG.sample_bilinear(dem, X0, Y0, CELL, pts[:, 0], pts[:, 1]))
    # her kol 200 m doğuya giderken ~2400 m yol alıyor: tan(eğim) ≈ tan(25°) × 200 / 2408
    expect = math.degrees(math.atan(math.tan(math.radians(25)) * 200 / math.hypot(200, 2400)))
    assert np.median(g) == pytest.approx(expect, abs=0.5)
    assert np.median(g) < 5


def test_ayni_hucrede_onemli_yol_kazanir():
    dem = plane(east_deg=10)
    duz = (np.array([[1500.0, 300.0], [1500.0, 2700.0]]), 1)     # ana yol, eş yükselti boyunca: ~0°
    dik = (np.array([[300.0, 1515.0], [2700.0, 1515.0]]), 5)     # patika, dik yön: ~10°; ana yolu kesiyor
    out = RG.road_grade_raster([duz, dik], dem, X0, Y0, CELL)
    r, c = int((Y0 - 1515) // CELL), int(1500 // CELL)
    assert out[r, c] < 1                                        # kesişimde ana yolun eğimi kaldı
    assert np.isnan(out[0, 0])                                  # yol geçmeyen hücre boş


def test_bosluk_doldurma_sadece_yol_hucrelerinde():
    g = np.full((5, 5), np.nan, np.float32)
    g[2, 1] = 4.0
    g[2, 3] = 6.0
    roads = np.zeros((5, 5), np.uint8)
    roads[2, 1:4] = 3
    out = RG.fill_road_gaps(g, roads)
    assert out[2, 2] == pytest.approx(5.0)                      # iki komşunun ortalaması
    assert np.isnan(out[0, 0])                                  # yol olmayan hücre dokunulmadı


def test_arac_yolda_yol_egimini_kullanir():
    p = {"landcover_speed_kmh": {"30": 30}, "max_slope_deg": 30, "road_speed_kmh": {"4": 20},
         "road_max_slope_deg": 45, "stream_factor": 0.3}
    slope = np.full((1, 2), 25.0, np.float32)                   # dik yamaç
    lc = np.full((1, 2), 30, np.uint8)
    roads = np.array([[4, 0]], np.uint8)                        # ilk hücrede toprak yol
    water = np.zeros((1, 2), np.uint8)
    old = vehicle_speed(slope, lc, roads, water, p)
    new = vehicle_speed(slope, lc, roads, water, p, road_slope=np.array([[3.0, np.nan]], np.float32))
    assert old[0, 0] == pytest.approx(20 * (1 - 25 / 45))      # eski: yamacın eğimi → ~8,9 km/sa
    assert new[0, 0] == pytest.approx(20 * (1 - 3 / 45))       # yeni: yolun eğimi → ~18,7 km/sa
    assert new[0, 1] == old[0, 1]                               # yol olmayan hücre değişmedi
