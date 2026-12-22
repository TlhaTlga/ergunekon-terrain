"""
Gerçek hareket verisi: OpenStreetMap'e gönüllülerin yüklediği açık GPS izleri.

NEDEN?
  Modelimiz "şu eğimde, şu zeminde insan şu hızda yürür" diyor. Bunu bir şeyle karşılaştırmadan
  doğru olup olmadığını bilemeyiz. OSM, insanların harita çizerken kullandığı GPS kayıtlarını
  herkese açık tutuyor ve bir harita kutusu (bbox) verince içindeki noktaları döndürüyor:

      GET https://api.openstreetmap.org/api/0.6/trackpoints?bbox=batı,güney,doğu,kuzey&page=0

  Her sayfa en fazla 5000 nokta. Bölgeyi ~5 km'lik karelere bölüp her kareyi ayrı soruyoruz (bkz. _tiles).

GİZLİLİK VE SINIR
  Kullanıcı izini yüklerken görünürlüğünü seçiyor. Sadece "trackable/identifiable" izler ZAMAN
  bilgisiyle ve sıralı gelir; diğerleri karışık sırada tek tek noktalardır. Hız hesaplamak için
  zaman şart, bu yüzden sadece zamanlı izleri kullanıyoruz. Kimin yüklediğiyle ilgilenmiyoruz.

ÇIKTI
  [{"points": [[enlem, boylam, unix_saniye], ...]}, ...]   → data/raw/gps_<bölge>.json (önbellek)
"""
from __future__ import annotations

import json
import math
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import numpy as np

from ..config import BBox

API = "https://api.openstreetmap.org/api/0.6/trackpoints"
HEADERS = {"User-Agent": "ergunekon-terrain/0.3 (ogrenci portfoy projesi)"}
PAGE_SIZE = 5000
TILE_DEG = 0.06          # kare kenarı (derece, ~5-6 km); API sınırı 0,25 derece kare


def _parse_time(s: str) -> float:
    """'2019-06-26T14:27:58Z' → unix saniye."""
    return datetime.fromisoformat(s.strip().replace("Z", "+00:00")).timestamp()


def parse_gpx(text: str) -> tuple[list[list[list[float]]], int]:
    """
    Bir API sayfasını çöz. Dönüş: (zamanlı iz parçaları, sayfadaki toplam nokta sayısı).
    GPX bir XML; ad alanlarını ({...}trk) yok saymak için '{*}' kullanıyoruz.
    """
    root = ET.fromstring(text)
    tracks, total = [], 0
    for seg in root.iterfind(".//{*}trkseg"):        # iterfind '{*}' jokerini destekler, iter desteklemez
        pts = []
        for p in seg.iterfind("{*}trkpt"):
            total += 1
            t = p.find("{*}time")
            if t is not None and t.text:
                pts.append([float(p.get("lat")), float(p.get("lon")), _parse_time(t.text)])
        if len(pts) >= 2:
            tracks.append(pts)
    return tracks, total


def _tiles(bbox: BBox, tile_deg: float = TILE_DEG) -> list[tuple[float, float, float, float]]:
    """
    Alanı küçük karelere böl. Neden küçük? API bir kutudaki izleri EN YENİDEN eskiye sıralar ve sayfa
    sayısını biz sınırlıyoruz. Büyük kutuda şehirdeki yüzlerce araç izi ilk sayfaları doldurur, dağdaki
    birkaç yürüyüş izi sıraya hiç giremez. Her kareyi ayrı sorunca seyrek bölgeler de temsil edilir.
    """
    nx = max(1, math.ceil((bbox.east - bbox.west) / tile_deg))
    ny = max(1, math.ceil((bbox.north - bbox.south) / tile_deg))
    xs, ys = np.linspace(bbox.west, bbox.east, nx + 1), np.linspace(bbox.south, bbox.north, ny + 1)
    return [(xs[i], ys[j], xs[i + 1], ys[j + 1]) for i in range(nx) for j in range(ny)]


def fetch_traces(bbox: BBox, cache: Path, max_pages: int = 4) -> list[dict]:
    """Bölgedeki zamanlı GPS izlerini indir (önbellek varsa oradan). max_pages: KARE başına sayfa sınırı."""
    if cache.exists():
        print(f"  [önbellek] {cache.name}")
        return json.loads(cache.read_text(encoding="utf-8"))
    tracks, raw = [], 0
    tiles = _tiles(bbox)
    for ti, (w, s, e, n) in enumerate(tiles):
        print(f"    kare {ti + 1}/{len(tiles)}", end="", flush=True)
        for page in range(max_pages):
            url = f"{API}?bbox={w:.5f},{s:.5f},{e:.5f},{n:.5f}&page={page}"
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=90) as r:
                        text = r.read().decode("utf-8")
                    break
                except Exception as ex:                       # ağ hatası: biraz bekleyip tekrar dene
                    if attempt == 2:
                        raise
                    print(f"    tekrar deneniyor ({ex})", flush=True)
                    time.sleep(5 * (attempt + 1))
            t, total = parse_gpx(text)
            tracks += t
            raw += total
            print(f" · {total}", end="", flush=True)
            if total < PAGE_SIZE:
                break
            time.sleep(1.0)                                   # OSM sunucusuna nazik ol
        print(flush=True)
    out = [{"points": t} for t in tracks]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out), encoding="utf-8")
    print(f"  toplam {raw} nokta, {len(out)} zamanlı iz parçası")
    return out
