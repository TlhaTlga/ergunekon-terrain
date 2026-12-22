"""
Görüş analizi testleri: cevabı sezgiyle bildiğimiz durumlar.
"""
import time

import numpy as np

from terrain.analysis.viewshed import building_heights, viewshed, visibility_classes

CELL = 30.0


def test_flat_plain_sees_everything_nearby():
    dem = np.zeros((61, 61))
    vis = viewshed(dem, CELL, (30, 30), observer_height=1.7, curvature=False)
    assert vis.all()


def test_wall_hides_what_is_behind_it():
    # Gözlemci batıda, 20 m yüksekliğinde bir duvar ortada. Duvarın hemen arkası görünmemeli,
    # ama duvarın kendisi ve gözlemci tarafı görünmeli.
    dem = np.zeros((41, 81))
    dem[:, 40] = 20.0
    vis = viewshed(dem, CELL, (20, 5), observer_height=1.7, curvature=False)
    assert vis[20, 30]          # duvarın önü
    assert vis[20, 40]          # duvarın tepesi
    assert not vis[20, 45]      # duvarın hemen arkası: gölgede
    assert not vis[20, 79]      # duvarın çok arkası (zemin seviyesi) de görünmez


def test_tall_target_behind_wall_becomes_visible():
    # Aynı duvar, ama hedef 60 m yüksekliğinde (örneğin bir kule): tepesi duvarın üstünden görünür.
    dem = np.zeros((41, 81))
    dem[:, 40] = 20.0
    vis = viewshed(dem, CELL, (20, 5), observer_height=1.7, target_height=60.0, curvature=False)
    assert vis[20, 79]


def test_valley_floor_hidden_from_other_side_of_ridge():
    # Gözlemci bir tepenin bir yamacında; tepenin öbür tarafındaki vadi tabanı görünmemeli.
    x = np.arange(121)
    profile = 300.0 * np.exp(-((x - 60) / 15.0) ** 2)   # ortada 300 m'lik bir sırt
    dem = np.tile(profile, (31, 1))
    vis = viewshed(dem, CELL, (15, 30), observer_height=1.7, curvature=False)
    assert vis[15, 50]          # sırtın bize bakan yamacı
    assert not vis[15, 100]     # sırtın arkasındaki vadi


def test_curvature_hides_distant_flat_ground_for_low_observer():
    # Düz bir ovada, 1.7 m göz yüksekliğinden ufuk yaklaşık 5 km. 60 km ötedeki zemin görünmemeli.
    dem = np.zeros((3, 2001))
    with_curv = viewshed(dem, CELL, (1, 0), observer_height=1.7, curvature=True)
    without = viewshed(dem, CELL, (1, 0), observer_height=1.7, curvature=False)
    assert without[1, 2000]
    assert not with_curv[1, 2000]


def test_max_distance_limits_view():
    dem = np.zeros((101, 101))
    vis = viewshed(dem, CELL, (50, 50), max_distance=600.0, curvature=False)
    assert vis[50, 60] and not vis[50, 90]


def test_performance_on_realistic_grid():
    # 1000 x 1000 hücre (~30 km x 30 km) rastgele engebeli arazi. Hedef: birkaç saniyenin altında.
    rng = np.random.default_rng(0)
    dem = np.cumsum(np.cumsum(rng.normal(0, 1, (1000, 1000)), 0), 1) * 0.05
    t0 = time.perf_counter()
    vis = viewshed(dem, CELL, (500, 500))
    elapsed = time.perf_counter() - t0
    print(f"\n1000x1000 görüş analizi: {elapsed:.2f} sn, görünür oran: {vis.mean():.1%}")
    assert elapsed < 10.0


# ---- Binalar (viewshed.py, 6. bölüm) ----
def test_bina_boyu_hucre_merkezi_kuraliyla_yazilir():
    # Köşeleri (sütun, satır) = (1,1)–(3,1)–(3,2)–(1,2) olan dikdörtgen: merkezi içinde kalan hücreler
    # satır 1–2 × sütun 1–3.
    # Kenarı tam hücre merkezinden geçmesin diye 0,5'lik paylarla çiziyoruz: (0,5–3,5) × (0,5–2,5).
    b = [{"h": 12.0, "p": [[0.5, 0.5], [3.5, 0.5], [3.5, 2.5], [0.5, 2.5]]}]
    hgt = building_heights(b, 5, 6)
    assert (hgt[1:3, 1:4] == 12.0).all()
    assert hgt.sum() == 12.0 * 6                 # başka hiçbir hücre boyanmadı


