"""
Yol eğimi: yolun KENDİ çizgisi boyunca ölçülen eğim.             (paket: terrain.analysis, modül: roadgrade)

SORUN (doğrulama adımı buldu)
  Araç modeli yol hücresinin eğimini, o hücredeki arazinin EN DİK eğiminden (slope.tif) alıyordu.
  Ama dağ yolu yamacı dümdüz tırmanmaz; virajlarla, eş yükselti eğrilerine yakın, hafif eğimle çıkar.
  25°'lik bir yamaçtaki yol çoğu zaman 5-8° eğimlidir. Model "yol da 25°" sanıp aracı yavaşlatıyordu:
  gerçek GPS izlerinde toprak yolda araçlar 31 km/sa giderken model 12 km/sa diyordu.

ÇÖZÜM
  OpenStreetMap'teki yol çizgisini ~10 m aralıklı noktalara böl, her noktada yüksekliği DEM'den oku,
  yol boyunca ilerledikçe yükseklik ne kadar değişiyor ona bak:
      eğim = |z(s + 75 m) − z(s − 75 m)| / 150 m          (s: yol üzerindeki mesafe)
  Neden 150 m'lik pencere? DEM aslında bir yüzey modeli (DSM): ormanda ağaç tepelerini de içerir ve
  gürültülüdür. İki komşu nokta arasındaki farkı alırsak bu gürültü eğim gibi görünür. Uzun pencere
  gürültüyü ortalar, virajın genel eğimini korur.

  Sonra her noktanın eğimini, noktanın düştüğü hücreye yazarız. Aynı hücreden iki yol geçiyorsa
  önemli olan (ana yol) en son yazılır ve kalır: roads.tif ile aynı öncelik kuralı.

Bu modül SAF: dosya ve ağ yok, sadece numpy. Bu yüzden testi kolay (tests/test_roadgrade.py).
"""
from __future__ import annotations

import warnings

import numpy as np

STEP_M = 10.0       # çizgiyi bu aralıkla noktalara böl (hücre 30 m: her hücreye ~3 nokta düşer)
WINDOW_M = 150.0    # eğimi bu uzunlukta bir pencere üzerinden ölç (DEM gürültüsünü bastırır)


def densify(xy: np.ndarray, step: float = STEP_M) -> tuple[np.ndarray, np.ndarray]:
    """
    Kırık çizgiyi eşit aralıklı noktalara böl.
    xy: (N, 2) köşe noktaları (UTM metre). Dönüş: (noktalar (M, 2), her noktanın yol başından uzaklığı (M,)).
    """
    seg = np.hypot(*np.diff(xy, axis=0).T)                 # her parçanın uzunluğu
    s_vert = np.concatenate([[0.0], np.cumsum(seg)])       # her köşenin yol başından uzaklığı
    total = s_vert[-1]
    if total <= 0:
        return xy[:1].astype(float), np.zeros(1)
    s = np.arange(0.0, total, step)                       # eşit aralıklı mesafeler
    s = np.append(s, total)                               # son noktayı da al
    x = np.interp(s, s_vert, xy[:, 0])                    # mesafeye göre doğrusal ara değer
    y = np.interp(s, s_vert, xy[:, 1])
    return np.column_stack([x, y]), s


