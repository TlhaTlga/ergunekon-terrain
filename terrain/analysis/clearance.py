"""
Koridor genişliği için "açıklık": her geçilebilir hücrenin en yakın GEÇİLMEZ hücreye uzaklığı (metre).

Yaklaşma yolu analizinde (OAKOC'deki "A") bir koridorun ne kadar geniş olduğu önemlidir: dar bir geçitten bir
birlik ancak tek kol hâlinde geçer, geniş bir vadide yayılabilir. Bir rotanın üstündeki her hücrenin açıklığının
iki katı, o noktadaki koridor genişliğinin kaba bir tahminidir (geçilmez yer iki yanda simetrikse doğru).

Yöntem: iki geçişli "chamfer" uzaklık dönüşümü. Önce sol üstten sağ alta, sonra tersine taranır; her hücre
komşusunun değerine adım uzunluğunu (yan komşu 1, çapraz komşu √2 hücre) ekleyerek kendi değerini küçültür.
Sonuç gerçek (Öklid) uzaklığa yakın bir tahmindir; en fazla ~%8 sapar.
Alanın kenarı geçilmez SAYILMAZ: kutunun dışında ne olduğunu bilmiyoruz.
Tarayıcıdaki karşılığı: service/static/engine.js → clearance (birebir aynı kural).
"""
from __future__ import annotations

import math

import numpy as np


def clearance(passable: np.ndarray, cell: float) -> np.ndarray:
    """passable: True = geçilebilir. Dönüş: metre; geçilmez hücrede 0, hiç geçilmez yer yoksa inf."""
    h, w = passable.shape
    d = np.where(passable, np.inf, 0.0)
    s2 = math.sqrt(2.0)
    for i in range(h):                                     # 1. geçiş: yukarıdan ve soldan gelen komşular
        for j in range(w):
            if d[i, j] == 0:
                continue
            v = d[i, j]
            if i > 0:
                v = min(v, d[i - 1, j] + 1)
                if j > 0: v = min(v, d[i - 1, j - 1] + s2)
                if j < w - 1: v = min(v, d[i - 1, j + 1] + s2)
            if j > 0: v = min(v, d[i, j - 1] + 1)
            d[i, j] = v
    for i in range(h - 1, -1, -1):                         # 2. geçiş: aşağıdan ve sağdan gelen komşular
        for j in range(w - 1, -1, -1):
            if d[i, j] == 0:
                continue
            v = d[i, j]
            if i < h - 1:
                v = min(v, d[i + 1, j] + 1)
                if j > 0: v = min(v, d[i + 1, j - 1] + s2)
                if j < w - 1: v = min(v, d[i + 1, j + 1] + s2)
            if j < w - 1: v = min(v, d[i, j + 1] + 1)
            d[i, j] = v
    return d * cell
