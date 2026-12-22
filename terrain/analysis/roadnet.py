"""
Yol ağı grafı: aracı ızgarada değil, YOLLARIN KENDİSİ üzerinde yürütmek.     (paket: terrain.analysis, modül: roadnet)

NEDEN? (ızgaranın göremediği üç şey)
  Şehir modunda araç rotası 10 m'lik ızgarada aranıyordu: "hücre yolsa geçilir, 8 komşudan yol olana gidilir".
  Bu kural yolun ŞEKLİNİ bilir ama BAĞLANTISINI bilmez:
    1. Refüj: bölünmüş bulvarın gidiş ve dönüş şeridi OSM'de iki ayrı yoldur. Arada 10-15 m'lik refüj varsa iki şerit
       ızgarada komşu hücrelere düşer ve A* refüjün üstünden karşıya "atlar".
    2. Ters şerit: tek yönlülüğü (oneway) bilmeyen ızgarada araç dönüş şeridinden ters yönde gidebilir.
    3. Köprü: üst üste geçen iki yol aynı hücreye düşer; araç köprüden alttaki yola "iner".
  Bağlıca'da ızgarada birbirine değen ama gerçekte bağlı olmayan 841 yol çifti saydık: 89'u refüj, 44'ü köprü/alt
  geçit (docs/06, bölüm 6.12).

GRAF NEDİR?
  Graf = düğümler + kenarlar. Burada:
    düğüm: yol üzerindeki bir nokta (satır, sütun koordinatı ve yüksekliğiyle)
    kenar: iki düğüm arasındaki düz yol parçası; uzunluğu ve hızı var. YÖNLÜ: u → v kenarı v → u'ya gitmeye izin vermez.
  İki yol ancak ORTAK BİR DÜĞÜMLERİ varsa birbirine bağlıdır. OSM'de kavşakta birleşen iki yol aynı noktayı paylaşır;
  köprü alttaki yolla, bulvarın iki şeridi birbiriyle (kavşak ve dönüş cepleri dışında) nokta paylaşmaz. Böylece:
    refüjden geçmek  → imkânsız (iki şerit arasında kenar yok)
    ters şerit       → imkânsız (tek yönlü yolda geri kenar eklenmez)
    köprüden inmek   → imkânsız (ortak düğüm yok)
  Hiçbirini ayrıca "yasaklamıyoruz"; doğru veri yapısı onları kendiliğinden ortadan kaldırıyor.

KENARLARI KISA TUTMAK (sıklaştırma)
  OSM'de bir yol parçası 200 m boyunca tek bir düz çizgi olabilir. Biz her parçayı en fazla 1 hücre boyunda (şehirde
  10 m) küçük parçalara bölüyoruz. Neden? (a) Görünürlük hücre hücre hesaplanıyor; 200 m'lik bir kenarın tamamına tek
  bir "görünür/görünmez" demek kaba olur. (b) Kesinti dairesi (bottleneck.py, yarıçap 1,5 hücre) yolu kesebilsin diye
  dairenin içine mutlaka bir düğüm düşmeli. Ara noktalar yalnız o yola aittir: başka yolla paylaşılmaz.

HIZ
  Kenarın hızı, mobility.py'deki yol kuralıyla aynı: yol sınıfının hızı × eğim çarpanı
      hız = yol_hızı × kırp(1 − eğim / yol_en_büyük_eğimi, 0,25, 1)
  Eğim yolun KENDİ boyunca, 150 m'lik pencereyle ölçülür (roadgrade.py; DSM gürültüsünü bastırmak için).
  Görev profilinin temposu (mission.py) arama sırasında tavan olarak uygulanır: süre = uzunluk / min(hız, tempo).

YUVARLAMA (Python ile tarayıcı aynı sayıları kullansın)
  Graf tarayıcıya roadnet.json olarak gider. Koordinatlar 0,01 hücreye, uzunluklar 0,01 m'ye, hızlar 0,01 km/sa'e,
  yükseklikler 0,1 m'ye yuvarlanıyor. Python'daki graf da yuvarlanmış sayılarla kuruluyor; böylece iki A* AYNI
  sayılarla çalışıyor ve sonuçları birebir karşılaştırılabiliyor.
"""
from __future__ import annotations

