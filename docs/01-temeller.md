# Ergunekon Arazi Motoru: Sıfırdan Öğrenme Rehberi

Bu rehberi bitirdiğinde şunları yapabilmelisin:
- Modülün ne yaptığını ve neden böyle tasarlandığını 2 dakikada anlatmak.
- Kodda herhangi bir dosyayı açıp "bu şunu yapıyor, çünkü…" diyebilmek.

Sırayla oku. Her bölümün sonunda o kavramın kodda nerede yaşadığı yazıyor.

---

## 0. Büyük resim

Ergunekon'un amacı bir araziyi analiz edip planlamaya yardım etmek. Şu ana kadar arazi
**uydurmaydı**: `DemoTerrainMeshGenerator` dağları bir formülle üretiyordu. Bu modül ilk kez
**gerçek** veriyi getiriyor.

```
 İnternet (Copernicus DEM)
        │  1. indir (download.py)
        ▼
 Ham karolar  data/raw/*.tif          (derece cinsinden, 1°x1°)
        │  2. birleştir + UTM'ye çevir (grid.py)
        ▼
 Izgara  dem.tif                      (metre cinsinden, 30 m x 30 m hücreler)
        │  3. analiz (analysis/slope.py, analysis/viewshed.py)
        ▼
 Katmanlar  slope.tif, aspect.tif, viewshed.tif  + PNG önizlemeler + summary.json
        │
        ▼  (sonraki fazlar)
 Spring arka ucu bu dosyaları okuyup sunar → React/Three.js sahnesi gerçek araziyi çizer
```

Neden analizi Python'da, sunucuyu Java'da yapıyoruz? Coğrafi veri ve bilimsel hesap ekosistemi
(GDAL, rasterio, numpy) Python'da çok güçlü. Kurumsal servis tarafında ise Spring güçlü. İkisini
dosya formatı (GeoTIFF) ile birbirine bağlıyoruz. Bu, gerçek projelerde çok sık görülen bir ayrım:
**veri işleme hattı** ayrı, **servis** ayrı.

---

## 1. Raster nedir?

Bir fotoğrafı düşün: piksellerden oluşan bir ızgara, her pikselde bir renk var. **Raster** de aynısı,
sadece her hücrede renk yerine bir **ölçüm** var: yükseklik, eğim, sıcaklık, arazi türü…

```
  satır →  sütun →
  ┌─────┬─────┬─────┐
  │ 812 │ 820 │ 835 │   her kutu = 30 m x 30 m'lik bir alan
  ├─────┼─────┼─────┤   içindeki sayı = o alanın ortalama yüksekliği (metre)
  │ 805 │ 818 │ 841 │
  └─────┴─────┴─────┘
```

Python'da raster = 2 boyutlu bir **numpy dizisi**: `dem[satır, sütun]`. `dem[0, 0]` sol-üst
(kuzeybatı) köşedir. Satır numarası **güneye**, sütun numarası **doğuya** doğru artar. Eğim kodundaki
bütün artı/eksi işaretleri bu kurala göre seçildi; kafan karışırsa buraya dön.

Raster'ın karşıtı **vektör** veridir: yollar (çizgi), binalar (çokgen), kuleler (nokta). OpenStreetMap
verisi vektördür; sonraki fazda onu da kullanacağız.

---

## 2. DEM, DSM, DTM: yükseklik verisi çeşitleri

- **DEM** (Digital Elevation Model): genel ad, "sayısal yükseklik modeli".
- **DSM** (Surface): yüzeyin yüksekliği; ağaçların ve binaların **tepesi** dahil.
- **DTM** (Terrain): çıplak zemin; ağaçlar ve binalar çıkarılmış.

**Copernicus GLO-30 bir DSM'dir.** Bunu bilmek önemli, çünkü iki sonucu var:
- Görüş analizi için **iyi**: ormanın içinden gerçekten bakamazsın, ağaçlar engel.
- Eğim için **dikkat**: ormanın kenarında ağaç tepesinden zemine "düşüş" yapay bir dik eğim gibi görünür.

---

