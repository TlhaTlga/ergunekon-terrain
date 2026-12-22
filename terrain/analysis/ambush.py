"""
Pusuya elverişlilik: rotanın hangi parçaları pusu kurmaya uygun bir arazide?      (paket: terrain.analysis, modül: ambush)

ÖNCE BİR DÜRÜSTLÜK NOTU
  Açık veriyle "burada pusu VAR" ya da "pusu olasılığı %37" diyemeyiz: düşmanın nerede olduğunu bilmiyoruz ve böyle
  bir olasılığı doğrulayacak gerçek veri yok. Söyleyebileceğimiz şey şu: "arazi burada pusuya ELVERİŞLİ, çünkü şu
  sebepler var." Askeri arazi analizi de böyle çalışır (OCOKA / KOCOA: gözetleme ve atış alanı, örtü ve gizlenme …).
  Bu yüzden sonuç bir sayı değil, GEREKÇELİ bir düzey: yakın pusuya elverişli / uzak pusuya elverişli / değil.

PUSUCU NEYE İHTİYAÇ DUYAR? (bizim ölçtüğümüz üç şey)
  1. Yolu GÖREN bir mevzi: nişancı aracı görmeli.
  2. Mevzi ÖRTÜLÜ olmalı: ağaç, çalı ya da bina. Açık tarlada bekleyen biri pusu değil, hedeftir.
  3. Mevzi silahın menzili içinde olmalı. İki bant (config/threats.json, her değerin kaynağı orada):
       yakın: ≤ 35 m   el bombası menzili içi ("yakın pusu" tanımı)
       uzak : ≤ 300 m  RPG-7'nin hareketli hedefe etkili menzili (zırhlıya karşı tipik pusu silahı)
  Ek bilgi (düzeyi değiştirmez, gerekçede yazılır): mevzi yoldan ne kadar YÜKSEK? Yüksekteki nişancı aracın üstünü
  görür, aracın silahları onu zor bulur.

NASIL HESAPLIYORUZ? "TERS GÖRÜŞ"
  Rota boyunca her ~50 m'de bir nokta alıyoruz (darboğazdaki örneklemenin aynısı: bottleneck.cut_positions).
  Her noktada şu soruyu soruyoruz: "bu noktadaki aracı hangi hücrelerden görebilen bir nişancı olur?"
  Bunun için görüşü (viewshed.py, R2) TERSİNE çalıştırıyoruz: göz aracın tepesinde (2,5 m), hedef nişancının
  gözünde (1,0 m). Görüş hattı iki yönlüdür: A, B'yi görüyorsa B de A'yı görür (aynı iki yükseklik için). Böylece
  tek bir görüş hesabı, o noktayı gören BÜTÜN olası mevzileri verir. Sonra bunlardan örtülü ve menzil içinde
  olanları sayıyoruz.
  (Not: R2 ışınları ızgarada yaklaşık yürüdüğü için iki yönün sonucu hücre hücre birebir aynı olmayabilir; fark
  ufuk çizgisindeki tek tük hücrelerde kalır.)

DÜZEY KURALI (bilerek basit ve açık)
  yakın : ≤ 35 m'de en az bir görünen örtülü hücre var
  uzak  : yakın değil, ama ≤ 300 m'de en az bir görünen örtülü hücre var
  yok   : hiçbiri yok
  Aynı düzeydeki noktalar, örtülü mevzi SAYISINA göre sıralanır (çok mevzi = pusucunun seçeneği çok).

BİLİNEN SINIRLAR (docs/06'da da yazılı)
  - DEM bir yüzey modeli (DSM): ormanda yükseklik ağaç TEPESİNİ ölçer. Ormandaki nişancı modelde ağaçların üstünde
    duruyor gibi hesaplanır; ormandan görüş biraz FAZLA çıkar. Binada ise çatı, gerçekten de bir mevzi.
  - Kaçış (yolun iki yanı kapalı mı?) ve aracın o noktadaki hızı henüz düzeye girmiyor; hızı tarayıcı gerekçede
    "baş araç bu parçada X sn" diye gösteriyor.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .bottleneck import cut_positions
from .viewshed import viewshed

PARAMS = ("yakin_m", "uzak_m", "hedef_yukseklik_m", "nisanci_yukseklik_m", "ornek_araligi_m", "ortu_bitki",
          "ortu_yapi")
LEVELS = ("yakin", "uzak", "yok")          # önemliden önemsize
EXPO_YOK, EXPO_UZAK, EXPO_YAKIN, EXPO_BILINMIYOR = 0, 1, 2, 255   # exposure_map hücre değerleri
NONE, VEG, BLD = 0, 1, 2                   # örtü katmanının kodları: yok, bitki, yapı


def load_threats(path: str | Path) -> dict:
    """threats.json'ı oku ve denetle: her eşik var mı, kaynağı yazılmış mı? Eksikse ValueError (missions.json gibi)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    p = data.get("pusu", {})
    for name in PARAMS:
        v = p.get(name)
        if not isinstance(v, dict) or "deger" not in v or not str(v.get("kaynak", "")).strip():
            raise ValueError(f"pusu.{name}: {{'deger': ..., 'kaynak': '...'}} biçiminde olmalı, kaynak boş olamaz")
    if not 0 < p["yakin_m"]["deger"] < p["uzak_m"]["deger"]:
        raise ValueError("pusu: 0 < yakin_m < uzak_m olmalı")
    return data