def test_ust_uste_binen_binalarda_yuksek_olan_kazanir():
    b = [{"h": 6.0, "p": [[0.5, 0.5], [2.5, 0.5], [2.5, 2.5], [0.5, 2.5]]},
         {"h": 20.0, "p": [[1.5, 1.5], [3.5, 1.5], [3.5, 3.5], [1.5, 3.5]]}]
    hgt = building_heights(b, 5, 5)
    assert hgt[1, 1] == 6.0 and hgt[2, 2] == 20.0 and hgt[3, 3] == 20.0


def test_l_bicimli_bina_icbukey_kosesi_bos_kalir():
    # L biçimi: içbükey (girintili) köşedeki hücre binanın dışında kalmalı. Çift-tek kuralı bunu doğru bilir.
    L = [[0.5, 0.5], [3.5, 0.5], [3.5, 1.5], [1.5, 1.5], [1.5, 3.5], [0.5, 3.5]]
    hgt = building_heights([{"h": 9.0, "p": L}], 5, 5)
    assert hgt[1, 1] == 9.0 and hgt[1, 3] == 9.0 and hgt[3, 1] == 9.0
    assert hgt[3, 3] == 0.0 and hgt[2, 2] == 0.0


def test_bina_arkasi_ayri_sinif_arazinin_sakladigi_ayri_sinif():
    # Düz arazi, ortada 15 m'lik bir bina sırası; ayrıca uzakta 30 m'lik bir toprak set.
    # Binanın arkası "bina arkasında" (1), setin arkası "görünmez" (0), önü "görünür" (2) olmalı.
    dem = np.zeros((21, 121))
    dem[:, 80] = 30.0                                   # toprak set (arazinin parçası)
    hgt = np.zeros_like(dem)
    hgt[:, 40] = 15.0                                   # bina sırası
    k = visibility_classes(dem, hgt, CELL, (10, 5), curvature=False)
    assert k[10, 20] == 2                               # binanın önü: görünür
    assert k[10, 40] == 2                               # binanın çatısı: görünür
    assert k[10, 60] == 1                               # binanın arkası: arazi açık ama bina saklıyor
    assert k[10, 100] == 0                              # setin arkası: arazi saklıyor (bina olmasa da görünmez)


def test_binalar_yalniz_saklayabilir():
    # Gerçekçi bir arazide rastgele binalar: binalı görünür alan, binasız görünür alanın içinde kalmalı
    # (çatı hücreleri hariç; onlar yerdeki hedef değil). Fonksiyonun dayandığı kural bu.
    rng = np.random.default_rng(3)
    dem = np.cumsum(np.cumsum(rng.normal(0, 0.3, (80, 80)), 0), 1)
    hgt = np.where(rng.random((80, 80)) < 0.08, rng.uniform(3, 25, (80, 80)), 0.0)
    hgt[40, 40] = 0.0                                   # gözlemci yerde
    t = viewshed(dem, 10.0, (40, 40))
    b = viewshed(dem + hgt, 10.0, (40, 40))
    ground = hgt == 0
    assert not (b & ~t & ground).any()


def test_catidaki_gozcu_daha_cok_gorur():
    dem = np.zeros((41, 81))
    hgt = np.zeros_like(dem)
    hgt[:, 30] = 10.0                                   # önünde bir bina sırası
    hgt[20, 5] = 20.0                                   # gözlemcinin durduğu yüksek bina
    yerde = visibility_classes(dem, np.where(np.arange(81) == 5, 0.0, hgt), CELL, (20, 5), curvature=False)
    catida = visibility_classes(dem, hgt, CELL, (20, 5), curvature=False)
    assert (catida == 2).sum() > (yerde == 2).sum()
