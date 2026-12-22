# Bölüm 4: Doğrulama

Önce `03-rota-planlama.md`'yi bitirmiş olmalısın. Bu bölümün sonunda şunları anlatabilmelisin:
- "Algoritma doğru" ile "model doğru" arasındaki farkı.
- Modeli harita bazlı, otomatik ve her bölgede çalışan bir yöntemle nasıl test ettiğimizi.
- Doğrulama kodunun kendisini nasıl doğruladığımızı.

---

## 1. İki ayrı "doğru"

| Soru | Nasıl cevaplanır | Durum |
|---|---|---|
| A* verilen kurallara göre en iyi yolu buluyor mu? | Dijkstra ve bağımsız Python kodu ile karşılaştırma | ✓ 118 rastgele rotada birebir |
| Kurallar (hızlar, katsayılar) gerçeğe uyuyor mu? | Gerçek hareket verisiyle karşılaştırma | Bu bölüm |

Birincisi **doğrulama (verification)**: kodu doğru yazdık mı? İkincisi **geçerleme (validation)**: doğru
şeyi mi modelledik? Mühendislikte ikisi ayrı sorulur.

## 2. Neden her harita için ayrı veri gerekmiyor?

Modelin kuralları her yerde aynı: eğim yavaşlatır (Tobler), orman yavaşlatır, yol hızlandırır.
Kuralları farklı türde birkaç bölgede ölçüp düzeltirsin, hata payını raporlarsın, sonra model her
haritaya uygulanır. Hava tahmin modelleri de böyle: her köye istasyon kurulmaz.

Bu yüzden doğrulama adımı **bölgeden bağımsız** yazıldı. Verilen bbox için veriyi kendisi bulur. Veri
azsa "bu bölge için yapılamadı" der, hattı durdurmaz.

## 3. Yaya: OpenStreetMap'in açık GPS izleri

OSM'ye harita çizen gönüllüler GPS kayıtlarını yükler. API, bir kutu içindeki noktaları sayfa sayfa
verir (sayfa başı 5000). Sadece sahibinin "zamanıyla paylaşılabilir" dediği izler sıralı ve zamanlı
gelir; hız hesabı için sadece onları kullanıyoruz. Kimin yüklediğiyle ilgilenmiyoruz.

Kod: `terrain/sources/gpstraces.py` (indirme, önbellek) ve `terrain/analysis/validate.py` (hesap).

### 3.1 GPS gürültüsü tuzağı (testin yakaladığı hata)

İlk yazdığım sürüm, ardışık noktalar arasındaki adımları toplayarak yol uzunluğunu ölçüyordu.
Sahte yürüyüşçülerle test ettim: modelden **%15 yavaş** yürüttüğüm insanlar için ölçüm
**%35 hızlı** dedi.

Sebep: GPS her noktada birkaç metre sapar. Noktalar sıksa (1-5 sn) adımlar da birkaç metredir ve
sapmalar toplanınca yol zikzak yapıp uzar.

```
gerçek yol:   ●────────●────────●          adımlar toplamı ≈ gerçek
GPS:          ●╲  ╱●╲  ╱●╲  ╱●             adımlar toplamı >> gerçek
                ●     ●     ●
```

Çözüm: **seyreltme**. Bir noktayı ancak son alınan noktadan en az 25 m uzaktaysa al, aradakileri atla.
Sapma 25 m'lik adımlarda birkaç yüzdeye iner; virajlar da 25 m çözünürlükle izlenir. Düzeltmeden sonra
aynı test 0,84 ölçtü (beklenen 0,85). Bu hatayı gerçek veride değil testte yakaladık. Testin değeri tam da bu.

### 3.1b Gerçek verinin yakaladığı üç tuzak daha

Uludağ'da ilk gerçek çalıştırma "yeterli veri yok" dedi. Veri vardı; kod onu işleyemiyordu:

1. **Aynı saniye.** Noktaların %87'sinde zaman bir öncekiyle aynıydı: cihazlar saniyede birkaç nokta
   kaydediyor, OSM zamanı tam saniyeye yuvarlıyor. Kod "zaman ilerlemedi = sinyal koptu" deyip her
   seferinde parçayı sıfırlıyordu. Artık sadece geriye giden zaman kopma sayılıyor.
