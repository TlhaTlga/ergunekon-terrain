"""
Arazi örtüsü: ESA WorldCover 2021 (10 m, 11 sınıf).

Her hücrenin "üstünde ne var" bilgisi: orman mı, tarla mı, şehir mi, su mu? Geçilebilirliğin
eğimden sonraki en önemli girdisi. Bir araç %10 eğimli bir çayırda rahat gider, aynı eğimdeki sık
ormanda ilerleyemez.

ÖNEMLİ MÜHENDİSLİK NOKTASI: COG ve kısmi okuma
  WorldCover 3°x3°'lik karolar halinde ve her karo yüzlerce MB. Bizim bölgemiz bunun çok küçük bir
  parçası. Dosyalar "Cloud Optimized GeoTIFF" (COG) biçiminde: içleri küçük bloklara bölünmüş ve
  başlarında bir içindekiler tablosu var. GDAL (rasterio'nun altındaki kütüphane) internetteki dosyanın
  önce içindekiler kısmını okur, sonra HTTP "range" istekleriyle SADECE bizim bölgeye düşen blokları indirir.
  Sonuç: yüzlerce MB yerine birkaç MB. Büyük coğrafi veriyle çalışmanın modern yolu bu.

Kategorik veri olduğu için 10 m'den 30 m'ye inerken ortalama alamayız ("orman" ile "su"nun ortalaması
olmaz). "mode" (çoğunluk) yöntemiyle her 30 m hücreye, içine düşen 10 m hücrelerden en sık görülen sınıf verilir.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.warp import Resampling, reproject
from rasterio.windows import from_bounds

from ..config import BBox
from ..grid import Grid

URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"

# Sınıf kodu -> (Türkçe ad, WorldCover'ın resmi lejant rengi)
CLASSES: dict[int, tuple[str, str]] = {
    10: ("Ağaç örtüsü", "#006400"),
    20: ("Çalılık", "#ffbb22"),
    30: ("Çayır", "#ffff4c"),
    40: ("Tarım arazisi", "#f096ff"),
    50: ("Yapılaşmış alan", "#fa0000"),
    60: ("Çıplak / seyrek bitki", "#b4b4b4"),
    70: ("Kar ve buz", "#f0f0f0"),
    80: ("Kalıcı su", "#0064c8"),
    90: ("Otsu sulak alan", "#0096a0"),
    95: ("Mangrov", "#00cf75"),
    100: ("Yosun ve liken", "#fae6a0"),
}

# GDAL'a: "dosyayı açarken klasörün içeriğini listelemeye çalışma" (S3'te gereksiz ve yavaş)
GDAL_ENV = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="2")


def tile_id(lat: float, lon: float) -> str:
    """Karolar 3°'nin katlarındaki sol-alt köşeyle adlandırılır: (40.1, 29.2) -> N39E027."""
    la, lo = math.floor(lat / 3) * 3, math.floor(lon / 3) * 3
    return f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}"


def tiles_for_bbox(bbox: BBox) -> list[str]:
    ids = []
    for la in range(math.floor(bbox.south / 3) * 3, math.floor((bbox.north - 1e-9) / 3) * 3 + 1, 3):
        for lo in range(math.floor(bbox.west / 3) * 3, math.floor((bbox.east - 1e-9) / 3) * 3 + 1, 3):
            ids.append(tile_id(la, lo))
    return ids


def _bbox_key(bbox: BBox) -> str:
    """Önbellek dosyası adı için bölgeye özgü kısa bir parmak izi."""
    s = f"{bbox.west:.4f},{bbox.south:.4f},{bbox.east:.4f},{bbox.north:.4f}"
    return hashlib.sha1(s.encode()).hexdigest()[:10]


def fetch_crop(bbox: BBox, cache_dir: Path, pad_deg: float = 0.02) -> Path:
    """
    Bölgeyi kaplayan WorldCover parçasını internetten kısmi okumayla al, yerel bir GeoTIFF'e yaz.
    Daha önce alındıysa önbellekten döndür.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / f"worldcover_{_bbox_key(bbox)}.tif"
    if out.exists():
        print(f"  [önbellek] {out.name}")
        return out
    b = (bbox.west - pad_deg, bbox.south - pad_deg, bbox.east + pad_deg, bbox.north + pad_deg)
    parts = []
    with rasterio.Env(**GDAL_ENV):
        for t in tiles_for_bbox(bbox):
            url = URL.format(tile=t)
            print(f"  [kısmi okuma] {t} …", flush=True)
            with rasterio.open(url) as src:
                win = from_bounds(*b, transform=src.transform).round_offsets().round_lengths()
                data = src.read(1, window=win, boundless=True, fill_value=0)
                profile = dict(src.profile) | {"driver": "GTiff", "height": data.shape[0], "width": data.shape[1],
                                         "transform": src.window_transform(win), "compress": "deflate",
                                         "tiled": True, "blockxsize": 256, "blockysize": 256, "nodata": 0}
            part = cache_dir / f"worldcover_{t}_{_bbox_key(bbox)}.part.tif"
            with rasterio.open(part, "w", **profile) as dst:
                dst.write(data, 1)
            parts.append(part)
            print(f"    {data.shape[1]} x {data.shape[0]} piksel alındı ({data.nbytes / 1e6:.1f} MB)")
    if len(parts) == 1:
        parts[0].replace(out)
    else:   # bölge birden çok karoya taşıyorsa parçaları birleştir
        srcs = [rasterio.open(p) for p in parts]
        try:
            mosaic, tr = merge(srcs, bounds=b)
            prof = dict(srcs[0].profile) | {"height": mosaic.shape[1], "width": mosaic.shape[2], "transform": tr}
        finally:
            for s in srcs:
                s.close()
        with rasterio.open(out, "w", **prof) as dst:
            dst.write(mosaic)
        for p in parts:
            p.unlink(missing_ok=True)
    return out


def landcover_on_grid(crop_path: Path, grid: Grid) -> np.ndarray:
    """Kırpılmış WorldCover'ı analiz ızgarasına (UTM, 30 m) çoğunluk yöntemiyle oturt."""
    out = np.zeros(grid.shape, dtype=np.uint8)
    with rasterio.open(crop_path) as src:
        reproject(source=rasterio.band(src, 1), destination=out,
                  src_transform=src.transform, src_crs=src.crs, src_nodata=0,
                  dst_transform=grid.transform, dst_crs=grid.crs, dst_nodata=0,
                  resampling=Resampling.mode)
    return out
