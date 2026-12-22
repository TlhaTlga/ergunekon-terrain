"""
Rota planlama testleri. Gerçek haritada "doğru rota" bilinmez; o yüzden cevabını kesin bildiğimiz
küçük yapay haritalar kuruyoruz: düz zemin, ortasında kapı olan duvar, eğik düzlem...
"""
import math

import numpy as np
import pytest

from terrain.analysis import route as rt

CELL = 30.0


def plan(speed, start, goal, **kw):
    T = rt.edge_times(CELL, speed, **kw)
    return rt.astar(T, start, goal, CELL, rt.max_speed_ms(speed))


def test_duz_zeminde_sure_mesafe_bolu_hiz():
    speed = np.full((20, 20), 3.6, dtype=np.float32)        # 3,6 km/sa = 1 m/sn
    r = plan(speed, (5, 2), (5, 12))                         # 10 hücre doğu
    assert r.total_seconds == pytest.approx(300.0)           # 300 m / 1 m/sn
    assert r.length_m(CELL) == pytest.approx(300.0)


def test_capraz_adim_kok_iki_kat():
    speed = np.full((20, 20), 3.6, dtype=np.float32)
    r = plan(speed, (0, 0), (10, 10))
    assert r.total_seconds == pytest.approx(10 * CELL * math.sqrt(2))


def test_duvardaki_kapidan_gecer():
    speed = np.full((21, 21), 5.0, dtype=np.float32)
    speed[:, 10] = 0.0                                       # geçilmez duvar
    speed[18, 10] = 5.0                                      # tek kapı, güneyde
    r = plan(speed, (2, 2), (2, 18))
    assert any((p == [18, 10]).all() for p in r.path)
    assert all(speed[tuple(p)] > 0 for p in r.path)


def test_ulasilamayan_hedef_hata_verir():
    speed = np.full((10, 10), 5.0, dtype=np.float32)
    speed[:, 5] = 0.0
    with pytest.raises(ValueError):
        plan(speed, (5, 1), (5, 8))


def test_astar_dijkstra_ile_ayni_maliyeti_daha_az_aramayla_bulur():
    rng = np.random.default_rng(7)
    speed = rng.uniform(0.5, 8.0, (60, 60)).astype(np.float32)
    speed[rng.random((60, 60)) < 0.15] = 0.0                 # rastgele engeller
    speed[5, 5] = speed[54, 50] = 4.0
    T = rt.edge_times(CELL, speed)
    a = rt.astar(T, (5, 5), (54, 50), CELL, rt.max_speed_ms(speed))
    d = rt.astar(T, (5, 5), (54, 50), CELL, rt.max_speed_ms(speed), heuristic=False)
    assert a.cost == pytest.approx(d.cost)                   # A* en iyiyi buldu
    assert a.expanded < d.expanded                           # ve daha az düğüme baktı


def test_yaya_inis_cikistan_hizli():
    dem = np.tile(np.arange(30, dtype=np.float32) * 6.0, (5, 1))   # doğuya doğru %20 yokuş
    surface = np.ones_like(dem)
    T = rt.edge_times(CELL, dem=dem, surface=surface)
    vmax = rt.max_speed_ms(surface=surface)
    up = rt.astar(T, (2, 2), (2, 27), CELL, vmax).total_seconds
    down = rt.astar(T, (2, 27), (2, 2), CELL, vmax).total_seconds
    assert down < up


def test_gizlilik_cezasi_gorunur_bolgeden_kacirir():
    speed = np.full((30, 30), 5.0, dtype=np.float32)
    visible = np.zeros((30, 30), dtype=bool)
    visible[5:25, 12:18] = True                              # ortada görünür bir şerit; kuzey ve güneyden dolanılabilir
    plain = plan(speed, (15, 2), (15, 27))
    T = rt.edge_times(CELL, speed, visible=visible, visibility_penalty=4)
    hidden = rt.astar(T, (15, 2), (15, 27), CELL, rt.max_speed_ms(speed), real_times=rt.edge_times(CELL, speed))
    assert rt.exposure(hidden, visible)["visible_minutes"] < rt.exposure(plain, visible)["visible_minutes"]
    assert hidden.total_seconds > plain.total_seconds        # saklanmanın bedeli: daha uzun yol


def test_gecilmez_noktayi_en_yakin_gecilebilir_hucreye_tasir():
    speed = np.full((10, 10), 5.0, dtype=np.float32)
    speed[3:6, 3:6] = 0.0                                     # göl
    T = rt.edge_times(CELL, speed)
    r, c = rt.nearest_passable((4, 4), T, radius=5)
    assert speed[r, c] > 0 and max(abs(r - 4), abs(c - 4)) == 2