2. **Seçim yanlılığı.** "90 m'de kes, 10 sn'den kısa sürdüyse at" kuralı, 32 km/sa'ten hızlı her parçayı
   atıyordu. Sonuç: her yol sınıfında gerçek hız tıpatıp 25 km/sa. Şüphe uyandıran işaret tam olarak bu
   tekdüzelikti. Artık kısa kalan parça atılmıyor, uzamaya devam ediyor.
3. **Yanlış hücre.** Yol 1 hücre genişliğinde çizildiği için GPS noktası yanındaki orman hücresine
   düşebiliyor. Model hızı o hücreden alınınca araç modeli haksız yere yavaş görünüyordu. Artık sadece
   yol hücrelerinin hızı kullanılıyor.

Ders: doğrulama kodu da bir model. O da doğrulanmalı. Sahte veriyle test ve "bu sonuç fazla düzgün
değil mi?" diye sormak buna dahil.

### 3.2 Hangi iz yürüyüş?

İzin türü bilinmiyor. Ortanca hızına bakıyoruz: ≤ 7 km/sa yaya, ≥ 20 km/sa araç, arası belirsiz
(muhtemelen bisiklet) ve kullanılmıyor. Yaya izlerinde molalar (0,5 km/sa altı) atılıyor. Tobler
hareket hâlindeki hızı tahmin eder, molaları değil.

### 3.3 Ne ölçüyoruz?

- **oran = gerçek hız / model hızı.** 1 = mükemmel. 0,8 = model %25 fazla iyimser.
  Yolda ve arazide ayrı ayrı, her arazi örtüsü sınıfı için ayrı ayrı.
- **İz süresi hatası.** Her iz için modelin toplam süre tahmini ile gerçek süre. Kullanıcının
  gerçekte merak ettiği sayı bu: "4 saat sürer dediğin yol kaç saat sürdü?"
- **"Model geçilmez dedi, ama biri geçti" sayısı.** Modelin en tehlikeli hatası. Ama dikkat: GPS'in
  5-10 m hatası, bir noktayı 30 m'lik hücre kenarında komşu hücreye (mesela dere hücresine) düşürebilir.
  Bu sayının birkaç tane olması normal, çok olması bir uyarıdır.
- **Grafik `9_dogrulama_yaya.png`:** eğime göre gerçek hızların ortancası (noktalar) ve modelin
  eğrisi. Model eğrisi noktaların hep üstündeyse model iyimser, altındaysa temkinli.

## 4. Araç: OSRM ile karşılaştırma

OSRM, OSM yol ağında araç rotası hesaplayan bağımsız, yaygın bir motor. Hız sınırları, kavşaklar,
dönüş cezaları onda var, bizde yok. Bölgeden birbirine en az 2 km uzak 10 yol noktası seçip
(90 çift) iki sistemin sürelerini karşılaştırıyoruz.

Adil olsun diye bizim tarafta aracı **sadece yollara** kısıtlıyoruz (normalde arazi aracı yoldan
çıkabiliyor, OSRM çıkamaz). 10 noktanın her birinden **tek bir Dijkstra** ile bütün hücrelere süre
hesaplanıyor (`route.costs_from`). 90 ayrı A* yerine 10 arama yeterli.

Beklenti: bizim model OSRM'den hızlı çıkabilir. Kavşak, trafik ışığı ve şehir içi yavaşlama yok;
yol hızları (80/60/30) varsayım. Grafik `9_dogrulama_osrm.png`: köşegen tam uyum, gri bant ±%25.

## 5. Araç: gerçek sürüş izleri

Uludağ'da indirdiğimiz izlerin çoğu araç izi çıktı: harita gönüllüleri yolları arabayla dolaşıp
kaydetmiş. Bunları da kullanıyoruz: yol sınıfına göre gerçek sürüş hızı ile modelin o yol
hücrelerindeki hızı (`9_dogrulama_arac.png`).

İlk Uludağ sonucu (102 araç izi, 242 km):

