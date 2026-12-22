"""Yol ağı grafı testleri (terrain/analysis/roadnet.py): refüj, ters şerit, köprü, tempo, eğim, darboğaz."""
import json
import math

import numpy as np
import pytest

from terrain.analysis.bottleneck import graph_bottlenecks, group_cuts
from terrain.analysis.roadnet import (RoadNet, build_roadnet, graph_astar, main_component, near_mask,
                                     nearest_node, two_way)
from terrain.sources.osm import oneway_of

CELL, X0, Y0 = 10.0, 0.0, 1000.0                      # 100 × 100 hücre, UTM benzeri metre koordinatları
PROFILE = {"road_speed_kmh": {"1": 80, "2": 60, "3": 30, "4": 20, "5": 0}, "road_max_slope_deg": 45}
FLAT = np.zeros((100, 100))


def way(*pts, oneway=0, code=2):
    """Yapay OSM yolu. Ortak nokta kimliği = koordinatın kendisi (gerçek veride enlem/boylam)."""
    xy = np.asarray(pts, dtype=float)
    return {"xy": xy, "keys": [tuple(p) for p in pts], "code": code, "oneway": oneway, "name": ""}


def rc(x, y):                                          # UTM → (satır, sütun), export.to_cells ile aynı kural
    return (Y0 - y) / CELL - 0.5, (x - X0) / CELL - 0.5


def route(net, a, b, **kw):
    return graph_astar(net, nearest_node(net, rc(*a)), nearest_node(net, rc(*b)), **kw)


def boulevard():
    """
    Bölünmüş bulvar: A şeridi doğuya (y=500), B şeridi batıya (y=512) tek yönlü; arada 12 m'lik REFÜJ.
    İki şerit yalnız uçlarda (x=100 ve x=600) kısa bağlantı yollarıyla birleşir.
    """
    return build_roadnet([
        way((100, 500), (600, 500), oneway=1),           # A → doğu
        way((600, 512), (100, 512), oneway=1),           # B → batı
        way((100, 500), (100, 512)), way((600, 500), (600, 512)),
    ], FLAT, X0, Y0, CELL, PROFILE)


def test_oneway_etiketleri():
    assert oneway_of({"oneway": "yes"}) == 1 and oneway_of({"oneway": "-1"}) == -1
    assert oneway_of({"highway": "motorway"}) == 1 and oneway_of({"junction": "roundabout"}) == 1
    assert oneway_of({"highway": "residential"}) == 0 and oneway_of({"highway": "motorway", "oneway": "no"}) == 0


def test_refujden_gecilmez():
    net = boulevard()
    # A'da x=300'den karşı şeride (B'de x=300, 12 m ötede): doğuya git, uçtan dön, batıya gel = 300 + 12 + 300
    r = route(net, (300, 500), (300, 512))
    assert math.isclose(r.length_m, 612, abs_tol=0.05)


def test_ters_seritten_gidilmez():
    net = boulevard()
    # A tek yönlü doğuya; x=400'den x=300'e geri gitmek için bütün halkayı dolanmalı: 200 + 12 + 500 + 12 + 200
    r = route(net, (400, 500), (300, 500))
    assert math.isclose(r.length_m, 924, abs_tol=0.05)
    pts = r.points(net)
    on_a = np.isclose(pts[:, 0], rc(0, 500)[0])
    assert (np.diff(pts[:, 1])[on_a[:-1] & on_a[1:]] > 0).all()      # A üzerindeki her adım doğuya


def test_kopruden_inilmez():
    # X ile Y (350, 300)'de üst üste geçiyor ama ortak noktaları yok (köprü): birinden diğerine geçilemez
    net = build_roadnet([way((100, 300), (600, 300)), way((350, 100), (350, 600))], FLAT, X0, Y0, CELL, PROFILE)
    with pytest.raises(ValueError):
        route(net, (150, 300), (350, 550))


