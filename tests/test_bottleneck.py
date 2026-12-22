"""Darboğaz analizi testleri (terrain/analysis/bottleneck.py)."""
import math

import numpy as np

from terrain.analysis.bottleneck import apply_cuts, bottlenecks, cut_mask, cut_positions, group_cuts
from terrain.analysis.route import astar, edge_times, max_speed_ms

CELL = 10.0


def ladder():
    """
    Yapay şehir: A yolu 5. satırda soldan sağa (0..40. sütun). B yolu 10. sütunda yukarı çıkar, 1. satırda
    30. sütuna gider, 30. sütundan geri iner: A'nın 10–30 arasındaki kısmına bir DOLANMA yolu.
    Yol dışı hız 0 (şehir modu gibi: araç yalnız yolda).

        satır 1   . . . . . . . . . . B B B B B B ... B B . . . . . . . . . .
        satır 2-4                     B                  B
        satır 5   A A A A A A A A A A A A A A A A ... A A A A A A A A A A A A
                  0                   10                 30                 40
    """
    v = np.zeros((8, 41))
    v[5, :] = 60.0
    v[1:6, 10] = 60.0
    v[1, 10:31] = 60.0
    v[1:6, 30] = 60.0
    return v


def route_on(v, s=(5, 0), g=(5, 40)):
    return astar(edge_times(CELL, v), s, g, CELL, max_speed_ms(v))


def test_kesinti_dairesi_3x3():
    m = cut_mask((7, 7), (3, 3))
    assert m.sum() == 9 and m[2:5, 2:5].all()
    assert cut_mask((7, 7), (0, 0)).sum() == 4          # köşede dairenin çoğu harita dışında


def test_kesinti_orijinale_dokunmaz():
    v = ladder()
    cut = apply_cuts(v, [(5, 20)])
    assert v[5, 20] == 60.0 and cut[5, 20] == 0.0 and cut[4:7, 19:22].sum() == 0.0


def test_kesinti_noktalari_aralikli():
    path = np.array([[0, c] for c in range(41)])          # 400 m düz rota
    idx, along = cut_positions(path, CELL, spacing_m=50)
    assert idx == [5, 10, 15, 20, 25, 30, 35] and along == [50.0, 100.0, 150.0, 200.0, 250.0, 300.0, 350.0]
    idx, _ = cut_positions(path, CELL, spacing_m=50, max_cuts=4)   # 400 / 4 = 100 m'de bir
    assert idx == [10, 20, 30]


def test_darbogaz_dolanma_ve_ulasilamaz():
    v = ladder()
    r = route_on(v)
    assert r.path[:, 0].tolist() == [5] * 41               # en hızlı rota düz A yolu
    cuts = bottlenecks(v, CELL, r, spacing_m=50)
    by_col = {c.rc[1]: c.extra_s for c in cuts}
    # Dolanma yolunun dışında kalan parçalar (ve kavşakların kendisi) kesilirse hedefe ulaşılamaz
    for col in (5, 10, 30, 35):
        assert math.isinf(by_col[col]), col
    # 10–30 arası kesilirse B'den dolanılır; kayıp, kesintiyi elle koyup A* çalıştırmakla birebir aynı olmalı
    for col in (15, 20, 25):
        manual = route_on(apply_cuts(v, [(5, col)])).total_seconds - r.total_seconds
        assert by_col[col] > 0 and math.isclose(by_col[col], manual)
    # Aynı caddedeki üç kesinti aynı kaybı verir (aynı dolanma yolu)
    assert max(by_col[c] for c in (15, 20, 25)) - min(by_col[c] for c in (15, 20, 25)) < 1e-9


def test_baslangic_ve_hedef_kesilmez():
    v = ladder()
    cuts = bottlenecks(v, CELL, route_on(v), spacing_m=10)
    cols = [c.rc[1] for c in cuts]
    assert 1 not in cols and 39 not in cols                # (5,1) ve (5,39) daireleri başlangıcı/hedefi içerir
    assert 2 in cols and 38 in cols


def test_gruplama():
    v = ladder()
    chokes = group_cuts(bottlenecks(v, CELL, route_on(v), spacing_m=50))
    assert len(chokes) == 3
    assert math.isinf(chokes[0].extra_s) and math.isinf(chokes[1].extra_s)
    assert (chokes[0].from_m, chokes[0].to_m, chokes[0].cuts) == (50.0, 100.0, 2)    # rota sırasıyla ilk sonsuz grup önce
    assert (chokes[2].from_m, chokes[2].to_m, chokes[2].cuts) == (150.0, 250.0, 3) and chokes[2].extra_s > 0