def cover_raster(landcover: np.ndarray, buildings: np.ndarray | None, cfg: dict) -> np.ndarray:
    """
    ÖRTÜ katmanı: her hücre için 0 = örtü yok, 1 = bitki (ağaç, çalı), 2 = yapı.
    Bina katmanı varsa (iki modda da; en az bir bina hücresi) yapı = binaların gerçek tabanları. Bina gelmediyse
    (kaynaklar cevap vermedi) WorldCover'ın "yapılaşmış alan" sınıfı (köyler, kasabalar) yapı sayılır.
    cfg: threats.json → "pusu". Tarayıcıdaki karşılığı: engine.js → coverGrid (aynı kural).
    """
    out = np.zeros(landcover.shape, dtype=np.uint8)
    out[np.isin(landcover, cfg["ortu_bitki"]["deger"])] = VEG
    if buildings is not None and buildings.any():
        out[buildings] = BLD
    else:
        out[np.isin(landcover, cfg["ortu_yapi"]["deger"])] = BLD
    return out


@dataclass
class AmbushPoint:
    index: int               # rotadaki sıra numarası (pts dizisinde)
    rc: tuple[int, int]      # örnek noktanın hücresi
    along_m: float           # başlangıçtan rota boyunca metre
    level: str               # "yakin" | "uzak" | "yok"
    near: int                # ≤ yakin_m'deki görünen örtülü hücre sayısı
    far: int                 # (yakin_m, uzak_m] bandındaki görünen örtülü hücre sayısı
    veg: int                 # bunların kaçı bitki
    bld: int                 # kaçı yapı
    nearest_m: float | None  # en yakın görünen örtülü mevzi (m); yoksa None
    best_rc: tuple[int, int] | None   # o mevzinin hücresi (eşitlikte satır satır ilk)
    rise_m: float | None     # görünen örtülü mevziler yoldan en fazla kaç m yüksek