## 3. Koordinat sistemleri: neden UTM'ye çeviriyoruz?

GPS koordinatları (enlem/boylam, **WGS84**, kodu `EPSG:4326`) **derece** cinsindendir. Derece bir
açıdır, mesafe değil:
- 1° enlem her yerde ~111 km.
- 1° boylam ekvatorda ~111 km, Bursa'da (40°K) ~85 km, kutupta 0.

Yani derece cinsinden bir ızgarada hücreler kare değildir ve "metre başına kaç metre yükseliyor"
(eğim) hesabı doğrudan yapılamaz.

**Çözüm: UTM** (Universal Transverse Mercator). Dünya 6°'lik 60 dilime bölünür. Her dilimin içinde
koordinatlar **metre** cinsindendir ve bozulma çok küçüktür. Dilim numarası:

```
dilim = floor((boylam + 180) / 6) + 1      →  Bursa (29.2°D):  floor(209.2 / 6) + 1 = 35
```

35. dilim 24°–30°D arasını kapsar. Kuzey yarımkürede EPSG kodu `32600 + dilim` = **EPSG:32635**.

**Afin dönüşüm (transform):** Bir raster dosyası, hücrelerin dünyada nerede olduğunu 6 sayılık bir
formülle taşır:

```
x = sol_kenar + sütun × hücre_boyu
y = üst_kenar − satır × hücre_boyu      (y yukarı doğru artar ama satırlar aşağı doğru)
```

Kodda: `Grid.transform`, `Grid.rowcol_of()` (GPS → hücre) ve `Grid.lonlat_of()` (hücre → GPS).

### Yeniden örnekleme (resampling)

Derece ızgarasından metre ızgarasına geçerken yeni hücreler eskilerle tam üst üste gelmez. Her yeni
hücrenin değeri eskilerden hesaplanır:
- **Bilinear (çift doğrusal)**: en yakın 4 hücrenin mesafeye göre ağırlıklı ortalaması. Yükseklik gibi
  **sürekli** değişen veriler için doğru seçim. Biz bunu kullanıyoruz.
- **Nearest (en yakın komşu)**: en yakın hücrenin değerini aynen al. Arazi sınıfı gibi **kategorik**
  veriler için doğru seçim ("orman" ile "su"nun ortalaması olmaz).

Kodda: `grid.py → build_grid()`, `Resampling.bilinear`.

---

## 4. Eğim, bakı ve gölgelendirme

### Eğim (slope)

Bir hücrenin eğimi = o noktada yüksekliğin en hızlı değiştiği yöndeki değişim oranı.

```
eğim_açısı = arctan( √( (dz/dx)² + (dz/dy)² ) )
```

`dz/dx` = doğuya doğru her metrede kaç metre yükseliyor, `dz/dy` = kuzeye doğru.

**Horn yöntemi:** Bir hücrenin eğimini sadece iki komşusundan değil, çevresindeki 8 komşudan
ağırlıklı olarak hesaplar. Tek bir hatalı ölçüm sonucu bozmaz.

```
a b c
d e f      dz/dx = ((c + 2f + i) − (a + 2d + g)) / (8 × hücre)
g h i      dz/dy = ((g + 2h + i) − (a + 2b + c)) / (8 × hücre)
```

Kodda bunu döngüyle değil, **vektörleştirme** ile yapıyoruz: diziyi 1 hücre kaydırılmış 8 kopyasını
alıp tek seferde topluyoruz. 1 milyon hücre için Python döngüsü saniyeler sürer, numpy ise milisaniye.
Kodda: `analysis/slope.py → gradients()`.

Eğim neden önemli? Hareket kabiliyeti için temel girdi. Askerî bir araç arazide ~24° (%45) üstünü çıkamaz (FM 5-33), yaya ~45° üstünde
zorlanır. Sonraki fazdaki **geçilebilirlik** haritası doğrudan bunun üstüne kurulacak.

### Bakı (aspect)

