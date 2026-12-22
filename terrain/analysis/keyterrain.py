"""
Kilit arazi (key terrain) adayları: hâkim tepeleri bul.

Askerî arazi analizinde (OAKOC) "kilit arazi", tutan tarafa belirgin üstünlük sağlayan yerdir. En sık örneği
çevresini gören tepedir: oradan bakan, bölgenin büyük kısmını ve oradan geçen yolları gözetler.

Bu modül yalnız ADAYLARI bulur: çevresinden belirgin yüksek olan tepeleri. Hangisinin gerçekten kilit olduğuna
görüş hesabı karar verir (tarayıcıda: engine.js → viewshed; her adaydan ne kadar alan ve rotanın ne kadarı görünüyor).
Tarayıcıdaki karşılığı: service/static/engine.js → hillTops (birebir aynı kural).

Kural:
  1. Bir hücre, kenarı 2·yarıçap+1 hücre olan karenin içindeki EN YÜKSEK hücreyse tepe adayıdır.
  2. Aynı karedeki en alçak hücreden en az min_rise metre yüksek olmalı (düzlükteki küçük kabarıklar elensin).
  3. Adaylar yüksekten alçağa sıralanır; daha yüksek bir tepeye 2·yarıçaptan yakın olan aday atılır
     (düz bir tepe üstünde aynı yükseklikteki komşu hücreler tek tepe sayılsın).
Not: Yükseklik modeli bir yüzey modeli (DSM, bina ve ağaç tepesi dahil). Yarıçap yeterince büyük seçilince
tek bir bina tepe sayılmaz; çünkü çevresindeki tepe ondan yüksektir ya da yükselişi min_rise'a ulaşmaz.
"""
from __future__ import annotations

import numpy as np


def _window(a: np.ndarray, r: int, fn) -> np.ndarray:
    """Kare pencerede (kenar 2r+1) en büyük/en küçük değer. Önce satırlar, sonra sütunlar (ayrılabilir filtre)."""
    out = a.copy()
    for axis in (0, 1):
        src, acc = out, out.copy()
        n = src.shape[axis]
        for d in range(1, r + 1):
            sl_a = [slice(None)] * 2; sl_b = [slice(None)] * 2
            sl_a[axis], sl_b[axis] = slice(d, n), slice(0, n - d)
            acc[tuple(sl_a)] = fn(acc[tuple(sl_a)], src[tuple(sl_b)])     # yukarı/sola komşu
            acc[tuple(sl_b)] = fn(acc[tuple(sl_b)], src[tuple(sl_a)])     # aşağı/sağa komşu
        out = acc
    return out


def hill_tops(dem: np.ndarray, cell: float, radius_m: float = 300.0, min_rise_m: float = 20.0,
              max_n: int = 40) -> list[tuple[int, int, float, float]]:
    """
    Tepe adayları: [(satır, sütun, yükseklik, çevresinden yükseliş), ...], yüksekten alçağa, en çok max_n tane.
    radius_m: "çevre" yarıçapı (metre). min_rise_m: çevresindeki en alçak noktadan en az bu kadar yüksek olmalı.
    """
    r = max(1, int(round(radius_m / cell)))
    z = np.where(np.isfinite(dem), dem, -np.inf).astype(np.float64)
    hi = _window(z, r, np.maximum)
    lo = _window(np.where(np.isfinite(dem), dem, np.inf).astype(np.float64), r, np.minimum)
    cand = np.argwhere((z == hi) & np.isfinite(z) & (z - lo >= min_rise_m))
    order = np.argsort(-z[cand[:, 0], cand[:, 1]], kind="stable")
    out: list[tuple[int, int, float, float]] = []
    for i in order:
        rr, cc = int(cand[i, 0]), int(cand[i, 1])
        if any((rr - a) ** 2 + (cc - b) ** 2 <= 4 * r * r for a, b, _, _ in out):   # 2·yarıçap içinde daha yüksek tepe var
            continue
        out.append((rr, cc, float(z[rr, cc]), float(z[rr, cc] - lo[rr, cc])))
        if len(out) >= max_n:
            break
    return out