def test_tempo_ve_egim():
    net = boulevard()
    assert math.isclose(route(net, (100, 500), (600, 500)).total_seconds, 500 / (60 / 3.6), rel_tol=1e-6)
    assert math.isclose(route(net, (100, 500), (600, 500), tempo=24).total_seconds, 500 / (24 / 3.6), rel_tol=1e-6)
    # Doğuya doğru 22,5°'lik rampa: hız çarpanı 1 − 22,5/45 = 0,5 → 30 km/sa
    ramp = np.tile((np.arange(100) + 0.5) * CELL * math.tan(math.radians(22.5)), (100, 1))
    sloped = build_roadnet([way((100, 500), (600, 500))], ramp, X0, Y0, CELL, PROFILE)
    t = route(sloped, (100, 500), (600, 500)).total_seconds
    assert math.isclose(t, 500 / (30 / 3.6), rel_tol=0.01)


def test_cok_dik_yol_grafa_girmez():
    # FM 5-33: yolda en fazla %60 ≈ 31°. 35°'lik rampa bu sınırın üstünde: kenar konmaz, rota bulunamaz.
    # Aynı rampa sınır verilmezse (eski davranış) ×0,25 hızla geçilir.
    ramp = np.tile((np.arange(100) + 0.5) * CELL * math.tan(math.radians(35)), (100, 1))
    eski = build_roadnet([way((100, 500), (600, 500))], ramp, X0, Y0, CELL, PROFILE)
    assert route(eski, (100, 500), (600, 500)) is not None
    yeni = build_roadnet([way((100, 500), (600, 500))], ramp, X0, Y0, CELL, {**PROFILE, "road_nogo_slope_deg": 31.0})
    assert len(yeni.src) == 0


def test_kesinti_maskesi_ve_json():
    net = boulevard()
    m = near_mask(net, [rc(300, 500)], 1.5)
    # Yarıçap 1,5 hücre = 15 m. A'da x=290/300/310 (uzaklık 0, 1, 1 hücre) + B'de x=300 (1,2 hücre): 4 düğüm.
    # B'nin x=290'ı √(1,2² + 1²) ≈ 1,56 hücre: dışarıda. Yani bulvarı bir yerden kesmek İKİ şeridi birden kapatır.
    assert m.sum() == 4
    back = RoadNet.from_json(json.loads(json.dumps(net.to_json())))
    a, b = route(net, (400, 500), (300, 500)), route(back, (400, 500), (300, 500))
    assert a.total_seconds == b.total_seconds and (a.nodes == b.nodes).all()


def test_graf_darbogaz():
    # Merdiven: R1 (y=500) ve R2 (y=300) iki yönlü, uçlarda basamaklarla bağlı; R1'in sonunda çıkmaz bir uzantı.
    net = build_roadnet([
        way((100, 500), (600, 500)), way((100, 300), (600, 300)),
        way((100, 500), (100, 300)), way((600, 500), (600, 300)),
        way((600, 500), (800, 500)),                     # çıkmaz uzantı: hedef burada
    ], FLAT, X0, Y0, CELL, PROFILE)
    r = route(net, (100, 500), (800, 500))
    cuts = graph_bottlenecks(net, r, spacing_m=50)
    fin = [c for c in cuts if math.isfinite(c.extra_s)]
    # R1 kesilirse R2'den dolanılır: 200 + 500 + 200 − 500 = 400 m fazla, 60 km/sa'te 24 sn
    assert fin and all(math.isclose(c.extra_s, 400 / (60 / 3.6), rel_tol=1e-6) for c in fin)
    assert any(math.isinf(c.extra_s) for c in cuts)         # kavşak ve uzantı kesilirse hedefe ulaşılamaz
    groups = group_cuts(cuts)
    assert math.isinf(groups[0].extra_s) and len(groups) == 2


