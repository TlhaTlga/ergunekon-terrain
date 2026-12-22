"""
Copernicus DEM indirme.

Copernicus GLO-30, Avrupa Uzay Ajansı'nın dünya genelinde ~30 m çözünürlüklü yükseklik
modeli. AWS üzerinde herkese açık bir "kova"da (S3 bucket) 1°x1°'lik karolar halinde duruyor.
Her karonun adı sol-alt köşesinin enlem/boylamından türetiliyor, örneğin:

  Copernicus_DSM_COG_10_N40_00_E029_00_DEM.tif  ->  40-41°K enlem, 29-30°D boylam

Bu dosya üç iş yapar:
  1) bbox'ı kaplayan karoların adlarını hesaplar,
  2) bu adlardan indirme adreslerini kurar,
  3) indirir ve "önbellek"e (data/raw) koyar; dosya zaten varsa tekrar indirmez.
"""
from __future__ import annotations

import math
import sys
import time
import urllib.request
from pathlib import Path

from .config import BBox

BASE_URL = "https://copernicus-dem-30m.s3.amazonaws.com"


def tile_name(lat_floor: int, lon_floor: int) -> str:
    """Sol-alt köşesi verilen karonun adı. Güney/batı için S/W harfleri kullanılır."""
    ns = "N" if lat_floor >= 0 else "S"
    ew = "E" if lon_floor >= 0 else "W"
    # :02d -> en az 2 basamak (5 -> "05"), :03d -> en az 3 basamak (29 -> "029")
    return f"Copernicus_DSM_COG_10_{ns}{abs(lat_floor):02d}_00_{ew}{abs(lon_floor):03d}_00_DEM"


def tiles_for_bbox(bbox: BBox) -> list[str]:
    """bbox'ın değdiği bütün karolar. Bölge iki karonun sınırına denk gelirse ikisini de döndürür."""
    names = []
    # floor: aşağı yuvarla (40.03 -> 40). Kuzey sınır tam 41.0 ise 41 karosuna gerek yok,
    # bu yüzden üst sınırdan çok küçük bir değer çıkarıyoruz.
    for lat in range(math.floor(bbox.south), math.floor(bbox.north - 1e-9) + 1):
        for lon in range(math.floor(bbox.west), math.floor(bbox.east - 1e-9) + 1):
            names.append(tile_name(lat, lon))
    return names


def tile_url(name: str) -> str:
    # Her karo kendi adını taşıyan bir klasörün içinde, aynı adla duruyor.
    return f"{BASE_URL}/{name}/{name}.tif"


def _download(url: str, dest: Path, retries: int = 3) -> None:
    """Dosyayı parça parça indir, ilerlemeyi göster; yarım kalırsa bozuk dosya bırakma."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ergunekon-terrain/0.1"})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length", 0))
                done = 0
                while chunk := r.read(1 << 20):        # 1 MB'lık parçalar (1 << 20 = 2^20)
                    f.write(chunk)
                    done += len(chunk)
                    if total:
                        sys.stdout.write(f"\r    {done / 1e6:6.1f} / {total / 1e6:.1f} MB")
                        sys.stdout.flush()
            print()
            tmp.replace(dest)                           # indirme bitince tek hamlede gerçek ada taşı
            return
        except Exception as e:  # noqa: BLE001
            print(f"\n    ! deneme {attempt} başarısız: {e}")
            time.sleep(2 ** attempt)                    # üstel geri çekilme: 2, 4, 8 sn
    raise RuntimeError(f"İndirilemedi: {url}")


def download_tiles(bbox: BBox, raw_dir: Path) -> list[Path]:
    """bbox için gereken karoları indir (önbellekte varsa atla), yerel yollarını döndür."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in tiles_for_bbox(bbox):
        dest = raw_dir / f"{name}.tif"
        if dest.exists() and dest.stat().st_size > 0:
            print(f"  [önbellek] {name}")
        else:
            print(f"  [indiriliyor] {name}")
            _download(tile_url(name), dest)
        paths.append(dest)
    return paths