| Yol | Gerçek | Model | Yorum |
|---|---|---|---|
| Ana yol | 65 km/sa | 74 | model %12 iyimser (trafik, viraj) |
| Bağlantı yolu | 36 | 51 | model belirgin iyimser |
| Yerel yol | 30 | 27 | yakın |
| Toprak yol | 26 | 9 | **model çok kötümser** |

Toprak yoldaki fark, 2. bölümde "bilinen sınır" diye yazdığımız şeyi ölçülebilir hâle getirdi: yol
hücresinin eğimini arazinin eğiminden alıyoruz. Dağ yolu ise yamacı virajlarla, hafif eğimle tırmanır.
Model 25°'lik yamaçta "yol da 25° dik" sanıp aracı yavaşlatıyor. Doğru çözüm, yol eğimini yol
doğrultusunda ölçmek. OSRM karşılaştırması da (model/OSRM süre 0,74) ana yollarda iyimserliği doğruluyor.

**OSRM'in herkese açık sunucusu bir demo.** Bölge başına tek istek atıp önbelleğe alıyoruz.
Ciddi kullanımda OSRM Docker ile kendi makinende çalıştırılır.

## 6. Sonuçlar gelince ne yapacağız? (Kalibrasyon)

Doğrulama bir not kâğıdı değil, bir düzeltme aracı:
- Yaya oranı her yerde ~0,8 ise bütün yaya hızlarını 0,8 ile çarparız (tek katsayı).
- Sadece ormanda düşükse `mobility.json`'daki orman çarpanını düşürürüz.
- Sonra doğrulamayı **başka bir bölgede** tekrar çalıştırırız. Uludağ'da ayarladığımız katsayılar
  Kaz Dağları'nda da tutuyorsa model genelleşiyor demektir. Aynı veriyle hem ayarlayıp hem test
  edersen kendini kandırırsın (aşırı uyum, *overfitting*).

## 7. Sınırlar

- OSM GPS izlerinin sayısı bölgeye göre çok değişir. Az izli bölgelerde sonuç güvenilmez; rapor iz
  ve parça sayısını bu yüzden hep yazıyor.
- İzleri yükleyenler harita gönüllüleri: genelde yol ve patika üzerindeler. Sık ormanda arazide yürüme
  verisi azdır. Modelin en belirsiz kısmı en az test edilen kısım.
