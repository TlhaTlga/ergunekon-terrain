"""
Yollar ve akarsular: OpenStreetMap (Overpass API).

OpenStreetMap gönüllülerin çizdiği açık bir dünya haritası. Yollar ve nehirler orada VEKTÖR olarak
durur: noktalardan oluşan çizgiler (bir yol = enlem/boylam noktaları listesi). Bizim analizimiz ise
RASTER (ızgara). Bu dosya ikisini birleştirir:

  1) Overpass API'ye "bu kutunun içindeki yolları ve akarsuları ver" diye bir sorgu gönderir.
  2) Gelen çizgileri UTM koordinatlarına çevirir.
  3) "Rasterleştirir": her çizginin değdiği hücreleri işaretler (bir çizgiyi ızgaraya boyamak gibi).

Overpass ücretsiz ve paylaşımlı bir servis; nazik kullanmak gerekiyor. Bu yüzden cevabı bir kez
indirip önbelleğe (data/raw/osm_<bölge>.json) kaydediyoruz.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from rasterio.features import rasterize
from rasterio.warp import transform_geom

from ..config import BBox
from ..grid import Grid

# Overpass sunucuları (OSM wiki'deki kamuya açık kopyalar). Hepsi AYNI OpenStreetMap verisini sunar; yalnız makine
# farklı. Ana sunucu yoğunken "502 Bad Gateway" verebiliyor (2026-12-07'de birkaç saat boyunca öyleydi): o zaman
# sıradakine geçiyoruz. Sıra önemli: önce ana sunucu, aynalar yedek.
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]


def _overpass(query: str, what: str, timeout: int, retries: int = 3) -> dict:
    """
    Overpass sorgusunu gönder; bir sunucu hata verirse hemen SIRADAKİ sunucuyu dene.
    Bütün sunucular bir turda başarısız olursa biraz bekle (10, 20 sn …) ve baştan yeni tur.
    Neden önce bekleyip aynı sunucuyu denemiyoruz? 502/504 genelde dakikalarca süren bir yoğunluk; aynı sunucuyu
    10 sn sonra denemek çoğu zaman yine hata verir. Başka bir sunucu ise o an büyük ihtimalle boştur.
    """
    body = urllib.parse.urlencode({"data": query}).encode()
    for attempt in range(1, retries + 1):
        for url in OVERPASS_URLS:
            host = urllib.parse.urlparse(url).netloc
            try:
                print(f"  [Overpass] {what} isteniyor: {host} (tur {attempt}) …", flush=True)
                req = urllib.request.Request(url, data=body,
                                             headers={"User-Agent": "ergunekon-terrain/0.3 (ogrenci projesi)"})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.loads(r.read().decode("utf-8"))
            except Exception as ex:  # noqa: BLE001
                print(f"    ! {host} başarısız: {ex}")
        time.sleep(10 * attempt)       # bütün sunucular yoğun: biraz daha uzun bekle
    raise RuntimeError(f"Overpass'tan {what} alınamadı ({len(OVERPASS_URLS)} sunucu, {retries} tur). "
                       "Biraz sonra tekrar dene.")

# Yol sınıfları: sayı büyüdükçe yol küçülür. 0 = yol yok.
# Eskiden 1 = "Ana yol" otoyolu (motorway, trunk) ve şehir içi ana caddeyi (primary) birlikte tutuyordu, ikisine de
# aynı hız veriliyordu. GPS izleri iki bölgede (Uludağ, Ankara doğusu) bunun yanlış olduğunu gösterdi: model otoyolda
# yavaş, primary'de ~%35 fazla hızlıydı (docs/04 §9). Bu yüzden primary kendi sınıfına ayrıldı (§10). Sonra otoyol
# (motorway) ile devlet yolu (trunk) da ayrıldı: GPS'te otoyol ikisinden de belirgin hızlı (§12).
ROAD_CLASSES = {
    1: ("Otoyol", {"motorway", "motorway_link"}),
    2: ("Devlet yolu", {"trunk", "trunk_link"}),
    3: ("Ana cadde", {"primary", "primary_link"}),
    4: ("Bağlantı yolu", {"secondary", "secondary_link", "tertiary", "tertiary_link"}),
    5: ("Yerel yol", {"residential", "unclassified", "living_street", "service", "road"}),
    6: ("Toprak yol", {"track"}),
    7: ("Patika", {"path", "footway", "bridleway", "steps", "cycleway", "pedestrian"}),
}
# Sık kullanılan sınıf numaraları: kodda sayı yazmak yerine bunları kullan (sınıf eklenince tek yer değişsin)
TRACK = 6                                   # toprak yol
FOOTPATH = 7                                # patika: araç için yol sayılmaz
LOCAL = 5                                   # yerel yol: bundan küçük ve eşit kodlar "araçla gidilen asfalt" sayılır
# Akarsular: 1 = nehir/kanal (geçilmez, köprü hariç), 2 = dere (yavaşlatır)
WATER_CLASSES = {1: ("Nehir / kanal", {"river", "canal"}), 2: ("Dere", {"stream"})}


def fetch_osm(bbox: BBox, cache: Path, retries: int = 3) -> dict:
    """Bölgedeki yolları ve akarsuları Overpass'tan al (önbellekte varsa oradan oku)."""
    if cache.exists():
        print(f"  [önbellek] {cache.name}")
        return json.loads(cache.read_text(encoding="utf-8"))
    s, w, n, e = bbox.south, bbox.west, bbox.north, bbox.east
    # Overpass sorgu dili: "highway etiketi olan bütün yolları ve şu türdeki akarsuları, geometrileriyle ver"
    query = (f'[out:json][timeout:120];('
             f'way["highway"]({s},{w},{n},{e});'
             f'way["waterway"~"^(river|stream|canal)$"]({s},{w},{n},{e});'
             f');out tags geom;')
    data = _overpass(query, "yollar ve akarsular", timeout=180, retries=retries)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data), encoding="utf-8")
    print(f"    {len(data.get('elements', []))} çizgi alındı")
    return data