import heapq
import json
import math
from dataclasses import dataclass

import numpy as np

from .roadgrade import line_grade_deg, sample_bilinear

KMH = 1 / 3.6
H_SAFETY = 0.999   # sezgiseli %0,1 küçültürüz: yuvarlanmış uzunluk, yuvarlanmış koordinatların kuş uçuşu
#                    mesafesinden milimetre kadar kısa çıkabilir; tahmin gerçeği ASLA aşmamalı (A*'ın garantisi).


@dataclass
class RoadNet:
    cell: float
    rc: np.ndarray        # (N, 2) düğümlerin (satır, sütun) koordinatı; (0, 0) = sol üst hücrenin ortası
    z: np.ndarray         # (N,) düğüm yüksekliği (m)
    src: np.ndarray       # (E,) kenarın başladığı düğüm
    dst: np.ndarray       # (E,) kenarın bittiği düğüm
    length: np.ndarray    # (E,) metre
    speed: np.ndarray     # (E,) km/sa (eğim dahil, tempo hariç)
    oneway: np.ndarray | None = None   # (E,) True = kenar TEK YÖNLÜ bir yoldan geldi (tersi grafta yok)

    def __post_init__(self):
        # KOMŞULUK LİSTESİ (CSR biçimi): "u düğümünden çıkan kenarlar hangileri?" sorusunu hızlı cevaplamak için.
        # Kenarları başlangıç düğümüne göre sıralarız; start[u] … start[u+1] arası u'nun kenarlarıdır.
        # Ör. src = [0, 0, 1, 2] → start = [0, 2, 3, 4]: düğüm 0'ın kenarları 0-1, düğüm 1'inki 2, düğüm 2'ninki 3.
        if self.oneway is None:
            self.oneway = np.zeros(len(self.src), dtype=bool)
        order = np.argsort(self.src, kind="stable")
        for name in ("src", "dst", "length", "speed", "oneway"):
            setattr(self, name, getattr(self, name)[order])
        self.start = np.searchsorted(self.src, np.arange(len(self.rc) + 1))

    @property
    def n(self) -> int:
        return len(self.rc)

    def to_json(self) -> dict:
        """Tarayıcıya giden biçim: düz sayı dizileri (rc: [satır0, sütun0, satır1, ...], e: [u, v, uzunluk, hız, ...])."""
        e = []
        for u, v, L, sp in zip(self.src.tolist(), self.dst.tolist(), self.length.tolist(), self.speed.tolist()):
            e += [u, v, L, sp]                                  # düğüm numaraları tam sayı kalsın (12, 12.0 değil)
        off = np.flatnonzero(~main_component(self)).tolist()     # ana parça dışı düğümler (tıklama buraya yapışmaz)
        off2 = np.flatnonzero(~main_component(two_way(self))).tolist()   # tek yön kuralı kapalıyken ana parça dışı
        ow = np.flatnonzero(self.oneway).tolist()                 # tek yönlü yoldan gelen kenarların sıra numarası
        return {"cell": self.cell, "rc": self.rc.ravel().tolist(), "z": self.z.tolist(), "e": e, "ow": ow,
                "off": off, "off2": off2}

    @staticmethod
    def from_json(d: dict) -> "RoadNet":
        e = np.asarray(d["e"], dtype=float).reshape(-1, 4)
        ow = np.zeros(len(e), dtype=bool)
        ow[np.asarray(d.get("ow", []), dtype=np.int64)] = True
        return RoadNet(cell=float(d["cell"]), rc=np.asarray(d["rc"], dtype=float).reshape(-1, 2),
                       z=np.asarray(d["z"], dtype=float), src=e[:, 0].astype(np.int64), dst=e[:, 1].astype(np.int64),
                       length=e[:, 2].copy(), speed=e[:, 3].copy(), oneway=ow)


