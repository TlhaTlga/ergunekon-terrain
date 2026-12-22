"""
Bölge ayarları.

Bir analizin "neyi" hesaplayacağı kodun içine gömülmez, bir ayar dosyasında durur
(config/uludag.json). Böylece aynı kod başka bir bölge için hiç değişmeden çalışır:
sadece yeni bir JSON dosyası yazarsın. Buna "kodu veriden ayırmak" denir.

Bu dosya JSON'u okuyup tipleri belli, değiştirilemeyen (frozen) Python nesnelerine çevirir.
Neden sözlük (dict) olarak bırakmıyoruz? Çünkü cfg["obsrever"] gibi bir yazım hatası
programın ortasında patlar; cfg.observer ise editörde anında altı çizilir ve otomatik tamamlanır.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BBox:
    """Coğrafi sınırlar, derece cinsinden (WGS84: GPS'in kullandığı enlem/boylam sistemi)."""
    west: float   # en batı boylam
    south: float  # en güney enlem
    east: float   # en doğu boylam
    north: float  # en kuzey enlem

    def center(self) -> tuple[float, float]:
        """Kutunun merkezi (boylam, enlem). UTM bölgesini seçerken kullanacağız."""
        return (self.west + self.east) / 2, (self.south + self.north) / 2


@dataclass(frozen=True)
class Observer:
    """Görüş analizinde gözlemcinin durduğu nokta."""
    lat: float
    lon: float
    height_m: float                 # gözün yerden yüksekliği (ayakta bir insan ~1.7 m)
    snap_to_highest_within_m: float # verilen noktanın çevresindeki en yüksek hücreye "yapış" (0 = yapışma)


@dataclass(frozen=True)
class ViewshedSettings:
    max_distance_m: float   # bu mesafeden ötesine bakılmaz
    target_height_m: float  # hedefin yerden yüksekliği (0 = zeminin kendisi görünüyor mu?)


@dataclass(frozen=True)
class RegionConfig:
    name: str
    title: str
    bbox: BBox
    resolution_m: float     # çıktı ızgarasında bir hücrenin kenarı (metre)
    observer: Observer
    viewshed: ViewshedSettings


def load_config(path: str | Path) -> RegionConfig:
    """JSON dosyasını oku, iç içe sözlükleri yukarıdaki sınıflara dönüştür."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    cfg = RegionConfig(
        name=raw["name"],
        title=raw["title"],
        bbox=BBox(**raw["bbox"]),                     # **: sözlüğün anahtarlarını parametre olarak ver
        resolution_m=float(raw["resolution_m"]),
        observer=Observer(**raw["observer"]),
        viewshed=ViewshedSettings(**raw["viewshed"]),
    )
    b = cfg.bbox
    # Erken doğrulama: yanlış ayarı 10 dakikalık bir indirmeden SONRA değil, şimdi yakala.
    if not (b.west < b.east and b.south < b.north):
        raise ValueError(f"bbox ters çevrilmiş görünüyor: {b}")
    if not (b.south <= cfg.observer.lat <= b.north and b.west <= cfg.observer.lon <= b.east):
        raise ValueError("Gözlemci noktası bbox'ın dışında.")
    return cfg
