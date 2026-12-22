# Bölüm 2: Geçilebilirlik

Önce `01-temeller.md`'yi bitirmiş olmalısın. Bu bölümün sonunda şunları anlatabilmelisin:
- Geçilebilirlik haritası nedir, hangi verilerden ve nasıl üretilir.
- Vektör veriyi (yollar) raster'a (ızgara) nasıl çevirdik.
- Modeldeki sayıların neden "varsayım" olduğunu ve bunun nasıl yönetildiğini.

---

## 1. Soru: buradan ne kadar hızlı geçilir?

Eğim tek başına yetmez. Aynı 15°'lik yamaç:
- çayırsa bir araç için rahat,
- sık ormansa araç için neredeyse geçilmez,
- üstünden bir toprak yol geçiyorsa yine rahat.

Geçilebilirlik bu üç bilgiyi birleştirir: **eğim + arazi örtüsü + yollar/su**.

```
 dem.tif ──► eğim ────────────┐
 WorldCover ──► arazi örtüsü ─┼──► hız (km/sa) ──► 5 sınıf
 OpenStreetMap ──► yollar, su ┘        │
                                       └──► (sonraki faz) rota planlama: geçiş süresi = hücre / hız
```

Neden çıktı önce **hız**? Çünkü hız fiziksel bir birim: toplanabilir, karşılaştırılabilir. Bir sonraki
fazda her hücrenin geçiş süresini (`30 m / hız`) toplayarak en kısa **süreli** rotayı bulacağız.
Sınıflar (kolay/orta/zor/kısıtlı/geçilmez) ise insanlar için: haritada göstermek, özetlemek.

Sınıf adları bilerek Spring arka ucundaki `MobilityClass` enum'uyla aynı (`EASY`, `MODERATE`,
`DIFFICULT`, `RESTRICTED`, `BLOCKED`). İki sistem arasında ortak bir sözlük kurmak entegrasyonun yarısı.

---

## 2. Yeni veri kaynağı: ESA WorldCover

Uydu görüntülerinden (Sentinel-1 ve 2) üretilmiş, 10 m çözünürlüklü, 11 sınıflı küresel arazi örtüsü
haritası: ağaç örtüsü, çalılık, çayır, tarım, yapılaşmış alan, çıplak toprak, kar, su, sulak alan…

### Mühendislik noktası: COG ile kısmi okuma

WorldCover 3°×3°'lik karolar halinde, her biri yüzlerce MB. Bizim bölgemiz bunun küçük bir parçası.
Dosyalar **Cloud Optimized GeoTIFF (COG)**:
- İçleri küçük bloklara bölünmüş.
- Başlarında hangi bloğun dosyanın neresinde olduğunu söyleyen bir "içindekiler" var.

