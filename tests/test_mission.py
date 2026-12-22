"""Görev profili testleri (terrain/mission.py, config/missions.json)."""
import json
from pathlib import Path

import numpy as np
import pytest

from terrain.mission import PARAMS, apply_tempo, extal_minutes, halt_seconds, load_missions

MISSIONS = Path(__file__).resolve().parents[1] / "config" / "missions.json"


def test_dosya_gecerli_ve_her_degerin_kaynagi_var():
    m = load_missions(MISSIONS)
    assert m["default"] in m["profiles"]
    for p in m["profiles"].values():
        for name in PARAMS:
            assert p[name]["kaynak"].strip()


def test_kaynaksiz_deger_reddedilir(tmp_path):
    bad = json.loads(MISSIONS.read_text(encoding="utf-8"))
    bad["profiles"]["serbest"]["tempo_kmh"]["kaynak"] = " "
    f = tmp_path / "m.json"
    f.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        load_missions(f)


def test_tempo_tavani():
    v = np.array([[0.0, 10.0, 80.0]], dtype=np.float32)
    assert apply_tempo(v, 24).tolist() == [[0.0, 10.0, 24.0]]     # geçilmez 0 kalır, yavaş yer değişmez
    assert apply_tempo(v, None) is v


def test_ek_pay():
    assert extal_minutes(20, 1) == 1        # kalan 20 ≥ 13
    assert extal_minutes(12, 1) == 0
    assert extal_minutes(25, 1) == 1
    assert extal_minutes(60, 1) == 2        # 2 grup + kalan 10 (< 13)
    assert extal_minutes(63, 1) == 3        # 2 grup + kalan 13


def test_mola():
    assert halt_seconds(3600, 120, 10) == 0              # 1 saat: mola yok
    assert halt_seconds(4 * 3600, 120, 10) == 600         # tam 4 saat: 2. saatte 1 mola
    assert halt_seconds(4.5 * 3600, 120, 10) == 1200      # 2. ve 4. saatte
    assert halt_seconds(10 * 3600, None, 10) == 0
