"""Pusuya elverişlilik testleri (terrain/analysis/ambush.py). 100 × 100 hücre, 10 m; yol 50. satırda."""
import json
from pathlib import Path

import numpy as np
import pytest

from terrain.analysis.ambush import (BLD, EXPO_BILINMIYOR, EXPO_UZAK, EXPO_YAKIN, EXPO_YOK, VEG, ambush_mask,
                                     ambush_scan, cover_raster, exposure_map, group_ambush, load_threats,
                                     scan_point)

THREATS = Path(__file__).resolve().parents[1] / "config" / "threats.json"
CFG = load_threats(THREATS)["pusu"]
CELL = 10.0


def flat():
    return np.zeros((100, 100)), np.zeros((100, 100), dtype=np.uint8)


def test_yakinda_ortu_yakin_pusu():
    dem, cov = flat()
    cov[47, 50] = VEG                                     # yoldan 3 hücre = 30 m (≤ 35 m)
    p = scan_point(dem, CELL, cov, (50, 50), CFG)
    assert p["level"] == "yakin" and p["near"] == 1 and p["far"] == 0
    assert p["nearest_m"] == 30 and p["best_rc"] == (47, 50) and p["rise_m"] == 0 and p["veg"] == 1


def test_uzakta_ortu_uzak_pusu():
    dem, cov = flat()
    cov[30, 50] = BLD                                     # 200 m
    p = scan_point(dem, CELL, cov, (50, 50), CFG)
    assert p["level"] == "uzak" and p["far"] == 1 and p["bld"] == 1


def test_sirt_arkasindaki_ortu_gormez():
    dem, cov = flat()
    cov[30, 50] = VEG
    dem[40, :] = 30                                       # 100 m ötede 30 m'lik sırt: araç ile mevzi arasında
    assert scan_point(dem, CELL, cov, (50, 50), CFG)["level"] == "yok"


def test_menzil_disi_sayilmaz():
    dem, cov = flat()
    cov[15, 50] = VEG                                     # 350 m > 300 m
    assert scan_point(dem, CELL, cov, (50, 50), CFG)["level"] == "yok"


def test_yuksek_mevzi():
    dem, cov = flat()
    dem[47, 50] = 10                                      # 30 m ötede 10 m'lik tümsek, üstünde ağaç
    cov[47, 50] = VEG
    assert scan_point(dem, CELL, cov, (50, 50), CFG)["rise_m"] == 10


def test_rota_boyunca_parcalar():
    dem, cov = flat()
    cov[48, 40:46] = VEG                                  # yolun 20 m kuzeyinde, 40–45. sütunlarda ağaçlık
    path = np.column_stack([np.full(100, 50), np.arange(100)])
    pts = ambush_scan(dem, CELL, cov, path, CFG)
    assert [p.along_m for p in pts][:3] == [50, 100, 150]
    segs = group_ambush(pts)
    # Hesap: ağaçlığa ≤ 35 m olan yol noktaları 400 ve 450. metre; ≤ 300 m olanlar 150–350 ve 500–700.
    # 100. metre (10. sütun) en yakın ağaca √(2² + 30²) ≈ 30,07 hücre = 300,7 m: menzilin 70 cm dışında → yok.
    assert (segs[0].level, segs[0].from_m, segs[0].to_m) == ("yakin", 400, 450)
    assert [(s.level, s.from_m, s.to_m) for s in sorted(segs, key=lambda s: s.from_m)] == [
        ("yok", 50, 100), ("uzak", 150, 350), ("yakin", 400, 450), ("uzak", 500, 700), ("yok", 750, 950)]
    assert segs[0].nearest_m == 20 and segs[0].best_rc[0] == 48


def test_ortu_katmani():
    lc = np.array([[10, 20, 30, 50]])
    assert cover_raster(lc, None, CFG).tolist() == [[VEG, VEG, 0, BLD]]               # arazi modu: WorldCover 50 = yapı
    b = np.array([[False, False, True, False]])
    assert cover_raster(lc, b, CFG).tolist() == [[VEG, VEG, BLD, 0]]                  # bina katmanı var
    hic = np.zeros((1, 4), dtype=bool)                                                 # binalar gelmedi (kaynak yok)
    assert cover_raster(lc, hic, CFG).tolist() == [[VEG, VEG, 0, BLD]]                # WorldCover'a geri düşer


def test_kaynaksiz_esik_reddedilir(tmp_path):
    bad = json.loads(THREATS.read_text(encoding="utf-8"))
    bad["pusu"]["uzak_m"]["kaynak"] = ""
    f = tmp_path / "t.json"
    f.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        load_threats(f)


def test_pusu_haritasi():
    dem, cov = flat()
    cov[47, 50] = VEG
    cells = np.array([[50, 50], [50, 70], [50, 90], [50, 50]])             # tekrar eden hücre bir kez hesaplanır
    ex = exposure_map(dem, CELL, cov, cells, CFG)
    assert (ex[50, 50], ex[50, 70], ex[50, 90]) == (EXPO_YAKIN, EXPO_UZAK, EXPO_YOK)   # 30 m, ~202 m, ~400 m
    assert ex[0, 0] == EXPO_BILINMIYOR and (ex != EXPO_BILINMIYOR).sum() == 3
    assert ambush_mask(ex, "yakin")[50].tolist().count(1) == 1
    assert ambush_mask(ex, "yakin_uzak")[50].tolist().count(1) == 2
    with pytest.raises(ValueError):
        ambush_mask(ex, "hepsi")