def build_roadnet(ways: list[dict], dem: np.ndarray, x_left: float, y_top: float, cell: float,
                  profile: dict) -> RoadNet:
    """
    OSM yollarından araç grafını kur.
    ways: osm.road_ways_utm çıktısı ({xy, keys, code, oneway}); profile: mobility.json → profiles.arac.
    Hızı 0 olan sınıflar (patika) alınmaz. Izgaranın dışına çıkan parçalar atılır.
    """
    h, w = dem.shape
    road_v = profile["road_speed_kmh"]
    max_slope = profile["road_max_slope_deg"]
    nogo = profile.get("road_nogo_slope_deg")       # bu eğimin üstündeki yol parçası araç için geçilmez (FM 5-33)
    key_id: dict = {}                       # OSM noktası (enlem, boylam) → düğüm numarası (ORTAK noktalar burada birleşir)
    rc: list = []
    zs: list = []
    edges: list = []                        # (u, v, uzunluk, hız, tek_yönlü_mü)

    def to_rc(x, y):                        # UTM → (satır, sütun), 0,01 hücreye yuvarlanmış
        return round((y_top - y) / cell - 0.5, 2), round((x - x_left) / cell - 0.5, 2)

    def new_node(r, c, z):
        rc.append((r, c)); zs.append(round(float(z), 1))
        return len(rc) - 1

    for wy in ways:
        v_kmh = float(road_v.get(str(wy["code"]), 0))
        if v_kmh <= 0:
            continue
        xy = np.asarray(wy["xy"], dtype=float)
        # 1) Sıklaştır: her köşe arası ceil(uzunluk / hücre) parçaya bölünür. Köşe noktalarını işaretle (paylaşılabilirler).
        pts, is_vertex, vkey = [], [], []
        for i in range(len(xy) - 1):
            (x1, y1), (x2, y2) = xy[i], xy[i + 1]
            k = max(1, math.ceil(math.hypot(x2 - x1, y2 - y1) / cell))
            for j in range(k):
                t = j / k
                pts.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1)))
                is_vertex.append(j == 0); vkey.append(wy["keys"][i] if j == 0 else None)
        pts.append(tuple(xy[-1])); is_vertex.append(True); vkey.append(wy["keys"][-1])
        P = np.asarray(pts)
        # 2) Yükseklik ve yol boyunca eğim (roadgrade.py ile aynı yöntem: 150 m pencere)
        z = sample_bilinear(dem, x_left, y_top, cell, P[:, 0], P[:, 1])
        s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
        grade = line_grade_deg(s, z)
        # 3) Düğümler: köşe noktası ise ortak sözlükten (başka yolla paylaşılabilir), ara nokta ise yeni düğüm
        ids = []
        for i, (x, y) in enumerate(P):
            r, c = to_rc(x, y)
            inside = -0.5 <= r <= h - 0.5 and -0.5 <= c <= w - 0.5
            if not inside:
                ids.append(-1)                                   # ızgara dışı: bu noktaya giden kenarlar atılır
            elif is_vertex[i]:
                if vkey[i] not in key_id:
                    key_id[vkey[i]] = new_node(r, c, z[i])
                ids.append(key_id[vkey[i]])
            else:
                ids.append(new_node(r, c, z[i]))
        # 4) Kenarlar: uzunluk YUVARLANMIŞ koordinatlardan (tarayıcıyla aynı), hız eğimle düşürülmüş
        for i in range(len(P) - 1):
            a, b = ids[i], ids[i + 1]
            if a < 0 or b < 0 or a == b:
                continue
            (ra, ca), (rb, cb) = rc[a], rc[b]
            L = round(math.hypot(rb - ra, cb - ca) * cell, 2)
            if L <= 0:
                continue
            g = 0.5 * (grade[i] + grade[i + 1])                # parçanın eğimi: iki ucun ortalaması
            if nogo is not None and g > nogo:
                continue                                       # araç bu dikliğe çıkamaz: grafa kenar KONMAZ
            v = round(v_kmh * min(1.0, max(0.25, 1.0 - g / max_slope)), 2)
            ow = wy["oneway"] != 0
            if wy["oneway"] >= 0:
                edges.append((a, b, L, v, ow))                 # çizim yönünde
            if wy["oneway"] <= 0:
                edges.append((b, a, L, v, ow))                 # tersine (iki yönlü ya da oneway=-1)
    E = np.asarray(edges, dtype=float).reshape(-1, 5)
    return RoadNet(cell=cell, rc=np.asarray(rc, dtype=float).reshape(-1, 2), z=np.asarray(zs, dtype=float),
                   src=E[:, 0].astype(np.int64), dst=E[:, 1].astype(np.int64), length=E[:, 2].copy(),
                   speed=E[:, 3].copy(), oneway=E[:, 4] > 0)


