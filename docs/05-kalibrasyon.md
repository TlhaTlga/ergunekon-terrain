# Bölüm 5: Kalibrasyon

Önce `04-dogrulama.md`'yi bitirmiş olmalısın. Kalibrasyon, doğrulamanın bulduğu farkları kapatma işi.
Bu bölüm büyüdükçe yeni adımlar eklenecek; şu an ilk adım burada.

İki tür düzeltme var ve sırası önemli:

1. **Model hatası:** Formül yanlış bir şeyi ölçüyor. Önce bunu düzelt.
2. **Katsayı ayarı:** Formül doğru ama içindeki sayılar (ör. "toprak yolda 20 km/sa") tahmin.

Katsayıyı ayarlayarak model hatasını örtmek mümkündür, ama bu kendini kandırmaktır. Hata başka
bir bölgede başka bir biçimde geri gelir. Bu yüzden önce modeli düzelttik.

---

## 5.1 Yol eğimi: yamacın değil, yolun eğimi

**Kod:** `terrain/analysis/roadgrade.py` (yeni), `terrain/sources/osm.py` → `road_lines_utm`,
`terrain/analysis/mobility.py` → `vehicle_speed(..., road_slope=...)`, `run_pipeline.py` 7. adım.
**Çıktı:** `road_slope.tif`. **Test:** `tests/test_roadgrade.py`.

### Sorun

Araç modeli bir yol hücresinin eğimini `slope.tif`'ten alıyordu. Orada her hücrenin EN DİK yöndeki
eğimi var. Ama dağ yolları yamacı dümdüz tırmanmaz:

```
  yamaç yukarı ↑
     ╭──────────╮      serpantin (zikzak) yol: her kol yamaca neredeyse paralel,
     ╰──────────╮      yani yolun kendi eğimi yamacın eğiminden çok daha az.
     ╭──────────╯
     ╰──────────
```

Doğrulama bunu sayıyla gösterdi: toprak yolda gerçek araçlar 31 km/sa giderken model 12 km/sa dedi.

### Çözüm

OSM yol çizgisini 10 m aralıklı noktalara böl, her noktada DEM'den yüksekliği oku (çift doğrusal ara
değer), yol boyunca ilerledikçe yükseklik ne kadar değişiyor ona bak:

```
eğim(s) = atan( |z(s + 75 m) − z(s − 75 m)| / 150 m )        s: yol üzerindeki mesafe
```

150 m'lik pencere bilinçli. DEM bir yüzey modeli (DSM): ormanda ağaç tepelerini de görür, gürültülüdür.
İki komşu noktanın farkını alırsan bu gürültü eğim gibi görünür. Uzun pencere gürültüyü ortalar.

Her noktanın eğimi düştüğü hücreye yazılır. Aynı hücreden iki yol geçerse önemli olan kalır
(`roads.tif` ile aynı kural). Köşeden kesilen ve hiç nokta düşmeyen yol hücreleri komşularından
doldurulur (`fill_road_gaps`).

Arazide (yol dışı) eskisi gibi yamacın en dik eğimini kullanıyoruz. Bu bilinçli bir tercih: yolsuz
bir yamaçta aracın yan yatma riski de o eğimden gelir.

### Testler neyi kanıtlıyor?

| Test | Arazi | Beklenen |
|---|---|---|
| Dümdüz tırmanan yol | 15° yamaç, yol en dik yönde | 15° |
| Eş yükselti yolu | 25° yamaç, yol yamaca paralel | ~0° |
| Serpantin | 25° yamaç, 12 kollu zikzak | ~2°, formülle hesaplanan değer |
| Öncelik | Ana yol ile patika kesişiyor | Kesişimde ana yolun eğimi |

### Sonuç (Uludağ, 102 araç izi, 2.842 parça)