def scan_point(dem: np.ndarray, cell: float, cover: np.ndarray, rc: tuple[int, int], cfg: dict) -> dict:
    """Tek bir yol noktası için ters görüş ve sayım (yukarıdaki kural). Dönüş: AmbushPoint'in alanları (index hariç)."""
    near_m, far_m = cfg["yakin_m"]["deger"], cfg["uzak_m"]["deger"]
    r0, c0 = rc
    k = int(far_m // cell)                                   # bakılacak kare pencerenin yarı genişliği (hücre)
    h, w = dem.shape
    ra, rb, ca, cb = max(0, r0 - k), min(h, r0 + k + 1), max(0, c0 - k), min(w, c0 + k + 1)
    # PENCERELİ GÖRÜŞ: 300 m'den ötesi zaten sayılmıyor; görüşü bütün alan yerine yalnız bu kare pencerede hesaplarız.
    # R2 ışınları alanın kenarına değil PENCERENİN kenarına gider: şehirde (10 m) 61 × 61 hücre, arazide (30 m) 21 × 21.
    # Bütün yol ağını taramak (pusudan kaçınan rota) ancak böyle hızlı olur. Sonuç tam görüşle hücre hücre aynı
    # olmayabilir (ışınların hedefleri farklı; R2 bir yaklaşım), fark ufuk çizgisindeki tek tük hücrelerde kalır.
    vis = viewshed(dem[ra:rb, ca:cb], cell, (r0 - ra, c0 - ca), observer_height=cfg["hedef_yukseklik_m"]["deger"],
                   target_height=cfg["nisanci_yukseklik_m"]["deger"], max_distance=far_m)
    rr, cc = np.mgrid[ra:rb, ca:cb]
    d = np.hypot(rr - r0, cc - c0) * cell                    # hücre merkezleri arası mesafe (m)
    cov = cover[ra:rb, ca:cb]
    ok = vis & (cov > 0) & (d > 0) & (d <= far_m)
    near = int((ok & (d <= near_m)).sum())
    far = int(ok.sum()) - near
    level = "yakin" if near else ("uzak" if far else "yok")
    out = {"rc": (int(r0), int(c0)), "level": level, "near": near, "far": far,
           "veg": int((ok & (cov == VEG)).sum()), "bld": int((ok & (cov == BLD)).sum()),
           "nearest_m": None, "best_rc": None, "rise_m": None}
    if ok.any():
        dd = np.where(ok, d, np.inf)
        i = int(np.argmin(dd))                               # satır satır ilk en küçük (JS ile aynı eşitlik kuralı)
        out["nearest_m"] = float(dd.flat[i])
        out["best_rc"] = (int(rr.flat[i]), int(cc.flat[i]))
        out["rise_m"] = float((dem[ra:rb, ca:cb][ok] - dem[r0, c0]).max())
    return out


def ambush_scan(dem: np.ndarray, cell: float, cover: np.ndarray, path: np.ndarray, cfg: dict,
                max_points: int = 60) -> list[AmbushPoint]:
    """
    Rota boyunca pusuya elverişlilik. path: (N, 2) satır, sütun (ızgara rotasında tam sayı, grafta kesirli).
    Örnek noktalar bottleneck.cut_positions ile seçilir; kesirli nokta en yakın hücreye yuvarlanır (np.rint).
    """
    path = np.asarray(path, dtype=float)
    idx, along = cut_positions(path, cell, cfg["ornek_araligi_m"]["deger"], max_points)
    h, w = dem.shape
    out = []
    for i, a in zip(idx, along):
        r = int(np.clip(np.rint(path[i, 0]), 0, h - 1))
        c = int(np.clip(np.rint(path[i, 1]), 0, w - 1))
        out.append(AmbushPoint(index=int(i), along_m=float(a), **scan_point(dem, cell, cover, (r, c), cfg)))
    return out


def exposure_map(dem: np.ndarray, cell: float, cover: np.ndarray, cells: np.ndarray, cfg: dict,
                 progress=None) -> np.ndarray:
    """
    PUSU HARİTASI: verilen her hücre (yol hücreleri) için scan_point'in düzeyi, ızgara boyunda tek bir katman.
      2 = yakın pusuya elverişli, 1 = uzak, 0 = yok, 255 = hesaplanmadı (yol değil)
    ambush_scan TEK bir rotaya bakar ("bu rotada neresi tehlikeli?"). Pusudan KAÇINAN rota ise henüz bilinmeyen
    rotalar arasında seçim yapacağı için bütün yol ağının düzeyini önceden bilmek zorunda: bu fonksiyon onu üretir.
    cells: (N, 2) tam sayı satır, sütun; tekrar edenler bir kez hesaplanır. Şehirde ~10–15 bin yol hücresi,
    pencereli görüşle nokta başına ~0,6 ms (Python) → birkaç saniye.
    """
    out = np.full(dem.shape, EXPO_BILINMIYOR, dtype=np.uint8)
    code = {"yakin": EXPO_YAKIN, "uzak": EXPO_UZAK, "yok": EXPO_YOK}
    cells = np.unique(np.asarray(cells, dtype=int).reshape(-1, 2), axis=0)   # satır satır sıralı, tekrar yok
    for i, (r, c) in enumerate(cells):
        out[r, c] = code[scan_point(dem, cell, cover, (int(r), int(c)), cfg)["level"]]
        if progress and i % 500 == 0:
            progress(i, len(cells))
    return out


def ambush_mask(expo: np.ndarray, avoid: str) -> np.ndarray:
    """
    Pusu haritasından cezalı hücreler (0/1). avoid: "yakin" → yalnız yakın pusuya elverişli yollar;
    "yakin_uzak" → yakın VE uzak. Hesaplanmamış hücre (255) cezasızdır: orada yol yok, araç zaten gitmez.
    """
    if avoid == "yakin":
        return (expo == EXPO_YAKIN).astype(np.uint8)
    if avoid == "yakin_uzak":
        return ((expo == EXPO_YAKIN) | (expo == EXPO_UZAK)).astype(np.uint8)
    raise ValueError(f"Bilinmeyen kaçınma türü: {avoid}")


@dataclass
class AmbushSegment:
    level: str
    from_m: float
    to_m: float
    points: int              # kaç örnek nokta
    near: int                # parçadaki en büyük yakın sayısı
    far: int                 # parçadaki en büyük uzak sayısı
    veg: int
    bld: int
    nearest_m: float | None  # parçadaki en yakın mevzi
    best_rc: tuple[int, int] | None
    rise_m: float | None     # parçadaki en büyük yükseklik üstünlüğü
    worst: int               # parçanın "en kötü" örnek noktasının rotadaki sırası


def group_ambush(points: list[AmbushPoint]) -> list[AmbushSegment]:
    """
    Art arda AYNI düzeydeki noktaları tek parça yap ("rotanın 450–700. metresi yakın pusuya elverişli").
    Sıralama: önce düzey (yakın > uzak > yok), sonra mevzi sayısı (yakın, sonra uzak), sonra rotadaki sıra.
    """
    segs: list[list[AmbushPoint]] = []
    for p in points:
        if segs and segs[-1][-1].level == p.level:
            segs[-1].append(p)
        else:
            segs.append([p])
    out = []
    for g in segs:
        worst = max(g, key=lambda p: (p.near, p.far))       # eşitlikte ilki (max ilkini verir)
        withpos = [p for p in g if p.nearest_m is not None]
        best = min(withpos, key=lambda p: p.nearest_m) if withpos else None
        out.append(AmbushSegment(
            level=g[0].level, from_m=g[0].along_m, to_m=g[-1].along_m, points=len(g),
            near=worst.near, far=worst.far, veg=worst.veg, bld=worst.bld,
            nearest_m=best.nearest_m if best else None, best_rc=best.best_rc if best else None,
            rise_m=max(p.rise_m for p in withpos) if withpos else None, worst=worst.index))
    order = {lv: i for i, lv in enumerate(LEVELS)}
    return sorted(out, key=lambda s: (order[s.level], -s.near, -s.far, s.from_m))
