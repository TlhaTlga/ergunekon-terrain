"""
Rota planlama: iki nokta arasında en kısa SÜRELİ yolu bulmak (A* algoritması).

FİKİR: HARİTA = GRAF
  Her hücre bir düğüm. Her hücreden 8 komşusuna (4 kenar + 4 çapraz) bir kenar var.
  Her kenarın bir MALİYETİ var: o adımı atmak kaç saniye sürer?

      süre = mesafe / hız          mesafe: düz 30 m, çapraz 30·√2 ≈ 42,4 m

  "En kısa yol" artık "maliyetleri toplamı en küçük kenar dizisi" demek. Bu, bilgisayar biliminin
  klasik problemi; Dijkstra (1959) ve A* (1968) bunu çözer.

İKİ AŞAMA (bu dosyanın düzeni)
  1. edge_times(...)  : bütün kenarların süresini numpy ile TEK SEFERDE hesapla → (8, satır, sütun) dizisi.
                        Yavaş Python döngüsünün içinde fizik hesabı yapmıyoruz; döngü sadece toplama yapıyor.
  2. astar(...)       : bu tabloyu kullanarak en kısa yolu ara.

YÖN ÖNEMLİ (yaya)
  Geçilebilirlik haritasında yön bilmiyorduk, her eğimi "çıkış" saydık. Burada biliyoruz: A'dan B'ye
  giderken yükseklik farkı dz, mesafe d ise eğim s = dz/d. Tobler'i işaretli eğimle hesaplıyoruz:
  inişte hızlı, çıkışta yavaş. Bu yüzden A→B rotası ile B→A rotası farklı sürebilir (gerçekte de öyle).

GİZLİLİK
  Bir kenar gözlemcinin görebildiği bir hücreye giriyorsa süresini (1 + ceza) ile çarpıyoruz.
  ceza = 4 → "görünür 1 dakika, saklı 5 dakika kadar kötü". Algoritma değişmiyor, sadece maliyet
  değişiyor: çok amaçlı bir problemi (hızlı OL + görünme) tek bir sayıya indirmenin en basit yolu.
"""
from __future__ import annotations

import heapq
import math
import time
from dataclasses import dataclass

import numpy as np

# 8 komşu: (satır farkı, sütun farkı). Sıra önemli değil ama sabit olmalı; kenar tablosu bu sırayla dizilir.
NEIGHBORS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
KMH = 1 / 3.6       # km/sa → m/sn


def _neighbor_view(a: np.ndarray, dr: int, dc: int, fill) -> np.ndarray:
    """b[r, c] = a[r+dr, c+dc]. Komşunun değerini her hücrenin kendi yerine getirir; harita dışı = fill."""
    h, w = a.shape
    b = np.full_like(a, fill)
    rs, re = max(0, -dr), min(h, h - dr)
    cs, ce = max(0, -dc), min(w, w - dc)
    b[rs:re, cs:ce] = a[rs + dr:re + dr, cs + dc:ce + dc]
    return b


def tobler_signed_kmh(grade: np.ndarray) -> np.ndarray:
    """Tobler'in orijinal, yöne bağlı hali. grade = dz/d (iniş negatif). En hızlı: hafif iniş (-0,05) → 6 km/sa."""
    return 6.0 * np.exp(-3.5 * np.abs(grade + 0.05))