Yamacın aşağı indiği yön, pusula açısı olarak: 0 = kuzey, 90 = doğu, 180 = güney, 270 = batı.
Düz yerde yön yoktur, `-1` yazarız. Güneye bakan yamaç güneş alır, kuzeye bakan gölgede kalır.
Kodda: `aspect_degrees()`.

### Gölgelendirme (hillshade)

Araziyi hayali bir güneşle (kuzeybatıdan, 45° yükseklikten) aydınlatıp her hücrenin ne kadar aydınlık
olduğunu hesaplar. Haritalardaki kabartma hissi buradan gelir. Matematiği: yüzeyin dik vektörü
(normal) ile ışık yönü arasındaki açının kosinüsü. Analiz için değil, **görselleştirme** için.

---

## 5. Görüş analizi (viewshed)

Soru: Bu tepedeki bir gözlemci, arazinin hangi kısımlarını görebilir?

### Temel fikir: açı karşılaştırması

Gözlemciden bir hedefe düz bir çizgi çek. Aradaki herhangi bir tepe çizginin üstüne çıkıyorsa
hedef görünmez. Bunu **yükselme oranı** ile düşünmek kolaylaştırır:

```
oran = (hücre_yüksekliği − göz_yüksekliği) / mesafe
```

Gözlemciden uzaklaşırken her hücrenin oranına bakarız. O ana kadar görülen **en büyük oran** ufuk
çizgisidir. Bir hücre ancak oranı ufuk çizgisinden büyükse görünür.

```
göz ●
      ╲ ← ufuk çizgisi (o ana kadarki en dik bakış)
       ╲        ▲ tepe (yeni ufuk)
   ─────╲──────/ ╲──────── ← bu vadi tabanı tepenin "gölgesinde": görünmez
```

### Algoritma: R3 ve R2

- **R3 (kesin):** Her hücre için ayrı bir çizgi çek. N×N'lik ızgarada N² hücre, her biri ~N adım:
  **O(N³)**. 1000×1000'de ~10⁹ işlem, çok yavaş.
- **R2 (yaklaşık, bizim kullandığımız):** Sadece ızgaranın **kenarındaki** hücrelere ışın at (~4N ışın).
  Her ışın yürürken ufuk çizgisini taşır, geçtiği her hücre için tek karşılaştırma yapar: **O(N²)**.

Bütün ışınları **aynı anda** ilerletiyoruz: "k. adım" bütün ışınlar için tek bir numpy işlemi.
Python döngüsü sadece ~N kez döner.

**Ölçüm:** 1000×1000 hücrelik rastgele arazide benim test ortamımda **0,06 saniye**
(`tests/test_viewshed.py → test_performance_on_realistic_grid`).

**Bedeli:** Bazı hücrelerden birden fazla ışın geçer. Sonuç kesin değil, çok iyi bir yaklaşık. Bu
bilinçli bir **hız / doğruluk** tercihi. R3 yerine R2 kullanmamızın sebebi bu.

### Dünyanın eğriliği ve kırılma

Dünya düz değil. d mesafedeki bir nokta, düz dünyaya göre yaklaşık şu kadar alçakta görünür:

```
düşüş = d² / (2R) × (1 − k)       R = 6.371 km,  k = 0,13 (atmosferik kırılma)
```

- 5 km'de ~1,7 m: önemsiz.
- 20 km'de ~27 m: **önemli**. Bir tepeyi saklayabilir.

Düz bir ovada 1,7 m göz yüksekliğinden ufuk ~5 km uzaktadır. Testlerden biri bunu doğruluyor:
60 km ötedeki zemin eğrilik açıkken görünmüyor, kapalıyken görünüyor.

Kodda: `analysis/viewshed.py`. Her satır açıklamalı.

### Varsayımlar ve sınırlar

- 30 m çözünürlükte bir bina, tek bir ağaç ya da küçük bir hendek görünmez.
- DSM kullandığımız için ağaçlar engel sayılıyor, ama ağacın arkasını mevsime göre görebilirsin
  (yaprak döken orman). Model bunu bilmiyor.
- Hava durumu, sis ve gece görüşü hesapta yok. Bu, "geometrik görünürlük".