def _classify(tags: dict, table: dict[int, tuple[str, set[str]]], key: str) -> int:
    v = tags.get(key)
    for code, (_, values) in table.items():
        if v in values:
            return code
    return 0


def _lines(osm: dict, key: str, table) -> list[tuple[dict, int]]:
    """Overpass cevabından (GeoJSON çizgisi, sınıf kodu) çiftleri üret."""
    out = []
    for el in osm.get("elements", []):
        if el.get("type") != "way" or "geometry" not in el:
            continue
        code = _classify(el.get("tags", {}), table, key)
        if code:
            coords = [(p["lon"], p["lat"]) for p in el["geometry"]]   # GeoJSON sırası: (boylam, enlem)
            if len(coords) >= 2:
                out.append(({"type": "LineString", "coordinates": coords}, code))
    return out


def _burn(lines: list[tuple[dict, int]], grid: Grid, priority_high_first: bool = True) -> np.ndarray:
    """
    Çizgileri ızgaraya boya. Aynı hücreden iki yol geçerse "daha önemli" olan kalsın diye,
    önemsizden önemliye doğru sırayla boyuyoruz: sonradan boyanan üstte kalır.
    all_touched=True: çizginin dokunduğu her hücre işaretlenir (ince yollar kaybolmasın).
    """
    if not lines:
        return np.zeros(grid.shape, dtype=np.uint8)
    lines = sorted(lines, key=lambda x: -x[1] if priority_high_first else x[1])   # 5,4,3,2,1 sırasıyla
    shapes = [(transform_geom("EPSG:4326", grid.crs, g), code) for g, code in lines]
    return rasterize(shapes, out_shape=grid.shape, transform=grid.transform, fill=0,
                     all_touched=True, dtype="uint8")


def roads_on_grid(osm: dict, grid: Grid) -> np.ndarray:
    return _burn(_lines(osm, "highway", ROAD_CLASSES), grid)


def waterways_on_grid(osm: dict, grid: Grid) -> np.ndarray:
    return _burn(_lines(osm, "waterway", WATER_CLASSES), grid)


def road_lines_utm(osm: dict, grid: Grid) -> list[tuple[np.ndarray, int]]:
    """
    Yol çizgilerini ızgaranın koordinat sisteminde (UTM metre) köşe dizileri olarak ver.
    roadgrade.road_grade_raster bunlarla yol boyunca eğim ölçer. Dönüş: [(köşeler (N, 2), sınıf)].
    """
    out = []
    for g, code in _lines(osm, "highway", ROAD_CLASSES):
        utm = transform_geom("EPSG:4326", grid.crs, g)          # (boylam, enlem) → (x, y) metre
        out.append((np.asarray(utm["coordinates"], dtype=float), code))
    return out