def edge_times(cell: float, speed_kmh: np.ndarray | None = None, *, dem: np.ndarray | None = None,
               surface: np.ndarray | None = None, visible: np.ndarray | None = None,
               visibility_penalty: float = 0.0) -> np.ndarray:
    """
    Her hücreden 8 komşusuna geçiş süresi (saniye). Sonuç (8, H, W), float64; np.inf = geçilemez.

    İki kullanım:
      speed_kmh verilirse            : yönsüz. süre = mesafe × ortalama(1/hız_A, 1/hız_B)
                                       (yolun yarısı A hücresinde, yarısı B hücresinde geçer)
      dem + surface verilirse (yaya) : yönlü. hız = ortalama zemin çarpanı × Tobler(dz/d)
    """
    shape = (speed_kmh if speed_kmh is not None else dem).shape
    out = np.empty((8,) + shape, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        if speed_kmh is not None:
            inv = np.where(speed_kmh > 0, 1.0 / (speed_kmh * KMH), np.inf)      # sn/m; hız 0 → sonsuz
        for k, (dr, dc) in enumerate(NEIGHBORS):
            dist = cell * math.hypot(dr, dc)
            if speed_kmh is not None:
                t = dist * 0.5 * (inv + _neighbor_view(inv, dr, dc, np.inf))
            else:
                f_b = _neighbor_view(surface, dr, dc, 0.0)
                grade = (_neighbor_view(dem, dr, dc, np.nan) - dem) / dist
                v = 0.5 * (surface + f_b) * tobler_signed_kmh(grade) * KMH
                ok = (surface > 0) & (f_b > 0) & np.isfinite(grade)
                t = np.where(ok, dist / np.where(ok, v, 1.0), np.inf)
            if visible is not None and visibility_penalty > 0:
                vis_b = _neighbor_view(visible.astype(np.float32), dr, dc, 0.0)
                t = t * (1.0 + visibility_penalty * vis_b)                     # görünür hücreye adım: cezalı
            out[k] = t
    return out


def max_speed_ms(speed_kmh: np.ndarray | None = None, surface: np.ndarray | None = None) -> float:
    """
    Haritadaki en yüksek olası hız (m/sn). A*'ın tahmini (sezgisel) bunu kullanır.
    Yönlü yaya modelinde tavan: en iyi zemin × Tobler'in tepe değeri (6 km/sa).
    """
    v = float(np.nanmax(speed_kmh)) if speed_kmh is not None else float(np.nanmax(surface)) * 6.0
    return v * KMH


def nearest_passable(rc: tuple[int, int], times: np.ndarray, radius: int = 30) -> tuple[int, int]:
    """
    Nokta su ya da uçurum gibi geçilmez bir hücreye düştüyse, en yakın geçilebilir hücreyi bul.
    "Geçilebilir" = en az bir komşusuna gidilebilen hücre.
    """
    ok = np.isfinite(times).any(axis=0)
    if ok[rc]:
        return rc
    r0, c0 = rc
    r1, r2 = max(0, r0 - radius), min(ok.shape[0], r0 + radius + 1)
    c1, c2 = max(0, c0 - radius), min(ok.shape[1], c0 + radius + 1)
    rr, cc = np.nonzero(ok[r1:r2, c1:c2])
    if rr.size == 0:
        raise ValueError(f"{rc} çevresinde {radius} hücre içinde geçilebilir yer yok")
    i = int(np.argmin((rr + r1 - r0) ** 2 + (cc + c1 - c0) ** 2))
    return int(rr[i] + r1), int(cc[i] + c1)


@dataclass
class Route:
    path: np.ndarray          # (N, 2) satır/sütun dizisi, başlangıçtan hedefe
    step_seconds: np.ndarray  # (N-1,) her adımın GERÇEK süresi (gizlilik cezası hariç)
    cost: float               # algoritmanın küçülttüğü toplam maliyet (ceza dahil)
    expanded: int             # incelenen düğüm sayısı: algoritmanın ne kadar "çalıştığı"
    seconds: float            # hesaplama süresi

    @property
    def total_seconds(self) -> float:
        return float(self.step_seconds.sum())

    def length_m(self, cell: float) -> float:
        d = np.diff(self.path, axis=0)
        return float(np.hypot(d[:, 0], d[:, 1]).sum() * cell)


def astar(times: np.ndarray, start: tuple[int, int], goal: tuple[int, int], cell: float,
          vmax_ms: float, real_times: np.ndarray | None = None, heuristic: bool = True) -> Route:
    """
    A* araması.

    Dijkstra gibi çalışır: başlangıçtan dışa doğru, "buraya en ucuz nasıl gelinir?" sorusunu cevaplayarak
    yayılır. Fark sıralamada: Dijkstra sıradaki düğümü sadece g'ye (buraya kadarki maliyet) göre seçer;
    A* ise f = g + h'ye göre seçer. h = "buradan hedefe EN İYİMSER tahminle ne kadar kalır?"
        h = kuş uçuşu mesafe / haritadaki en yüksek hız
    h asla gerçek maliyeti aşmadığı için ("kabul edilebilir" sezgisel) A* yine en iyi yolu bulur,
    ama hedefin ters yönüne doğru boşuna yayılmaz. heuristic=False → h = 0 → saf Dijkstra.

    real_times: gizlilik cezası varken raporda gerçek yürüyüş süresini göstermek için cezasız tablo.
    """
    t0 = time.perf_counter()
    _, h, w = times.shape
    n = h * w
    flat = [times[k].ravel() for k in range(8)]
    offsets = [dr * w + dc for dr, dc in NEIGHBORS]
    s, g_idx = start[0] * w + start[1], goal[0] * w + goal[1]
    gr, gc = goal
    k_h = (cell / vmax_ms) if heuristic else 0.0          # h = k_h × hücre cinsinden kuş uçuşu mesafe

    g = np.full(n, np.inf)               # g[düğüm]: başlangıçtan buraya bilinen en ucuz maliyet
    parent = np.full(n, -1, dtype=np.int64)
    closed = np.zeros(n, dtype=bool)     # kesinleşmiş düğümler
    g[s] = 0.0
    heap = [(k_h * math.hypot(start[0] - gr, start[1] - gc), 0.0, s)]   # (f, g, düğüm) — en küçük f önce çıkar
    expanded = 0

    while heap:
        _, gu, u = heapq.heappop(heap)
        if closed[u]:
            continue                      # aynı düğüm kuyruğa birden çok girmiş olabilir; eskisini atla
        closed[u] = True
        expanded += 1
        if u == g_idx:
            break
        for k in range(8):
            t = flat[k][u]
            if t == math.inf:
                continue                  # geçilemez kenar (harita kenarı dahil: orada da süre sonsuz)
            v = u + offsets[k]
            if closed[v]:
                continue
            ng = gu + t
            if ng < g[v]:                 # v'ye daha ucuz bir yol bulduk
                g[v] = ng
                parent[v] = u
                vr, vc = divmod(v, w)
                heapq.heappush(heap, (ng + k_h * math.hypot(vr - gr, vc - gc), ng, v))

    if not closed[g_idx]:
        raise ValueError("Hedefe ulaşılamıyor: aradaki bütün yollar geçilmez hücrelerle kesiliyor")

    # Yolu geriye doğru kur: hedeften başlayıp parent zincirini izle
    nodes = [g_idx]
    while nodes[-1] != s:
        nodes.append(int(parent[nodes[-1]]))
    nodes.reverse()
    path = np.array([divmod(i, w) for i in nodes], dtype=np.int64)

    # Her adımın gerçek süresi
    ref = real_times if real_times is not None else times
    d = np.diff(path, axis=0)
    k_of = {nb: k for k, nb in enumerate(NEIGHBORS)}
    ks = np.array([k_of[(int(a), int(b))] for a, b in d])
    steps = ref[ks, path[:-1, 0], path[:-1, 1]]
    return Route(path=path, step_seconds=steps, cost=float(g[g_idx]), expanded=expanded,
                 seconds=time.perf_counter() - t0)


def exposure(route: Route, visible: np.ndarray) -> dict:
    """Rota gözlemciye ne kadar açık? Görünür hücrelerde geçen süre ve hücre oranı."""
    vis_steps = visible[route.path[1:, 0], route.path[1:, 1]].astype(bool)
    return {
        "visible_cell_share": round(float(vis_steps.mean()), 4) if vis_steps.size else 0.0,
        "visible_minutes": round(float(route.step_seconds[vis_steps].sum() / 60), 1),
    }


def costs_from(times: np.ndarray, start: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """
    Tek kaynaktan BÜTÜN hücrelere en kısa süre (saf Dijkstra, hedef yok, sezgisel yok).
    Dönüş: (süre dizisi (H, W) sn; ulaşılamayan = inf,  parent dizisi (H*W,) yolu geri kurmak için).

    Bir noktadan her yere tek seferde: doğrulamada 10 noktanın bütün çiftlerini hesaplamak için,
    ileride de "4 saatte nerelere ulaşılabilir?" (arama kurtarma) haritası için kullanılır.
    """
    _, h, w = times.shape
    n = h * w
    flat = [times[k].ravel() for k in range(8)]
    offsets = [dr * w + dc for dr, dc in NEIGHBORS]
    g = np.full(n, np.inf)
    parent = np.full(n, -1, dtype=np.int64)
    closed = np.zeros(n, dtype=bool)
    s = start[0] * w + start[1]
    g[s] = 0.0
    heap = [(0.0, s)]
    while heap:
        gu, u = heapq.heappop(heap)
        if closed[u]:
            continue
        closed[u] = True
        for k in range(8):
            t = flat[k][u]
            if t == math.inf:
                continue
            v = u + offsets[k]
            if closed[v]:
                continue
            ng = gu + t
            if ng < g[v]:
                g[v] = ng
                parent[v] = u
                heapq.heappush(heap, (ng, v))
    return g.reshape(h, w), parent


def path_length_m(parent: np.ndarray, start: tuple[int, int], goal: tuple[int, int], w: int, cell: float) -> float:
    """costs_from'un parent dizisinden hedefe giden yolun uzunluğu (metre)."""
    s, v = start[0] * w + start[1], goal[0] * w + goal[1]
    total = 0.0
    while v != s and v >= 0:
        u = int(parent[v])
        if u < 0:
            return math.inf
        total += cell * math.hypot(v // w - u // w, v % w - u % w)
        v = u
    return total
