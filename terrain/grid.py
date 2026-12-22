"""
Ham karoları analize hazır bir ızgaraya dönüştürme.                       (paket: terrain, modül: grid)

BU DOSYA NE YAPIYOR, KİM KULLANIYOR?
  Yükseklik verisini (Copernicus DEM) indirdikten sonra elimizde dereceli, karo karo dosyalar var. Bu modül
  onları tek bir, metre cinsinden, kare hücreli ızgaraya çevirir. Projedeki BÜTÜN hesaplar (eğim, görüş, hız,
  A*) bu ızgaranın üstünde çalışır. Kullananlar: terrain/area.py (build_area) ve run_pipeline.py.

1) "IZGARA" (RASTER) NEDİR?
  Araziyi satranç tahtası gibi eşit karelere bölüp her kareye tek bir sayı yazarız: o karenin yüksekliği.
  Bilgisayarda bu, iki boyutlu bir dizidir (numpy dizisi): dem[satır, sütun] = yükseklik (metre).
  Satır 0 en üstte (kuzeyde), sütun 0 en solda (batıda). Satır numarası GÜNEYE doğru artar.

2) DERECE NEDEN İŞE YARAMAZ?
  Copernicus verisi enlem/boylam ızgarasında gelir; her hücre 1 yay saniyesi (1/3600 derece) boyunda.
  Sorun: derece bir mesafe birimi değildir.
    - 1° enlem (kuzey-güney) her yerde ≈ 111 km.
    - 1° boylam (doğu-batı) = 111 km × cos(enlem). Neden cos? Boylam çizgileri kutuplarda birleşir;
      enlem dairesinin yarıçapı (Dünya yarıçapı × cos enlem) kutba gidildikçe küçülür.
      Ekvatorda cos 0° = 1 → 111 km. Ankara'da cos 40° ≈ 0,77 → ≈ 85 km. Kutupta cos 90° = 0 → 0 km.
  Yani Ankara'da Copernicus'un bir hücresi kare DEĞİL: kuzey-güney ≈ 30,9 m, doğu-batı ≈ 23,7 m.
  Eğim "yükseklik farkı / yatay mesafe" demektir; yatay mesafe yönden yöne değişen bir ızgarada eğim yanlış çıkar.

3) ÇÖZÜM: UTM (Universal Transverse Mercator) İZDÜŞÜMÜ
  Küre şeklindeki Dünya'yı düz bir kâğıda hatasız açmak imkânsız (portakal kabuğunu yırtmadan masaya
  seremezsin). UTM'nin hilesi: Dünya'yı boylamca 6°'lik 60 dar dilime böl; her dilimi ayrı ayrı aç.
  Dilim dar olduğu için kâğıda açarken bozulma çok küçük kalır: mesafeler en fazla binde 1 civarında hatalı
  olur (30 m'lik bir hücrede 3 cm).
  Bir dilimin içinde koordinatlar METREDİR:
    - x ("doğu", easting): dilimin orta boylamı 500.000 m kabul edilir; doğu artı, batı eksi yönde.
    - y ("kuzey", northing): ekvatordan kuzeye metre.
  Örnek (gerçek hesap, Hasanoğlan, 33,19°D 39,988°K): UTM 36. dilim, x ≈ 516.221 m, y ≈ 4.426.443 m.
  Dilim 36'nın orta boylamı 33°D; Hasanoğlan ondan biraz doğuda olduğu için x 500.000'den biraz büyük.
  Aynı noktadan 1° doğuya gidince x 85.376 m artıyor: yukarıdaki "111 × cos 40°" hesabıyla tutarlı.

  (Küçük bir incelik: UTM'nin "kuzey"i gerçek kuzeyle tam aynı değildir. Orta boylamdan uzaklaştıkça
  aradaki açı büyür. Yukarıdaki örnekte 1° doğuya gidince y de 660 m değişiyor; bu o açının etkisi.
  Birkaç km'lik alanlarda önemsiz.)

4) DÖNÜŞTÜRÜRKEN YENİ DEĞERLER NEREDEN GELİYOR? (YENİDEN ÖRNEKLEME, BILINEAR)
  Yeni UTM ızgarasının hücre ortaları, eski dereceli ızgaranın hücre ortalarıyla çakışmaz. Her yeni hücre
  için "bu noktadaki yükseklik ne?" sorusunu eski ızgaradan cevaplamamız gerekir. "Bilinear" (çift doğrusal)
  aradeğerleme: noktanın etrafındaki 4 eski hücreyi al, yakın olana daha çok ağırlık vererek ortala.
    Nokta, 4 hücrenin oluşturduğu karenin içinde soldan dx, yukarıdan dy oranında olsun (0 ile 1 arası).
    z = (1−dx)(1−dy)·z_solüst + dx(1−dy)·z_sağüst + (1−dx)dy·z_solalt + dx·dy·z_sağalt
  Örnek: sol üst 1000, sağ üst 1010, sol alt 1004, sağ alt 1020 m; dx = 0,25, dy = 0,5:
    0,375·1000 + 0,125·1010 + 0,375·1004 + 0,125·1020 = 375 + 126,25 + 376,5 + 127,5 = 1005,25 m
  Ağırlıkların toplamı her zaman 1'dir; nokta bir köşeye ne kadar yakınsa o köşenin ağırlığı o kadar büyük.
  Yükseklik gibi SÜREKLİ değişen veri için doğru seçim budur. Arazi sınıfı gibi KATEGORİK veride ise ortalama
  anlamsızdır ("orman" ile "su"nun ortalaması "çayır" değildir); orada "en yakın komşu" kullanılır.

  DİKKAT: Şehir modunda ızgara 10 m. Aradeğerleme yeni BİLGİ üretmez: 30 m'lik veriden 10 m'lik ızgara yapınca
  tepelerin şekli 30 m'lik hâliyle kalır, sadece aradaki noktalar düzgünce doldurulur.

5) AFİN DÖNÜŞÜM (transform): HÜCRE NUMARASI ↔ METRE
  Izgaranın hangi hücresinin dünyada nerede olduğunu 6 sayılık bir formül söyler:
      x = a·sütun + b·satır + c
      y = d·sütun + e·satır + f
  Bizim ızgaramız döndürülmemiş, kare hücreli olduğu için b = d = 0, a = hücre, e = −hücre:
      x = c + sütun · hücre          (c = ızgaranın sol kenarı)
      y = f − satır · hücre          (f = ızgaranın üst kenarı; satır arttıkça güneye, yani y küçülür → eksi)
  Bu formül hücrenin SOL ÜST KÖŞESİNİ verir; hücrenin ORTASI için sütun + 0,5, satır + 0,5 yazılır.
  Örnek: Hasanoğlan ızgarası c = 515.160 m, f = 4.427.394 m, hücre 10 m. Satır 2, sütun 3'ün ortası:
      x = 515.160 + 3,5 · 10 = 515.195 m,   y = 4.427.394 − 2,5 · 10 = 4.427.369 m
  Ters yön (metre → hücre): sütun = ⌊(x − c) / hücre⌋, satır = ⌊(f − y) / hücre⌋  (⌊ ⌋ = aşağı yuvarla).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from affine import Affine
from rasterio.crs import CRS
from rasterio.merge import merge
from rasterio.transform import from_origin, rowcol
from rasterio.warp import Resampling, reproject, transform as warp_transform, transform_bounds

from .config import BBox

# EPSG: koordinat sistemlerine verilmiş numaralar (bir kataloğun sıra numarası gibi). 4326 = WGS84, yani GPS'in
# kullandığı enlem/boylam sistemi. Bütün kaynaklarımız (Copernicus, OSM, Overture) bu sistemde veri verir.
WGS84 = CRS.from_epsg(4326)


def utm_crs(lon: float, lat: float) -> CRS:
    """
    Bir noktanın düştüğü UTM diliminin koordinat sistemi.

    Dilim numarası: dilimler 180°B'den başlar ve 6'şar derece doğuya doğru numaralanır (1'den 60'a).
      lon + 180      → boylamı 0–360 aralığına kaydır (180°B = 0 olsun)
      // 6           → kaç tane 6°'lik dilim geçtik (tam bölme, kesirli kısım atılır)
      + 1            → numaralar 0'dan değil 1'den başlıyor
    Örnek: Hasanoğlan 33,19°D → (213,19) // 6 = 35 → 35 + 1 = 36. Uludağ 29,2°D → 209,2 // 6 = 34 → 35.
    EPSG numarası: kuzey yarımkürede 32600 + dilim (Ankara: 32636), güneyde 32700 + dilim.
    (Bilerek atlanan istisnalar: Norveç ve Svalbard çevresinde dilim sınırları düzensizdir; Türkiye'yi etkilemez.)
    """
    zone = int((lon + 180) // 6) + 1
    return CRS.from_epsg((32600 if lat >= 0 else 32700) + zone)


# @dataclass: "bu sınıf sadece veri taşır" demek. Python kurucu fonksiyonu (__init__) kendisi yazar:
# Grid(dem=..., transform=..., crs=..., cell=...) diye oluşturulur.
@dataclass
class Grid:
    """
    Analize hazır yükseklik ızgarası. Bütün analiz modülleri bu nesneyi alır.

    dem       : yükseklikler (metre), float32. NaN ("Not a Number") = veri yok. DEM = Digital Elevation Model,
                sayısal yükseklik modeli. (Copernicus bina ve ağaç tepelerini de ölçer; tam adı yüzey modeli, DSM.)
    transform : afin dönüşüm: hücre (satır, sütun) ↔ metre (x, y). Formülü dosyanın başında, 5. bölümde.
                transform.c = ızgaranın sol kenarı (x), transform.f = üst kenarı (y); başka modüller bunları kullanır.
    crs       : koordinat sistemi (Coordinate Reference System), yani hangi UTM dilimi.
    cell      : hücre boyu (metre). Arazi modunda 30, şehir modunda 10.
    """
    dem: np.ndarray
    transform: Affine
    crs: CRS
    cell: float

    # @property: bir fonksiyonu alan gibi kullanmamızı sağlar: grid.shape() değil grid.shape yazarız.
    @property
    def shape(self) -> tuple[int, int]:
        """(satır sayısı, sütun sayısı). Ör. Hasanoğlan: (190, 215)."""
        return self.dem.shape

    def rowcol_of(self, lon: float, lat: float) -> tuple[int, int]:
        """
        GPS koordinatının (boylam, enlem) ızgaradaki hücresi. İki adım:
          1) derece → UTM metre   (izdüşüm formülleri; pyproj/PROJ kütüphanesi hesaplar)
          2) metre → hücre        (afin dönüşümün tersi: satır = ⌊(f − y) / hücre⌋, sütun = ⌊(x − c) / hücre⌋)
        Kullanıldığı yer: run_pipeline.py, config'de enlem/boylamla verilen gözlemci ve rota noktalarını
        ızgaraya oturtmak için.
        """
        # warp_transform liste ister (aynı anda binlerce nokta çevirebilsin diye); tek noktayı listeye koyuyoruz.
        xs, ys = warp_transform(WGS84, self.crs, [lon], [lat])
        r, c = rowcol(self.transform, xs[0], ys[0])
        return int(r), int(c)

    def lonlat_of(self, row: int, col: int) -> tuple[float, float]:
        """
        Bir hücrenin ORTASININ GPS koordinatı: rowcol_of'un tersi. Raporlarda ve rotaları haritaya
        (GeoJSON) yazarken kullanılır.
        """
        # Affine nesnesi ile bir (sütun, satır) çiftini "çarpmak" = afin formülü uygulamak → (x, y) metre.
        # DİKKAT sıraya: affine (x yönü, y yönü) ister, yani önce SÜTUN sonra SATIR.
        # +0,5: hücrenin sol üst köşesi değil, ortası.
        x, y = self.transform * (col + 0.5, row + 0.5)
        lons, lats = warp_transform(self.crs, WGS84, [x], [y])   # UTM metre → derece
        return float(lons[0]), float(lats[0])


def build_grid(tile_paths: list[Path], bbox: BBox, cell: float, pad_deg: float = 0.02) -> Grid:
    """
    Karoları birleştir, alana kırp ve metre cinsinden UTM ızgarasına dönüştür.

    tile_paths : indirilen Copernicus karoları (her biri 1° × 1°, 3600 × 3600 hücre)
    bbox       : kullanıcının seçtiği alan (derece)
    cell       : istenen hücre boyu (metre)
    pad_deg    : kırparken her yönde bırakılan pay (derece). 0,02° ≈ 2,2 km kuzey-güney, ≈ 1,7 km doğu-batı.
    """
    # ---- 1) MOZAİK: karoları birleştir ve alanı biraz geniş kırp ----
    # Alan iki karonun sınırına denk gelebilir (ör. 33°D çizgisi). merge, birden çok karoyu tek bir büyük
    # resim gibi yan yana yapıştırır ve sadece istediğimiz kutuyu keser.
    # Neden pay bırakıyoruz? Derece cinsinden bir dikdörtgen, UTM'ye çevrilince hafifçe dönmüş ve eğrilmiş bir
    # dörtgene dönüşür (bkz. giriş 3. bölümdeki "kuzey" inceliği). Biz UTM'de düz bir dikdörtgen istiyoruz;
    # onun köşeleri, dereceli kutunun biraz dışına taşar. Pay olmasaydı o köşelerde veri olmazdı (NaN).
    srcs = [rasterio.open(p) for p in tile_paths]
    try:
        # nodata: dosyanın "burada veri yok" anlamına gelen özel değeri. Copernicus karolarında tanımlı değil
        # (None); veride boşluk olmadığı varsayılıyor.
        src_crs, src_nodata = srcs[0].crs, srcs[0].nodata
        # bounds sırası: (batı, güney, doğu, kuzey). Sonuç: (bant, satır, sütun) dizisi ve bu kesitin afin dönüşümü.
        mosaic, mosaic_transform = merge(
            srcs, bounds=(bbox.west - pad_deg, bbox.south - pad_deg, bbox.east + pad_deg, bbox.north + pad_deg)
        )
    finally:
        # try/finally: arada hata olsa bile dosyalar mutlaka kapatılsın (açık dosya sayısının bir sınırı var).
        for s in srcs:
            s.close()

    # ---- 2) HEDEF IZGARAYI TANIMLA: alan UTM'de nereye düşüyor, kaç satır/sütun? ----
    dst_crs = utm_crs(*bbox.center())                     # dilimi alanın ORTASINA göre seç
    # transform_bounds: dereceli kutuyu UTM'ye çevirip onu tamamen içine alan en küçük düz dikdörtgeni verir.
    # Neden densify_pts=21? Sadece 4 köşeyi çevirmek yetmez: dereceli kutunun KENARLARI UTM'de hafifçe eğrilir
    # ve en dış nokta köşede değil kenarın ortasında olabilir. Her kenara 21 ara nokta koyup hepsini çeviriyoruz.
    left, bottom, right, top = transform_bounds(WGS84, dst_crs, bbox.west, bbox.south, bbox.east, bbox.north,
                                                densify_pts=21)
    # Kaç hücre? Genişliği hücre boyuna böl, YUKARI yuvarla (ceil) ki alanın kenarı dışarıda kalmasın.
    # Örnek (Hasanoğlan): genişlik 517.308 − 515.160 = 2.147 m → 2.147 / 10 = 214,7 → 215 sütun.
    #                     yükseklik 4.427.394 − 4.425.503 = 1.891 m → 189,1 → 190 satır.
    width = int(np.ceil((right - left) / cell))
    height = int(np.ceil((top - bottom) / cell))
    # from_origin(sol, üst, hücre_x, hücre_y): sol üst köşesi ve hücre boyu verilen afin dönüşüm.
    # Sonuç, giriş 5. bölümdeki formülün c = left, f = top, a = cell, e = −cell hâli.
    dst_transform = from_origin(left, top, cell, cell)

    # ---- 3) YENİDEN ÖRNEKLE: her yeni hücrenin değerini eski ızgaradan hesapla ----
    # Önce hedef diziyi "veri yok" (NaN) ile doldur; reproject bildiği hücreleri üzerine yazar.
    # float32: 4 baytlık ondalık sayı. float64'ün yarı belleği; yükseklik için hassasiyeti (~1 mm) fazlasıyla yeter.
    dem = np.full((height, width), np.nan, dtype=np.float32)
    # reproject her YENİ hücre için şunu yapar: hücre ortasını UTM'den dereceye çevir, eski ızgarada o noktanın
    # etrafındaki 4 hücreyi bul, bilinear formülle (giriş 4. bölüm) değeri hesapla. "Hedeften kaynağa" gitmek
    # önemli: kaynaktan hedefe gitseydik bazı yeni hücrelere hiç değer düşmez, delikler kalırdı.
    reproject(
        source=mosaic[0].astype(np.float32), destination=dem,          # mosaic[0]: tek bant (yükseklik)
        src_transform=mosaic_transform, src_crs=src_crs, src_nodata=src_nodata,
        dst_transform=dst_transform, dst_crs=dst_crs, dst_nodata=np.nan,
        resampling=Resampling.bilinear,
    )
    return Grid(dem=dem, transform=dst_transform, crs=dst_crs, cell=cell)


def snap_to_highest(grid: Grid, rc: tuple[int, int], radius_m: float) -> tuple[int, int]:
    """
    Verilen hücrenin çevresindeki (radius_m yarıçaplı daire içindeki) en yüksek hücreyi bul.

    Neden? Bir gözlem noktasını haritada elle işaretlerken birkaç yüz metre kaçırmak kolaydır; zirvenin 200 m yanı
    ile zirvenin kendisi arasında görüş alanı çok farklı olabilir (yamaçta durursan tepenin arkası görünmez).
    Kullanıldığı yer: run_pipeline.py (config'deki gözlemci noktası).
    """
    if radius_m <= 0:
        return rc                                          # 0 = "yapışma" kapalı: noktayı olduğu gibi bırak
    r0, c0 = rc
    k = int(radius_m // grid.cell)                         # yarıçap kaç hücre? ör. 300 m / 30 m = 10 hücre

    # Önce dairenin içine sığdığı kareyi (2k+1 × 2k+1 hücre) kes. max/min: ızgaranın kenarından taşmasın.
    # Python dilimlemesinde bitiş hariç tutulur, o yüzden + 1.
    r1, r2 = max(0, r0 - k), min(grid.shape[0], r0 + k + 1)
    c1, c2 = max(0, c0 - k), min(grid.shape[1], c0 + k + 1)
    window = grid.dem[r1:r2, c1:c2]

    # np.mgrid: penceredeki her hücrenin satır ve sütun numarasını içeren iki dizi üretir.
    # Ör. 3 × 3 pencerede rr = [[0,0,0],[1,1,1],[2,2,2]], cc = [[0,1,2],[0,1,2],[0,1,2]] (r1, c1'den başlayarak).
    rr, cc = np.mgrid[r1:r2, c1:c2]
    # Kare değil DAİRE içinde ara: merkeze uzaklığın karesi ≤ yarıçapın karesi (Pisagor: Δsatır² + Δsütun² ≤ k²).
    # Karekök almaya gerek yok: iki pozitif sayının kareleri, kendileriyle aynı sırada büyür.
    inside = (rr - r0) ** 2 + (cc - c0) ** 2 <= k ** 2
    # Daire dışındaki ve verisi olmayan (NaN) hücrelere −∞ yaz: en büyüğü ararken asla seçilmezler.
    # np.where(koşul, a, b): koşul doğruysa a'dan, değilse b'den al (hücre hücre).
    masked = np.where(inside & ~np.isnan(window), window, -np.inf)
    # argmax: en büyük değerin yerini, diziyi tek sıra gibi düzleştirip SIRA NUMARASI olarak verir (ör. 47).
    # unravel_index o sıra numarasını tekrar (satır, sütun) çiftine çevirir (ör. 47 → (2, 5) bir 21 sütunlu dizide).
    # Bilinen sınır: penceredeki her hücre NaN olursa hepsi −∞ olur ve argmax ilk hücreyi (pencerenin sol üst
    # köşesini) döndürür; o zaman nokta merkezden köşeye kayar. Copernicus'ta boşluk olmadığı için pratikte olmuyor.
    i = np.unravel_index(np.argmax(masked), masked.shape)
    return int(r1 + i[0]), int(c1 + i[1])                  # pencere içindeki yerden bütün ızgaradaki yere geç