- Gizlilik nedeniyle zamanlı izler tüm izlerin sadece bir kısmı.
- Görüş analizi bu adımda doğrulanmıyor (ileride: GDAL'ın görüş aracıyla bağımsız karşılaştırma).

## 8. Kendini dene

1. `python run_pipeline.py` çalıştır. Kaç iz bulundu, kaçı yaya? Oran 1'e ne kadar yakın?
   (İlk çalıştırma bölgeyi ~5 km'lik karelere bölüp her kareyi ayrı indirir: birkaç dakika sürer, sonra önbellekten.)
2. `9_dogrulama_yaya.png`'de model eğrisi noktaların üstünde mi altında mı? Ne demek?
3. `config/uludag.json`'ı kopyalayıp başka bir bölge (mesela Kaz Dağları) için bir config yaz, hattı
   `--config` ile çalıştır. İki bölgenin doğrulama sonuçları tutarlı mı?

## 9. İki araç doğrulaması neden çelişiyor? (iki bölgede ölçüm)

Uludağ'da GPS "model biraz **yavaş**" diyordu (gerçek/model 1,09), OSRM "model ~%30 **hızlı**" diyordu
(bizim/OSRM 0,705). Bütün yol hızlarını ×0,75 yapınca OSRM düzeliyor (0,954), GPS bozuluyordu (1,51).
Nedenini ölçtük. Sonra aynı ölçümü ikinci bir bölgede (Ankara doğusu, Hasanoğlan çevresi) tekrarladık,
çünkü tek bölgede bulunan bir sebep genel bir kural olmayabilir.

**Kodda ve `mobility.json`'da değişiklik yapılmadı.** Ölçüm, proje dışında duran bir betikle yapıldı.
Betik yalnız projenin kendi fonksiyonlarını çağırıyor (ızgara, arazi örtüsü, OSM yolları, yol eğimi,
araç hızı, GPS parçaları, OSRM tablosu); bölgeyi `--bbox batı,güney,doğu,kuzey` ile alıyor. Yani
yöntem Uludağ'a bağlı değil, her kutuda çalışıyor. Hatta henüz eklenmedi; bu ayrı bir iş.

### Yöntem (her bölgede aynı)

1. **GPS araç parçaları** hattaki gibi çıkarılır, ama ek olarak her parçanın hangi **OSM yol türünden**
   geçtiği bulunur (`motorway`, `trunk`, `primary`, `secondary`, `tertiary`, yerel, `track`). Bizim
   4 yol sınıfımız bunları birleştiriyor: "Ana yol" = motorway + trunk + primary, hepsi 80 km/sa.
   Ayrıca şehir içi/dışı (WorldCover "yapılaşmış alan"), eğim yönü, parça uzunluğu ve duraklama eşiğine
   göre kırılım alınır. 20 parçadan az olan kırılım yorumlanmaz.
2. **OSRM çiftleri** hattaki gibi seçilir (yollarda rastgele, birbirinden ≥2 km uzak 10 nokta).
   Bizim rotalarımızın hangi yol türlerinden geçtiği ölçülür.
3. **Ayrıştırma:** toplam süre oranı üç çarpana bölünür:
   bizim/OSRM süre = (bizim/OSRM **uzunluk**) × (gerçek/model **hız**) × (OSRM/gerçek **hız**).
   "Gerçek hız" = GPS'te o yol türünde ölçülen ortanca hızların, bizim rotalardaki uzunluk paylarıyla
   harmonik ortalaması (bir **tahmin**: parça ortancası, süreye göre ağırlıklı değil).
4. **Karşı-olgusal deneme:** modelin hızı her yol türünde GPS oranıyla çarpılır, OSRM çiftleri yeniden
   hesaplanır. "Model gerçek sürücülere uysaydı OSRM'le ne kadar uyardı?" sorusunun cevabı.

### Sonuçlar

**GPS: gerçek/model oranı, OSM yol türüne göre**

| Yol türü | Uludağ (parça · oran) | Ankara doğusu (parça · oran) |
|---|---|---|
| motorway | 92 · **1,50** | 486 · **1,21** |
| trunk | 1094 · **1,20** | 1548 · 1,00 |
| primary | 237 · **0,69** | 1278 · **0,63** |
| secondary | 346 · **0,62** | 352 · **0,63** |
| tertiary | 291 · 0,83 | 400 · **0,64** |
| yerel | 112 · 1,19 | 413 · 0,97 |
| track | 669 · 1,72 | 49 · 1,19 |
| **Hepsi (ortanca)** | 2842 · **1,09** | 4529 · **0,84** |

**OSRM ve ayrıştırma**

| | Uludağ | Ankara doğusu |
|---|---|---|
| bizim/OSRM süre (çift ortancası) | 0,705 (±%25 içinde %27) | 0,780 (±%25 içinde %61) |
| OSRM noktaları şehir içinde | 8 / 10 | 6 / 10 |
| Rotalarımızın uzunluğu | trunk %45, primary %27, sec. %12, ter. %13 | trunk %35, ter. %25, sec. %12, primary %11, motorway %10 |
| Uzunluk çarpanı (bizim rota kısa) | 0,953 → farkın ~%14'ü | 0,934 → ~%28'i |
| Model, gerçek sürücülerden hızlı | 0,836 → ~%53'ü | 0,781 → ~%103'ü |
| OSRM ile gerçek sürücü farkı | 0,896 (OSRM **yavaş**) → ~%33'ü | 1,077 (OSRM **hızlı**) → ~%−31 |
| Karşı-olgusal: model GPS'e göre düzeltilse | 0,705 → **0,809**, ±%25 içinde %56 | 0,780 → **0,995**, ±%25 içinde %93 |

(Payların toplamı 1; Ankara'da OSRM farkı ters yönde olduğu için payı eksi çıkıyor.)

### Ne tekrarlandı, ne tekrarlanmadı?

**İki bölgede de tekrarlanan (güvenilir):**
- **Model şehir içi primary/secondary yollarda ~%35–40 fazla hızlı** (oran 0,62–0,69).
  Bu, iki bölgede de en sağlam bulgu.
- **Otoyolda model yavaş** (1,21–1,50). Trunk'ta yavaş ya da doğru (1,00–1,20).
- Sebep "Ana yol" sınıfının kaba olması: otoyolla şehir içi caddeye aynı 80 km/sa veriliyor.
- **GPS'in toplam oranı, izlerin hangi yollarda yoğunlaştığına bağlı.** Uludağ'da izler trunk ve
  toprak yolda yoğun, oran 1,09. Ankara'da izlerin daha büyük kısmı şehir içi primary'de, oran 0,84.
  Yani tek sayılık bir "GPS oranı" bölgeden bölgeye bu karışım yüzünden değişir. Uludağ'daki
  "çelişki" büyük ölçüde bundan doğuyordu.
- Bizim rotalarımız OSRM'inkinden %5–7 kısa (ızgara yürüyüşü köşe kırpıyor; tek yön yasağı yok).
  Hangisinin ne kadar katkı verdiğini ayırmadık.
- Duraklama eşiği ortancayı az değiştiriyor (Uludağ 1,084 / 1,086 / 1,090; Ankara 0,831 / 0,838 /
  0,853 için 0 / 5 / 10 km/sa). Tek bir iz sonucu çekmiyor (en büyük iz parçaların %5'i / %3'ü).
- Uzun parçaların oranı yüksek (≥300 m: 1,61 / 1,46), çünkü uzun parçalar çoğunlukla otoyol.
  Etkinin kaynağı uzunluk değil, yol türü.

**Tekrarlanmayan (bölgeye özgü, genelleme yapma):**
- **"OSRM gerçek sürücülerden yavaş" Uludağ'a özgü.** Ankara'da OSRM gerçek sürücülerden %8 hızlı çıktı.
  OSRM'e "doğru cevap" gibi bakılmamalı; o da bir model.
- **Eğim yönü.** Uludağ'da ana yol dışında yokuş yukarı oran 1,18 (model yokuşta fazla yavaşlatıyor
  gibi), Ankara'da iniş/düz/çıkış hepsi ~0,74. Ankara düz olduğu için eğim etkisini ölçemiyor;
  bu soru dağlık ikinci bir bölge ister.
- **Toprak yol (track).** Uludağ'da 669 parça ve oran 1,72; Ankara'da yalnız 49 parça (1,19). Toprak yol
  hızı şimdilik tek bölgeye dayanıyor.
- **Şehir içi/dışı kırılımı** tek başına bir şey açıklamıyor. Şehir içinde hem trunk hem cadde var;
  belirleyici olan yol türü.

### Bu ne demek? (öneriler, uygulanmadı)

1. **"Ana yol" sınıfı bölünmeli** (en az motorway/trunk ↔ primary). Ya da OSM türü korunmalı.
   İki bölgede de tutarlı çıkan tek düzeltme bu. Bunun için `mobility.json` ve `osm.ROAD_CLASSES`
   değişmeli. **Uygulandı, bkz. §10.**
2. **Tek bir genel çarpan yanlış çözüm.** ×0,75 bir yol türünü düzeltirken öbürünü bozuyor.
3. **Doğrulama raporu yol türüne göre verilmeli.** Tek sayılık oran bölgenin yol karışımını ölçüyor,
   modelin doğruluğunu değil. Hattın doğrulama adımını her bölge için böyle çalışır hâle getirmek ayrı
   bir iş.
4. Kalibrasyon önerisi de (bölüm 6) bölgeye göre değişecek. Ankara'nın sayılarıyla Uludağ'ınkiler
   birlikte, iz bazlı ayrımla yapılmalı.

### Denenmeyenler

- Üçüncü bir bölge, özellikle dağlık ve toprak yollu bir yer (eğim ve track sonuçlarını sınamak için):
  denenmedi.
- OSRM'in kendi süresini parçalarına ayırmak (dönüş cezası 7,5 sn, `maxspeed` etiketleri, profildeki
  0,8 çarpanları): denenmedi. Bu yüzden OSRM'in neden Uludağ'da yavaş, Ankara'da hızlı olduğunu bilmiyoruz.
- Kavşak ve ışık sayısını GPS izinde saymak: denenmedi.
- Süreye göre ağırlıklı yol türü hızları: denenmedi. "Gerçek hız" bu yüzden tahmin.
- Kısa rota farkını ızgara etkisi ve tek yön diye ayırmak: denenmedi.

## 10. "Ana yol" ikiye bölündü (uygulandı)

**Ne değişti?** `terrain/sources/osm.py → ROAD_CLASSES` ve `config/mobility.json`:

| Kod | Sınıf | OSM türleri | Hız |
|---|---|---|---|
| 1 | Otoyol / devlet yolu | motorway, trunk (+ bağlantıları) | 80 km/sa (değişmedi) |
| 2 | **Ana cadde (yeni)** | primary (+ bağlantısı) | **50 km/sa** |
| 3 | Bağlantı yolu | secondary, tertiary | 60 km/sa (§11 ile 40 oldu) |
| 4 | Yerel yol | residential, unclassified, service… | 30 km/sa |
| 5 | Toprak yol | track | 20 km/sa |
| 6 | Patika | path, footway… | araç için 0 |

Eski 2–5 numaralı sınıflar 3–6'ya kaydı. Hazır alanların dosyaları eski numaralarla üretildiği için format
sürümü 8'e çıktı: bütün alanlar bir sonraki açılışta yeniden hazırlanır.

**50 km/sa nereden geldi?** §9'daki GPS ölçümünden. Primary'de gerçek/model oranı Uludağ'da 0,69 (×80 = 55),
Ankara doğusunda 0,63 (×80 = 50) çıkmıştı. Düşük olanı seçtik.

**Önce → sonra** (aynı veri, aynı OSRM noktaları):

| | Uludağ önce | Uludağ sonra | Ankara doğusu önce | Ankara doğusu sonra |
|---|---|---|---|---|
| GPS gerçek/model, hepsi | 1,09 | 1,16 | 0,84 | **0,96** |
| GPS, primary | 0,69 | **1,09** | 0,63 | **0,995** |
| bizim/OSRM süre | 0,705 (±%25 içinde %27) | 0,737 (%44) | 0,780 (%61) | 0,808 (**%78**) |
| Kalibrasyondan önceki iz hatası | %38 | **%28** | ölçülmedi | ölçülmedi |

Uludağ ölçümü `run_pipeline.py` ile, Ankara ölçümü §9'daki bölgeden bağımsız betikle yapıldı. Betikte sınıf
numaraları yeni düzene göre düzeltildi.

**Bunlar ne anlatıyor?**
- Primary artık iki bölgede de gerçeğe yakın.
- Uludağ'da GPS toplam oranı 1,09'dan 1,16'ya çıktı; bu "kötüleşme" değil. Uludağ'da izlerin çoğu otoyol ve
  devlet yolunda, orada model hâlâ yavaş (oran 1,21). Önceden primary'deki fazla hız bu yavaşlığı ortalamada
  saklıyordu.
- Ankara'da bütün sayılar düzeldi.

**Hâlâ kalan sorunlar:**
- Bağlantı yolu (secondary/tertiary) iki bölgede de ~%37 fazla hızlı (oran 0,63–0,64; gerçek ~35–38 km/sa).
  Henüz düzeltilmedi. Şu an ana caddeden (50) hızlı görünüyor (60), bu da A*'ı yan yollara itebilir.
- Otoyolda model yavaş (oran 1,21). Bunun için sınıf 1'i de motorway / trunk diye bölmek gerekebilir.
- Üçüncü bir bölgede denenmedi.

## 11. Bağlantı yolu 60 → 40 km/sa (uygulandı)

**Neden?** §9 ve §10'daki GPS ölçümü bağlantı yolunun (secondary, tertiary) iki bölgede de ~%37 fazla hızlı
olduğunu gösterdi: gerçek hız Ankara doğusunda ~35, Uludağ'da ~37–39 km/sa. Kalibrasyon önerisi de 40 diyordu.
Bölünmeden sonra bu yollar ana caddeden (50) hızlı görünüyordu (60); bu tutarsızlık da kalktı.

**Önce (§10 sonrası) → sonra:**

| | Uludağ önce | Uludağ sonra | Ankara doğusu önce | Ankara doğusu sonra |
|---|---|---|---|---|
| GPS, bağlantı yolu | ~0,62–0,83 | **1,07** | 0,63–0,64 | **0,95** |
| GPS gerçek/model, hepsi | 1,16 | 1,28 | 0,96 | **1,02** |
| bizim/OSRM süre | 0,737 (±%25 içinde %44) | **0,85 (%78)** | 0,808 (%78) | **0,941 (%93)** |
| Kalibrasyondan önceki iz hatası | %28 | %32 | ölçülmedi | ölçülmedi |
| Araç rotaları (run_pipeline) | 25 dk · 60 dk | 26 dk · 64 dk | – | – |

**Okuma:**
- Ankara'da her şey düzeldi; OSRM çiftlerinin %93'ü ±%25 içinde.
- Uludağ'da OSRM uyumu çok arttı (%44 → %78).
- Ama Uludağ'da GPS toplam oranı (1,28) ve iz hatası (%28 → %32) **kötüleşti**. Sebep: model Uludağ'da artık
  yalnız iki sınıfta belirgin yavaş: otoyol/devlet yolu (oran 1,21) ve toprak yol (1,72). Bağlantı yolu
  yavaşlayınca bu iki yavaşlığı dengeleyen fazla hız da kalktı. Yani iz hatasının artması bu adımın değil,
  kalan iki sınıfın hatası.
- Sıradaki adaylar: otoyol (motorway ~92–95 km/sa ölçüldü) ve toprak yol (yalnız Uludağ'da yeterli veri var,
  tek bölgeye dayanır).

## 12. Otoyol ve devlet yolu ayrıldı (uygulandı)

**Ne değişti?** "Otoyol / devlet yolu" sınıfı ikiye bölündü. Sınıflar artık 7 tane:

| Kod | Sınıf | OSM | Hız |
|---|---|---|---|
| 1 | Otoyol | motorway | **90 km/sa** (yeni) |
| 2 | Devlet yolu | trunk | 80 km/sa |
| 3 | Ana cadde | primary | 50 km/sa |
| 4 | Bağlantı yolu | secondary, tertiary | 40 km/sa |
| 5 | Yerel yol | residential, service… | 30 km/sa |
| 6 | Toprak yol | track | 20 km/sa |
| 7 | Patika | path, footway… | araç için 0 |

Kodda sınıf numaraları artık elle yazılmıyor: `osm.TRACK`, `osm.FOOTPATH` ve `osm.LOCAL` sabitleri kullanılıyor.
Sınıf eklenince yalnız `ROAD_CLASSES` ile `mobility.json` değişir.

**Neden 90?** GPS'te motorway gerçek hızı Ankara doğusunda 92 km/sa, Uludağ'da ~115 km/sa ölçüldü. Uludağ'da
yalnız 92 parça var. Düşük ve daha çok veriye dayanan değer yuvarlandı. Devlet yolu 80'de kaldı: oranı Ankara'da
1,01, Uludağ'da 1,20. İki bölge burada farklı söylüyor, tek bölgeye göre değiştirmedik.

**Önce (§11 sonrası) → sonra:**

| | Uludağ önce | Uludağ sonra | Ankara doğusu önce | Ankara doğusu sonra |
|---|---|---|---|---|
| GPS, otoyol | 1,50 | 1,35 | 1,21 | **1,08** |
| GPS gerçek/model, hepsi | 1,28 | 1,27 | 1,02 | 1,01 |
| bizim/OSRM süre | 0,85 (±%25 içinde %78) | 0,85 (%78) | 0,941 (%93) | 0,92 (%92) |
| Kalibrasyondan önceki iz hatası | %32 | %32 | ölçülmedi | ölçülmedi |
| Araç rotaları | 26 · 64 dk | 26 · 64 dk | – | – |

**Okuma:**
- Etki küçük. Her iki bölgede de otoyol yolların küçük bir kısmı: Uludağ'da 92, Ankara'da 486 GPS parçası.
  Uludağ'daki test rotaları otoyoldan geçmiyor, bu yüzden rota süreleri değişmedi.
- Ankara'da otoyol neredeyse oturdu (1,08). Uludağ'da hâlâ yavaş (1,35), ama orada veri az.
- Uludağ'daki iz hatasını (%32) asıl belirleyen sınıflar: devlet yolu (oran 1,20, 1094 parça) ve toprak yol
  (1,72, 669 parça). İkisi de iki bölgede tutarlı değil ya da tek bölgeye dayanıyor. Bu yüzden şimdilik
  değiştirmedik.

## 13. Hangi ölçüm hangi model sürümüne ait?

**Neden bu bölüm?** Model zaman içinde değişti (yol eğimi, yol sınıfları 5 → 6 → 7, bağlantı yolu hızı). Eski bir
sürümle ölçülmüş bir sayıyı bugünkü modelin güvencesi gibi okumak yanıltır. Kullanıcı geri bildiriminde (10 Aralık)
bu açıkça istendi. Aşağıdaki tablo her iddianın hangi sürüme ait olduğunu ve bugün hâlâ geçerli olup olmadığını söyler.

| İddia | Nerede | Hangi model | Bugünkü modelle? |
|---|---|---|---|
| Yol eğimi düzeltmesi: araç GPS oranı 1,31 → 1,09 (Uludağ) | 05 §5.1 | 5 sınıflı yol tablosu (§10'dan önce) | **Geçerli değil.** §10–12'den sonra Uludağ'da oran 1,27 (§12 tablosu). Yol eğiminin etkisi ayrıca yeniden ölçülmedi |
| Kalibrasyon: görülmemiş izlerde araç hatası %38 → %24, yaya %12 → %11 | 05 §5.2 | §10'dan önce | **Eski.** Bugünkü modelle Uludağ: araç %32 → %22, yaya %12 → %11 (05 §5.3) |
| İki bölge GPS / OSRM ayrıştırması | §9 | §10'dan önce | Tablolar o günün değerleri; §10, §11 ve §12'nin "önce → sonra" tabloları sonraki durumu veriyor |
| Otoyol 90 km/sa sonrası: Uludağ 1,27, Ankara doğusu 1,01; OSRM 0,85 / 0,92 | §12 | **7 sınıf (güncel)** | Evet, bugünkü `mobility.json` ile aynı |
| A* = Dijkstra, 118 rastgele rota birebir | §1 tablosu | o tarihteki kod | Tarayıcı (engine.js) ile Python'un karşılaştırması bir kez yapıldı, **pytest'te yok**. Python tarafında A* = Dijkstra her pytest'te `test_astar_dijkstra_ile_ayni_maliyeti_daha_az_aramayla_bulur` ile yeniden kontrol ediliyor |
| engine.js ↔ Python: medyan fark %0,006 | 06 | o tarihteki kod | Bugünkü kodla yeniden ölçülmedi |
| Kalibrasyon iki bölgede, bölgeler arası sınama: Uludağ %32 → %22, Ankara %50 → %18; taşınınca %104 / %49 | 05 §5.3 | **7 sınıf (güncel)** | Evet (10 Aralık) |
| Hareket süresi hakemi: Uludağ %53 → %14, Ankara %24 → %20; taşınınca %52 / %28; duruş payı %4 / %17 | 05 §5.4 | **7 sınıf (güncel)** | Evet (10 Aralık) |
| pytest'teki testlerin hepsi geçiyor | her adımda | güncel kod | Testler **kodun kurallara uyduğunu** gösterir; modelin arazide doğru olduğunu göstermez |

**Okuma kuralı:** Bir sayının yanında sürüm yazmıyorsa, onu bugünkü modelin ölçümü sayma. Uygulamada her alanın
künyesi (06 §6.20) o alanın hangi kodla ve hangi `mobility.json` ile hazırlandığını gösteriyor. Ama kodun kendisi
için git gibi bir sürüm geçmişi yok: parmak izi yalnız "aynı mı, farklı mı" der, neyin değiştiğini söylemez.
