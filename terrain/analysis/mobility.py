"""
Geçilebilirlik (trafficability): bir hücreden ne kadar hızlı geçilebilir?

Çıktı her profil için bir HIZ haritası (km/sa) ve ondan türetilen 5 SINIF:
    0 EASY (kolay) · 1 MODERATE (orta) · 2 DIFFICULT (zor) · 3 RESTRICTED (kısıtlı) · 4 BLOCKED (geçilmez)
Sınıflar bilerek Spring arka ucundaki MobilityClass enum'uyla aynı: Python hattının çıktısı ileride
doğrudan Java tarafına aktarılabilsin diye. İki sistem arasında ortak bir "sözlük" kurmak, entegrasyonun yarısı.

NEDEN HIZ? Neden doğrudan "kolay/zor" değil?
  Hız fiziksel bir birim: toplanabilir, karşılaştırılabilir. Bir sonraki fazda rota planlamada her hücrenin
  "geçiş süresi" = hücre boyu / hız olacak ve A* en kısa SÜREli yolu arayacak. Sınıflar ise insan için,
  haritada göstermek ve arka uçta özetlemek için.

İKİ PROFİL
  yaya : Tobler'in yürüyüş fonksiyonu (1993, coğrafyada standart). Düzde ~5 km/sa, eğim arttıkça üstel düşer.
         Arazi örtüsü bir çarpanla yavaşlatır (sık ormanda yürümek çayırda yürümekten yavaştır).
  arac : Arazi örtüsüne göre bir taban hız; eğim arttıkça düşer, araç sınırını (24,2° = %45, FM 5-33) aşınca sıfır; yolda 31°'yi (%60) aşınca da sıfır.
         Yollar arazi örtüsünün yerine geçer (asfalt ormanın içinden geçse de araç yolda hızlıdır).

Su ve nehirler geçilmez; ama aynı hücrede bir yol varsa geçilebilir (köprü yaklaşımı).

Bütün sayılar config/mobility.json'da; bu dosya sadece "kuralları" uygular. Bu ayrım, modeli
kodu değiştirmeden kalibre edebilmemizi sağlar.
"""
from __future__ import annotations

import numpy as np

CLASS_CODES = ("EASY", "MODERATE", "DIFFICULT", "RESTRICTED", "BLOCKED")
CLASS_TR = ("Kolay", "Orta", "Zor", "Kısıtlı", "Geçilmez")
CLASS_COLORS = ("#2f8f4e", "#a6c14a", "#e7a83a", "#c4532f", "#2b2b2b")


def _lut(mapping: dict, default: float) -> np.ndarray:
    """
    Arama tablosu (lookup table): 256 elemanlı bir dizi, indeks = sınıf kodu, değer = parametre.
    Sonra tablo[landcover_dizisi] tek hamlede her hücrenin parametresini verir; döngü yok, sözlük araması yok.
    """
    t = np.full(256, default, dtype=np.float32)
    for k, v in mapping.items():
        t[int(k)] = v
    return t


def tobler_kmh(slope_deg: np.ndarray) -> np.ndarray:
    """
    Tobler yürüyüş fonksiyonu: hız = 6 · e^(-3.5 · |tan(eğim) + 0.05|) km/sa.
    Orijinali yöne bağlı (hafif inişte en hızlı); bizim ızgaramız yönsüz olduğu için eğimi her zaman
    "çıkış" gibi ele alıyoruz: biraz temkinli (yavaş) bir tahmin. Düzde 5,04 km/sa verir.
    """
    return (6.0 * np.exp(-3.5 * np.abs(np.tan(np.radians(slope_deg)) + 0.05))).astype(np.float32)