def two_way(net: RoadNet) -> RoadNet:
    """
    TEK YÖN KURALI KAPALI: tek yönlü yollardan gelen her u → v kenarına bir de v → u kenarı ekle.

    Neden ayrı bir graf? Görev profili (config/missions.json → tek_yon_kurali) "trafik düzenine uy" ya da "uyma"
    diyebilir. Zırhlı bir kol boş bir caddede ters şeride girebilir; bu bir KURAL meselesi, fizik değil.
    REFÜJ ise fizik: bulvarın gidiş ve dönüş şeridi OSM'de iki AYRI yol olduğu için aralarında zaten kenar yok.
    Bu fonksiyon yalnızca var olan kenarların tersini ekler; iki şerit arasında yeni bir bağlantı KURMAZ.
    Sonuç: araç gidiş şeridinde ters yönde gidebilir ama refüjün üstünden karşı şeride yine geçemez.
    Dönüş: yeni graf (eski graf değişmez); yeni grafta hiçbir kenar "tek yönlü" sayılmaz.
    """
    ow = net.oneway
    return RoadNet(cell=net.cell, rc=net.rc, z=net.z,
                   src=np.concatenate([net.src, net.dst[ow]]), dst=np.concatenate([net.dst, net.src[ow]]),
                   length=np.concatenate([net.length, net.length[ow]]), speed=np.concatenate([net.speed, net.speed[ow]]))


def nearest_node(net: RoadNet, rc: tuple[float, float], usable: np.ndarray | None = None) -> int:
    """
    Tıklanan noktaya (satır, sütun) en yakın düğüm. usable verilirse yalnız onlar arasından (ör. kesilmemiş olanlar).
    Kuş uçuşu mesafenin karesiyle karşılaştırıyoruz; eşitlikte küçük numaralı düğüm (argmin ilkini verir).
    """
    d2 = (net.rc[:, 0] - rc[0]) ** 2 + (net.rc[:, 1] - rc[1]) ** 2
    if usable is not None:
        d2 = np.where(usable, d2, np.inf)
    return int(np.argmin(d2))


def near_mask(net: RoadNet, centers: list[tuple[float, float]], radius_cells: float) -> np.ndarray:
    """Kesinti: merkezlere uzaklığı ≤ yarıçap olan düğümler True. Bu düğümlere giren ve çıkan kenarlar kullanılmaz."""
    m = np.zeros(net.n, dtype=bool)
    for r0, c0 in centers:
        m |= (net.rc[:, 0] - r0) ** 2 + (net.rc[:, 1] - c0) ** 2 <= radius_cells ** 2
    return m


