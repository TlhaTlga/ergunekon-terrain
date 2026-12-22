"""
Uydu görüntüsü.                                                     (paket: terrain.sources, modül: imagery)

NE İŞE YARAR?
  3D arazinin üstüne gerçek uydu fotoğrafı sermek için, seçilen alanın görüntüsünü indirir ve bizim
  ızgaramızla (UTM, kuzey yukarı) birebir çakışan tek bir resme çevirir. SADECE GÖRÜNTÜ İÇİNDİR:
  hiçbir hesaba girmez. Hesap ızgarası 30 m (şehir modunda 10 m) olarak kalır.

KAYNAKLAR
  esri : Esri World Imagery. Maxar uydu görüntüleri; şehirlerde 15–30 cm, çoğu yerde 0,6–1,2 m.
         Kaynak gösterilmesi şart, ticari kullanım yasak (öğrenci projesi / sunum için uygun).
  s2   : Sentinel-2 cloudless 2024 (EOX). 10 m; evleri tek tek göstermez. Ticari olmayan kullanımda
         kaynak gösterilerek serbest. Esri'ye ulaşılamazsa yedek olarak kullanılır.

HARİTA KAROLARI NASIL ÇALIŞIR? (bilmen gereken tek şey)
  Web haritaları dünyayı 256×256 piksellik kare resimlere (karo) böler. Zoom seviyesi z'de dünya
  2^z × 2^z karodur; z bir artınca her karo 4'e bölünür, ayrıntı 2 katına çıkar.
  Bu karolar "Web Mercator" denen bir izdüşümde. Bizim ızgaramız ise UTM'de. İkisi aynı yeri biraz
  farklı biçimde düz kâğıda yayar. O yüzden karoları yan yana koymak yetmez; bizim ızgaradaki her
  pikselin enlem/boylamını bulup karolardaki karşılık gelen pikseli okuyoruz (yeniden örnekleme).
"""
from __future__ import annotations

import io
import math
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

TILE = 256                      # bir karonun kenarı (piksel)
EARTH_M_PER_PX0 = 156543.03392  # zoom 0'da ekvatorda bir pikselin kaç metre olduğu (2πR / 256)

SOURCES = {
    "esri": {
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "max_zoom": 18,
        "attribution": "Uydu: Esri, Maxar, Earthstar Geographics ve GIS kullanıcı topluluğu (Powered by Esri)",
    },
    "s2": {
        "url": "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg",
        "max_zoom": 15,
        "attribution": "Uydu: Sentinel-2 cloudless - https://s2maps.eu by EOX IT Services GmbH "
                       "(Contains modified Copernicus Sentinel data 2024)",
    },
}


def lonlat_to_px(lon, lat, z: int):
    """Boylam/enlem → zoom z'de dünya pikseli (x sağa, y aşağı). Web Mercator formülü."""
    n = TILE * 2 ** z
    lat_r = np.radians(np.clip(lat, -85.05, 85.05))
    x = (np.asarray(lon) + 180.0) / 360.0 * n
    y = (1.0 - np.log(np.tan(lat_r) + 1.0 / np.cos(lat_r)) / math.pi) / 2.0 * n
    return x, y


def m_per_px(lat: float, z: int) -> float:
    """Zoom z'de, bu enlemde bir karo pikseli yerde kaç metre? (Kuzeye gittikçe küçülür.)"""
    return EARTH_M_PER_PX0 * math.cos(math.radians(lat)) / 2 ** z


def pick_zoom(lat: float, target_m: float, max_zoom: int) -> int:
    """İstenen ayrıntıya (piksel başına target_m metre) yetecek en küçük zoom."""
    z = math.ceil(math.log2(EARTH_M_PER_PX0 * math.cos(math.radians(lat)) / target_m))
    return int(min(max(z, 1), max_zoom))


