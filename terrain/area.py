"""
Bir alanı baştan sona hazırlamak.                                   (paket: terrain, modül: area)

NE İŞE YARAR?
  Haritada seçilen herhangi bir dikdörtgen için, rota ve görüş hesabının ihtiyaç duyduğu bütün katmanları
  üretir: yükseklik, eğim, arazi örtüsü, yollar, yol eğimi, yaya ve araç hızı.

  run_pipeline.py'nin 1–8. adımlarıyla AYNI işi yapar, aynı fonksiyonları çağırır. Fark şu:
  run_pipeline bir config dosyasından okur ve her şeyi diske yazar; build_area ise kutuyu doğrudan alır,
  sonucu bellekte döndürür ve ilerlemeyi bir "progress" fonksiyonuna haber verir. Servis (service/app.py)
  bu haberleri tarayıcıya iletir; kullanıcı "yollar indiriliyor…" gibi satırları görür.

İKİ MOD
  arazi modu (alanın uzun kenarı > 5 km): 30 m ızgara. Araç yol dışına da çıkabilir (arazi aracı).
    Binalar burada da iner (14 Aralık'tan beri): bina hücresi yaya ve araç için geçilmez, görüşü keser, 3B
    sayfada çizilir. 30 m hücrede kaba kalır: ortası bina içine düşmeyen hücre bina sayılmaz (apply_building_rules).
  şehir modu (uzun kenar ≤ 5 km): 10 m ızgara ve üç ek kural:
    1) Binalar "geçilmez" hücre olur: yaya da araç da bina içinden geçemez. Binalar Overture'dan gelir
       (OSM + yapay zekâ ile çıkarılmış tabanlar; bkz. terrain/sources/buildings.py). Her alan için hangi
       binanın nereden geldiği ve "bina bilinmeyen yapılaşmış alan" sayılır, meta.json'a yazılır.
    2) Araç YALNIZCA yollardan gider. Şehirde boş görünen arsaların çoğu çitli, duvarlı ya da özel mülk;
       OSM'de bu engeller yok. Araç için en dürüst varsayım: yol olmayan yerden geçemez.
    3) Yaya yollardan ve açık alandan yürüyebilir, binaların içinden yürüyemez.
  Uyarı: yükseklik verisi yine 30 m'lik Copernicus; 10 m'ye ara değerle (bilinear) inceltiliyor.
  Yani şehir modunda daha ince olan şey yollar ve binalar; tepelerin şekli değil.

UYDU GÖRÜNTÜSÜ
  Her iki modda da alanın uydu fotoğrafı indirilir (terrain/sources/imagery.py). Sadece görüntü içindir.
  İndirilemezse alan yine hazırlanır, sadece "Uydu" katmanı olmaz.

ÖNBELLEK (aynı şeyi iki kez indirmemek için)
  Yükseklik karoları adlarıyla saklanır (bir karo 1°×1°). Komşu iki alan aynı karoyu kullanırsa ikincisi
  yeniden indirmez. Arazi örtüsü ve yollar ise alanın kendisine göre saklanır: aynı alanı tekrar
  seçersen hiçbir şey inmez.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .analysis import roadgrade
from .analysis.mobility import foot_surface_factor, foot_speed, vehicle_speed
from .analysis.roadnet import build_roadnet
from .analysis.slope import hillshade, slope_degrees
from .config import BBox
from .download import download_tiles
from .provenance import file_time, files_span
from .grid import Grid, build_grid
from .sources import buildings as bsrc
from .sources import imagery
from .sources import landcover as lcsrc
from .sources import osm

MAX_SIDE_KM = 40.0          # bir kenar en fazla bu kadar: 30 m'de ~1,8 milyon hücre, tarayıcının rahat taşıdığı sınır
MIN_SIDE_KM = 1.0           # bundan küçük alan anlamsız (10 m'de bile 100 hücreden az)
CITY_MAX_KM = 5.0           # uzun kenarı bundan küçük alanlar şehir modunda hazırlanır
CITY_CELL = 10.0            # şehir modu hücre boyu (m): bir sokak bir-iki hücre genişliğinde
TERRAIN_CELL = 30.0         # arazi modu hücre boyu (m): yükseklik verisinin kendi çözünürlüğü

# İlerleme bildiriminde kullanıcının göreceği adım adları, sırasıyla
STEPS = ["Yükseklik verisi", "Izgara", "Eğim ve gölgelendirme", "Arazi örtüsü",
         "Yollar ve akarsular", "Binalar", "Yol eğimi", "Geçilebilirlik", "Uydu görüntüsü"]


@dataclass
class Area:
    """Bir alanın bütün katmanları. Hepsi aynı boyda (satır × sütun) numpy dizileri."""
    bbox: BBox
    grid: Grid                    # yükseklik (dem) + koordinat bilgisi
    slope: np.ndarray             # derece
    shade: np.ndarray             # 0–1 gölgelendirme (görüntü için)
    landcover: np.ndarray         # WorldCover sınıf kodu
    roads: np.ndarray             # 0 yol yok, 1 ana yol … 5 patika
    water: np.ndarray             # 0 yok, 1 nehir, 2 dere
    road_slope: np.ndarray        # yolun kendi boyunca eğim (derece), yol dışı NaN
    foot_surface: np.ndarray      # yaya zemin çarpanı (0 = geçilmez); rota hesabında Tobler'le çarpılır
    speed_yaya: np.ndarray        # km/sa (yönsüz, temkinli: harita renkleri için)
    speed_arac: np.ndarray        # km/sa
    mode: str = "arazi"           # "arazi" (30 m) ya da "sehir" (10 m, binalar, araç yalnız yolda)
    buildings: np.ndarray | None = None          # şehir modunda: True = bina hücresi (her kaynaktan)
    buildings_ml: np.ndarray | None = None       # şehir modunda: True = bina hücresi ama yapay zekâ tahmini
    building_stats: dict | None = None           # kaynak dağılımı ve kapsama (meta.json'a gider)
    road_lines: list | None = None               # yol çizgileri UTM'de [(köşeler, sınıf)]: 3D'de çizmek için
    building_polys: list | None = None           # bina tabanları UTM'de [(köşeler, yükseklik_m, tür, ölçülmüş)]
    satellite: np.ndarray | None = None          # uydu resmi (H, W, 3); indirilemediyse None
    satellite_info: dict | None = None           # kaynak, kaynak gösterimi metni, m/piksel
    roadnet: object | None = None                # şehir modunda: araç için yol ağı grafı (analysis/roadnet.py)
    sources: dict | None = None                  # künye: her veri kaynağı bilgisayara ne zaman indi (terrain/provenance.py)


def side_km(bbox: BBox) -> tuple[float, float]:
    """Kutunun yaklaşık doğu-batı ve kuzey-güney kenar uzunlukları (km). 1° enlem ≈ 110,6 km; boylam enlemle kısalır."""
    lat = math.radians((bbox.south + bbox.north) / 2)
    return (bbox.east - bbox.west) * 111.32 * math.cos(lat), (bbox.north - bbox.south) * 110.57


def check_bbox(bbox: BBox) -> None:
    """Alan çok büyük ya da çok küçükse anlaşılır bir hata ver (servis bunu kullanıcıya gösterir)."""
    w, h = side_km(bbox)
    if max(w, h) > MAX_SIDE_KM:
        raise ValueError(f"Alan çok büyük: {w:.1f} × {h:.1f} km. Bir kenar en fazla {MAX_SIDE_KM:.0f} km olabilir.")
    if min(w, h) < MIN_SIDE_KM:
        raise ValueError(f"Alan çok küçük: {w:.2f} × {h:.2f} km. Bir kenar en az {MIN_SIDE_KM:.0f} km olmalı.")


def mode_for(bbox: BBox) -> tuple[str, float]:
    """Alanın boyuna göre mod ve hücre boyu."""
    return ("sehir", CITY_CELL) if max(side_km(bbox)) <= CITY_MAX_KM else ("arazi", TERRAIN_CELL)


def apply_building_rules(roads: np.ndarray, buildings: np.ndarray, surface: np.ndarray,
                         sp_y: np.ndarray, sp_a: np.ndarray) -> None:
    """
    Bina kuralı (İKİ modda da; dizileri yerinde değiştirir): bina hücresi, üstünden yol geçmiyorsa yaya ve araç için
    geçilmez. Arazi modunda araç yol dışına da çıkabilir (arazi aracı), ama binanın içinden geçemez.
    Yol bina hücresinin üstünden geçiyorsa yol kazanır (aşağıdaki apply_city_rules'taki gerekçe).

    30 m HÜCREDE DİKKAT: Bir hücre, ORTASI bir binanın içine düşüyorsa bina sayılır (buildings_on_grid). 10 × 10 m'lik
    tek bir ev çoğu zaman hiçbir hücrenin ortasına denk gelmez, yani hesaba girmez; sık yapılaşmış bloklar ise girer.
    Bu kaba bir yaklaşım; docs/06 §6.31'de ölçtük.
    """
    blocked = buildings & (roads == 0)
    surface[blocked] = 0.0
    sp_y[blocked] = 0.0
    sp_a[blocked] = 0.0


def apply_city_rules(roads: np.ndarray, buildings: np.ndarray, surface: np.ndarray,
                     sp_y: np.ndarray, sp_a: np.ndarray) -> None:
    """
    Şehir kuralları (dizileri yerinde değiştirir):
      - bina hücresi (üstünden yol geçmiyorsa) yaya ve araç için geçilmez,
      - araç yol olmayan hiçbir hücreye giremez.
    Yol bina hücresinin üstünden geçiyorsa yol kazanır: OSM'de yol varsa orada bir geçit vardır
    (bina altından geçen yol, ya da bina çizimi biraz taşmış).
    """
    blocked = buildings & (roads == 0)
    surface[blocked] = 0.0
    sp_y[blocked] = 0.0
    sp_a[roads == 0] = 0.0


def area_key(bbox: BBox) -> str:
    """Alanın kimliği: koordinatların (4 ondalık, ~10 m) kısa bir parmak izi. Aynı kutu → aynı kimlik."""
    s = f"{bbox.west:.4f},{bbox.south:.4f},{bbox.east:.4f},{bbox.north:.4f}"
    return hashlib.sha1(s.encode()).hexdigest()[:12]


def build_area(bbox: BBox, data_dir: Path, mcfg: dict, cell: float | None = None,
               progress: Callable[[int, str], None] = lambda i, msg: None, satellite: bool = True) -> Area:
    """
    Alanı hazırla. progress(adım_no, mesaj) her adımın başında çağrılır (adım_no, STEPS listesindeki sıra).
    mcfg: config/mobility.json'ın içeriği (hız katsayıları).
    cell verilmezse alanın boyuna göre seçilir (mode_for).
    """
    check_bbox(bbox)
    raw = data_dir / "raw"
    key = area_key(bbox)
    mode, auto_cell = mode_for(bbox)
    cell = cell or auto_cell

    progress(0, "Copernicus yükseklik karoları (önbellekte yoksa indiriliyor)")
    tiles = download_tiles(bbox, raw)

    progress(1, f"Karolar birleştiriliyor, {cell:.0f} m'lik ızgaraya çevriliyor ({'şehir' if mode == 'sehir' else 'arazi'} modu)")
    grid = build_grid(tiles, bbox, cell)

    progress(2, "Her hücrenin eğimi ve kabartma gölgesi hesaplanıyor")
    slope = slope_degrees(grid.dem, grid.cell)
    shade = hillshade(grid.dem, grid.cell)

    progress(3, "ESA WorldCover'dan sadece bu alanın parçası okunuyor")
    crop = lcsrc.fetch_crop(bbox, raw)                           # dönen değer önbellekteki .tif dosyasının yolu
    lc = lcsrc.landcover_on_grid(crop, grid)

    progress(4, "OpenStreetMap'ten yollar ve akarsular isteniyor (uzun sürebilir)")
    data = osm.fetch_osm(bbox, raw / f"osm_{key}.json")
    roads = osm.roads_on_grid(data, grid)
    water = osm.waterways_on_grid(data, grid)
    road_lines = osm.road_lines_utm(data, grid)

    # Binalar İKİ modda da iner (eskiden yalnız şehir modunda). Arazi modunda 30 m hücrede kaba kalır ama yoğun bir
    # kasabanın binaları görüşü keser ve araç onların içinden geçmez; 3B sayfada da görünürler (docs/06 §6.31).
    progress(5, f"Binalar isteniyor (Overture: OpenStreetMap + yapay zekâ tabanları; en çok "
                f"{bsrc.OVERTURE_LIMIT_S // 60} dk beklenir, sonra OpenStreetMap'e dönülür)")
    blds, binfo = bsrc.fetch_buildings(bbox, raw, key)
    bfile = (raw / "overture" / f"buildings_{key}.geojson" if binfo["provider"] == "overture"
             else raw / f"buildings_{key}.json")                # sources.buildings.py'deki önbellek adlarıyla aynı
    buildings, buildings_ml = bsrc.buildings_on_grid(blds, grid)
    polys = bsrc.building_polys_utm(blds, grid)
    bstats = bsrc.building_stats(blds, buildings, buildings_ml, lc, roads, binfo)

    progress(6, "Yolların eğimi yolun kendi çizgisi boyunca ölçülüyor")
    road_slope = roadgrade.road_grade_raster(road_lines, grid.dem, grid.transform.c, grid.transform.f, grid.cell)
    road_slope = roadgrade.fill_road_gaps(road_slope, roads)

    progress(7, "Yaya ve araç için hız haritaları çıkarılıyor")
    py, pa = mcfg["profiles"]["yaya"], mcfg["profiles"]["arac"]
    surface = foot_surface_factor(slope, lc, roads, water, py)
    sp_y = foot_speed(slope, lc, roads, water, py)
    sp_a = vehicle_speed(slope, lc, roads, water, pa, road_slope=road_slope)
    roadnet = None
    if mode == "arazi":
        apply_building_rules(roads, buildings, surface, sp_y, sp_a)
    if mode == "sehir":
        apply_city_rules(roads, buildings, surface, sp_y, sp_a)
        # Araç şehirde ızgarada değil YOL GRAFINDA gider: refüjden geçmez, ters şeride girmez, köprüden inmez.
        # Izgara (sp_a) yine üretiliyor: renkli hız katmanı ve graf dosyası yoksa yedek olarak.
        roadnet = build_roadnet(osm.road_ways_utm(data, grid), grid.dem, grid.transform.c, grid.transform.f,
                                grid.cell, pa)

    sat, sat_info = None, None
    if satellite:
        progress(8, "Uydu görüntüsü indiriliyor (sadece görüntü için)")
        sat, sat_info = _satellite(grid, bbox, raw / "imagery")

    # Künye: her kaynak bilgisayara NE ZAMAN indi? (önbellek dosyasının tarihi; kaynağın üretim tarihi değil)
    sources = {"dem": files_span(tiles), "landcover": file_time(crop), "osm": file_time(raw / f"osm_{key}.json")}
    sources["buildings"] = {"at": file_time(bfile), "provider": binfo["provider"], "release": binfo.get("release")}

    return Area(bbox=bbox, grid=grid, slope=slope, shade=shade, landcover=lc, roads=roads, water=water,
                road_slope=road_slope, foot_surface=surface, speed_yaya=sp_y, speed_arac=sp_a,
                mode=mode, buildings=buildings, buildings_ml=buildings_ml, building_stats=bstats,
                road_lines=road_lines, building_polys=polys,
                satellite=sat, satellite_info=sat_info, roadnet=roadnet, sources=sources)


def _satellite(grid: Grid, bbox: BBox, cache: Path):
    """Önce Esri, olmazsa Sentinel-2. İkisi de olmazsa (None, None): alan yine hazır olur."""
    from rasterio.warp import transform as warp_transform

    def to_lonlat(x, y):                                         # UTM metre → (boylam, enlem)
        return warp_transform(grid.crs, "EPSG:4326", list(x), list(y))

    rows, cols = grid.shape
    for source in ("esri", "s2"):
        try:
            return imagery.satellite_for_area(source, to_lonlat, grid.transform.c, grid.transform.f,
                                              cols * grid.cell, rows * grid.cell, bbox.center()[1], cache)
        except Exception as ex:  # noqa: BLE001
            print(f"  ! uydu ({source}) alınamadı: {ex}")
    return None, None