def main_component(net: RoadNet) -> np.ndarray:
    """
    ANA PARÇA: birbirinin HER düğümüne yönlü kenarlarla gidilip dönülebilen en büyük düğüm kümesi
    ("en büyük güçlü bağlı bileşen"). True = ana parçada.

    Neden lazım? Tek yönlü yollar yüzünden bazı düğümlere girilir ama oradan alanın içinde geri çıkılamaz. Tipik örnek:
    alanın sınırından DIŞARI çıkan tek yönlü yol; dışarısı haritada olmadığı için o yol bir çıkmaza dönüşür.
    Başlangıç böyle bir yere konursa rota "ulaşılamıyor" diye düşer. Tıklamaları ana parçaya yapıştırarak bunu önlüyoruz.
    Ölçtük: Bağlıca'da düğümlerin %92,4'ü, Hasanoğlan'da %98,6'sı ana parçada (docs/06, bölüm 6.12).

    Algoritma: KOSARAJU (iki derinlik öncelikli arama, DFS).
      1. Grafta DFS yap; her düğümü İŞİ BİTTİĞİNDE (bütün çocukları gezildikten sonra) bir listeye ekle.
      2. Kenarları TERS çevir. Listeyi sondan başa dolaş; henüz bir parçaya atanmamış her düğümden ters grafta DFS yap:
         ulaştığın her düğüm aynı parçadadır.
    Neden işe yarar? 1. adımda en son biten düğüm, "kaynak" konumundaki bir parçadadır. Ters grafta ondan çıkılarak
    yalnız kendi parçasına ulaşılır: diğer parçalara giden ters kenarlar, onlar zaten atanmış olduğu için atlanır.
    Özyineleme yerine elle yığın (stack) kullanıyoruz: 15.000 düğümlü bir zincir Python'un özyineleme sınırını aşar.
    """
    n = net.n
    if n == 0:
        return np.zeros(0, dtype=bool)
    start, dst = net.start.tolist(), net.dst.tolist()
    seen = [False] * n
    order: list[int] = []
    for root in range(n):                                    # 1. adım: bitiş sırası
        if seen[root]:
            continue
        seen[root] = True
        stack = [(root, start[root])]
        while stack:
            u, i = stack[-1]
            if i < start[u + 1]:
                stack[-1] = (u, i + 1)
                v = dst[i]
                if not seen[v]:
                    seen[v] = True
                    stack.append((v, start[v]))
            else:
                order.append(u)
                stack.pop()
    rev: list[list[int]] = [[] for _ in range(n)]           # 2. adım: ters graf
    for u, v in zip(net.src.tolist(), dst):
        rev[v].append(u)
    comp = [-1] * n
    c = 0
    for root in reversed(order):
        if comp[root] >= 0:
            continue
        comp[root] = c
        stack = [root]
        while stack:
            u = stack.pop()
            for v in rev[u]:
                if comp[v] < 0:
                    comp[v] = c
                    stack.append(v)
        c += 1
    comp = np.asarray(comp)
    return comp == np.bincount(comp).argmax()


@dataclass
class GraphRoute:
    nodes: np.ndarray       # düğüm numaraları, başlangıçtan hedefe
    step_seconds: np.ndarray
    length_m: float
    climb_m: float
    expanded: int
    cost: float = 0.0       # A*'ın küçülttüğü değer: cezasızsa süreyle aynı, pusu cezası varsa "cezalı saniye"
    vis_seconds: float = 0.0   # cezalı (işaretli) hücrelere varan adımlarda geçen GERÇEK süre (sn)

    @property
    def total_seconds(self) -> float:
        return float(self.step_seconds.sum())

    def points(self, net: RoadNet) -> np.ndarray:
        """Rotanın (satır, sütun) noktaları: çizim, kesinti yerleri, görünürlük için."""
        return net.rc[self.nodes]

    def cells(self, net: RoadNet, shape: tuple[int, int]) -> np.ndarray:
        """Her düğümün düştüğü hücre (satır, sütun tam sayı). Görünürlük bu hücrelerden okunur."""
        r = np.clip(np.rint(net.rc[self.nodes, 0]), 0, shape[0] - 1).astype(int)
        c = np.clip(np.rint(net.rc[self.nodes, 1]), 0, shape[1] - 1).astype(int)
        return np.column_stack([r, c])