# Etiketi olmadığında da tek yönlü sayılan yollar (OSM kuralı): otoyol, otoyol bağlantısı, döner kavşak.
IMPLIED_ONEWAY = {"motorway", "motorway_link"}


def oneway_of(tags: dict) -> int:
    """
    Yolun yönü: +1 = yalnız çizim yönünde, −1 = yalnız tersine, 0 = iki yönlü.
    OSM'de "oneway=yes" yolun noktalarının SIRASI yönünde gidilir demek; "oneway=-1" tersi.
    Etiket yoksa: otoyol ve döner kavşak (junction=roundabout) tek yönlü kabul edilir, gerisi iki yönlü.
    """
    v = str(tags.get("oneway", "")).lower()
    if v in ("yes", "true", "1"):
        return 1
    if v in ("-1", "reverse"):
        return -1
    if v in ("no", "false", "0"):
        return 0
    if tags.get("highway") in IMPLIED_ONEWAY or tags.get("junction") in ("roundabout", "circular"):
        return 1
    return 0


def road_ways_utm(osm: dict, grid: Grid) -> list[dict]:
    """
    Yol GRAFI için yollar (terrain/analysis/roadnet.py kullanır). road_lines_utm'den farkı: her yolun
      - köşe noktalarının KİMLİĞİNİ (enlem, boylam; 7 basamağa yuvarlanmış) ve
      - yönünü (oneway_of) de taşır.
    Neden kimlik? OSM'de iki yol gerçekten birleşiyorsa AYNI noktayı (düğümü) paylaşır; bu yüzden ortak noktası aynı
    koordinatta durur. Köprü alttaki yolla, bulvarın gidiş şeridi dönüş şeridiyle nokta paylaşmaz. Grafta bağlantıyı
    "aynı koordinat = aynı düğüm" kuralıyla kuruyoruz. (Overpass "out geom" düğüm numaralarını vermiyor, koordinatı veriyor.)
    Dönüş: [{"xy": (N, 2) UTM metre, "keys": [(enlem, boylam), ...], "code": 1..5, "oneway": −1/0/+1, "name": str}]
    """
    out = []
    for el in osm.get("elements", []):
        if el.get("type") != "way" or "geometry" not in el:
            continue
        tags = el.get("tags", {})
        code = _classify(tags, ROAD_CLASSES, "highway")
        if not code or len(el["geometry"]) < 2:
            continue
        coords = [(p["lon"], p["lat"]) for p in el["geometry"]]
        utm = transform_geom("EPSG:4326", grid.crs, {"type": "LineString", "coordinates": coords})
        out.append({"xy": np.asarray(utm["coordinates"], dtype=float),
                    "keys": [(round(p["lat"], 7), round(p["lon"], 7)) for p in el["geometry"]],
                    "code": code, "oneway": oneway_of(tags), "name": tags.get("name", "")})
    return out


# ---------------------------------------------------------------------------------------------------------------
# Binalar: Overpass'tan ham indirme. Çözümleme, yükseklik ve ızgaraya boyama terrain/sources/buildings.py'de
# (orada Overture birincil kaynak, bu fonksiyon yedek yol).
# ---------------------------------------------------------------------------------------------------------------
def fetch_buildings(bbox: BBox, cache: Path, retries: int = 3) -> dict:
    """
    Bölgedeki binaları Overpass'tan al. Yollardan AYRI bir sorgu ve ayrı önbellek dosyası:
    böylece eski yol önbellekleri geçerli kalır, bina istemeyen 30 m modu bunu hiç indirmez.
    Not: yalnızca tek parça (way) binalar alınır; avlulu büyük yapılar (multipolygon ilişkisi) atlanır.
    """
    if cache.exists():
        print(f"  [önbellek] {cache.name}")
        return json.loads(cache.read_text(encoding="utf-8"))
    s, w, n, e = bbox.south, bbox.west, bbox.north, bbox.east
    query = f'[out:json][timeout:180];way["building"]({s},{w},{n},{e});out tags geom;'
    data = _overpass(query, "binalar", timeout=240, retries=retries)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data), encoding="utf-8")
    print(f"    {len(data.get('elements', []))} bina alındı")
    return data