Bu sınırları kendin söylemek, sistemin ne yapıp ne yapmadığını bildiğini gösterir.

---

## 6. Kodun haritası

```
ergunekon-terrain/
├── config/uludag.json        Bölge ayarı: sınırlar, çözünürlük, gözlemci. Yeni bölge = yeni JSON.
├── run_pipeline.py           Orkestra şefi: adımları sırayla çağırır, süreleri ölçer, özet yazar.
├── terrain/
│   ├── config.py             JSON → tipli, değiştirilemez Python nesneleri. Hatalı ayarı erken yakalar.
│   ├── download.py           Karo adlarını hesaplar, indirir, önbelleğe koyar.
│   ├── grid.py               Birleştir + UTM'ye çevir. GPS ↔ hücre dönüşümleri. Gözlemciyi zirveye "yapıştır".
│   ├── io.py                 GeoTIFF (makine için) ve PNG (insan için) yazar.
│   └── analysis/
│       ├── slope.py          Eğim, bakı, gölgelendirme. SAF fonksiyonlar.
│       └── viewshed.py       Görüş analizi. SAF fonksiyon.
├── tests/                    Cevabını bildiğimiz yapay arazilerle testler.
└── data/                     (git'e girmez) indirilen ve üretilen dosyalar.
```

### Tasarım kararları ve nedenleri

| Karar | Neden |
|---|---|
| Analiz fonksiyonları **saf** (dosya/ağ yok, sadece dizi alır dizi döndürür) | Test etmek kolay; başka bir yerde (bir web servisinde) aynen yeniden kullanılabilir. |
| Ayarlar JSON'da, kodda değil | Aynı kod her bölge için çalışır; kodu değiştirmeden deneme yapılır. |
| `frozen=True` dataclass'lar | Ayarlar program boyunca yanlışlıkla değişmez; yazım hataları editörde yakalanır. |
| İndirilen dosyalar önbelleğe alınır, `.part` ile yazılır | 40 MB'ı her seferinde indirmeyiz; yarım kalan indirme bozuk dosya bırakmaz. |
| Her adımın süresi ölçülür | "Hızlı mı?" sorusuna tahminle değil, rakamla cevap. |
| Çıktılar GeoTIFF | Endüstri standardı; QGIS'te açılır, Java tarafında GeoTools/GDAL ile okunur. |

### Bir çalıştırmada veri nasıl akıyor?

1. `run_pipeline.py` → `load_config()` JSON'u okur.
2. `download_tiles()` → `tiles_for_bbox()` hangi karoların gerektiğini hesaplar (Uludağ için 1 tane:
   `N40_E029`), yoksa indirir.
3. `build_grid()` → karoları birleştirir, UTM 35'e çevirir. Sonuç: `Grid` nesnesi (dizi + transform + crs).
4. `slope_degrees()`, `aspect_degrees()`, `hillshade()` → üç yeni dizi.
5. `rowcol_of()` gözlemcinin GPS'ini hücreye çevirir, `snap_to_highest()` 300 m içindeki en yüksek
   hücreye taşır, `viewshed()` görünürlük maskesini üretir.
6. `io.py` hepsini `data/output/uludag/` altına yazar, `summary.json` sayısal özeti tutar.

---

## 7. Kendini dene

Anladığını en iyi bu sınar. Her birini yap, sonucun neden değiştiğini kendine açıkla:

1. `config/uludag.json` içinde `observer.height_m` değerini 1.7'den 15'e çıkar (bir gözetleme kulesi).
   Görünen alan ne kadar büyüdü? Neden?
2. `target_height_m` değerini 0'dan 3'e çıkar. Ne anlama geliyor, sonuç nasıl değişti?
3. `resolution_m` değerini 30'dan 60'a çıkar. Süreler ve sonuçlar nasıl değişti?
4. Kendi seçtiğin bir bölge için yeni bir JSON yaz ve hattı onunla çalıştır.
5. `test_slope.py`'ye 30°'lik bir rampa testi ekle (ipucu: her hücrede `30 × tan(30°)` yükselme).
