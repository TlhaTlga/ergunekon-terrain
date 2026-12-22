"""
terrain/sources/buildings.py testleri.                             (paket: tests, modül: test_buildings)

Ağa çıkmadan, elle yazılmış küçük Overture / Overpass cevaplarıyla:
  - her binanın kaynağı (osm / ml / diger) ve yüksekliğinin ölçülmüş mü tahmin mi olduğu doğru okunuyor mu?
  - Overture çalışmazsa Overpass'a dönülüyor mu?
  - binalar ızgaraya doğru hücrelere boyanıyor mu, kapsama doğru sayılıyor mu?
"""
import time

import numpy as np
import pytest

pytest.importorskip("rasterio")
from rasterio.crs import CRS                                                     # noqa: E402
from rasterio.transform import from_origin                                       # noqa: E402

from terrain.config import BBox                                                  # noqa: E402
from terrain.grid import Grid                                                    # noqa: E402
from terrain.sources import buildings as B                                       # noqa: E402

BOX = BBox(west=32.0, south=39.99, east=32.01, north=40.0)


def square(lon, lat, d=0.0003):
    """(lon, lat) sol alt köşeli küçük kare çokgen (GeoJSON)."""
    ring = [[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]
    return {"type": "Polygon", "coordinates": [ring]}


def feature(geom, dataset, height=None, floors=None, underground=False):
    """Overture'un döndürdüğü biçimde tek bina (yalnızca bizim okuduğumuz alanlar)."""
    return {"type": "Feature", "geometry": geom,
            "properties": {"sources": [{"dataset": dataset}], "height": height, "num_floors": floors,
                           "is_underground": underground}}


def test_kaynak_turu():
    assert B.kind_of("OpenStreetMap") == "osm"
    assert B.kind_of("Microsoft ML Buildings") == "ml"
    assert B.kind_of("Google Open Buildings") == "ml"
    assert B.kind_of("Esri Community Maps") == "diger"


def test_yukseklik_sirasi():
    assert B.height_from(21.5, 3) == (21.5, True)            # önce yükseklik
    assert B.height_from(None, 4) == (12.0, True)            # yoksa kat × 3 m
    assert B.height_from(None, None) == (B.DEFAULT_BUILDING_M, False)   # yoksa 6 m tahmin
    assert B.height_from("0", None) == (B.DEFAULT_BUILDING_M, False)    # 0 m anlamsız: tahmin


def test_overture_cozumleme():
    data = {"release": "2026-11-18.0", "features": [
        feature(square(32.001, 39.991), "OpenStreetMap", height=21.5),
        feature(square(32.003, 39.991), "Microsoft ML Buildings"),
        feature(square(32.005, 39.991), "Esri Community Maps", floors=2),
        feature(square(32.007, 39.991), "OpenStreetMap", underground=True),          # yer altı: atlanır
        feature({"type": "MultiPolygon", "coordinates": [square(32.001, 39.995)["coordinates"]]}, "OpenStreetMap"),
    ]}
    blds = B.parse_overture(data)
    assert [b.kind for b in blds] == ["osm", "ml", "diger", "osm"]
    assert [(b.height_m, b.measured) for b in blds] == [(21.5, True), (6.0, False), (6.0, True), (6.0, False)]


def test_overture_calismazsa_overpass(tmp_path):
    def bozuk(bbox, cache):                                     # Overture'a ulaşılamıyormuş gibi davran
        raise RuntimeError("ağ yok")

    def overpass(bbox, cache):                                  # Overpass cevabı: 5 katlı tek bina
        ring = square(32.002, 39.992)["coordinates"][0]
        return {"elements": [{"type": "way", "tags": {"building": "yes", "building:levels": "5"},
                              "geometry": [{"lon": x, "lat": y} for x, y in ring]}]}

    blds, info = B.fetch_buildings(BOX, tmp_path, "abc", overture=bozuk, overpass=overpass)
    assert info["provider"] == "overpass" and "ağ yok" in info["warning"]
    assert len(blds) == 1 and blds[0].kind == "osm" and blds[0].height_m == 15.0


def test_overture_kullanilir_ve_kutu_disi_atilir(tmp_path):
    def overture(bbox, cache):                                  # biri içeride, biri kenardan taşan iki bina
        return {"release": "2026-11-18.0", "features": [
            feature(square(32.002, 39.992), "Microsoft ML Buildings"),
            feature(square(32.0099, 39.992), "OpenStreetMap"),       # kutuya değiyor ama ortası dışarıda
        ]}

    blds, info = B.fetch_buildings(BOX, tmp_path, "abc", overture=overture, overpass=None)
    assert info == {"provider": "overture", "release": "2026-11-18.0"}
    assert [b.kind for b in blds] == ["ml"]


def test_izgaraya_boyama_ve_kapsama():
    # 10 × 10 hücre, hücre 0,001°: hesap kolay olsun diye ızgarayı doğrudan enlem/boylamda kuruyoruz
    grid = Grid(dem=np.zeros((10, 10)), transform=from_origin(32.0, 40.0, 0.001, 0.001),
                crs=CRS.from_epsg(4326), cell=0.001)
    # hücre (satır r, sütun c) ortası: boylam 32,0005 + 0,001·c, enlem 39,9995 − 0,001·r
    osm_b = B.Building(square(32.001, 39.998, 0.001), 9.0, True, "osm")        # yalnız (1, 1) hücresinin ortasını kapsar
    ml_b = B.Building(square(32.004, 39.994, 0.002), 6.0, False, "ml")         # (4..5, 4..5) hücrelerinin ortalarını
    mask, ml = B.buildings_on_grid([osm_b, ml_b], grid)
    assert mask[1, 1] and not ml[1, 1]
    assert ml[4:6, 4:6].all() and mask[4:6, 4:6].all()
    assert int(mask.sum()) == 5 and int(ml.sum()) == 4             # komşu hücreler (kenarı değen) boyanmaz

    lc = np.full((10, 10), 30)
    lc[:, :] = 50                                               # her yer yapılaşmış
    roads = np.zeros((10, 10), int)
    roads[9, :] = 3                                             # alt satır yol
    s = B.building_stats([osm_b, ml_b], mask, ml, lc, roads, {"provider": "overture", "release": "x"})
    assert s["by_kind"] == {"osm": 1, "ml": 1, "diger": 0}
    assert s["height_measured"] == 1
    assert s["cells"] == int(mask.sum()) and s["cells_ml"] == int(ml.sum())
    assert s["builtup_cells"] == 100
    assert s["builtup_unknown_cells"] == 100 - 10 - int(mask.sum())     # yol ve bina olmayan yapılaşmış hücreler


def test_overture_suresi_dolarsa_overpassa_doner(tmp_path):
    # Overture takılmış gibi: 5 sn uyuyor. Süre sınırı 0,2 sn; beklemeden Overpass'a dönmeli.
    def yavas(bbox, cache):
        time.sleep(5)
        return {"features": []}

    def overpass(bbox, cache):
        return {"elements": []}

    t0 = time.time()
    blds, info = B.fetch_buildings(BOX, tmp_path, "abc", overture=yavas, overpass=overpass, limit_s=0.2)
    assert time.time() - t0 < 2
    assert info["provider"] == "overpass" and "sn içinde cevap gelmedi" in info["warning"]


def test_iki_kaynak_da_yoksa_alan_binasiz_hazirlanir(tmp_path):
    def bozuk(bbox, cache):
        raise RuntimeError("ağ yok")

    blds, info = B.fetch_buildings(BOX, tmp_path, "abc", overture=bozuk, overpass=bozuk)
    assert blds == [] and info["provider"] == "yok" and "binasız" in info["warning"]


def test_onbellek_varsa_sure_siniri_uygulanmaz(tmp_path):
    # Önbellek dosyası varsa overture doğrudan çağrılır (diskten okuma); sınır 0 olsa bile sonuç gelir.
    (tmp_path / "overture").mkdir()
    (tmp_path / "overture" / "buildings_abc.geojson").write_text("{}")

    def onbellek(bbox, cache):
        time.sleep(0.05)
        return {"release": "r", "features": []}

    blds, info = B.fetch_buildings(BOX, tmp_path, "abc", overture=onbellek, overpass=None, limit_s=0)
    assert info == {"provider": "overture", "release": "r"}
