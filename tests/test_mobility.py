"""
Geçilebilirlik modeli testleri: modelin "sağduyu" kurallarını sağladığını kontrol eder.
Model sayıları varsayım olsa da bu kurallar varsayım değil: su geçilmez olmalı, orman çayırdan yavaş olmalı…
"""
import json
from pathlib import Path

import numpy as np

from terrain.analysis.mobility import classify, foot_speed, tobler_kmh, vehicle_speed

CFG = json.loads((Path(__file__).parents[1] / "config" / "mobility.json").read_text(encoding="utf-8"))
FOOT, CAR, TH = CFG["profiles"]["yaya"], CFG["profiles"]["arac"], CFG["classes"]


def grid(value, dtype=np.float32):
    return np.full((3, 3), value, dtype=dtype)


def run(profile_fn, p, slope=0.0, lc=30, road=0, water=0):
    return float(profile_fn(grid(slope), grid(lc, np.uint8), grid(road, np.uint8), grid(water, np.uint8), p)[1, 1])


def test_tobler_flat_is_about_5_kmh():
    assert abs(float(tobler_kmh(np.array(0.0))) - 5.04) < 0.01


def test_tobler_decreases_with_slope():
    s = tobler_kmh(np.array([0, 10, 20, 30], dtype=float))
    assert np.all(np.diff(s) < 0)


def test_forest_slower_than_grass():
    assert run(foot_speed, FOOT, lc=10) < run(foot_speed, FOOT, lc=30)
    assert run(vehicle_speed, CAR, lc=10) < run(vehicle_speed, CAR, lc=30)


def test_water_blocks_without_bridge():
    assert run(foot_speed, FOOT, lc=80) == 0
    assert run(vehicle_speed, CAR, water=1) == 0


def test_road_over_river_acts_as_bridge():
    assert run(vehicle_speed, CAR, water=1, road=2) > 0
    assert run(foot_speed, FOOT, water=1, road=3) > 0


def test_vehicle_blocked_above_max_slope_off_road():
    assert run(vehicle_speed, CAR, slope=CAR["max_slope_deg"] + 1) == 0
    assert run(vehicle_speed, CAR, slope=CAR["max_slope_deg"] + 1, road=3) > 0   # yol varsa geçer


def test_vehicle_blocked_on_too_steep_road():
    # FM 5-33: yolda da tırmanma sınırı var (road_nogo_slope_deg ≈ 31°). Altında yavaşlar, üstünde geçilmez.
    lim = CAR["road_nogo_slope_deg"]
    assert run(vehicle_speed, CAR, slope=lim - 1, road=3) > 0
    assert run(vehicle_speed, CAR, slope=lim + 1, road=3) == 0


def test_vehicle_cannot_use_footpath():
    # patika (7) araç için yol sayılmaz: arazi örtüsü hızına düşer
    assert run(vehicle_speed, CAR, lc=10, road=7) == run(vehicle_speed, CAR, lc=10)


def test_main_road_is_fastest():
    assert run(vehicle_speed, CAR, road=1) > run(vehicle_speed, CAR, road=3) > run(vehicle_speed, CAR, lc=10)


def test_classify_thresholds():
    v = np.array([0.0, 1.0, 5.0, 10.0, 40.0], dtype=np.float32)
    assert classify(v, TH).tolist() == [4, 3, 2, 1, 0]