> **Sürüm notu (10 Aralık):** Bu bölümdeki sayılar 5 sınıflı eski yol tablosuyla ölçüldü (04 §10–12'den önce).
> Bugünkü modelle yeniden çalıştırılmadılar. Hangi sayının hangi sürüme ait olduğu: 04 §13.


| Yol | Gerçek | Eski model | Yeni model | Oran (gerçek/model) |
|---|---|---|---|---|
| Ana yol | 84,7 km/sa | 73,2 | 78,2 | 1,16 → 1,08 |
| Bağlantı | 38,9 | 48,1 | 55,5 | 0,88 → 0,72 |
| Yerel | 33,4 | 25,1 | 28,2 | 1,31 → 1,19 |
| Toprak | 31,1 | 12,1 | 18,3 | 2,56 → 1,72 |

Toprak yolların altındaki yamaç ortalama 12,5° eğimli, yolun kendisi 3,1°.

**Dikkat: bağlantı yolu kötüleşti.** Eskiden iki hata birbirini kısmen götürüyordu: eğim modeli
aracı yavaşlatıyor, "bağlantı yolu 60 km/sa" varsayımı hızlandırıyordu. Eğimi düzeltince ikinci hata
ortaya çıktı. Model düzeltmelerinde bu sık olur, ve iyi bir şeydir: artık her hata kendi yerinde görünüyor.

Toprak yoldaki kalan fark da artık eğimden değil, `mobility.json`'daki "toprak yol 20 km/sa" tavanından.

## 5.2 Katsayıları veriden ayarlamak: çapraz doğrulamayla

**Kod:** `terrain/analysis/calibrate.py` (yeni), `terrain/report.py` → `plot_calibration`,
`run_pipeline.py` 10. adımın sonu. **Çıktı:** `9_kalibrasyon.png`, `validation.json` → `calibration`.
**Test:** `tests/test_calibrate.py`.

### Hakem: izin toplam süresi

Önceki karşılaştırmalar "hareket hâlindeki hız"a bakıyordu. Kullanıcının sorusu ise "kaç dakikada
varırım?". Bu yüzden ölçüt artık **izin toplam süresi**: ışıklar, yavaşlamalar, kısa molalar dahil.
Bu ölçüt, GPS ile OSRM arasındaki çelişkiyi (biri "model yavaş", öteki "model hızlı" diyordu)
gerçek veriyle çözdü: Uludağ'daki 10 dakikadan uzun 14 araç izinde model toplam süreyi
**%17 UZUN** buluyor. Yani en azından bu izlerde OSRM'in süreleri gerçekten de uzun.

### Ne ayarlanıyor?

- **Araç:** yol sınıfı başına bir süre çarpanı: `k = Σ gerçek süre / Σ model süresi`.
  Önerilen hız = şimdiki hız / k.
- **Yaya:** Tobler'in üç sayısı, `hız = a · e^(−b·|eğim + c|) × zemin`. Şekil (b, c) hareket hâlindeki
  parçalardan çıkarılıyor (her c için doğrusal regresyon, en iyi c seçiliyor). Düzey (a) toplam süreden.

### Çapraz doğrulama: neden ve nasıl?

Katsayıyı bir veriye göre ayarlayıp hatayı aynı veride ölçersen hata her zaman küçük çıkar. Bu bir şey
kanıtlamaz. Doğrusu: izleri 5 gruba böl, 4'üyle ayarla, ayarda hiç kullanılmamış 5.'sinde ölç, 5 kez
döndür. Bölme **iz** düzeyinde, çünkü aynı yürüyüşün parçaları birbirine çok benzer.

### Sonuç (Uludağ)

> **Sürüm notu (10 Aralık):** Bu bölümdeki sayılar 5 sınıflı eski yol tablosuyla ölçüldü (04 §10–12'den önce).
> Bugünkü modelle yeniden çalıştırılmadılar. Hangi sayının hangi sürüme ait olduğu: 04 §13.


| | İz | Şimdiki hata | Ayarlı, görülmemiş izlerde | Yön (+ model uzun) |
|---|---|---|---|---|
| Araç | 14 | %38 | %24 | +%17 → +%5 |
| Yaya | 13 | %12 | %11 | +%1 → −%1 |

Önerilen değerler: ana yol 80 → 82, bağlantı 60 → 40, yerel 30 → 28, toprak 20 → 28 km/sa.
Tobler a 6 → 5,4, b 3,5 → 1,96, c 0,05 → 0,10 (molalar dahil düz yolda 5,0 → 4,4 km/sa).

### Dürüst okuma: neden henüz config'e yazmadık?

1. **Araçta ortanca düzeliyor ama bazı izler kötüleşiyor.** Grafikte çizgilerin bir kısmı yukarı gidiyor.
   Eşiği 10 dakikadan 5 dakikaya indirince (26 iz) hata yine %44'ten %29'a iniyor, ama yön tersine dönüyor:
   kısa şehir içi yolculuklarda model süreyi KISA buluyor. Tek bir "sınıf çarpanı" bütün yolculuk
   türlerine uymuyor. Eksik bir terim var: **kilometre başına kavşak/duruş payı** (şehirde büyük, dağ
   yolunda küçük). Sıradaki model düzeltmesi bu.
2. **Yaya kazancı anlamlı değil.** 13 izde 1 puanlık fark gürültü içinde. Eğri şekli ilginç olsa da
   (Tobler'den çok daha az eğime duyarlı, en hızlı nokta %10 inişte) bunu başka bir bölgede görmeden
   kabul etmek erken.
3. **Tek bölge.** Yol haritasındaki kapı "iki bölgede" diyor. Önerilen katsayılar ikinci bir bölgede
   hiç görmeden test edilmeden uygulanmayacak.

Kısacası: ayar ortanca hatayı %38'den %24'e indirdi ama bazı yolculuk türlerinde kötüleştirdi.
Bu yüzden önce eksik terim eklenmeli.

## 5.3 İkinci bölge: ayar başka bölgeye taşınıyor mu?

**Soru:** Uludağ'da ayarlanan katsayılar Ankara'da da işe yarıyor mu? Yaramıyorsa ayar genel bir şeyi değil,
bölgenin kendine özgü bir yanını yakalamıştır ve config'e yazılmamalı. 5.2'deki "neden henüz yazmadık" listesinin
3. maddesi tam bu sınavı istiyordu.

**Nasıl ölçtük?**
- Hat artık başka bir bölgede çalışabiliyor: `config/ankara_dogu.json` (Hasanoğlan çevresi, 34 × 22 km, 30 m).
- `config/routes.json`'a `"region": "uludag"` eklendi. Rota noktaları Uludağ'a ait olduğu için başka bölgede rota
  adımı atlanıyor; hattın geri kalanı çalışıyor.
- Yeni seçenek `--transfer`: başka bölgenin `validation.json`'unu okur. O bölgede **bütün veriyle** ayarlanmış
  katsayıları bu bölgenin izlerine, hiç yeniden ayarlamadan uygular.
  - Kod: `calibrate.py` içinde `evaluate_vehicle_transfer` ve `evaluate_walking_transfer`.
  - Çıktı: `validation.json` → `calibration_transfer`.
- Çalıştırdığımız komutlar:

```bash
python run_pipeline.py --config config/uludag.json
python run_pipeline.py --config config/ankara_dogu.json --transfer data/output/uludag/validation.json
python run_pipeline.py --config config/uludag.json --transfer data/output/ankara_dogu/validation.json
```

**Sonuç (bugünkü 7 sınıflı model, 10 Aralık; hata = izin toplam süresi, ortanca)**

| | Uludağ (14 araç izi) | Ankara doğusu (23 araç izi) |
|---|---|---|
| Şimdiki model | %32 · model süreyi **uzun** buluyor (+%32) | %50 · model süreyi **kısa** buluyor (−%50) |
| Kendi bölgesinde ayarlı, görülmemiş izlerde (5 katlı) | %22 (+%6) | %18 (−%17) |
| **Öbür bölgede ayarlanmış katsayılarla** | **%104** (+%104), Ankara'nın ayarıyla | **%49** (−%49), Uludağ'ın ayarıyla |

Önerilen yol hızları iki bölgede ters yönlere gidiyor:

| | Otoyol | Devlet yolu | Ana cadde | Bağlantı | Yerel | Toprak |
|---|---|---|---|---|---|---|
| Şimdiki (km/sa) | 90 | 80 | 50 | 40 | 30 | 20 |
| Uludağ önerisi | 108 | 89 | 47 | 40 | 28 | 28 |
| Ankara önerisi | 96 | 72 | 40 | 24 | 16 | 14 |

**Okuma:**
- Bölge içinde ayar iki yerde de güzel çalışıyor (%32 → %22, %50 → %18).
- **Ama bölgeden bölgeye taşınmıyor.** Uludağ'ın ayarı Ankara'da hiçbir şey kazandırmıyor (%50 → %49).
- Ankara'nın ayarı Uludağ'da hatayı üçe katlıyor (%32 → %104).
- Yani yol sınıfı başına tek bir süre çarpanı, bölgenin genel bir özelliğini değil o bölgedeki sürüş koşullarını
  ölçüyor. Bu ayar `mobility.json`'a yazılırsa bir bölgeyi düzeltip öbürünü bozar.

**Neden ters yönde?** Ham GPS'te izlerin ne kadar süre durduğunu ölçtük. Ölçüm hız < 3 km/sa olan anlar üzerinden,
10 dakikadan uzun ve ortanca hızı 12 km/sa'in üstündeki 18'er iz üzerinde yapıldı:

| | Uludağ | Ankara doğusu |
|---|---|---|
| Durma payı (iz başına ortanca) | %10 | %28 |
| Durma payı (toplam süre içinde) | %19 | %28 |
| İz başına dağılım (%10 / %50 / %90) | %3 / %10 / %39 | %17 / %28 / %38 |

Ankara'daki izler çoğunlukla şehir içi: ışık, trafik ve park duruşları süreye giriyor. Kaba bir hesap yapalım:
model yalnız hareket süresini bilseydi, %28 durma tek başına ~%28'lik bir "model kısa" hatası doğururdu. Kalanı
şehir içi caddelerdeki yavaş hareketten geliyor (04 §9'da secondary/tertiary oranı 0,63). Uludağ'da ise izler
dağ ve devlet yolunda; araçlar modelden hızlı gidiyor.

**Bu, projenin bir kararıyla doğrudan ilgili.** Araç modeli askeri intikal içindir: trafik ışığı ve trafik kuralı
cezası **bilerek eklenmiyor**. Sivil GPS izlerinin toplam süresi ise tam da bu duruşları içeriyor. Bu yüzden
"kapıdan kapıya toplam süre" hakemi şehir içinde bizim modelimiz için yanlış hakem. Ankara'nın −%50'sinin büyük
kısmı, modelin bilerek dışarıda bıraktığı şeyi ölçüyor.

**Karar:** `mobility.json` **değiştirilmedi**. İki bölgede de görülen tek tutarlı şey 04 §9'daki bulgu: şehir içi
ana cadde ve bağlantı yolunda araçlar yavaş. Hareket hâlindeki hızlarda bile bu böyle.

**Sıradaki adım (yapıldı, §5.4):** Araç kalibrasyonunu **hareket süresiyle** (duruşlar çıkarılarak) yapmak.
Bu, askeri modelin sorusuyla ("ışıkta beklemeyen bir araç ne kadar hızlı gider?") uyumlu bir hakem olur. Kavşak ve
dönüşte fiziksel yavaşlama ayrı bir terim olarak eklenir (06 §6.26, "dönüşte yavaşlama").

**Yaya:** Ankara'da yalnız 4 yaya izi var (24 parça); yaya kalibrasyonu ikinci bölgede sınanamadı. Tobler önerisi
hâlâ tek bölgeye (Uludağ, 13 iz) dayanıyor.

**Testler:** `tests/test_calibrate.py`'ye 3 yeni test eklendi:
- Kuralı aynı olan başka bir "bölgede" taşınan ayar hatayı düşürüyor.
- Kuralı farklı olan bölgede taşınan ayar hatayı büyütüyor; sınama bunu yakalıyor.
- Genel çarpan da kaydediliyor.

## 5.4 Hakem değişti: toplam süre yerine hareket süresi

**Neden?** §5.3'ün sonucu: şehir içi sivil izlerin toplam süresi ışık, trafik ve park duruşlarını içeriyor.
Askeri araç modeli bunları bilerek içermiyor. Doğru hakem "araç hareket ederken ne kadar sürdü?" sorusu.

**Hareket süresi nasıl ölçülüyor?** Kod: `validate.py` → `moving_duration`.
- Parçanın noktaları 25 m'lik pencerelere ayrılır.
- Pencere 5 km/sa'ten hızlı geçildiyse süresi olduğu gibi sayılır.
- Yavaş geçildiyse araç orada durmuş demektir. O pencerenin uzunluğu, parçanın kendi hareket hızıyla geçilmiş
  sayılır. Örnek: 10 m/sn giden bir araç 25 m'lik bir pencerede 60 sn beklediyse, o pencereye 60 sn değil 2,5 sn
  yazılır.
- Neden 25 m'lik pencere? Duran bir araçta GPS her saniye birkaç metre titrer; ham noktalara bakılsa bu titreme
  hareket gibi görünürdü. Test bunu deniyor: 60 sn'lik bir duruşta ±2 m titreyen iz, duruşu doğru çıkarıyor.
- Kavşak öncesi yavaşlama ve kalkışta hızlanma 5 km/sa'in üstünde kaldığı sürece **hareket** sayılır. Bunlar
  fiziksel yavaşlamalar, askeri araç için de geçerli.
- Parçada hiç hareket yoksa (araç baştan sona durmuş) o parça bu hakemle sınanmaz.

**Kod:**
- `calibrate.py`: `calibrate_vehicle` ve `evaluate_vehicle_transfer` artık `target="toplam" | "hareket"` alıyor.
- Hat iki hakemi yan yana raporluyor: `validation.json` → `calibration.vehicle` ve `calibration.vehicle_moving`.

**Sonuç (bugünkü model, 10 Aralık):**

| | Uludağ | Ankara doğusu |
|---|---|---|
| Araç parçalarında duruşa giden süre | %4 | %17 |
| **Toplam süre hakemi:** şimdiki → kendi ayarı (görülmemiş izlerde) | %32 → %22 (14 iz) | %50 → %18 (23 iz) |
| **Hareket süresi hakemi:** şimdiki → kendi ayarı | %53 → %14 (12 iz) | %24 → %20 (14 iz) |
| Hareket hakemi, yön (şimdiki model) | +%53 (model süreyi **uzun** buluyor) | −%23 (model süreyi **kısa** buluyor) |
| Hareket hakemi, **öbür bölgenin ayarıyla** | %53 → %52 | %24 → %28 |

Önerilen yol hızları, hareket hakemiyle (km/sa):

| | Otoyol | Devlet yolu | Ana cadde | Bağlantı | Yerel | Toprak |
|---|---|---|---|---|---|---|
| Şimdiki | 90 | 80 | 50 | 40 | 30 | 20 |
| Uludağ | 98 | 81 | 48 | 40 | 33 | 32 |
| Ankara | 91 | 74 | 44 | 34 | 28 | 21 |
| (Toplam hakemle Ankara, §5.3) | 96 | 72 | 40 | 24 | 16 | 14 |

**Okuma:**
- **Hakem değişince Ankara'daki fark yarıya indi.** Model hatası −%50'den −%23'e geriledi. Ankara'nın önerdiği hızlar
  da bugünkü değerlere çok yaklaştı (ör. yerel yol 16 → 28, bağlantı 24 → 34). Yani §5.3'teki farkın yarısı
  gerçekten duruşlardı.
- **İki bölge artık bazı sınıflarda aynı yönü gösteriyor:** otoyol biraz hızlı (91–98), ana cadde biraz yavaş
  (44–48). Devlet yolu ve bağlantı yolunda bölgeler ayrışıyor. Toprak yol çok ayrışıyor: Ankara'da çok az toprak
  yol izi var (04 §9: 49 parça).
- **Ama ayar hâlâ bölgeden bölgeye taşınmıyor** (%53 → %52, %24 → %28). Kalan fark bölge düzeyinde bir sapma:
  Uludağ'da araçlar modelden hızlı, Ankara'da yavaş. Tek bir sınıf çarpanı tablosu ikisini birden düzeltemiyor.
- **İz sayısı azaldı.** Hareket hakeminde, hareket süresi 10 dakikayı geçen iz sayısı düşüyor: Uludağ'da 14'ten
  12'ye, Ankara'da 23'ten 14'e. İki hakemin sayıları birebir aynı izler üzerinden değil.

**Karar:** `mobility.json` **yine değiştirilmedi**. Bölge içinde iyi çalışan ama bölgeler arasında taşınmayan bir
ayarı config'e yazmak, bir bölgeyi düzeltip öbürünü bozar.

**Bundan sonra ne olabilir? (denenmedi):**
- **Üçüncü bölge.** Özellikle dağlık ve toprak yollu bir yer: Uludağ'daki "araçlar modelden hızlı" bulgusu
  tekrarlanıyor mu?
- **Bölgeden bağımsız açıklayıcılar.** Yol sınıfı tek başına yetmiyor; hız sınırı (`maxspeed`), şerit sayısı,
  virajlılık gibi OSM bilgileri ya da fiziksel dönüş yavaşlaması (06 §6.26) farkı açıklayabilir mi?
- **İki bölgenin verisini birlikte ayarlayıp üçüncü bölgede sınamak.**

**Testler:**
- `tests/test_validate.py`'ye 3 yeni test eklendi:
  - sabit hızda hareket süresi = toplam süre;
  - 60 sn'lik duruş çıkıyor ve GPS titremesi hareket sayılmıyor;
  - hiç hareket yoksa sonuç NaN.
- `tests/test_calibrate.py`'ye 1 yeni test eklendi: ışıkta beklenen süre toplam hakemde çarpanı ~1,4'e çekiyor,
  hareket hakeminde ~1,0'da kalıyor.

## 5.5 Kalibrasyon yerine: ölçülmüş belirsizliği göstermek

**Neden?** §5.3–5.4'e göre ayar bir bölgeden ötekine taşınmıyor, o yüzden `mobility.json` değişmedi. Ama ölçtüğümüz
hatalar boşa gitmiyor. Modelin ne kadar şaşabileceğini kullanıcıya göstermek dürüst bir yol.

**Nasıl?** Kod: `terrain/analysis/uncertainty.py`.
- Her iz için hata e = (model − gerçek) / gerçek. Bu, ayardan **önceki** hata, yani servisin şu an kullandığı
  modelinki.
- Hata, oran olarak yazılır: gerçek/model = 1/(1+e).
- Bütün bölgelerin izleri tek havuzda toplanır. Bu oranların %10 ve %90'lık dilimleri alınır.
- Kullanılan hakemler:
  - araç: hareket süresi (§5.4);
  - yaya: toplam süre.
- 8'den az iz varsa o mod için aralık verilmez.

**Neden havuz?** Kullanıcının seçtiği alan ölçülen bölgelerden hiçbiri olmayabilir. Bölgeler arasındaki fark da
belirsizliğin parçası; havuz onu aralığa katar.

**Sonuç (10 Aralık):**

| Mod | İz | Gerçek/model, %10 | ortanca | %90 |
|---|---|---|---|---|
| Araç | 26 (Uludağ 12, Ankara 14) | 0,61 | 1,00 | 1,65 |
| Yaya | 13 (yalnız Uludağ) | 0,79 | 0,99 | 1,17 |

Okuma: model "10 dk" diyorsa, araç için gerçek süre izlerin ~10'da 8'inde 6–17 dk arasında kaldı. Araçta ortanca tam
1,00 çıktı: Uludağ'daki "model uzun" ile Ankara'daki "model kısa" birbirini dengeliyor.

**Dürüstçe sınırları:**
- **Az iz var.** Araçta 26, yayada 13 iz, yani dilimler kaba.
- **Yaya tek bölge.** Yaya aralığı tek bölgeden geliyor.
- **Yeni alan.** Yeni bir alanın sapması bu aralığın dışında kalabilir.

**Yeniden üretmek için** (yeni bir bölgede hat çalıştırınca):

```bash
python -m terrain.analysis.uncertainty data/output/uludag/validation.json data/output/ankara_dogu/validation.json
```

Arayüzdeki karşılığı: 06 §6.27. Testler: `tests/test_uncertainty.py` (6 test) ve `tests/test_service.py` (1 test).

## Kendini dene

1. `python run_pipeline.py` çalıştır. 7. adımdaki "arazi → yol boyunca" eğim satırlarına bak.
2. `road_slope.tif`'i QGIS'te `slope.tif` ile yan yana aç. Serpantin bir yol bul ve iki haritadaki farkı gör.
3. `roadgrade.py`'de `WINDOW_M`'yi 150'den 30'a indir, hattı tekrar çalıştır. Toprak yol eğimi ne oldu? Neden?
4. `calibrate.py`'de `MIN_TRACK_S`'yi 600'den 300'e indir. Araç sonucunun yönü nasıl değişti? Neden?
5. `9_kalibrasyon.png`'de ayardan sonra kötüleşen bir araç izi bul (çizgisi yukarı gidiyor). `validation.json`'dan
   kimliğine bak. Sence neden kötüleşti?
