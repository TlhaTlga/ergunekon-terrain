"""
Darboğaz analizi: "Bu rotanın şurası kesilirse ne kadar geç kalırız?"

SORU
  Bir zırhlı kolun intikali için en hızlı araç rotasını bulduk (route.py → A*). Ama rota bir zincir gibidir:
  tek bir halkası (bir köprü, dar bir geçit, tek bir ana cadde) kopunca bütün plan değişir. Yol kesilmesinin
  sebebi moloz, barikat, yıkılmış bir köprü ya da pusu olabilir. Önemli olan soru şu:

      Rotanın HER noktası için: burası kesilseydi, hedefe en hızlı ulaşma süresi ne kadar uzardı?

  Sonuç bir sayı listesi: "rotanın 340. metresi kesilirse +4 dk 10 sn", "1.200. metresi kesilirse hedefe
  hiç ulaşılamaz". En pahalı yerler DARBOĞAZ'dır: planlamacı oraları korur, yedek plan hazırlar ya da
  rotayı baştan başka yerden geçirir.

NEDEN DÖNÜŞ CEZASI DEĞİL DE BU? (docs/06'da ölçümleriyle)
  Şehir alanlarımızda araç rotası tipik olarak 3 dakika, 3-4 dönüş. Dönüş başına birkaç saniye kayıp toplam
  süreyi az değiştirir. Bir yolun kesilmesi ise rotayı baştan değiştirir: kayıp dakikalarla ölçülür.

YÖNTEM: "KES VE YENİDEN ARA"
  1. Rotanın üzerinde belli aralıklarla (ör. her 50 m'de bir) bir KESİNTİ NOKTASI seç.
  2. O noktanın çevresindeki küçük bir daireyi (yarıçap ≈ 1,5 hücre) aracın hız haritasında 0 yap. Hızı 0 olan
     hücre geçilmez sayılır (route.py → edge_times süreyi sonsuz yapar).
  3. Aynı başlangıçtan aynı hedefe A*'ı yeniden çalıştır. Yeni süre − eski süre = o kesintinin MALİYETİ.
     A* yol bulamazsa maliyet sonsuz: "burası kesilirse hedefe ulaşılamaz" (gerçek bir darboğaz).

  Bu en basit ve en açıklanabilir yöntem: her sonucu tek başına doğrulayabilirsin (kesintiyi elle koy, rotaya bak).
  Bedeli hesap süresi: N kesinti noktası için N kez A*. Literatürde bunun daha hızlı yolları var ("replacement
  paths" problemi), ama hem karmaşıklar hem de tarayıcıdaki sürümü birebir aynı tutmayı zorlaştırırlar.
  Kesinti noktası sayısını sınırlayarak (en fazla MAX_CUTS) süreyi kontrol altında tutuyoruz.

NEDEN YARIÇAP 1,5 HÜCRE?
  Yollar ızgaraya 1 hücre genişliğinde çizgiler olarak işleniyor (osm.py) ve A* 8 komşuya gidebiliyor (çapraz dahil).
  Tek bir hücreyi kapatmak yetmez: çapraz giden bir yolda araç kapatılan hücrenin köşesinden "sıyrılıp" geçebilir.

      . . X . .        X = yol hücreleri (çapraz yol)
      . X . . .        Ortadaki X'i kapatsak bile, solundaki ve üstündeki hücreler yolsa
      X . . . .        araç köşeden atlayabilir.

  Merkeze uzaklığın karesi ≤ 1,5² = 2,25 olan hücreler: merkez, 4 kenar komşusu (uzaklık² = 1) ve 4 çapraz komşusu
  (uzaklık² = 2). Yani 3 × 3'lük bir blok. 1 hücre genişliğindeki bir çizgi bu bloğun içinden geçmeden karşıya geçemez.
  Şehir modunda (10 m hücre) bu 30 m × 30 m'lik bir blok: bir barikat, bir moloz yığını ya da kısa bir köprü kadar.

ŞEHİR MODU VE ARAZİ MODU FARKI
  Şehir modunda araç yalnız yolda gidebildiği için kesinti yolu gerçekten keser. Arazi modunda araç yoldan çıkıp
  tarladan dolaşabilir; o zaman kesintinin maliyeti "yoldan çıkıp araziden dolanmanın" maliyeti olur. İkisi de
  gerçekçi: arazide bir barikatın etrafından dolanılabilir.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .route import Route, astar, edge_times, max_speed_ms

CUT_RADIUS_CELLS = 1.5     # kesinti dairesinin yarıçapı (hücre); neden 1,5 → dosya başındaki açıklama
DEFAULT_SPACING_M = 50.0   # kesinti noktaları arası mesafe (rota boyunca)
MAX_CUTS = 60              # en fazla kaç kesinti denenir (uzun rotada aralık otomatik büyür)
SAME_EXTRA_S = 2.0         # art arda iki kesintinin maliyeti bundan az farklıysa "aynı yol parçası" sayılır


def cut_mask(shape: tuple[int, int], center: tuple[int, int], radius_cells: float = CUT_RADIUS_CELLS) -> np.ndarray:
    """
    Kesinti dairesi: merkeze uzaklığı ≤ yarıçap olan hücreler True.

    Pisagor: Δsatır² + Δsütun² ≤ yarıçap². Karekök almadan karşılaştırıyoruz (kareler aynı sırada büyür).
    Örnek, yarıçap 1,5 (yarıçap² = 2,25):
        Δ = (0,0) → 0     içeride      Δ = (1,0) → 1    içeride
        Δ = (1,1) → 2     içeride      Δ = (2,0) → 4    dışarıda
    Sonuç 3 × 3 = 9 hücre (ızgaranın kenarında daha az).
    """
    h, w = shape
    r0, c0 = center
    rr, cc = np.ogrid[0:h, 0:w]          # ogrid: satır numaraları sütun vektörü, sütun numaraları satır vektörü;
    #                                      toplanınca numpy bunları (h, w) boyutuna "yayar" (broadcasting)
    return (rr - r0) ** 2 + (cc - c0) ** 2 <= radius_cells ** 2


def apply_cuts(speed_kmh: np.ndarray, centers: list[tuple[int, int]],
               radius_cells: float = CUT_RADIUS_CELLS) -> np.ndarray:
    """Hız haritasının kopyasında kesinti dairelerini 0 yap (0 km/sa = geçilmez). Orijinal haritaya dokunmaz."""
    out = speed_kmh.copy()
    for c in centers:
        out[cut_mask(out.shape, c, radius_cells)] = 0.0
    return out


def cut_positions(path: np.ndarray, cell: float, spacing_m: float = DEFAULT_SPACING_M,
                  max_cuts: int = MAX_CUTS) -> tuple[list[int], list[float]]:
    """
    Rota üzerinde kesinti denenecek noktaları seç: (rotadaki sıra numaraları, rota boyunca metre).

    Rota bir hücre dizisi. Önce her hücreye kadar gidilen yolu topluyoruz ("kümülatif mesafe"):
        cum[0] = 0,  cum[i] = cum[i-1] + bir adımın uzunluğu  (düz adım = cell, çapraz adım = cell·√2)
    Sonra her `aralık` metrede bir (aralık, 2·aralık, 3·aralık, ...) o mesafeye ilk ulaşan hücreyi seçiyoruz.

    Uzun rotada nokta sayısı patlamasın diye: aralık = max(spacing_m, toplam uzunluk / max_cuts).
    Ör. 2 km'lik rotada 50 m'de bir → 39 nokta; 20 km'lik rotada 20.000 / 60 ≈ 333 m'de bir → 59 nokta.
    """
    d = np.diff(path, axis=0)
    # hypot yerine √(a² + b²): karekök IEEE standardında her dilde TAM doğru yuvarlanır, hypot yuvarlanmaz. Böylece
    # tarayıcıdaki (engine.js → cutPositionsRC) kümülatif mesafe son basamağına kadar aynı çıkar.
    cum = np.concatenate([[0.0], np.cumsum(np.sqrt(d[:, 0] * d[:, 0] + d[:, 1] * d[:, 1]) * cell)])
    total = float(cum[-1])
    step = max(spacing_m, total / max_cuts)
    idx, along = [], []
    k = 1
    while k * step < total:
        i = int(np.searchsorted(cum, k * step))   # cum sıralı (hep artıyor): ≥ hedef olan ilk konum, ikili arama ile
        if not idx or i != idx[-1]:
            idx.append(i)
            along.append(float(cum[i]))
        k += 1
    return idx, along


@dataclass
class Cut:
    index: int                 # rotadaki sıra numarası
    rc: tuple[int, int]        # kesinti merkezi (satır, sütun)
    along_m: float             # başlangıçtan rota boyunca kaç metre ilerde
    extra_s: float             # kesinti yüzünden süre ne kadar uzadı (sn); math.inf = hedefe ulaşılamaz


def bottlenecks(speed_kmh: np.ndarray, cell: float, route: Route, spacing_m: float = DEFAULT_SPACING_M,
                radius_cells: float = CUT_RADIUS_CELLS, max_cuts: int = MAX_CUTS) -> list[Cut]:
    """
    Rotanın her kesinti noktası için "burası kesilirse kaç saniye kaybederiz?" (rota sırasıyla).

    speed_kmh: aracın hız haritası (km/sa). Kullanıcının elle koyduğu kesintiler varsa ONLAR ZATEN İŞLENMİŞ olmalı
               (apply_cuts): "şu an bildiğimiz durumdan sonra bir kesinti daha olursa ne olur?" sorusu.
    route:     bu hız haritasında bulunmuş en hızlı rota (başlangıç = ilk hücre, hedef = son hücre).

    Başlangıç ya da hedef hücresini içine alan kesintiler atlanır: aracın durduğu yeri "kesmek" anlamsız
    (rota boyunca uzak olsa da kuş uçuşu yakın olabilir, ör. rota bir döngü çiziyorsa; o yüzden ayrıca bakıyoruz).
    """
    start, goal = tuple(route.path[0]), tuple(route.path[-1])
    base = route.total_seconds
    idx, along = cut_positions(route.path, cell, spacing_m, max_cuts)
    r2 = radius_cells ** 2
    out = []
    for i, a in zip(idx, along):
        rc = (int(route.path[i, 0]), int(route.path[i, 1]))
        if any((p[0] - rc[0]) ** 2 + (p[1] - rc[1]) ** 2 <= r2 for p in (start, goal)):
            continue
        cut = apply_cuts(speed_kmh, [rc], radius_cells)
        try:
            # vmax kesintili haritadan: kesinti en hızlı hücreyi kapattıysa tahmin yine iyimser ve tutarlı kalır
            new = astar(edge_times(cell, cut), start, goal, cell, max_speed_ms(cut))
            extra = new.total_seconds - base
        except ValueError:                      # astar: "Hedefe ulaşılamıyor"
            extra = math.inf
        out.append(Cut(index=i, rc=rc, along_m=a, extra_s=extra))
    return out


@dataclass
class Choke:
    from_m: float              # bu darboğaz parçası rota boyunca nereden...
    to_m: float                # ...nereye kadar
    extra_s: float             # kesilirse kayıp (parçadaki en kötü kesinti)
    rc: tuple[int, int]        # en kötü kesintinin yeri (haritada göstermek için)
    cuts: int                  # parçada kaç kesinti noktası var


def group_cuts(cuts: list[Cut], same_s: float = SAME_EXTRA_S) -> list[Choke]:
    """
    Art arda gelen ve maliyeti hemen hemen aynı olan kesintileri tek bir "yol parçası" olarak birleştir,
    en pahalıdan ucuza sırala.

    Neden aynı çıkıyorlar? İki kavşak arasındaki bir caddeyi düşün. Cadde nereden kesilirse kesilsin, araç önceki
    kavşaktan sapıp sonraki kavşakta rotaya geri döner: dolanma yolu AYNI, kayıp da aynı. Bu yüzden 50 m'de bir
    ölçülen 6 nokta aslında tek bir bilgi: "bu cadde kesilirse +2 dk". Listede 6 kez görmek yerine bir kez görürüz.
    İki sonsuz (ulaşılamaz) da aynı sayılır.
    """
    groups: list[list[Cut]] = []
    for c in cuts:
        if groups:
            p = groups[-1][-1]
            both_inf = math.isinf(p.extra_s) and math.isinf(c.extra_s)
            if both_inf or abs(p.extra_s - c.extra_s) <= same_s:
                groups[-1].append(c)
                continue
        groups.append([c])
    out = []
    for g in groups:
        worst = max(g, key=lambda c: c.extra_s)
        out.append(Choke(from_m=g[0].along_m, to_m=g[-1].along_m, extra_s=worst.extra_s, rc=worst.rc, cuts=len(g)))
    out.sort(key=lambda ch: -ch.extra_s)       # sonsuz en başa gelir (−∞ en küçük)
    return out


def graph_bottlenecks(net, route, tempo: float | None = None, removed: np.ndarray | None = None,
                      spacing_m: float = DEFAULT_SPACING_M, radius_cells: float = CUT_RADIUS_CELLS,
                      max_cuts: int = MAX_CUTS) -> list[Cut]:
    """
    bottlenecks() ile aynı "kes ve yeniden ara" yöntemi, YOL GRAFI üzerinde (roadnet.py; şehir modu araç rotası).
    Kesinti = merkeze yarıçap kadar yakın düğümlerin kapatılması. Düğümler en fazla 1 hücre aralıklı olduğu için
    yarıçapı 1,5 hücrelik bir daire, merkezinden geçen yolu mutlaka keser.
    removed: kullanıcının zaten koyduğu kesintiler ("bilinen durum").
    """
    from .roadnet import graph_astar, near_mask
    pts = route.points(net)
    start, goal = int(route.nodes[0]), int(route.nodes[-1])
    base_removed = removed if removed is not None else np.zeros(net.n, dtype=bool)
    base = route.total_seconds
    idx, along = cut_positions(pts, net.cell, spacing_m, max_cuts)
    r2 = radius_cells ** 2
    out = []
    for i, a in zip(idx, along):
        rc = (float(pts[i, 0]), float(pts[i, 1]))
        if any((p[0] - rc[0]) ** 2 + (p[1] - rc[1]) ** 2 <= r2 for p in (pts[0], pts[-1])):
            continue
        cut = base_removed | near_mask(net, [rc], radius_cells)
        try:
            extra = graph_astar(net, start, goal, tempo, cut).total_seconds - base
        except ValueError:
            extra = math.inf
        out.append(Cut(index=i, rc=rc, along_m=a, extra_s=extra))
    return out
