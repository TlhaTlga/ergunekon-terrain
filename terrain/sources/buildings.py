"""
Binalar: nereden geliyor, ne kadar güvenilir?                    (paket: terrain.sources, modül: buildings)

BU DOSYAYI OKUMADAN ÖNCE BİLMEN GEREKEN ÜÇ ŞEY
  1) Vektör ve raster. Bir bina haritada iki şekilde tutulabilir:
       - VEKTÖR: köşe noktalarının listesi. "Bu bina şu 4 noktayla çevrili bir dörtgen." Kesin ama hesap
         yapması zor: "şu nokta binanın içinde mi?" sorusu her seferinde geometri hesabı ister.
       - RASTER: ızgara. Alanı 10 m × 10 m hücrelere böler, her hücreye "bina var / yok" yazarız. Kaba ama
         rota algoritması (A*) tam bunu ister: her hücre bir düğüm, "bu hücreye girilebilir mi?" tek bir
         dizi okuması.
     Kaynaklardan binalar VEKTÖR gelir; bu dosyanın asıl işi onları RASTER'a çevirmek (rasterleştirmek).

  2) İki koordinat sistemi.
       - Enlem/boylam (derece). Adı EPSG:4326 (WGS84). Bütün kaynaklar bu sistemde verir. Sorun: bir derece
         her yerde aynı uzunlukta değildir. 1° enlem her yerde ≈ 111 km; ama 1° boylam = 111 km × cos(enlem).
         Ankara'da (enlem ≈ 40°): 111 × cos 40° ≈ 85 km. Yani derece cinsinden "kare" bir hücre yerde
         dikdörtgendir; mesafe hesabı bozulur.
       - UTM (metre). Dünyayı 6°'lik dilimlere bölüp her dilimi düz bir kâğıda açar. Dilimin içinde x ve y
         doğrudan metredir, Pisagor çalışır. Bizim ızgaramız UTM'de (terrain/grid.py dilimi kendisi seçer).
     O yüzden her binayı önce enlem/boylamdan UTM'ye çeviriyoruz (transform_geom), sonra ızgaraya boyuyoruz.

  3) GeoJSON çokgeni. Bir bina şöyle yazılır:
         {"type": "Polygon", "coordinates": [ dış_halka, delik_1, delik_2, ... ]}
     Her halka [boylam, enlem] noktalarının listesidir (DİKKAT: önce boylam, sonra enlem) ve KAPALIDIR:
     son nokta ilk noktanın tekrarıdır. Dörtgen bir ev 5 noktayla yazılır: A, B, C, D, A.
     İlk halka binanın dış duvarı; sonrakiler delik (ör. avlu). "MultiPolygon" ise birden çok parçalı bina:
     {"type": "MultiPolygon", "coordinates": [ çokgen_1, çokgen_2, ... ]}, her çokgen yukarıdaki gibi.

SORUN
  OpenStreetMap'te binaları gönüllüler çizer; Türkiye'nin pek çok yerinde çizilmemiştir. Hasanoğlan'da (Ankara)
  OSM'de 73 bina vardı, uydu görüntüsünde ise yüzlerce ev görünüyordu. Çizilmemiş bir ev modelde "yok" demektir:
  yaya rotası evin içinden geçebilir.

ÇÖZÜM: OVERTURE MAPS
  Overture, birkaç açık bina kaynağını tek veri setinde birleştirir (ODbL lisansı):
    - OpenStreetMap: insan çizimi, önceliği en yüksek.
    - Microsoft ML Buildings: bilgisayar uydu fotoğrafına bakıp binaları kendisi bulmuş. Yöntemin özü:
      bir derin sinir ağı fotoğraftaki HER PİKSEL için "bu piksel bina mı?" diye karar verir (buna
      "anlamsal bölütleme", semantic segmentation denir). Sonra yan yana "bina" piksellerinden oluşan
      lekelerin kenarı çizilip düzgün bir çokgene çevrilir. İnsan bakmadan, milyonlarca bina için.
    - Esri Community Maps ve başka kaynaklar.
  Aynı binayı iki kaynak da biliyorsa (iki çokgen üst üste biniyorsa) Overture yalnızca birini tutar, OSM'yi.
  Bu "birleştirme" (conflation) işini bizim yapmamız gerekmiyor.
  İndirme kutuya göre yapılır, yani dünyanın her yerinde aynı kod çalışır.
  Overture'a ulaşılamazsa eski yola döneriz: binaları doğrudan Overpass'tan (yalnız OSM) isteriz.

HER BİNA İÇİN İKİ DÜRÜSTLÜK BİLGİSİ
  1) kind: "osm" (insan çizdi), "ml" (yapay zekâ tahmini) ya da "diger" (başka bir kaynak). ML binaları bazen
     yanlıştır: tarladaki bir konteyneri ya da aracı bina sanabilir, fotoğraf çekildikten sonra yapılmış evi
     bilemez. Yine de "geçilmez" sayıyoruz: evin içinden geçen bir rota, olmayan bir kutunun etrafından
     dolaşan rotadan daha kötü bir hatadır. Ama 3D sayfada ayrı renkte gösteriyoruz.
  2) measured: yükseklik ölçülmüş mü (yükseklik ya da kat sayısı yazılmış), yoksa tahmin mi (6 m varsayım).
     Türkiye'de neredeyse hiçbir binanın yüksekliği yazılı değil. Binalar görüş hesabına bu tahminle girer;
     belirsizlik görüşte ayrı bir sınıf olarak gösterilir (terrain/analysis/viewshed.py, 6. bölüm).
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rasterio.features import rasterize
from rasterio.warp import transform_geom

from ..config import BBox
from ..grid import Grid
from . import osm

DEFAULT_BUILDING_M = 6.0          # yüksekliği bilinmeyen bina için varsayım: ~2 katlı bir ev
LEVEL_M = 3.0                     # bir kat ≈ 3 m (döşeme + tavan arası dahil kaba bir ortalama)
ML_DATASETS = ("ML", "Open Buildings")   # kaynak adında bunlardan biri geçiyorsa o bina yapay zekâ tahminidir


# @dataclass: Python'a "bu sınıf sadece veri taşıyor" demek. __init__ (kurucu), yazdırma ve karşılaştırma
# fonksiyonlarını Python kendisi yazar. Building(geometry=..., height_m=6.0, ...) diye oluşturulur.
@dataclass
class Building:
    """Tek bina. geometry: enlem/boylamda GeoJSON çokgeni (Polygon ya da MultiPolygon)."""
    geometry: dict
    height_m: float
    measured: bool                # True: yükseklik ölçülmüş (yükseklik ya da kat sayısı yazılı); False: 6 m tahmin
    kind: str                     # "osm" | "ml" | "diger"
    dataset: str = ""             # kaynağın tam adı (ör. "Microsoft ML Buildings"); boş bırakılabilir


# ---------------------------------------------------------------------------------------------------------------
# Yükseklik ve kaynak türü
# ---------------------------------------------------------------------------------------------------------------
def _number(v) -> float | None:
    """
    Gelen değeri sayıya çevir. Kaynaklar yüksekliği farklı biçimlerde yazar:
    OSM'de elle yazılmış metin ("12 m", "12,5"), Overture'da gerçek sayı (12.0).
    '12 m' → 12.0, '12,5' → 12.5, 12 → 12.0. Anlaşılmıyorsa ya da 0/negatifse None ("bilgi yok").
    """
    if v is None:
        return None
    try:
        # str(): sayı da gelse metne çevir, böylece hepsini aynı yoldan geçiririz.
        # "m" harfini at, Türkçe ondalık virgülü noktaya çevir (float() sadece noktayı anlar), boşlukları kırp.
        x = float(str(v).replace("m", "").replace(",", ".").strip())
    except ValueError:
        return None                       # "yaklaşık 3 kat" gibi sayıya çevrilemeyen metin
    return x if x > 0 else None           # 0 m ya da eksi yükseklik fiziksel olarak anlamsız: bilgi yok say


def height_from(height, levels) -> tuple[float, bool]:
    """
    Binanın yüksekliği (metre) ve bunun ölçülmüş mü tahmin mi olduğu.

    Sıra, bilginin güvenilirliğine göre:
      1) Yükseklik yazılmışsa onu kullan.                    (en iyisi)
      2) Yoksa kat sayısı × 3 m. Ör: 5 kat → 15 m.            (iyi bir yaklaşım; zemin kat ve çatı farkı hariç)
      3) O da yoksa 6 m, ama "tahmin" diye işaretle.          (hiç bilgi yok)
    Dönüş bir ikili (tuple): (yükseklik, ölçülmüş_mü). İkinci değer sayesinde 3D sayfa ve görüş hesabı,
    hangi yüksekliğe güvenebileceğini bilir.
    """
    h = _number(height)
    if h is not None:
        return h, True
    n = _number(levels)
    if n is not None:
        return n * LEVEL_M, True
    return DEFAULT_BUILDING_M, False


def building_height(tags: dict) -> tuple[float, bool]:
    """
    OSM etiketlerinden yükseklik. OSM'de her nesnenin "etiketleri" (tags) vardır: anahtar = değer çiftleri,
    ör. {"building": "yes", "building:levels": "4"}. Yükseklik "height", kat sayısı "building:levels" anahtarında.
    """
    return height_from(tags.get("height"), tags.get("building:levels"))   # .get(): anahtar yoksa None döner, hata vermez


def kind_of(dataset: str) -> str:
    """Kaynak adından tür: "OpenStreetMap" → "osm", adında ML / Open Buildings geçen → "ml", başka → "diger"."""
    if dataset == "OpenStreetMap":
        return "osm"
    # any(...): parantezin içindeki koşullardan EN AZ BİRİ doğruysa True.
    # Burada: "ML" ya da "Open Buildings" kelimesi kaynak adının içinde geçiyor mu?
    if any(k in dataset for k in ML_DATASETS):
        return "ml"
    return "diger"


# ---------------------------------------------------------------------------------------------------------------
# Overture
#
# Overture verisi nerede duruyor? Amazon'un bulut depolama servisinde (S3), "Parquet" dosyaları olarak.
#   - Parquet SÜTUN düzenli bir dosya biçimidir. Bir CSV'de veri satır satır yazılır: bina 1'in her şeyi,
#     sonra bina 2'nin her şeyi... Parquet'te ise önce bütün binaların "geometry" sütunu, sonra bütün
#     "height" sütunu... Faydası: sadece ihtiyacın olan sütunları okursun.
#   - Ayrıca dosya "satır gruplarına" bölünür ve her grubun başında özet bilgi durur: "bu gruptaki binaların
#     boylamı en az şu, en çok şu". Böylece bütün dünyanın binalarını (yüzlerce GB) indirmeden, kutumuza
#     değmeyen grupları hiç okumadan atlayabiliriz.
#
# "Kutuma değiyor mu?" testi (overturemaps paketi bunu yapıyor, matematiği basit):
#   İki aralık [a1, a2] ve [b1, b2] ancak ve ancak  a1 < b2  VE  a2 > b1  ise çakışır.
#   Örnek: [3, 5] ve [4, 9] → 3 < 9 ve 5 > 4 → çakışır.   [3, 5] ve [6, 9] → 5 > 6 yanlış → çakışmaz.
#   İki dikdörtgen ise ancak ve ancak hem doğu-batı aralıkları HEM kuzey-güney aralıkları çakışıyorsa çakışır.
#   Her binanın Overture'da hazır bir "bbox" sütunu (kendi çevreleyen kutusu) var; test ona uygulanıyor.
#   Sonuç: kutuya DEĞEN bütün binalar gelir, kenardan taşanlar da. Onları aşağıda inside() ayıklıyor.
# ---------------------------------------------------------------------------------------------------------------
def download_overture(bbox: BBox) -> dict:
    """
    Overture'dan kutunun binalarını indir; GeoJSON FeatureCollection döndür.
    FeatureCollection = "nesne listesi" demek: {"type": "FeatureCollection", "features": [bina1, bina2, ...]}.
    Her "Feature" bir geometri (çokgen) ve özelliklerden (properties: kaynak, yükseklik...) oluşur.
    """
    # İçe aktarmayı fonksiyonun içinde yapıyoruz: overturemaps ve shapely ağır paketler. Böylece sadece bina
    # indirileceği zaman yüklenirler; testler ve arazi modu onları hiç yüklemez.
    import shapely
    from overturemaps import core

    # Overture verisini ayda bir yeni "sürüm" (release) olarak yayınlıyor. Hangi sürümü kullandığımızı
    # meta.json'a yazacağız: sonuçları tekrar üretmek isteyen biri aynı veriyi bulabilsin (bilimsel tekrarlanabilirlik).
    release = core.get_latest_release()
    reader = core.record_batch_reader("building", bbox=(bbox.west, bbox.south, bbox.east, bbox.north),
                                      release=release)   # kutu sırası: batı, güney, doğu, kuzey (min x, min y, max x, max y)
    feats = []
    # Veri tek seferde değil, "batch" denen parçalar hâlinde akar (bellek dolmasın diye). reader bazen None
    # dönebilir; "reader or []" o durumda boş listeyi döndürür, döngü hiç çalışmaz.
    for batch in reader or []:
        for row in batch.to_pylist():                     # her satır bir bina: {"geometry": ..., "height": ...}
            # Geometri "WKB" (Well-Known Binary) biçiminde gelir: çokgenin ikili (byte) kodlanmış hâli.
            # İçinde sırasıyla şunlar var: bayt sırası, geometri türü (3 = Polygon), halka sayısı, her halkanın
            # nokta sayısı ve noktaların 8 baytlık ondalık sayı (double) olarak x, y değerleri. Metin yerine
            # ikili yazmak hem yer kazandırır hem okuması hızlıdır. shapely bunu çözüp bir çokgen nesnesi yapar,
            # mapping() de o nesneyi GeoJSON sözlüğüne çevirir.
            geom = shapely.from_wkb(row["geometry"])
            feats.append({"type": "Feature", "geometry": shapely.geometry.mapping(geom),
                          "properties": {"sources": row.get("sources"), "height": row.get("height"),
                                         "num_floors": row.get("num_floors"),
                                         "is_underground": row.get("is_underground")}})   # yalnız kullandığımız sütunlar
    return {"type": "FeatureCollection", "release": release, "features": feats}


def fetch_overture(bbox: BBox, cache: Path, retries: int = 3) -> dict:
    """
    Overture binalarını getir. Önce önbelleğe (diskteki dosyaya) bak; yoksa indir ve kaydet.
    Önbellek neden? Aynı alanı ikinci açışta internete hiç çıkmadan, saniyeler içinde hazırlamak için.
    """
    if cache.exists():
        print(f"  [önbellek] {cache.name}")
        return json.loads(cache.read_text(encoding="utf-8"))
    # Ağ işlemleri bazen geçici olarak başarısız olur (sunucu meşgul, bağlantı koptu). Hemen vazgeçmek yerine
    # birkaç kez deneriz ve denemeler arasında giderek daha uzun bekleriz: 5, 10, 15 sn. Sunucu zaten
    # yoğunsa, ona hemen tekrar yüklenmek durumu kötüleştirir; beklemek hem bize hem ona iyi gelir.
    for attempt in range(1, retries + 1):                 # range(1, 4) → 1, 2, 3
        try:
            print(f"  [Overture] binalar isteniyor (deneme {attempt}) …", flush=True)
            data = download_overture(bbox)
            cache.parent.mkdir(parents=True, exist_ok=True)       # klasör yoksa oluştur (varsa hata verme)
            # Önce geçici dosyaya yaz, sonra tek hamlede adını değiştir (os.replace "atomik"tir: dosya ya hiç yoktur
            # ya tamdır). Neden? Süre sınırı dolunca bu indirme arka planda bitebilir (_with_limit); servis de
            # "yeni bina verisi hazır mı?" diye dosyanın VARLIĞINA bakıyor. Yarım yazılmış dosyayı hazır sanmasın.
            tmp = cache.with_name(cache.name + ".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, cache)
            print(f"    {len(data['features'])} bina alındı (sürüm {data['release']})")
            return data
        except Exception as ex:  # noqa: BLE001
            print(f"    ! başarısız: {ex}")
            time.sleep(5 * attempt)
    raise RuntimeError("Overture'dan bina verisi alınamadı.")     # üç deneme de olmadı: çağırana haber ver


def parse_overture(data: dict) -> list[Building]:
    """
    Overture'un GeoJSON'unu Building listesine çevir.
    Yer altı yapıları (otopark, metro istasyonu...) atlanır: onların üstünden yürünebilir, yüzeyde engel değiller.
    """
    out = []
    for f in data.get("features", []):
        p = f.get("properties") or {}                     # "or {}": alan yoksa ya da None ise boş sözlük kullan
        g = f.get("geometry") or {}
        if p.get("is_underground") or g.get("type") not in ("Polygon", "MultiPolygon"):
            continue                                      # yer altında, ya da alanı olmayan bir şekil (nokta, çizgi)
        # "sources" bir liste: bir binanın bilgisi birden çok kaynaktan gelebilir. Overture'da listenin İLK
        # elemanı binanın şeklinin (tabanının) geldiği kaynaktır; sonrakiler ek bilgi (ör. ad, yükseklik) vermiş olabilir.
        sources = p.get("sources") or [{}]
        dataset = (sources[0] or {}).get("dataset") or "?"
        h, measured = height_from(p.get("height"), p.get("num_floors"))   # Overture'da kat sayısının adı "num_floors"
        out.append(Building(geometry=g, height_m=h, measured=measured, kind=kind_of(dataset), dataset=dataset))
    return out


# ---------------------------------------------------------------------------------------------------------------
# Overpass (yedek yol)
#
# Overpass, OSM verisini sorguyla veren ücretsiz bir servis. Cevabında her bina bir "way" (çizgi) nesnesidir:
# köşe noktalarının listesi. Başı ile sonu aynı noktaysa çizgi kapanır ve bir alan (bina tabanı) olur.
# ---------------------------------------------------------------------------------------------------------------
def parse_overpass(osm_b: dict) -> list[Building]:
    """Overpass cevabından Building listesi. Hepsi "osm" (tek kaynak OSM)."""
    out = []
    for el in osm_b.get("elements", []):
        if el.get("type") != "way" or "geometry" not in el:
            continue                                      # nokta (node) ya da geometrisi gelmemiş nesne
        ring = [(p["lon"], p["lat"]) for p in el["geometry"]]   # GeoJSON sırası: önce boylam, sonra enlem
        # Kapalı bir çokgen en az 3 farklı köşe + başa dönüş noktası = 4 nokta ister (üçgen: A, B, C, A).
        # Daha azı bir çizgi ya da noktadır, alanı yoktur.
        if len(ring) < 4:
            continue
        if ring[0] != ring[-1]:
            ring.append(ring[0])                          # çizim kapanmamışsa kapat (GeoJSON kuralı)
        h, measured = building_height(el.get("tags", {}))
        out.append(Building(geometry={"type": "Polygon", "coordinates": [ring]}, height_m=h, measured=measured,
                            kind="osm", dataset="OpenStreetMap"))
    return out


# SÜRE SINIRI: Overture'u en çok bu kadar bekleriz (saniye). Ölçümler (docs/06 §6.29):
#   - Normal günde: Hasanoğlan 6,6 sn ve 25 sn; Kızılay 5 × 5 km (18.080 bina) 7,3 sn; Bağlıca 85 sn.
#   - Bir kez: Hasanoğlan 6 dk 28 sn. Kullanıcı o sırada "Binalar" adımında bekledi.
# 3 dk, normal en yavaş ölçümün (85 sn) iki katından fazla: yavaş ama çalışan bir günü kesmeyiz, takılmayı keseriz.
OVERTURE_LIMIT_S = 180


def _with_limit(fn, limit_s: float, *args):
    """
    fn(*args)'ı en çok limit_s saniye bekle. Bitmezse TimeoutError.

    NASIL? İş ayrı bir iş parçacığında (thread) çalışır; biz join(timeout) ile en çok limit_s kadar bekleriz.
    Python'da çalışan bir iş parçacığını dışarıdan güvenle durdurmanın yolu yok. O yüzden süre dolunca onu
    BIRAKIRIZ: arka planda indirmeyi bitirmeye devam eder (daemon = program kapanınca onu beklemez).
    Bunun bir faydası da var: fetch_overture bittiğinde dosyayı önbelleğe yazar. Kullanıcı alanı sonra yeniden
    hazırlatırsa binalar o zaman diskten saniyeler içinde gelir.
    """
    box = {}

    def run():
        try:
            box["ok"] = fn(*args)
        except Exception as ex:  # noqa: BLE001
            box["err"] = ex
    t = threading.Thread(target=run, daemon=True, name="overture")
    t.start()
    t.join(limit_s)
    if t.is_alive():
        raise TimeoutError(f"{limit_s:.0f} sn içinde cevap gelmedi")
    if "err" in box:
        raise box["err"]
    return box["ok"]


def fetch_buildings(bbox: BBox, raw: Path, key: str, overture=fetch_overture,
                    overpass=osm.fetch_buildings, limit_s: float = OVERTURE_LIMIT_S) -> tuple[list[Building], dict]:
    """
    Alanın binaları: önce Overture, olmazsa Overpass. Dönüş: (binalar, kaynak bilgisi).

    overture ve overpass PARAMETRE olarak geliyor; varsayılan değerleri gerçek indirme fonksiyonları.
    Neden? Test yazarken internete çıkmak istemiyoruz (yavaş, her seferinde farklı sonuç). Testte bu iki
    parametreye sahte fonksiyonlar veriyoruz: "Overture bozukmuş gibi davran" ya da "şu iki binayı döndür".
    Bu tekniğin adı "bağımlılık enjeksiyonu" (dependency injection): fonksiyon, ihtiyaç duyduğu şeyi
    kendisi seçmek yerine dışarıdan alır.
    """
    cache = raw / "overture" / f"buildings_{key}.geojson"   # key: alanın kimliği; her alanın kendi önbellek dosyası
    try:
        # Önbellekte varsa süre sınırı gerekmez (diskten okumak saniyeler sürer); yoksa en çok limit_s bekleriz.
        data = overture(bbox, cache) if cache.exists() else _with_limit(overture, limit_s, bbox, cache)
        # Sürüm bilgisi bizim indirdiğimiz dosyanın içinde yazar. Komut satırıyla (overturemaps download)
        # indirilmiş dosyalarda ise yanındaki ".state" dosyasındadır.
        release = data.get("release") or _release_from_state(cache)
        return inside(parse_overture(data), bbox), {"provider": "overture", "release": release}
    except Exception as ex:  # noqa: BLE001
        # Overture'daki bir sorun bütün alanın hazırlanmasını durdurmasın: daha az bina ile de olsa
        # devam etmek, hiç alan vermemekten iyidir. Ama hangi yoldan gidildiğini meta.json'a yazıyoruz.
        why = f"Overture kullanılamadı ({ex})"
        print(f"  ! {why}; binalar Overpass'tan (yalnız OSM) isteniyor")
    # Yedek yol. Ölçüm: Hasanoğlan'da Overture 1.228 bina verirken Overpass 73 bina verdi (yalnız OSM çizimleri);
    # Kızılay 5 × 5 km'de Overpass 149 sn uğraşıp hiç cevap veremedi. Yani yedek yol hem eksik hem güvenilmez:
    # kullanıcıya bunu "warning" ile açıkça söylüyoruz (meta.json → buildings.warning; 3B sayfa "Dikkat" kutusu).
    try:
        data = overpass(bbox, raw / f"buildings_{key}.json")
        blds = inside(parse_overpass(data), bbox)
        return blds, {"provider": "overpass", "release": None,
                      "warning": f"{why}. Binalar yalnız OpenStreetMap'ten geldi ({len(blds)} bina); "
                                 "bu bölgede gerçek binaların çoğu eksik olabilir."}
    except Exception as ex:  # noqa: BLE001
        # İki kaynak da olmadı. Eskiden burada bütün alan hazırlığı başarısız oluyordu. Binasız bir alan,
        # hiç alan olmamasından iyidir: yollar, arazi, görüş yine çalışır. Ama bunu gizlemiyoruz.
        print(f"  ! Overpass da kullanılamadı ({ex}); alan BİNASIZ hazırlanıyor")
        return [], {"provider": "yok", "release": None,
                    "warning": f"{why}; OpenStreetMap (Overpass) da cevap vermedi. Alan binasız hazırlandı."}


def inside(blds: list[Building], bbox: BBox) -> list[Building]:
    """
    Yalnızca ORTASI kutunun içinde olan binaları tut.

    Neden? İki kaynak da kutuya DEĞEN her binayı verir; kutunun kenarından yarısı taşan binalar da gelir.
    Bunları da sayarsak, yan yana iki alan seçildiğinde sınırdaki bina iki alanda da sayılır. "Ortası içinde"
    kuralıyla her bina tam olarak bir alana düşer.

    "Ortası" nasıl buluyoruz? Köşe noktalarının ortalamasıyla:  orta_x = (x1 + x2 + ... + xn) / n.
    Dürüst not: bu, binanın gerçek ağırlık merkezi (centroid) DEĞİL. Gerçek merkez alana göre ağırlıklı
    hesaplanır; köşeleri bir kenarda sık olan bir binada köşe ortalaması o kenara kayar. Ama burada sadece
    "kutunun içinde mi?" diye soruyoruz; 10–20 m'lik bir binada bu kayma birkaç metre, kutu ise kilometrelerce.
    Sonucu yalnızca kutu sınırına birkaç metre uzaklıktaki binalarda değiştirebilir.
    """
    out = []
    for b in blds:
        # Dış halka (binanın dış duvarı): Polygon'da coordinates[0].
        # MultiPolygon'da coordinates[0] ilk PARÇA, onun [0]'ı da o parçanın dış halkası → coordinates[0][0].
        ring = b.geometry["coordinates"][0] if b.geometry["type"] == "Polygon" else b.geometry["coordinates"][0][0]
        # ring[:-1]: son noktayı at. Halka kapalı olduğu için son nokta ilk noktanın tekrarıdır (A, B, C, D, A);
        # onu da sayarsak A iki kez sayılır ve ortalama A'ya doğru kayar.
        # np.mean(..., axis=0): (N, 2) boyutlu dizide SÜTUN ortalaması → [boylam ortalaması, enlem ortalaması].
        lon, lat = np.mean(np.asarray(ring[:-1], dtype=float), axis=0)
        if bbox.west <= lon <= bbox.east and bbox.south <= lat <= bbox.north:
            out.append(b)
    return out


def _release_from_state(cache: Path) -> str | None:
    """overturemaps komut satırıyla indirilmiş dosyalarda sürüm, yanındaki .state dosyasında ("last_release") yazar."""
    state = cache.with_name(cache.name + ".state")        # buildings_x.geojson → buildings_x.geojson.state
    try:
        return json.loads(state.read_text(encoding="utf-8")).get("last_release")
    except (OSError, ValueError):                         # dosya yok (OSError) ya da içi bozuk JSON (ValueError)
        return None


# ---------------------------------------------------------------------------------------------------------------
# Izgara ve 3D çizim
#
# RASTERLEŞTİRME: bir çokgeni ızgaraya "boyamak"
#   Izgaranın her hücresi için şu soruyu soruyoruz: "bu hücrenin ORTA NOKTASI binanın içinde mi?"
#
#   a) Hücrenin orta noktası nerede? Izgaranın bir "affine dönüşümü" (transform) var: satır/sütun numarasını
#      metreye çeviren iki doğrusal denklem:
#          x = x_sol + (sütun + 0,5) × hücre        (doğuya doğru artar)
#          y = y_üst − (satır + 0,5) × hücre        (güneye doğru AZALIR: satır numarası aşağı doğru artar ama
#                                                    kuzey yukarıda; o yüzden eksi)
#      +0,5: hücrenin köşesi değil ortası. Örnek: hücre 10 m, x_sol = 1000 → 0. sütunun ortası x = 1005.
#
#   b) Nokta çokgenin içinde mi? "Işın atma" (ray casting) yöntemi: noktadan sağa doğru sonsuz bir yatay
#      çizgi çek, çokgenin kenarlarını kaç kez kestiğini say. TEK sayıda kesiyorsa içeride, ÇİFT sayıda
#      kesiyorsa dışarıda. Neden? Dışarıdan gelen bir ışın her kenar geçişinde içeri↔dışarı değiştirir.
#      Güzel bir yan etkisi: avlulu bir binada (delikli çokgen) avlunun içindeki nokta önce deliğin kenarını,
#      sonra dış duvarı keser: 2 kesişme = çift = dışarıda. Yani avlu kendiliğinden "bina değil" çıkar.
#      rasterio (altında GDAL kütüphanesi) bunu satır satır, çok daha hızlı bir yöntemle yapar ama sonuç aynı.
#
#   c) all_touched=False: sadece ORTASI içeride olan hücre bina olur. all_touched=True olsaydı binanın kenarının
#      azıcık değdiği her hücre de bina olurdu. 10 m'lik ızgarada 6 m'lik bir sokağın iki yanındaki binalar
#      sokak hücresine birer metre değse sokak kapanırdı. Bedeli: 10 m'den dar bir kulübe hiçbir hücrenin
#      ortasını kapsamayabilir ve ızgarada hiç görünmeyebilir.
# ---------------------------------------------------------------------------------------------------------------
def _mask(blds: list[Building], grid: Grid) -> np.ndarray:
    """
    Verilen binaların kapladığı hücreler: ızgarayla aynı boyda bir True/False dizisi ("maske").
    Maske = her hücre için evet/hayır cevabı. mask[satır, sütun] == True → o hücre bina.
    """
    if not blds:
        return np.zeros(grid.shape, dtype=bool)           # hiç bina yok: her yer False
    # Her binayı enlem/boylamdan (EPSG:4326) ızgaranın UTM sistemine çevir. rasterize her şekle bir değer ister:
    # (şekil, 1) → "bu şeklin içine 1 yaz". Dışarıda kalan hücreler fill=0 değerini alır.
    shapes = [(transform_geom("EPSG:4326", grid.crs, b.geometry), 1) for b in blds]
    # Sonuç 0/1'lerden oluşan bir dizi (uint8 = 0–255 arası tam sayı). .astype(bool) ile True/False'a çeviriyoruz.
    return rasterize(shapes, out_shape=grid.shape, transform=grid.transform, fill=0,
                     all_touched=False, dtype="uint8").astype(bool)


def buildings_on_grid(blds: list[Building], grid: Grid) -> tuple[np.ndarray, np.ndarray]:
    """
    Binaları ızgaraya boya (kural için yukarıdaki RASTERLEŞTİRME notuna bak).
    Dönüş: (bina hücresi, yapay zekâ tahmini bina hücresi). İkinci maske birincinin alt kümesidir.
    İki ayrı maske neden? Rota hesabı için ikisi de aynı (geçilmez). Ama "bu alanda binaların ne kadarı
    tahmin?" sorusunu hücre hücre cevaplayabilmek için ML olanları ayrıca biliyoruz.
    """
    allm = _mask(blds, grid)                                      # her kaynaktan bütün binalar
    ml = _mask([b for b in blds if b.kind == "ml"], grid)         # liste üreteci: sadece kind == "ml" olanlar
    # "&" iki maskeyi hücre hücre VE'ler: ikisinde de True olan hücre True olur. ML maskesi zaten bütün
    # binaların içinde olmalı; bu satır o garantiyi açıkça yazıyor.
    return allm, ml & allm


def building_polys_utm(blds: list[Building], grid: Grid) -> list[tuple[np.ndarray, float, str, bool]]:
    """
    Bina tabanları UTM metrede, 3D sayfada çizmek için: [(dış halka (N, 2), yükseklik_m, tür, ölçülmüş_mü)].
    3D sayfa her tabanı yüksekliği kadar yukarı "uzatır" (extrude): yerdeki dörtgen bir kutuya dönüşür.
    Burada sadece dış halkayı veriyoruz; avlular 3D'de çizilmiyor (görüntü için kabul edilebilir sadeleştirme).
    """
    out = []
    for b in blds:
        utm = transform_geom("EPSG:4326", grid.crs, b.geometry)
        # Tek parçalı (Polygon) binayı da tek elemanlı bir parça listesine çeviriyoruz; böylece aşağıdaki döngü
        # iki türü aynı şekilde işler.
        polys = utm["coordinates"] if utm["type"] == "MultiPolygon" else [utm["coordinates"]]
        for poly in polys:                                # çok parçalı binada her parça ayrı bir kutu olarak çizilir
            out.append((np.asarray(poly[0], dtype=float), b.height_m, b.kind, b.measured))   # poly[0] = dış halka
    return out


def building_stats(blds: list[Building], bld_mask: np.ndarray, ml_mask: np.ndarray, landcover: np.ndarray,
                   roads: np.ndarray, info: dict) -> dict:
    """
    Alanın bina kapsaması: modelin bu alanda binaları ne kadar bildiğini gösteren sayılar (meta.json'a gider).

    "Bina bilinmeyen yapılaşmış alan" ne demek?
      ESA WorldCover uydu görüntülerinden her 10 m'lik kareye bir arazi sınıfı vermiş; 50 = "yapılaşmış".
      Bir hücre yapılaşmışsa, ama orada ne yol ne de bina biliyorsak, modelin o hücre hakkında bilgisi yok demektir.
      Bu hücrelerin hepsi gözden kaçmış bina DEĞİLDİR: yapılaşmış sınıfına avlu, otopark ve beton alan da girer.
      Yani bu sayı "eksik bina sayısı" değil, "modelin kör olduğu yapılaşmış alan"ın büyüklüğü.
    """
    # Python'da True = 1, False = 0 gibi toplanır. sum(b.kind == k for b in blds) → kind'i k olan bina sayısı.
    kinds = {k: sum(b.kind == k for b in blds) for k in ("osm", "ml", "diger")}
    built = landcover == 50                       # dizi karşılaştırması: her hücre için ayrı ayrı True/False
    # Mantık işlemleri hücre hücre uygulanır:
    #   &  = VE    (ikisi de doğru)
    #   ~  = DEĞİL (True ↔ False)
    # built & (roads == 0) & ~bld_mask → "yapılaşmış VE yol değil VE bina değil" olan hücreler.
    # .sum() True'ları sayar. int(): numpy sayısını sıradan Python sayısına çevir (JSON'a yazılabilsin diye).
    return {**info, "count": len(blds), "by_kind": kinds,          # **info: info sözlüğünün alanlarını buraya kopyala
            "height_measured": sum(b.measured for b in blds),
            "cells": int(bld_mask.sum()), "cells_ml": int(ml_mask.sum()),
            "builtup_cells": int(built.sum()),
            "builtup_unknown_cells": int((built & (roads == 0) & ~bld_mask).sum())}