GDAL önce içindekiler kısmını okur, sonra HTTP **range** istekleriyle ("bu dosyanın sadece şu
baytlarını ver") yalnızca bizim bölgeye düşen blokları indirir. Yüzlerce MB yerine birkaç MB.
Kodda: `sources/landcover.py → fetch_crop()`.

### Kategorik veride yeniden örnekleme

10 m'den 30 m'ye inerken bir 30 m hücreye 9 tane 10 m hücre düşer. Yükseklikte ortalama alırdık,
ama "orman" (10) ile "su" (80) sınıflarının ortalaması 45 olur. 45 ise anlamsız bir sınıf.
Bu yüzden **mode (çoğunluk)**: 9 hücrede en sık görülen sınıf kazanır. `Resampling.mode`.

---

## 3. Yeni veri kaynağı: OpenStreetMap

### Vektör ve raster

OpenStreetMap'te bir yol, noktalardan oluşan bir **çizgidir** (vektör). Bizim analizimiz ise
**ızgaradır** (raster). Birleştirmek için çizgiyi ızgaraya "boyarız": **rasterleştirme**.

```
 yol (vektör):  (29.10, 40.18) → (29.11, 40.19) → …
                        │  1) UTM metreye çevir   (transform_geom)
                        │  2) dokunduğu hücreleri işaretle (rasterize, all_touched=True)
                        ▼
 ızgara:   . . . 2 2 . .
           . . 2 . . . .        2 = "bağlantı yolu" sınıfı
           . 2 . . . . .
```

`all_touched=True`: çizginin değdiği her hücre işaretlenir. Yoksa 30 m'lik hücrelerde ince yollar
yer yer kopuk görünür, rota planlamada yol "kesilmiş" olur.

### Öncelik

Aynı hücreden hem otoyol hem patika geçiyorsa hangisi kalmalı? Önemliden önemsize sıralayıp
**önemsizden başlayarak** boyuyoruz. Sonra boyanan üstte kalır, en önemli yol kazanır.

### Overpass ve nezaket

Overpass ücretsiz, paylaşımlı bir servis. Cevabı bir kez alıp `data/raw/osm_uludag.json`'a
kaydediyoruz, tekrar çalıştırmada servisi yormuyoruz. Servis yoğunsa artan aralıklarla tekrar deniyoruz.

**Yedek sunucular.** Overpass'ın birden fazla kamuya açık kopyası (aynası) var; hepsi aynı OpenStreetMap verisini
sunuyor. 2026-12-07'de ana sunucu (overpass-api.de) saatlerce "502 Bad Gateway" verdi ve yeni alan hazırlanamadı.
Artık `osm.py → _overpass` sunucuları sırayla deniyor: biri hata verirse beklemeden sıradakine geçiyor; hepsi bir
turda başarısız olursa bekleyip baştan deniyor. O gün ana sunucu 502 verdi, ikincisi (kumi.systems) JSON yerine
bozuk bir cevap döndü, üçüncüsü (private.coffee) veriyi verdi; Fatih Sultan – Konutkent alanı 24 sn'de hazırlandı.

---

## 4. Model

### Yaya: Tobler'in yürüyüş fonksiyonu

```
hız = 6 · e^(−3,5 · |tan(eğim) + 0,05|)   km/sa
```

Coğrafyada standart bir formül (Waldo Tobler, 1993). Düz yolda ~5 km/sa verir, eğim arttıkça üstel olarak düşer.

Orijinali **yöne bağlıdır**: hafif inişte en hızlı, çıkışta yavaş. Bizim ızgaramızda yön yok (bir
hücreye hangi yönden girileceğini bilmiyoruz), o yüzden her eğimi "çıkış" gibi ele alıyoruz.
Bu temkinli bir tahmin, yani gerçekten biraz yavaş. Rota planlama fazında yönü bileceğiz ve bunu düzelteceğiz.

Arazi örtüsü bir çarpanla yavaşlatır (orman 0,6, çayır 0,95…). 50°'den dik yerler (uçurum) geçilmez.

### Arazi aracı

- **Arazide:** örtüye göre bir taban hız (çayır 30, orman 4 km/sa…) × eğim çarpanı `1 − (eğim/24,2°)²`.
  Karesel düşüş: hafif eğimde az etkiler, 24,2°'ye (%45) yaklaşınca hızla sıfıra iner. Bunun üstü geçilmez.
- **Yolda:** yol sınıfına göre hız (otoyol 90, devlet yolu 80, ana cadde 50, bağlantı 40, yerel 30, toprak 20; docs/04 §10–12) × daha yumuşak bir eğim çarpanı (en az ×0,25).
  Yolun eğimi yolun kendi çizgisi boyunca ölçülür. **31°'den (%60) dik yol parçası geçilmez.** Patika araç için
  yol sayılmaz.
- **Eğim sınırları nereden geldi?** ABD Ordusu'nun *FM 5-33 Terrain Analysis* (1990) el kitabından:
  - Kitap %45'ten dik eğimi "askerî araçların geçemediği" eğim, yani engel sayar.
  - Kitaptaki çözümlü örnekte M113 (paletli zırhlı personel taşıyıcı) arazide en fazla %45, yolda en fazla %60
    tırmanır.
  - **Dikkat:** Bunlar paletli bir aracın değerleri. Tekerlekli araçlar genelde daha kötü tırmanır, bu yüzden bu
    sınırlar tekerlekli için bir **üst sınır** sayılmalı. Kitabın araç tablosu PDF'te resim olarak durduğu için
    tekerlekli araç değerlerini okuyamadık.
  - **Önce ne vardı?** Arazide 30° (%58), yolda hiç sınır yoktu: en dik yolda bile hız ×0,25'e iniyor ama araç
    geçiyordu. Zırhlı araçlar bu yüzden dik bir toprak yoldan tepeye çıkıyor görünüyordu.
  - **Uludağ'da önce → sonra** (`run_pipeline.py`):
    - Araç için geçilmez alan %10 → %20.
    - Ortalama araç hızı 10,85 → 9,87 km/sa.
    - Birinci araç rotası 17,8 km / 24 dk → 19,1 km / 25 dk. İkinci araç rotası 51 → 54 dk.
    - GPS doğrulaması (gerçek/model oranı 1,09) ve OSRM karşılaştırması (0,705) değişmedi.
    - Kalibrasyondaki görülmemiş iz hatası %24 → %23.
  - **Henüz yapılmadı:**
    - FM 5-33'ün eğimle yavaşlama formülü bizimkinden çok daha sert; ona geçmedik. Geçici bir betikle denedik.
      Formülü sayılardan geri çıkardık: hız × (45 − eğim%) / 60.
      - Formül yolda ve arazide birlikte uygulanınca:
        - GPS oranı 1,09 → **1,51** (model sivil araçlardan çok yavaş kaldı).
        - OSRM oranı 0,705 → **0,954**; ±%25 içinde kalan çift oranı %27 → **%99**.
        - İki doğrulama kaynağı ters yönü gösteriyor.
      - Formül yalnız arazide uygulanınca: GPS 1,09 ve OSRM 0,705 değişmedi. Ortalama araç hızı 9,87 → 7,81 km/sa
        oldu.
      - Neden ters yön? GPS ile OSRM zaten bu değişiklikten önce de birbiriyle çelişiyordu: GPS "model biraz yavaş",
        OSRM "model %30 hızlı" diyordu. Formüldeki sabit ×0,75 (düz yolda bile) OSRM'ye yaklaştırıyor, GPS'ten
        uzaklaştırıyor.
    - Yan eğim (yamaçta yan gitme) yok.
    - Şehir modunda araç hâlâ yalnız yolda gidiyor.
- **Su:** nehir ve göl geçilmez, **ama aynı hücrede yol varsa geçilir**. Bu, köprülerin kaba bir yaklaşımı.

### Bu sayılar nereden geldi? (Dürüst cevap)

Tobler formülü dışındaki sayılar **mühendislik varsayımı**. Ölçülmüş değerler değil, makul tahminler.
Bunları yönetmenin doğru yolu:
1. **Koddan ayır:** hepsi `config/mobility.json`'da. Model mantığı değişmeden kalibre edilir.
2. **Kuralları test et:** sayılar varsayım olsa da bazı kurallar değil. Su geçilmez, orman çayırdan
   yavaş, yol varsa nehir geçilir, ana yol toprak yoldan hızlı. `tests/test_mobility.py` bunları kontrol ediyor.
3. **Açıkça söyle:** bu katsayılar varsayım; gerçek sistemde arazi testleriyle kalibre edilir.
   NATO'nun araç hareket kabiliyeti için geliştirdiği referans model (NRMM) bu işin çok daha ayrıntılı, toprak mekaniğine kadar inen versiyonu.

### Bilinen sınırlar

- **Yol hücrelerindeki eğim:** DEM 30 m; yol yarmalarını ve viyadükleri görmez. Bir yol hücresi
  DEM'de dik görünebilir. Bu yüzden yolda eğim etkisini yumuşattık.
- **Mevsim ve hava:** çamur, kar ve su baskını yok.
- **WorldCover doğruluğu:** ESA'nın bağımsız doğrulamasına göre genel doğruluk ~%77. Sınıflar yer yer yanlış.
- **Kalabalık, engel, köprü taşıma kapasitesi** yok.

---

## 5. Kodun haritası (yeni dosyalar)

```
terrain/sources/landcover.py   WorldCover: karo adı, COG'dan pencereli okuma, önbellek, "mode" ile ızgaraya oturtma
terrain/sources/osm.py         Overpass sorgusu, önbellek, yol/akarsu sınıflandırma, rasterleştirme
terrain/analysis/mobility.py   Tobler, yaya/araç hız modelleri, 5 sınıfa ayırma (SAF fonksiyonlar)
config/mobility.json           Bütün katsayılar ve eşikler
tests/test_mobility.py         Sağduyu kuralları
```

`mobility.py`'deki **arama tablosu (lookup table)** fikrine dikkat et:

```python
tablo = np.full(256, varsayilan); tablo[10] = 0.6; tablo[30] = 0.95; ...
carpanlar = tablo[arazi_ortusu]     # 1 milyon hücre, döngü yok, tek hamle
```

Sözlükte tek tek aramak yerine sınıf kodunu doğrudan dizi indeksi olarak kullanıyoruz.
Vektörleştirmenin bir başka güzel örneği.

---

## 6. Kendini dene

1. `config/mobility.json`'da aracın `max_slope_deg` değerini 24,2'den 18'e düşür (daha zayıf bir araç).
   Geçilmez alan oranı ne kadar arttı?
2. Ormanın (`"10"`) araç hızını 4'ten 0'a indir. Harita nasıl değişti? Bu gerçekçi mi?
3. `7_gecilebilirlik_arac.png`'de bir "geçilmez" bölge bul. `5_arazi_ortusu.png` ve `3_egim.png`'ye
   bakarak nedenini açıkla: dik mi, su mu, orman mı?
4. `test_mobility.py`'ye kendi kuralını ekle. Örneğin: "kar (70) üstünde yaya, çayırdan yavaştır."