def tile_range(lon_min, lat_min, lon_max, lat_max, z):
    """Kutuyu kapsayan karo numaraları: (x0, x1, y0, y1), sınırlar dahil."""
    x0, y1 = lonlat_to_px(lon_min, lat_min, z)
    x1, y0 = lonlat_to_px(lon_max, lat_max, z)        # kuzey = küçük y
    return int(x0 // TILE), int(x1 // TILE), int(y0 // TILE), int(y1 // TILE)


def _http_get(url: str) -> bytes | None:
    """Bir karoyu indir. Yoksa (404) None; geçici hatada iki kez daha dene."""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ergunekon-terrain/0.3 (ogrenci projesi)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return None
            time.sleep(1 + attempt)
        except Exception:  # noqa: BLE001
            time.sleep(1 + attempt)
    raise RuntimeError(f"karo indirilemedi: {url}")


def fetch_mosaic(source: str, lon_min, lat_min, lon_max, lat_max, z: int, cache_dir: Path,
                 fetch: Callable[[str], bytes | None] = _http_get, workers: int = 4):
    """
    Kutuyu kapsayan karoları indirip (önbellekte varsa oradan okuyup) tek büyük resimde birleştir.
    Dönüş: (resim (H, W, 3) uint8, (sol_üst_dünya_pikseli_x, _y)).
    """
    src = SOURCES[source]
    x0, x1, y0, y1 = tile_range(lon_min, lat_min, lon_max, lat_max, z)
    mosaic = np.full(((y1 - y0 + 1) * TILE, (x1 - x0 + 1) * TILE, 3), 128, dtype=np.uint8)   # eksik karo: gri

    def one(xy):
        x, y = xy
        path = cache_dir / source / str(z) / str(x) / f"{y}.img"
        if path.exists():
            data = path.read_bytes()
        else:
            data = fetch(src["url"].format(z=z, x=x, y=y))
            if data is None:
                return xy, None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return xy, np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))

    jobs = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]
    with ThreadPoolExecutor(workers) as pool:                  # 4 karo aynı anda: hızlı ama sunucuyu yormaz
        for (x, y), img in pool.map(one, jobs):
            if img is not None:
                r, c = (y - y0) * TILE, (x - x0) * TILE
                mosaic[r:r + TILE, c:c + TILE] = img[:TILE, :TILE]
    return mosaic, (x0 * TILE, y0 * TILE)


def bilerp(img: np.ndarray, fy: np.ndarray, fx: np.ndarray) -> np.ndarray:
    """
    img'yi ondalıklı (satır, sütun) konumlarında oku: en yakın 4 pikselin uzaklığa göre ağırlıklı ortalaması.
    img (H, W) ya da (H, W, K). Dışarı taşan konumlar kenara yapıştırılır.
    """
    h, w = img.shape[:2]
    fy = np.clip(fy, 0, h - 1.0001)
    fx = np.clip(fx, 0, w - 1.0001)
    r0, c0 = fy.astype(int), fx.astype(int)
    dy, dx = fy - r0, fx - c0
    if img.ndim == 3:
        dy, dx = dy[..., None], dx[..., None]
    a, b = img[r0, c0].astype(np.float32), img[r0, c0 + 1].astype(np.float32)
    c, d = img[r0 + 1, c0].astype(np.float32), img[r0 + 1, c0 + 1].astype(np.float32)
    return (a * (1 - dx) + b * dx) * (1 - dy) + (c * (1 - dx) + d * dx) * dy


