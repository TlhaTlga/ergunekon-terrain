"""Koridor açıklığı (terrain/analysis/clearance.py)."""
import math

import numpy as np

from terrain.analysis.clearance import clearance


def test_vadi_genisligi():
    # 9 hücre genişliğinde geçilebilir bir şerit, iki yanı geçilmez: ortadaki hücre iki yana 5 hücre uzak
    p = np.zeros((20, 11), bool); p[:, 1:10] = True
    d = clearance(p, cell=10)
    assert d[10, 5] == 50 and d[10, 1] == 10 and d[10, 0] == 0
    assert 2 * d[10, 5] == 100                             # genişlik tahmini: 2 × açıklık = 100 m (gerçek 90–110)


def test_capraz_uzaklik_yaklasik_oklid():
    p = np.ones((30, 30), bool); p[0, 0] = False
    d = clearance(p, cell=1)
    assert abs(d[20, 20] - math.hypot(20, 20)) < 0.01 and abs(d[20, 10] - math.hypot(20, 10)) / math.hypot(20, 10) < 0.09


def test_engel_yoksa_sonsuz():
    assert np.isinf(clearance(np.ones((5, 5), bool), cell=10)).all()