def sample_bilinear(dem: np.ndarray, x0: float, y0: float, cell: float, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """
    DEM'den (x, y) noktalarındaki yüksekliği çift doğrusal (bilinear) ara değerle oku.
    (x0, y0): ızgaranın SOL ÜST köşesi; satırlar güneye doğru artar (y azalır).
    Hücre değeri hücre MERKEZİNDE kabul edilir; ızgara dışı noktalar kenara kırpılır.
    """
    h, w = dem.shape
    c = (x - x0) / cell - 0.5                             # sütun (ondalıklı), merkez = .0
    r = (y0 - y) / cell - 0.5                             # satır (ondalıklı)
    c = np.clip(c, 0, w - 1.000001)
    r = np.clip(r, 0, h - 1.000001)
    c0, r0 = np.floor(c).astype(int), np.floor(r).astype(int)
    fc, fr = c - c0, r - r0                                # kesirli kısımlar: komşulara olan ağırlık
    z00, z01 = dem[r0, c0], dem[r0, c0 + 1]
    z10, z11 = dem[r0 + 1, c0], dem[r0 + 1, c0 + 1]
    return (z00 * (1 - fc) * (1 - fr) + z01 * fc * (1 - fr)
            + z10 * (1 - fc) * fr + z11 * fc * fr)


def line_grade_deg(s: np.ndarray, z: np.ndarray, window: float = WINDOW_M) -> np.ndarray:
    """
    Yol boyunca her noktadaki eğim (derece): ±window/2 içindeki iki ucun yükseklik farkı / aradaki mesafe.
    Yolun başında ve sonunda pencere yola sığmaz: o zaman pencere yolun içinde kalacak şekilde kısalır.
    Yol penceden kısaysa bütün yolun ortalama eğimi kullanılır.
    """
    half = window / 2
    lo = np.searchsorted(s, s - half, side="left")         # pencerenin geri ucundaki nokta
    hi = np.searchsorted(s, s + half, side="right") - 1    # pencerenin ileri ucundaki nokta
    lo = np.clip(lo, 0, len(s) - 1)
    hi = np.clip(hi, 0, len(s) - 1)
    ds = s[hi] - s[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        g = np.abs(z[hi] - z[lo]) / ds
    if not np.all(ds > 0):                                # tek noktalık çok kısa yol
        g = np.where(ds > 0, g, 0.0)
    return np.degrees(np.arctan(g))


def road_grade_raster(lines: list[tuple[np.ndarray, int]], dem: np.ndarray, x0: float, y0: float,
                      cell: float) -> np.ndarray:
    """
    Bütün yolların eğimini ızgaraya yaz. lines: [(köşeler (N, 2) UTM metre, yol sınıfı 1..5)].
    Dönüş: (H, W) derece; yol geçmeyen hücreler NaN (orada araç modeli arazinin eğimini kullanır).
    Öncelik: sınıf 5 (patika) önce, 1 (ana yol) en son yazılır: aynı hücrede önemli yol kazanır.
    """
    h, w = dem.shape
    out = np.full((h, w), np.nan, dtype=np.float32)
    for xy, code in sorted(lines, key=lambda t: -t[1]):
        if len(xy) < 2:
            continue
        pts, s = densify(np.asarray(xy, dtype=float))
        z = sample_bilinear(dem, x0, y0, cell, pts[:, 0], pts[:, 1])
        g = line_grade_deg(s, z)
        col = np.floor((pts[:, 0] - x0) / cell).astype(int)
        row = np.floor((y0 - pts[:, 1]) / cell).astype(int)
        ok = (row >= 0) & (row < h) & (col >= 0) & (col < w)   # ızgara dışına taşan kısımlar atlanır
        out[row[ok], col[ok]] = g[ok]
    return out


def fill_road_gaps(grade: np.ndarray, roads: np.ndarray, passes: int = 2) -> np.ndarray:
    """
    roads.tif çizginin DOKUNDUĞU her hücreyi işaretler (all_touched); 10 m'lik noktalarımız ise
    hücrenin köşesinden geçen çizgide o hücreye hiç düşmeyebilir. Böyle yol hücrelerinde eğim boş (NaN)
    kalır. Onları 8 komşudaki yol eğimlerinin ortalamasıyla doldururuz (en fazla `passes` tur).
    Hâlâ boş kalan yol hücresinde araç modeli arazinin eğimine geri döner (eski davranış).
    """
    g = grade.copy()
    h, w = g.shape
    for _ in range(passes):
        need = (roads > 0) & np.isnan(g)
        if not need.any():
            break
        pad = np.pad(g, 1, constant_values=np.nan)
        nb = np.stack([pad[1 + dr:1 + dr + h, 1 + dc:1 + dc + w]                 # 8 komşunun değerleri
                       for dr in (-1, 0, 1) for dc in (-1, 0, 1) if (dr, dc) != (0, 0)])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)                       # komşuların hepsi NaN: uyarı verme
            mean = np.nanmean(nb, axis=0)
        g = np.where(need & np.isfinite(mean), mean, g)
    return g
