"""
terrain/area.py ve bina yardımcıları testleri.                      (paket: tests, modül: test_area)
rasterio gerektirir (terrain.area onu içe aktarır); yoksa atlanır.
"""
import numpy as np
import pytest

pytest.importorskip("rasterio")
from terrain.area import CITY_CELL, TERRAIN_CELL, apply_building_rules, apply_city_rules, mode_for   # noqa: E402
from terrain.config import BBox                                                 # noqa: E402
from terrain.sources.buildings import DEFAULT_BUILDING_M, building_height       # noqa: E402


def test_kucuk_alan_sehir_buyuk_alan_arazi_modu():
    assert mode_for(BBox(west=32.0, south=39.9, east=32.03, north=39.93)) == ("sehir", CITY_CELL)   # ~2,6 × 3,3 km
    assert mode_for(BBox(west=29.02, south=40.03, east=29.38, north=40.24)) == ("arazi", TERRAIN_CELL)


def test_sehir_kurallari():
    roads = np.array([[3, 3, 3], [0, 0, 0], [0, 3, 0]])
    bld = np.array([[True, False, False], [True, True, False], [False, True, False]])
    surface, sp_y, sp_a = np.ones((3, 3)), np.full((3, 3), 5.0), np.full((3, 3), 30.0)
    apply_city_rules(roads, bld, surface, sp_y, sp_a)
    assert sp_y[1, 0] == 0 and sp_y[1, 1] == 0 and surface[1, 1] == 0   # bina: yaya geçemez
    assert sp_y[0, 0] == 5 and sp_y[2, 1] == 5                          # bina ama üstünden yol geçiyor: açık
    assert sp_y[1, 2] == 5                                              # boş arsa: yaya geçer
    assert sp_a[1, 2] == 0 and (sp_a[roads > 0] == 30).all()            # araç yalnız yolda



def test_arazi_modunda_bina_kurali():
    # Arazi modu: bina hücresi (üstünden yol geçmiyorsa) yaya ve araca kapalı, ama araç yol dışına çıkabilir.
    roads = np.array([[3, 3, 3], [0, 0, 0], [0, 3, 0]])
    bld = np.array([[True, False, False], [True, True, False], [False, True, False]])
    surface, sp_y, sp_a = np.ones((3, 3)), np.full((3, 3), 5.0), np.full((3, 3), 30.0)
    apply_building_rules(roads, bld, surface, sp_y, sp_a)
    assert sp_y[1, 1] == 0 and sp_a[1, 1] == 0 and surface[1, 1] == 0   # bina: kimse geçemez
    assert sp_a[0, 0] == 30 and sp_a[2, 1] == 30                        # bina ama üstünden yol geçiyor: açık
    assert sp_a[1, 2] == 30 and sp_a[2, 0] == 30                        # yol dışı boş arazi: araç geçer


def test_bina_yuksekligi():
    assert building_height({"height": "12 m"}) == (12.0, True)
    assert building_height({"building:levels": "4"}) == (12.0, True)
    assert building_height({"building": "yes"}) == (DEFAULT_BUILDING_M, False)