def render_on_grid(mosaic, origin, z, to_lonlat, x_left, y_top, width_m, height_m, out_w, out_h,
                   coarse: int = 16) -> np.ndarray:
    """
    Mozaiği bizim ızgaranın kapsadığı dikdörtgene (UTM) yeniden örnekle. Çıktı (out_h, out_w, 3) uint8.
    to_lonlat(x_dizisi, y_dizisi) → (boylam, enlem): UTM metreyi enlem/boylama çeviren fonksiyon.

    Hız hilesi: her pikselin enlem/boylamını tek tek hesaplamak (16 milyon nokta) yavaş. Bunun yerine her
    16 pikselde bir hesaplayıp aradakileri doğrusal dolduruyoruz. Birkaç km içinde UTM → enlem/boylam
    dönüşümü neredeyse düz bir çizgi gibi davrandığı için hata santimetre düzeyinde kalır.
    """
    gw, gh = out_w // coarse + 2, out_h // coarse + 2
    cx = np.minimum(np.arange(gw) * coarse, out_w - 1) + 0.5        # seyrek ızgaranın piksel merkezleri
    cy = np.minimum(np.arange(gh) * coarse, out_h - 1) + 0.5
    X = x_left + cx[None, :] / out_w * width_m * np.ones((gh, 1))
    Y = y_top - cy[:, None] / out_h * height_m * np.ones((1, gw))
    lon, lat = to_lonlat(X.ravel(), Y.ravel())
    px, py = lonlat_to_px(np.asarray(lon), np.asarray(lat), z)
    px = px.reshape(gh, gw) - origin[0]                               # mozaik içindeki konum
    py = py.reshape(gh, gw) - origin[1]

    out = np.empty((out_h, out_w, 3), dtype=np.uint8)
    cols = np.arange(out_w) + 0.5
    # seyrek ızgaradaki ondalıklı konum: piksel merkezi → hangi seyrek noktalar arasında
    gx = np.interp(cols, cx, np.arange(gw))
    for r0 in range(0, out_h, 256):                                   # 256 satırlık parçalar: bellek az kalsın
        rows = np.arange(r0, min(out_h, r0 + 256)) + 0.5
        gy = np.interp(rows, cy, np.arange(gh))
        GY, GX = np.meshgrid(gy, gx, indexing="ij")
        sx, sy = bilerp(px, GY, GX), bilerp(py, GY, GX)               # bu piksellerin mozaikteki yeri
        out[r0:r0 + len(rows)] = np.clip(bilerp(mosaic, sy - 0.5, sx - 0.5), 0, 255).astype(np.uint8)
    return out


def satellite_for_area(source: str, to_lonlat, x_left, y_top, width_m, height_m, center_lat, cache_dir: Path,
                       max_px: int = 4096, min_m: float = 0.5, max_tiles: int = 700,
                       fetch: Callable[[str], bytes | None] = _http_get):
    """
    Alanın uydu resmini üret. Dönüş: (resim (H, W, 3), bilgi sözlüğü).
    Çıktı çözünürlüğü: uzun kenar en fazla max_px piksel, piksel en az min_m metre.
    Karo sayısı max_tiles'ı geçerse zoom bir azaltılır (40 km'lik alan için 20 cm'lik görüntü indirmeyelim).
    """
    src = SOURCES[source]
    target = max(min_m, max(width_m, height_m) / max_px)              # çıktıda bir piksel kaç metre
    out_w = max(1, round(width_m / target))
    out_h = max(1, round(height_m / target))

    # alanın enlem/boylam sınırları (köşeler + kenar ortaları; UTM kutusu enlem/boylamda hafif eğik)
    xs = np.array([0, 0.5, 1, 0, 1, 0, 0.5, 1]) * width_m + x_left
    ys = y_top - np.array([0, 0, 0, 0.5, 0.5, 1, 1, 1]) * height_m
    lon, lat = map(np.asarray, to_lonlat(xs, ys))
    pad = 0.0005
    box = (lon.min() - pad, lat.min() - pad, lon.max() + pad, lat.max() + pad)

    z = pick_zoom(center_lat, target, src["max_zoom"])
    while z > 1:
        x0, x1, y0, y1 = tile_range(*box, z)
        if (x1 - x0 + 1) * (y1 - y0 + 1) <= max_tiles:
            break
        z -= 1
    mosaic, origin = fetch_mosaic(source, *box, z, cache_dir, fetch=fetch)
    img = render_on_grid(mosaic, origin, z, to_lonlat, x_left, y_top, width_m, height_m, out_w, out_h)
    info = {"source": source, "attribution": src["attribution"], "zoom": z,
            "m_per_px": round(max(target, m_per_px(center_lat, z)), 2)}
    return img, info