def foot_surface_factor(slope: np.ndarray, landcover: np.ndarray, roads: np.ndarray, water: np.ndarray,
                        p: dict) -> np.ndarray:
    """
    Yaya için ZEMİN çarpanı (0 = geçilmez, 1 = düz yol kadar rahat). Eğimin etkisi burada YOK.
    Neden ayrı? Rota planlamada yürüme yönünü biliyoruz (iniş mi çıkış mı); orada Tobler'i yöne göre
    hesaplayıp bu çarpanla çarpıyoruz. Haritada ise yön bilinmediği için foot_speed temkinli sürümü kullanır.
    """
    on_road = roads > 0
    f = np.where(on_road, _lut(p["road_factor"], 1.0)[roads], _lut(p["landcover_factor"], 0.7)[landcover])
    f = np.where((water == 2) & ~on_road, f * p["stream_factor"], f)               # dere: yavaşlatır
    blocked = (((water == 1) | (landcover == 80)) & ~on_road)                      # nehir / göl: köprü yoksa geçilmez
    blocked |= (slope > p["max_slope_deg"]) & ~on_road                             # uçurum
    blocked |= np.isnan(slope)
    return np.where(blocked, 0.0, f).astype(np.float32)


def foot_speed(slope: np.ndarray, landcover: np.ndarray, roads: np.ndarray, water: np.ndarray, p: dict) -> np.ndarray:
    """Yön bilinmeden yaya hızı = Tobler (her eğim çıkış sayılır) × zemin çarpanı."""
    return (tobler_kmh(np.nan_to_num(slope)) * foot_surface_factor(slope, landcover, roads, water, p)).astype(np.float32)


def vehicle_speed(slope: np.ndarray, landcover: np.ndarray, roads: np.ndarray, water: np.ndarray, p: dict,
                  road_slope: np.ndarray | None = None) -> np.ndarray:
    """
    Arazi aracı hızı (km/sa).
    road_slope: yolun KENDİ boyunca ölçülen eğim (roadgrade.py). Verilirse yol hücrelerinde arazinin en
    dik eğimi yerine bu kullanılır; yol geçmeyen ya da ölçülemeyen (NaN) hücrelerde arazinin eğimi.
    Neden? Dağ yolu yamacı virajlarla, hafif eğimle tırmanır; yamacın eğimi yolun eğimi değildir.
    """
    # arazide: taban hız × eğim çarpanı. (eğim/sınır)² ile düşüş: hafif eğimde az, sınıra yaklaştıkça hızla azalır
    # (arazide yamacın en dik eğimini kullanmaya devam ediyoruz: yamaçta yan yatma/devrilme riski de ondan gelir)
    off = _lut(p["landcover_speed_kmh"], 10.0)[landcover] * np.clip(1.0 - (slope / p["max_slope_deg"]) ** 2, 0.0, 1.0)
    # yolda: yol hızı × daha yumuşak bir eğim çarpanı
    road_v = _lut(p["road_speed_kmh"], 0.0)[roads]
    on_road = road_v > 0
    rs = slope if road_slope is None else np.where(np.isfinite(road_slope), road_slope, slope)
    on = road_v * np.clip(1.0 - rs / p["road_max_slope_deg"], 0.25, 1.0)
    v = np.where(on_road, on, off)
    v = np.where((water == 2) & ~on_road, v * p["stream_factor"], v)
    blocked = (((water == 1) | (landcover == 80)) & ~on_road) | np.isnan(slope)
    # Yolda da bir tırmanma sınırı var: yol ne kadar iyi olursa olsun araç belli bir eğimin üstüne çıkamaz.
    # Önceden yolda hız en kötü ×0,25'e iniyor ama araç HER yoldan geçiyordu; dik bir toprak yoldan zırhlı tepeye
    # çıkıyordu. Sınır FM 5-33'ten (M113 için yolda en fazla %60 ≈ 31°; mobility.json → road_nogo_slope_deg).
    nogo = p.get("road_nogo_slope_deg")
    if nogo is not None:
        blocked |= on_road & (rs > nogo)
    return np.where(blocked, 0.0, v).astype(np.float32)


def classify(speed: np.ndarray, thresholds: dict, scale: float = 1.0) -> np.ndarray:
    """Hızı 5 sınıfa böl. scale: yaya hızları araçtan küçük olduğu için eşikleri ölçekler."""
    t = {k: v * scale for k, v in thresholds.items() if not k.startswith("_")}
    c = np.full(speed.shape, 4, dtype=np.uint8)             # varsayılan: geçilmez
    c[speed > t["RESTRICTED"]] = 3
    c[speed >= t["DIFFICULT"]] = 2
    c[speed >= t["MODERATE"]] = 1
    c[speed >= t["EASY"]] = 0
    return c