def test_ana_parca():
    # Bulvara A'nın ortasından güneye, alanın DIŞINA çıkan tek yönlü bir yol: girilir ama geri dönülmez.
    # A'nın (300, 500)'de KÖŞESİ olmalı: kavşak ancak ortak köşe noktasıyla kurulur (ara noktalar paylaşılmaz).
    ways = [way((100, 500), (300, 500), (600, 500), oneway=1), way((600, 512), (100, 512), oneway=1),
            way((100, 500), (100, 512)), way((600, 500), (600, 512)),
            way((300, 500), (300, 300), (300, -50), oneway=1)]
    net = build_roadnet(ways, FLAT, X0, Y0, CELL, PROFILE)
    main = main_component(net)
    spur = net.rc[:, 0] > rc(0, 500)[0] + 0.5                # bulvarın güneyindeki düğümler
    assert spur.sum() > 0 and not main[spur].any()            # çıkış yolu ana parçada değil
    assert main[~spur].all()                                  # bulvarın tamamı ana parçada
    assert sorted(net.to_json()["off"]) == np.flatnonzero(spur).tolist()
    # Çıkış yoluna girilebilir ama oradan bulvara dönülemez
    s_, g_ = nearest_node(net, rc(300, 400)), nearest_node(net, rc(300, 512))
    with pytest.raises(ValueError):
        graph_astar(net, s_, g_)
    assert graph_astar(net, g_, s_).length_m > 0


def test_tek_yon_kurali_kapali_refuj_yine_gecilmez():
    net = two_way(boulevard())
    # Ters gitmek artık serbest: A'da x=400'den x=300'e doğrudan 100 m (kural açıkken 924 m)
    assert math.isclose(route(net, (400, 500), (300, 500)).length_m, 100, abs_tol=0.05)
    # Ama karşı şeride hâlâ refüjün üstünden geçilemez: uçtaki bağlantıya gidip dönmek gerekir.
    # A x=300 → B x=300: en kısası batı ucundan (x=100): 200 + 12 + 200 = 412 m (kural açıkken 612 m)
    assert math.isclose(route(net, (300, 500), (300, 512)).length_m, 412, abs_tol=0.05)


def test_tek_yon_bilgisi_jsonda_korunur():
    net = boulevard()
    assert net.oneway.sum() == 2 * 50                          # A ve B: her biri 500 m / 10 m = 50 kenar
    back = RoadNet.from_json(json.loads(json.dumps(net.to_json())))
    assert (back.oneway == net.oneway).all()
    d = two_way(net).to_json()
    assert len(d["e"]) // 4 == len(net.src) + 100 and d["ow"] == []


def kisa_ve_dolambacli():
    """Aynı iki nokta arasında iki yol: düz (y=500, 500 m) ve güneyden dolanan (y=300, 200 + 500 + 200 = 900 m)."""
    return build_roadnet([
        way((100, 500), (600, 500)),
        way((100, 500), (100, 300), (600, 300), (600, 500)),
    ], FLAT, X0, Y0, CELL, PROFILE)


def test_pusu_cezasi_dolandirir():
    net = kisa_ve_dolambacli()
    vis = np.zeros((100, 100), dtype=np.uint8)
    vis[49:52, 20:51] = 1                       # düz yolun x = 200–500 m arası (300 m) "yakın pusuya elverişli"
    serbest = route(net, (100, 500), (600, 500))
    assert math.isclose(serbest.length_m, 500, abs_tol=0.05) and serbest.vis_seconds == 0   # vis verilmedi
    # penalty = 1: düz yolun maliyeti ≈ 30 sn + 18 sn ceza = 48 < dolambaç 54 sn → yine düz yol
    r1 = route(net, (100, 500), (600, 500), vis=vis, penalty=1)
    assert math.isclose(r1.length_m, 500, abs_tol=0.05) and 17 < r1.vis_seconds < 19.5
    assert math.isclose(r1.cost, r1.total_seconds + r1.vis_seconds, rel_tol=1e-9)
    # penalty = 3: düz ≈ 30 + 54 = 84 > 54 → dolambaç; süre uzar ama işaretli yolda hiç zaman geçmez
    r3 = route(net, (100, 500), (600, 500), vis=vis, penalty=3)
    assert math.isclose(r3.length_m, 900, abs_tol=0.05) and r3.vis_seconds == 0
    assert math.isclose(r3.cost, r3.total_seconds)