def graph_astar(net: RoadNet, start: int, goal: int, tempo: float | None = None,
                removed: np.ndarray | None = None, vis: np.ndarray | None = None,
                penalty: float = 0.0) -> GraphRoute:
    """
    Graf üzerinde A*. route.py'deki ızgara A*'ıyla aynı fikir; tek fark komşuların nereden geldiği:
    ızgarada "8 komşu hücre", burada "bu düğümden çıkan yönlü kenarlar".
      süre(kenar) = uzunluk / min(hız, tempo)
      h(düğüm)    = kuş uçuşu mesafe / en yüksek hız   (iyimser: gerçek süreyi asla aşmaz → en iyi yol garantisi)
    removed: kesilmiş düğümler (True olanlara girilmez). Hedefe ulaşılamazsa ValueError.

    CEZA (vis, penalty): vis ızgara boyunda 0/1 bir harita (ör. "yakın pusuya elverişli yol hücreleri").
    Vardığı düğüm işaretli bir hücreye düşen kenar, aramada (1 + penalty) kat daha UZUN sayılır:
      maliyet(kenar) = süre(kenar) × (1 + penalty × vis[hedef düğümün hücresi])
    Yayanın "gözlemciden saklı" rotasıyla aynı kural (route.py, gizlilik cezası). penalty = 3 demek: "işaretli yolda
    geçen 1 dakikayı, işaretsiz yolda geçen 4 dakika kadar kötü say". Bu sayı bir ölçüm değil, kullanıcının tercihidir.
    Ceza ≥ 0 olduğu için maliyet süreden asla küçük olmaz → aynı h hâlâ iyimser, A* yine en ucuz yolu bulur.
    Dönüşte step_seconds GERÇEK süreler (cezasız); cost cezalı toplam; vis_seconds işaretli yolda geçen gerçek süre.
    """
    sp = net.speed if tempo is None else np.minimum(net.speed, tempo)
    t_edge = net.length / (sp * KMH)                                    # her kenarın süresi (sn)
    seen = np.zeros(len(t_edge), dtype=bool)                            # kenarın vardığı hücre işaretli mi?
    if vis is not None:
        h, w = vis.shape
        r = np.clip(np.rint(net.rc[net.dst, 0]), 0, h - 1).astype(int)   # hücre kuralı: GraphRoute.cells ile aynı
        c = np.clip(np.rint(net.rc[net.dst, 1]), 0, w - 1).astype(int)
        seen = vis[r, c] != 0
    c_edge = t_edge * (1 + penalty * seen) if penalty > 0 else t_edge  # aramanın kullandığı (cezalı) kenar maliyeti
    vmax = float(sp.max()) * KMH if len(sp) else 1.0
    kh = net.cell / vmax * H_SAFETY                                     # hücre cinsinden mesafe × kh = saniye
    gr, gc = net.rc[goal]
    hfun = lambda u: kh * math.hypot(net.rc[u, 0] - gr, net.rc[u, 1] - gc)
    blocked = removed if removed is not None else np.zeros(net.n, dtype=bool)
    if blocked[start] or blocked[goal]:
        raise ValueError("Başlangıç ya da hedef kesintinin içinde")
    g = np.full(net.n, np.inf)
    parent_edge = np.full(net.n, -1, dtype=np.int64)
    closed = np.zeros(net.n, dtype=bool)
    g[start] = 0.0
    heap = [(hfun(start), 0.0, start)]
    expanded = 0
    while heap:
        _, gu, u = heapq.heappop(heap)
        if closed[u]:
            continue
        closed[u] = True
        expanded += 1
        if u == goal:
            break
        for e in range(net.start[u], net.start[u + 1]):
            v = int(net.dst[e])
            if closed[v] or blocked[v]:
                continue
            ng = gu + c_edge[e]
            if ng < g[v]:
                g[v] = ng
                parent_edge[v] = e
                heapq.heappush(heap, (ng + hfun(v), ng, v))
    if not closed[goal]:
        raise ValueError("Hedefe yol ağı üzerinden ulaşılamıyor")
    es = []
    v = goal
    while v != start:                                                  # hedeften geriye: hangi kenarla gelindi?
        e = int(parent_edge[v]); es.append(e); v = int(net.src[e])
    es.reverse()
    es = np.asarray(es, dtype=np.int64)
    nodes = np.concatenate([[start], net.dst[es]]) if len(es) else np.array([start])
    dz = net.z[net.dst[es]] - net.z[net.src[es]]
    return GraphRoute(nodes=nodes, step_seconds=t_edge[es], length_m=float(net.length[es].sum()),
                      climb_m=float(np.maximum(dz, 0).sum()), expanded=expanded, cost=float(g[goal]),
                      vis_seconds=float(t_edge[es][seen[es]].sum()))


def save_roadnet(net: RoadNet, path) -> None:
    from pathlib import Path
    Path(path).write_text(json.dumps(net.to_json(), separators=(",", ":")), encoding="utf-8")
