# 6. Her yerde çalışan servis

Şimdiye kadar her şey Uludağ içindi: `config/uludag.json` dosyasına bir kutu yazıyorduk,
`run_pipeline.py` o kutu için veriyi indirip hesaplıyordu. Başka bir yer için yeni bir config
dosyası yazmak gerekiyordu.

Ama hesapların hiçbiri aslında Uludağ'a özel değil. Eğim, görüş, hız, A* yalnızca bir yükseklik
ızgarası, bir arazi örtüsü ızgarası ve yollar istiyor. Bunların üçü de dünyanın her yeri için açık
veri olarak var. Eksik olan tek şey şuydu: **kullanıcının haritada seçtiği kutuyu alıp bu hattı
çalıştıran bir kapı.** Bu bölüm o kapıyı anlatıyor.

## 6.1 Ne değişti, kısaca

```
Önce:  config/uludag.json ──► run_pipeline.py ──► data/output/uludag/*.tif, *.png
Şimdi: haritada kutu çiz ──► service/app.py ──► terrain/area.py ──► terrain/export.py ──► 3D sayfa
```

| Dosya | Paket / modül | Görevi |
|---|---|---|
| `terrain/area.py` | `terrain.area` | Bir kutu ver, o alanın bütün katmanlarını hazırla (`build_area`) |
| `terrain/export.py` | `terrain.export` | Hazır katmanları tarayıcının okuyacağı dosyalara çevir (`export_area`) |
| `service/app.py` | `service` klasörü, `app` modülü | Web sunucusu: tarayıcıdan isteği alır, işi arka planda yaptırır |
| `service/static/index.html` | (tarayıcı) | Harita sayfası: kutu çizme, "Analiz et", ilerleme |
| `service/static/viewer.html` | (tarayıcı) | 3D sayfa: tıklayarak nokta koy, rota ve görüş |
| `service/static/engine.js` | (tarayıcı) | Görüş ve A*'ın JavaScript hâli (Python'la aynı sonucu veriyor, bkz. bölüm 3) |

`run_pipeline.py` olduğu gibi duruyor. O hâlâ "bir bölgeyi baştan sona hesapla, doğrula, rapor üret"
işini yapıyor. Servis ise "hızlıca bir alan hazırla ve etkileşimli göster" işini yapıyor.

## 6.2 `build_area`: bir kutudan bütün katmanlara

`terrain/area.py` içindeki `build_area(bbox, data_dir, mcfg)` fonksiyonu, `run_pipeline.py`'nin
1–8. adımlarının aynısını yapıyor, sadece config dosyası yerine doğrudan kutuyu alıyor:

1. **Yükseklik verisi**: kutunun düştüğü 1°×1° Copernicus karolarını indir (`download_tiles`).
2. **Izgara**: karoları birleştir, kutunun ortasına göre UTM dilimini seç, 30 m'lik kare ızgaraya çevir (`build_grid`).
   UTM'yi otomatik seçmek önemli: Uludağ 35. dilimde, Van 38. dilimde. Yanlış dilim seçilse mesafeler bozulurdu.
3. **Eğim ve gölgelendirme** (`slope_degrees`, `hillshade`).
4. **Arazi örtüsü**: WorldCover'dan sadece bu kutunun parçasını oku (`fetch_crop`, `landcover_on_grid`).
5. **Yollar ve akarsular**: Overpass'tan bu kutunun OSM verisini al (`fetch_osm`).
6. **Yol eğimi**: yolun kendi çizgisi boyunca eğim (bölüm 5.1).
7. **Geçilebilirlik**: yaya zemin çarpanı, yaya hızı, araç hızı.

Her adımın başında `progress(i, "…")` çağrılıyor. Servis bunu dinleyip "şu an 5. adımdayım"
bilgisini tarayıcıya veriyor; harita sayfasındaki ✓ / → işaretleri buradan geliyor.

**Neden alan sınırı var (kenar 1–40 km)?** 40 km × 40 km, 30 m hücreyle yaklaşık 1,8 milyon hücre
demek. Görüş ve A* tarayıcıda çalıştığı için bundan büyüğü yavaşlıyor; ayrıca Overpass büyük
kutularda çok yavaşlıyor ya da zaman aşımına düşüyor. 1 km'den küçüğü ise 30 m ızgarada 30 hücreden az, anlamlı rota çıkmıyor.
Bu kontrol `check_bbox` fonksiyonunda.

**Aynı alanı ikinci kez indirmemek için** her kutuya bir kimlik veriyoruz: `area_key(bbox)`,
koordinatları 4 ondalığa yuvarlayıp kısa bir parmak izi (sha1) çıkarıyor. Aynı kutu → aynı kimlik →
`data/areas/<kimlik>/` zaten varsa hiç hesaplamadan "hazır" deniyor.

## 6.3 `export_area`: sayıları tarayıcıya nasıl taşıyoruz?

Tarayıcı GeoTIFF okuyamıyor. Ama PNG resmi çok iyi okuyor ve PNG **kayıpsız**: içine ne yazarsan
aynısı geri geliyor. Bu yüzden sayıları resim piksellerinin içine yazıyoruz.

Bir piksel kanalı (R, G ya da B) 0–255 arası tek bir sayı tutar. Yükseklik ise 0–8848 m arası ve
ondalıklı. Çözüm iki adım:

- **Ondalığı kurtar:** yüksekliği desimetre cinsinden yaz (metre × 10). 1234,5 m → 12345.
  Böylece tam sayı oldu, hassasiyet 10 cm.
- **İki kanala böl:** 12345'i 256'ya böl: bölüm 48 (R kanalına), kalan 57 (G kanalına).
  Tarayıcı geri okurken `48 × 256 + 57 = 12345` yapıyor. İki kanal birlikte 0–65535 tutuyor.
  Bu, `pack16` fonksiyonunun yaptığı iş.

Bir de en alçak noktayı (`dem_min`) çıkarıyoruz: 2000–3000 m'lik bir alanda 0'dan başlamaya
gerek yok, 65535 desimetre (6,5 km) yükseklik farkına kadar yetiyor.

| Dosya | Ne taşıyor | Tarayıcıda geri okuma |
|---|---|---|
| `grid1.png` | R,G: yükseklik; B: yaya zemin çarpanı | `(R·256+G)/10 + dem_min`, `B/200` |
| `grid2.png` | R,G: araç hızı | `(R·256+G)/100` km/sa |
| `heights.png` | 3D yüzey için seyreltilmiş yükseklik | aynı formül |
| `*.jpg` | Renkli katmanlar (kabartma, eğim, arazi örtüsü, yaya, araç) | doğrudan resim |
| `meta.json` | Boyutlar, hücre boyu, en alçak/yüksek nokta, varsayılan gözlemci | JSON |

Renkli katmanlar JPG çünkü onlarda küçük renk kayıpları önemli değil, dosya 5–10 kat küçük oluyor.
Hesaba giren sayılar ise kesinlikle PNG'de.

**3D yüzey neden seyreltilmiş?** Uludağ 1042 × 803 hücre: hepsini 3D'de çizmek 840 bin nokta
demek, tarayıcı zorlanıyor. `MESH_MAX = 600` ile en uzun kenarı 600 noktanın altına inecek şekilde
her 2. ya da 3. hücreyi alıyoruz. Bu sadece **görüntü** için. Rota ve görüş hesabı tam
çözünürlükte, 30 m'lik `grid1.png` üstünde yapılıyor.

**Kontrol:** `tests/test_export.py` bir sentetik arazi yazıp tarayıcının formülüyle geri okuyor.
Yükseklik farkı ≤ 10 cm, araç hızı farkı ≤ 0,006 km/sa. Uludağ verisiyle aynı deneme: en büyük
yükseklik farkı 0,05 m.

## 6.4 `service/app.py`: neden bir web servisi, neden arka planda?

Tarayıcıdaki bir sayfa kendi başına dosya indiremez, rasterio çalıştıramaz. Python'daki hesap
kodumuzu tarayıcıya bağlamak için arada küçük bir web sunucusu gerekiyor. FastAPI bunu birkaç
satırla yapmamızı sağlıyor: her fonksiyonun üstüne `@app.get("/adres")` yazınca o adres o fonksiyonu
çağırıyor.

**Sorun:** Bir alanı hazırlamak 30 saniye ile birkaç dakika arası sürüyor (en uzunu Overpass'tan
yolların gelmesi). Tarayıcı bir isteğin cevabını bu kadar beklerse zaman aşımına düşer, kullanıcı da
ne olduğunu göremez.

**Çözüm:** İş ikiye bölünüyor.

1. Tarayıcı `POST /api/areas` ile kutuyu gönderiyor. Servis işi bir **iş parçacığına** (thread)
   veriyor ve beklemeden "sıraya koydum, kimliği şu" diye cevap veriyor.
2. Tarayıcı saniyede bir `GET /api/areas/<kimlik>` ile "ne durumdasın?" diye soruyor.
   Cevapta hangi adımda olduğu yazıyor. "hazır" gelince 3D sayfaya geçiyor.

Aynı anda **tek** alan hazırlanıyor (`ThreadPoolExecutor(max_workers=1)`). Overpass ve OSM ücretsiz,
herkesin paylaştığı servisler; aynı anda beş istek atıp onları yormak istemiyoruz.

**Yarım kalan alan:** Dosyalar önce `<kimlik>.tmp` klasörüne yazılıyor, hepsi bitince klasörün adı
`<kimlik>` yapılıyor. Böylece hazırlık ortada çökerse yarım dosyalarla "hazır" görünen bir alan
oluşmuyor; bir sonraki denemede baştan yapılıyor.

**Tarayıcı önbelleği:** Servis her cevaba `Cache-Control: no-cache` ekliyor: tarayıcı dosyayı saklayabilir ama
kullanmadan önce "hâlâ aynı mı?" diye sormak zorunda (değişmediyse sunucu kısa bir "304 değişmedi" döner). Bu başlık
yokken Safari `engine.js`'in eski sürümünü önbellekten kullandı, `viewer.html` ise yeniydi; yeni sayfa eski dosyada
olmayan bir fonksiyonu içe aktarmaya çalışınca sayfanın tamamı daha başında düştü ve "Arazi yükleniyor…"da kaldı.
Alan dosyaları da (ör. `roadnet.json`) yeniden hazırlanınca aynı adreste değiştiği için kural hepsine uygulanıyor.
Bu başlık, eklenmeden ÖNCE saklanmış kopyaları temizlemiyor: tarayıcı onları hâlâ "taze" sayabiliyor (test sırasında
yeniden hazırlanmış Bağlıca'nın eski `grid2.png`'si önbellekten geldi, pusu taraması örtüyü göremedi). Bu yüzden
sayfalar da bütün veri isteklerini `fetch(adres, { cache: 'no-cache' })` ile yapıyor: tarayıcıda ne saklı olursa olsun
önce sunucuya soruluyor.

**Sürüm 10 (otoyol ayrıldı):** Otoyol (motorway, 90 km/sa) ile devlet yolu (trunk, 80 km/sa) ayrı sınıflar oldu.
Yol sınıfları 7'ye çıktı, sınıf numaraları yine kaydı (docs/04 §12).

**Sürüm 9 (bağlantı yolu hızı):** Bağlantı yolu 60 → 40 km/sa (docs/04 §11). Hız katmanı değiştiği için alanlar
yeniden hazırlanır.

**Sürüm 8 (ana yol bölündü):** Yol sınıfları 5'ten 6'ya çıktı. Primary "Ana cadde" adıyla kendi sınıfına
ayrıldı, eski 2–5 numaralar 3–6'ya kaydı (docs/04 §10). `roads.json` içindeki sınıf numaraları da değiştiği
için sürüm artırıldı.

**Sürüm 7 (araç eğim sınırları):** Dosya düzeni değişmedi, ama aracın geçebildiği yerler değişti: FM 5-33'e göre
arazide 24,2°'den (%45), yolda 31°'den (%60) dik yer artık geçilmez (docs/02). Eski alanlardaki `grid2.png` ve
`roadnet.json` eski kuralla üretildiği için sürümü 6'dan 7'ye çıkardık: eski alanlar listeden kalkar, aynı kutu
yeniden istenince baştan hazırlanır; hiçbir dosya elle silinmez. Kural: hesaplanan katmanın anlamı değişince de sürüm
artırılır, yalnız dosya düzeni değişince değil.

**Eski sürümle hazırlanmış alan:** Dosya düzeni değişince (`FORMAT_VERSION` artınca) eski alanlar
"hazır" sayılmıyor (`is_ready`) ve tekrar istenince baştan hazırlanıyor. Burada bir tuzak vardı:
servis açıkken bir alan hazırlanırsa, bellekteki `jobs` sözlüğünde o işin durumu "hazır" olarak
kalıyor. Sonra dosyası eskir ya da silinirse, `create_area` bu "hazır" işi görüp yeni iş açmıyordu.
Düzeltme: `is_ready()` False dediyse bellekteki durum "hata" da olsa "hazır" da olsa iş baştan
açılıyor (`tests/test_service.py::test_eski_surum_alan_yeniden_hazirlanir`).

**Güvenlik:** `/api/areas/<kimlik>/files/<ad>` adresinden yalnızca bilinen 14 dosya adı verilebiliyor
(`FILES` listesi), kimlik de yalnızca harf ve rakam olabiliyor. `../../config/...` gibi bir adresle
proje klasöründeki başka bir dosyaya ulaşılamıyor. Sunucu sadece `127.0.0.1`'i dinliyor, yani
yalnızca senin bilgisayarından açılabiliyor.

**Kontrol:** `tests/test_service.py`, ağır işi sahte fonksiyonlarla değiştirip sırayı, tekrar
indirmemeyi, büyük/ters kutunun reddedilmesini ve dosya listesini deniyor.

## 6.5 3D sayfa neyi değiştirdi?

Eski Uludağ görüntüleyicisinde başlangıç ve hedef noktaları elle yazılmıştı ("ova", "zirve").
Yenisi hiçbir yer bilgisi içermiyor; her şeyi `meta.json`'dan okuyor:

- Alanın genişliği/yüksekliği → kamera uzaklığı, sis, işaretlerin boyu. 3 km'lik bir alanla
  40 km'lik bir alan aynı ekranda düzgün görünsün diye her şey alanın boyuna göre ölçekleniyor.
- Varsayılan gözlemci → alanın en yüksek noktası (genelde gözetlemenin yapılacağı yer).
- Başlangıç ve hedef boş başlıyor; ikisini de koyana kadar rota hesaplanmıyor.

Görüş ve A* tarayıcıda, `engine.js` ile çalışıyor; bu yüzden nokta koyduğunda cevap 0,1 saniye
içinde geliyor, sunucuya gidip gelmiyor. `engine.js`'nin Python sürümüyle aynı sonucu verdiğini
bölüm 3'te 118 rastgele rotayla göstermiştik.

### Gözlemci neden "tek yöne bakıyor" gibi görünüyor? Hakim nokta sorusu

Görüş hesabı her zaman 360°: gözlemciden ızgaranın kenarındaki **her** hücreye bir ışın gönderiliyor
(bölüm 2, R2). Ama Hasanoğlan'ın ortasına (95, 107) 1,7 m gözle konan gözlemci alanın yalnız **%21**'ini
görüyor; güneybatı ve batı yönünde **%0**. Sebep algoritma değil, gözlemcinin durduğu yer: yaklaşık %15'lik
bir yamaçta duruyor ve 20 m güneybatısındaki hücre göz hizasından **3,1 m yüksek**. Işın o hücreye çarpınca
arkasındaki her şey saklanıyor. Yamaçta duran bir insan da gerçekte aynı şeyi yaşar: arkasındaki tepeyi göremez.

Gözü yükseltince açılıyor (ölçtük): Hasanoğlan ortası 1,7 / 10 / 30 m gözle %21 → %40 → %57,
Bağlıca ortası %27 → %40 → %52. Ayrıca Copernicus bir **yüzey** modeli (DSM): ağaç ve bina tepeleri de
"zemin" sayılıyor, bu da dipteki engelleri büyütebilir.

Gerçekte bir gözcü birkaç on metre yürüyüp tepeye çıkar. Ama bu otomatik bir kural olamaz: tepe görüşü
açar, aynı zamanda gözcüyü siluete çıkarır, karşı taraftan görülür, ulaşmak zaman alır. Bu yüzden sayfa
gözlemciyi **kendiliğinden taşımıyor, soruyor**:

1. Haritaya gözlemci koyunca önce tıklanan yerden görüş hesaplanıyor.
2. `engine.js → snapHighest` 100 m çevredeki (50 / 250 m de seçilebilir) en yüksek hücreyi **aday** olarak
   buluyor. Çevre kare değil daire: Δsatır² + Δsütun² ≤ k².
3. Adaydan görüş **aynı göz yüksekliğiyle** hesaplanıyor; kart iki sayıyı yan yana koyuyor:
   "Gözlemci 1.241 m … en yüksek nokta 1.253 m (+12 m), 98 m güneydoğusunda. Görünen alan 0,8 → 1,0 km²."
   Aday 3D'de yarı saydam bir koniyle gösteriliyor.
4. Kullanıcı "Hakim noktaya taşı" ya da "Burada kalsın" diyor. 1 m'den az kazançta taşıma önerilmiyor
   (DEM'in kendi hatası birkaç metre).

**Dürüst not:** En yüksek nokta her zaman en çok gören nokta değil. Hasanoğlan'da denerken bir noktada aday
3 m daha yüksekti ama görünen alan 1,4 → 1,2 km²'ye **düştü** (tepenin öbür yanı engel oldu). Kart bu durumda
"Dikkat: aday daha az alan görüyor" diye uyarıyor. "En çok gören noktayı ara" daha iyi bir ölçüt olurdu ama
çevredeki her hücre için ayrı görüş hesabı demek (100 m'de ~300 hesap); şimdilik yapmadık.

`snapHighest`, Python'daki `terrain/grid.py → snap_to_highest`'in birebir karşılığı: Hasanoğlan DEM'inde
903 rastgele nokta ve 3 yarıçapta iki sürüm **aynı** hücreyi buldu (fark 0).

## 6.6 Şehir modu: gerçek sokaklar ve binalar

İlk denemede (Hasanoğlan) iki sorun görüldü:

1. **Araç sokakları kullanmıyordu.** Araç modeli "arazi aracı" olarak yazılmıştı: yol dışında da gidebiliyordu
   (çayırda 30 km/sa, yapılaşmış hücrede 10 km/sa). Sokakların arası boş arsa olunca, araç rotası arsaların
   içinden kestirmeden gidiyordu.
2. **Binalar yoktu.** Rota bir evin içinden geçebilirdi. Bizim yükseklik verimiz bina tepelerini de ölçüyor,
   ama 30 m'lik ızgarada bir ev ortalamaya karışıp küçük bir tümseğe dönüşüyor, engel olmuyor.

Çözüm: **uzun kenarı 5 km ve altı olan alanlar "şehir modunda" hazırlanıyor** (`terrain/area.py`, `mode_for`):

| | Arazi modu (> 5 km) | Şehir modu (≤ 5 km) |
|---|---|---|
| Hücre | 30 m | 10 m |
| Binalar | iniyor ve 3B çiziliyor; ortası bina içine düşen 30 m hücre geçilmez (kaba, bkz. 6.31) | Overture'dan (OSM + yapay zekâ) indiriliyor, bina hücresi **geçilmez** (bkz. 6.7) |
| Araç | yol dışına da çıkar | **yalnızca yolda** gider |
| Yaya | her yerde (eğim ve zemine göre) | yolda ve açık alanda, **bina içinde değil** |

**Neden 10 m?** Bir sokak 6–10 m genişliğinde. 30 m'lik hücrede bir sokak, iki yanındaki evlerle aynı hücreye düşer;
"bina mı, yol mu?" sorusunun cevabı olmaz. 10 m'de sokak kendi hücresine sahip olur.

**Neden araç yalnızca yolda?** Haritada boş görünen arsaların çoğunun etrafında duvar, çit, bahçe var. OSM'de bu
engeller çoğu zaman çizilmemiş. "Bilmediğimiz yerden geçebilir" demek yerine "yol olmayan yerden geçemez" demek
şehir için daha dürüst. Kural `apply_city_rules` fonksiyonunda, üç satır.

**Bina hücresi nasıl belirleniyor?** Bina çokgeni ızgaraya boyanıyor, ama sadece **hücrenin ortası** binanın
içindeyse (`all_touched=False`). Böylece iki bina arasındaki dar geçit, binaların kenarı değdi diye kapanmıyor.
Bir yol bina hücresinin üstünden geçiyorsa yol kazanıyor (bina altından geçen yol ya da çizim taşması).

**Değişmeyen:** yükseklik verisi hâlâ 30 m'lik Copernicus; 10 m'ye ara değerle inceltiliyor. Şehir modunda
incelen şey sokaklar ve binalar, tepelerin şekli değil.

**Binaların yüksekliği** (3D çizim için): `height` bilgisi varsa o, yoksa kat sayısı × 3 m, o da yoksa 6 m
(tahmin). Türkiye'de çoğu binada bu etiketler yok, yani çoğu yükseklik tahmin. Bu yüzden binaları henüz görüş
hesabına (viewshed) katmıyoruz; yanlış yükseklik yanlış "görünmez" sonucu verirdi.

## 6.7 Binalar nereden geliyor, ne kadar güvenilir?

**Sorun.** İlk sürümde binalar yalnızca OpenStreetMap'ten geliyordu. OSM'de binaları gönüllüler çiziyor ve
Türkiye'nin pek çok yerinde çizilmemiş. Hasanoğlan'da OSM'de **73 bina** vardı; uydu fotoğrafında yüzlerce ev
görünüyordu. Çizilmemiş bir ev model için "yok" demek: yaya rotası evin içinden geçebilir.

Ne kadar eksik olduğunu ölçmek için ESA WorldCover'ın "yapılaşmış" sınıfını (kod 50) kullandık. Hasanoğlan'ın
10 m'lik 40.850 hücresinin 4.626'sı yapılaşmış; bunların içinde yol da bina da olmayan **2.726 hücre** vardı.
(Yapılaşmış sınıfı yalnız bina demek değil: avlu, otopark, beton alan da giriyor. Yani bu hücrelerin hepsi
bina değil, ama modelin orada hiçbir bilgisi yok.)

**Çözüm: Overture Maps** (`terrain/sources/buildings.py`). Overture, açık bina kaynaklarını tek veri setinde
birleştiriyor (ODbL lisansı): OSM (en yüksek öncelik) ve **Microsoft ML Buildings**, yani uydu görüntüsünden
yapay zekâyla çıkarılmış bina tabanları. Aynı binayı iki kaynak da biliyorsa Overture yalnız birini tutuyor.
İndirme kutuya göre yapılıyor (`overturemaps` paketi), yani haritada seçilen her alanda aynı kod çalışıyor.
Overture'a ulaşılamazsa eski yola dönülüyor: binalar doğrudan Overpass'tan (yalnız OSM).

Google Open Buildings de var ama Türkiye'yi kapsamıyor (Afrika, Güney/Güneydoğu Asya, Latin Amerika).

**İki alanda ölçülen sonuç** (Overture sürümü 2026-11-18.0; ortası kutunun içinde olan binalar):

| | Hasanoğlan | Bağlıca (Etimesgut) |
|---|---|---|
| Yalnız OSM (Overpass) | 73 bina | 675 bina |
| Overture | **1.207 bina** (73 OSM + 1.134 ML) | **1.673 bina** (707 OSM + 966 ML) |
| Bina hücresi | 121 → 1.363 | 2.936 → 5.127 |
| Yapılaşmış ama bina/yol bilinmeyen hücre | 2.726 → 2.323 | 13.048 → 11.518 |
| Yüksekliği ölçülmüş bina | 0 | 59 (hepsi OSM'deki kat sayısından) |

(Bina sayıları, `inside` fonksiyonundaki küçük bir düzeltmeden sonra yeniden ölçüldü: binanın "ortası" hesaplanırken
kapalı halkanın tekrar eden son noktası iki kez sayılıyordu. Düzeltme her alanda kutu sınırındaki 1 binayı
değiştirdi.)

**Yapay zekâ binalarına neden ayrı davranıyoruz?** Uydu fotoğrafının üstüne çizince Hasanoğlan'da ML binaları
evlere çoğunlukla iyi oturuyordu. Ama Bağlıca'da boş arazide ve yol kenarında küçük dikdörtgenler de vardı:
büyük ihtimalle konteyner, araç ya da şantiye. (Bunu gözle gördük, saymadık.) Bu yüzden:

- ML binası da **geçilmez** sayılıyor. Gerekçe: evin içinden geçen bir rota, olmayan bir kutunun etrafından
  dolaşan rotadan daha kötü bir hata.
- Ama her bina kaynağını taşıyor (`buildings.json`'da `"s": "osm" | "ml" | "diger"`) ve 3D sayfada ML binaları
  **turuncu**, OSM binaları açık bej çiziliyor.
- Her alanın `meta.json`'una `buildings` bölümü yazılıyor: kaynak, sürüm, kaç bina hangi kaynaktan, kaçının
  yüksekliği ölçülmüş, kaç yapılaşmış hücrede bina bilinmiyor. 3D sayfa bunu "Üstüne çiz" bölümünün altında
  gösteriyor. Böylece kullanıcı **o alanda** modelin binaları ne kadar bildiğini görüyor; bu oran yerden yere
  çok değişiyor.

**Bilinmeyen yapılaşmış hücrelere ceza yok (şimdilik).** Ceza bir katsayı demek ve o katsayı
`config/mobility.json`'a girer; kaç tanesinin gerçekten bina olduğunu bilmeden katsayı uydurmak istemiyoruz.
Sadece sayılıyor ve gösteriliyor.

**Yükseklik sorunu çözülmedi.** Overture'da Hasanoğlan'da hiçbir binanın, Bağlıca'da yalnız 59 binanın yüksekliği
(kat sayısı) var. Bağlıca'da 10 katın üstünde bloklar varken çoğu bina 6 m varsayılıyor. Binaları görüş
hesabına katmadan önce bu ayrıca ele alınmalı.

**Süre.** Komut satırıyla Overture indirmesi Hasanoğlan için 25 sn, Bağlıca için 85 sn sürdü. Sonuç
`data/raw/overture/buildings_<kimlik>.geojson` dosyasına kaydediliyor, ikinci sefer inmiyor.

**Kontrol:** `tests/test_buildings.py` ağa çıkmadan elle yazılmış küçük cevaplarla kaynak türünü, yükseklik
sırasını, yer altı yapılarının atlanmasını, Overture çalışmazsa Overpass'a dönülmesini, kutu dışı binaların
atılmasını, ızgaraya boyamayı ve kapsama sayımını deniyor.

## 6.8 Uydu katmanı

3D sayfada artık "Uydu" katmanı var (`terrain/sources/imagery.py`). **Sadece görüntü içindir**, hiçbir hesaba girmez.

- **Kaynak:** önce Esri World Imagery (Maxar uydu görüntüleri; şehirlerde 15–30 cm, çoğu yerde 0,6–1,2 m).
  Ulaşılamazsa Sentinel-2 cloudless (10 m). İkisinde de kaynak gösterilmesi şart ve ticari kullanım yasak;
  sayfanın sol altında kaynak yazısı bu yüzden duruyor. Google'ın görüntüleri kendi haritası dışında kullanılamıyor.
- **Nasıl oturtuluyor?** Web haritaları dünyayı 256×256 piksellik karolara böler ve "Web Mercator" izdüşümü kullanır.
  Bizim ızgara UTM'de. Karoları yan yana koymak yetmez: ızgaradaki her pikselin enlem/boylamını bulup karodaki
  karşılığını okuyoruz. `tests/test_imagery.py` bunu sahte bir dünyayla deniyor: bilinen bir noktaya kırmızı kare
  koyup sonuç resminde beklenen piksele düşüp düşmediğine bakıyor (en fazla 2 piksel fark).
- **Ne kadar indiriliyor?** Uzun kenar en fazla 4096 piksel, piksel en az 0,5 m. 5 km'lik bir alanda ~1,2 m/piksel,
  ~500 karo (birkaç on MB). Karolar `data/raw/imagery/` altında saklanır, ikinci sefer inmez.

**Dikkat:** ekran ne kadar netleşirse, insan hesabın da o kadar ince olduğunu sanır. O yüzden sayfanın başında
her zaman "hesap ızgarası 10 m / 30 m" yazıyor ve görüş alanı yumuşatılmadan, kare kare çiziliyor:
gördüğün her altın kare gerçekten bir hesap hücresi.

## 6.9 Darboğaz analizi: "Burası kesilirse ne kadar geç kalırız?"

### Neden dönüş cezası yerine bu?

Sıradaki iş "şehir içi araç için kavşak ve ışık payı" idi. İki şeyi konuştuk:

- **Trafik ışığı yok.** Harekât sırasında intikal eden zırhlı bir kol kırmızı ışıkta durmaz. Işık cezası
  sivil trafik modeli olurdu.
- **Dönüşte yavaşlama fiziksel bir gerçek, ama küçük.** Önce ölçtük. İki şehir alanında, aralarında kuş uçuşu
  en az 800 m olan 60'ar rastgele nokta çifti için araç rotası:

| Alan | Rota uzunluğu (medyan / en çok) | Süre (medyan / en çok) | 60° üstü dönüş (medyan / en çok) |
|---|---|---|---|
| Hasanoğlan | 1,80 / 3,32 km | 3,3 / 6,8 dk | 4 / 12 |
| Bağlıca | 2,14 / 4,42 km | 2,7 / 5,9 dk | 3 / 10 |

  Dönüş başına birkaç saniye kayıp (fizikten kaba bir tahmin, ölçülmüş değil) tipik bir rotada 15–20 sn,
  en kötüsünde yaklaşık 1 dk eder. Modelin zaten bilinen araç hatası bundan büyük: Uludağ'da görülmemiş izlerde
  %38 (bölüm 5). Yani dönüş cezası şu an gürültünün altında kalır.

Dakikalarca kayıp, dönüşten değil **rotanın kendisinin değişmesinden** gelir: yol molozla, barikatla ya da
yıkılmış bir köprüyle kesilir ve araç başka yoldan dolanmak zorunda kalır. Planlamacı için asıl soru şu:
**Rotanın hangi noktası kesilirse en çok geç kalırız?** Bu noktalara **darboğaz** diyoruz.

### Yöntem: kes ve yeniden ara

Kod: `terrain/analysis/bottleneck.py`, tarayıcıdaki birebir karşılığı `engine.js`.

1. Araç rotasının üzerinde her ~50 m'de bir kesinti noktası seçilir. Uzun rotada en fazla 60 nokta seçilir;
   aralık kendiliğinden büyür.
2. O noktanın çevresinde 3 × 3 hücre (yarıçap 1,5 hücre) aracın hız haritasında 0 yapılır, yani geçilmez olur.
   Neden 1 hücre değil? Yol ızgarada 1 hücre genişliğinde bir çizgi ve A* çapraz da gidebiliyor. Tek hücreyi
   kapatırsak araç köşeden sıyrılıp geçebilir. 3 × 3 blok 1 hücrelik çizgiyi kesin olarak keser. Şehirde
   bu 30 m'lik bir kesinti demek.
3. A* aynı başlangıçtan aynı hedefe yeniden çalışır. **Yeni süre − eski süre = o noktanın maliyeti.**
   Yol bulunamazsa maliyet sonsuzdur: "burası kesilirse hedefe ulaşılamaz".
4. Art arda gelen, maliyeti 2 sn'den az farklı noktalar tek bir "yol parçası" sayılır. İki kavşak arasındaki
   bir cadde nereden kesilirse kesilsin dolanma yolu aynıdır; aynı bilgiyi 6 kez göstermenin anlamı yok.

Bu en basit ve en açıklanabilir yöntem: her sonucu tek başına doğrulayabilirsin. Kesintiyi elle koyarsın,
yeni rotaya bakarsın. Bedeli şu: N nokta için N kez A*. Bunun daha hızlı yöntemleri var ("replacement paths"),
ama hem karmaşıklar hem de tarayıcı sürümünü Python'la birebir tutmayı zorlaştırırlar.

Kesintiler yalnız **aracı** etkiler. Yaya çoğu zaman molozun üstünden geçebilir.

### Ölçtüklerimiz

- **Python = JS.** İki şehir alanında 4'er rastgele rota, toplam 304 kesinti noktası denendi. Kesinti yerleri
  304/304, "ulaşılabilir mi?" sonucu 304/304 aynı; süre farkı en çok 0,0000 sn.
- **Hız.** Rota başına analiz tarayıcı motorunda (Node ile ölçüldü) 0,01–0,05 sn, Python'da 0,1–0,6 sn sürdü.
  3D sayfada Bağlıca'daki bir rotada 46 nokta 162 ms'de denendi.
- **Bağlıca örneği.** 2,3 km'lik, yaklaşık 2 dakikalık bir araç rotasında hiçbir nokta "ulaşılamaz" çıkmadı;
  en kötü parça +41 sn. Bağlıca'da yol ağı sık, hemen her kesintinin bir dolanma yolu var. Sayfada o parçayı
  "Burayı kes" ile kestik. Rota yeniden hesaplandı ve kart "kesintisiz 2 dk, kesintiler +41 sn" dedi.
  Analizin öngördüğü kayıpla aynı.
- **Hasanoğlan'da** denenen 4 rotanın 4'ünde de "ulaşılamaz" parçalar çıktı. Köyde yol ağı seyrek; başlangıç
  ya da hedef tek girişli bir sokaktaysa o sokak her zaman darboğazdır. Bu doğru bir sonuç: o sokak kesilirse
  araç gerçekten giremez.

### 3D sayfada

- **"Kesinti" düğmesi** (yerleştirme seçeneklerinin 4.'sü): haritaya tıklayınca oraya 3 × 3 hücrelik bir kesinti
  konur (kırmızı kutu). Aynı yere tekrar tıklayınca kalkar. Araç kartı "kesintisiz X, kesintiler +Y" diye
  farkı gösterir.
  - Rota tüpü arazinin biraz üstünde çiziliyor. Tüpe tıklayınca fare ışını tüpün gerisindeki araziye
    çarpıyordu ve kesinti yanlış yere düşüyordu. Bu yüzden kesinti modunda tıklama önce tüpe bakıyor.
  - Tıklanan yerin 5 hücre yakınında rota varsa kesinti en yakın rota hücresine, yoksa en yakın yola konuyor.
- **"Darboğazları bul"**: rotanın üstüne renkli küreler koyar ve en pahalı 5 yol parçasını listeler.
  Renk eşikleri (ulaşılamaz / +2 dk üstü / +30 sn – 2 dk / daha az) yalnız gösterim içindir, modelin parçası
  değildir. Elle konmuş kesintiler "bilinen durum" sayılır: analiz "bunlara ek olarak bir yer daha kesilirse?"
  sorusunu cevaplar.
- **"Burayı kes"**: listedeki parçayı gerçekten keser ve yeni rotayı gösterir. Tatbikattaki "köprü yıkıldı,
  ne yapıyoruz?" senaryosu için.

## 6.10 Kol: tek araç değil, arka arkaya n araç

A* tek bir aracın süresini veriyor; bu, kolun **başının** varış süresi. Birlik ise son araç (**kuyruk**) da
varınca hedefe ulaşmış sayılır. Kod: `terrain/analysis/convoy.py`; tarayıcıdaki birebir karşılığı `engine.js` → `convoy`.

### Formüller

- **Kol uzunluğu** = n × araç boyu + (n − 1) × aralık. n araç arasında n − 1 boşluk vardır.
  Örnek: 20 × 7 m + 19 × 50 m = **1.090 m**.
- **Ana varsayım: araçlar arası ZAMAN farkı sabit.** Bütün araçlar aynı yerlerde aynı hızla gider (aynı yokuşta
  aynı yavaşlar). O zaman her araç, öndekinin geçtiği her noktadan aynı τ saniye sonra geçer.
  τ = (araç boyu + aralık) / ortalama hız. Ortalama hız = rota uzunluğu / baş aracın süresi.
  - Zaman farkı sabitken **mesafe** değişir: yavaş yerde araçlar birbirine yaklaşır, hızlı yerde açılır.
    Gerçek kollardaki "akordeon etkisinin" kaba bir hali.
  - Gerçekte öndeki fren yapınca arkadakiler tepki süresi yüzünden daha çok yavaşlar ve bu dalga kolun sonuna
    doğru büyür. Bunu modellemiyoruz.
- **Kuyruğun gecikmesi** = (n − 1) × τ.
- **Bir noktayı işgal süresi** = kol uzunluğu / ortalama hız. Bu, ilk aracın önünün noktaya geldiği andan son
  aracın arkasının noktayı geçtiği ana kadar geçen süre. Bir köprü ya da darboğaz bu kadar süre kolun altında kalır.
- **Gözlemcinin kolu gördüğü süre.** Baş araç [a, b] aralığında görünürse, k. araç [a + kτ, b + kτ]'da görünür.
  Kolun görünür süresi bu aralıkların **birleşiminin** uzunluğu. Toplamları değil: iki araç aynı anda görünüyorsa
  o saniyeleri iki kez saymayız. Birleşim, aralıkları sıralayıp soldan sağa çakışanları birleştirerek bulunur.

### Ölçtüklerimiz

- **Python = JS.** İki şehir alanında 10'ar rastgele rota, 20 araç, araç boyu 7 m, aralık 50 m. Bütün çıktılar
  (uzunluk, τ, kuyruk, işgal, iki görünür süre) arasında en büyük fark 7 × 10⁻¹³ sn, yani yalnız kayan nokta
  yuvarlaması. Görünür aralıkların toplamı A*'ın kendi "görünür süre"siyle de aynı çıktı.
- **Etki büyük.** Bu 20 rotada kuyruk, baştan **0,8–2,8 dakika** sonra vardı. Baş aracın süresi 1,6–5,8 dakikaydı.
  Gözlemcinin (alanın ortasında, 10 m yükseklikte) kolu gördüğü süre, tek aracın yaklaşık 1,5–8 katı çıktı
  (bir rota gözlemciye hiç görünmüyordu).
  Örneğin bir rotada tek araç 0,5 dk görünürken kol 3,2 dk göründü.
- **3D sayfada Bağlıca'daki örnek rota:** 2,3 km, baş 2 dk 30 sn'de, kuyruk 3 dk 39 sn'de varıyor. Kol bir noktayı
  1 dk 10 sn işgal ediyor. Gözlemci tek aracı 54 sn, kolu 3 dk 13 sn görüyor. 50 araçla kol (2.800 m) rotadan
  uzun oluyor; sayfa bunu ayrıca uyarıyor.

### Dürüst notlar

- **Hız tablosu sivil gibi.** Bağlıca örneğinde ortalama hız 55 km/sa çıktı (`mobility.json`'daki yol hızları:
  otoyol 90, devlet yolu 80, ana cadde 50, bağlantı yolu 40, yerel yol 30 km/sa). Zırhlı bir kol şehirde büyük olasılıkla daha yavaş gider.
  Hız düşerse τ büyür, kuyruk gecikmesi ve işgal süresi de aynı oranda uzar. Araç profili ayrıca konuşulmalı.
- Araç sayısı, boy ve aralık sayfada **örnek değerlerle** (20 / 7 m / 50 m) geliyor. Gerçek değerler birliğin kendi
  usulünden gelmeli.
- Kol, başın rotasını aynen izliyor. Gerçekte kol bölünebilir, farklı yollardan gidebilir.

### Yürüyüş çizelgesi (march table)
Askeri yürüyüş planının standart tablosu. Rota üç tür noktaya bölünür: **SP** (Start Point, çıkış noktası),
**CP** (Checkpoint, kontrol noktası) ve **RP** (Release Point, dağılma noktası). Her nokta için tabloda dört şey yazar:
rotanın kaçıncı km'si, kolun başının o noktaya saat kaçta vardığı, kuyruğunun saat kaçta geçtiği ve **geçiş süresi**
(pass time: kolun o noktadan geçmesi ne kadar sürer).

Hesap yukarıdaki kol formülleriyle aynı (`convoy.march_table`, tarayıcıda `marchTable`):
- **Baş:** o noktaya kadarki hareket süresi + o ana kadar verilen molalar.
- **Geçiş:** (n − 1)·τ + ek pay. Kuyruk = baş + geçiş.
- **Konum:** CP bir adımın ortasına düşerse, zaman o adımın içinde doğrusal ara değerle bulunur.

Kullanıcı SP saatini (varsayılan 08:00) ve CP aralığını seçer. CP'ler 3D sahnede rotanın üstünde etiket olarak görünür.

**Varsayım:** CP'ler rota boyunca eşit aralıkla (varsayılan 1 km) otomatik konuyor. Doktrinde CP'ler kolay tanınan
arazi noktalarına (kavşak, köprü) konur. CP'leri kavşaklara oturtmak sonraki bir adım.

**Python = tarayıcı:** 200 rastgele rotada (3.122 satır) aynı sonuç, fark 0.

**Tarayıcıda denedik** (arazi alanı, 6,7 km, taktik yol yürüyüşü profili: 20 araç, 100 m aralık, tempo 24 km/sa):
SP 08:00 → RP 08:17, geçiş süresi 6 dk 9 sn. Kontrol: τ = 107 m / 6,57 m/sn ≈ 16,3 sn; 19 × 16,3 = 309 sn, buna
1 dk ek pay eklenince 369 sn = 6 dk 9 sn.

### Kol animasyonu
Yürüyüş çizelgesinin altında bir zaman sürgüsü ve "Oynat" düğmesi var. Sürgü, SP'den bu yana geçen zamanı gösterir
(SP saatine eklenmiş saat olarak). Kolun bütün geçişi oynatınca yaklaşık 30 sn'de izlenir.

Hesap (`engine.js` → `convoyPositions`, `wallToMove`):
- **Araçların sırası:** Araç j, baş aracın hareketini j·τ sn gecikmeyle aynen izler (kol formüllerindeki varsayım: akordeon etkisi yok).
- **Molalar:** Saat ile hareket süresi arasındaki ilişki dönemlidir. Bir dönem = E sn yürüyüş + H sn mola.
  `k = ⌊saat / (E + H)⌋`; kalan < E ise araç yürüyor (`hareket = k·E + kalan`), değilse molada bekliyor
  (`hareket = (k + 1)·E`). Bu, çizelgedeki "baş = hareket + mola" ilişkisinin tersi. 2.858 noktada ters ilişkinin
  hatasız olduğunu kontrol ettik.
- **Rotadaki yer:** Hareket süresinden adım süreleriyle ara değer bulunur.

Gözlemcinin görüş alanındaki bir hücrede bulunan araç **kırmızı**, görünmeyen **turuncu** çizilir. Altta "yolda X araç,
Y tanesi görünür, SP'de bekleyen, RP'ye varan" yazar. Araçlar uzaktan görünsün diye gerçek boylarından büyük çizilir.
Bu kısım yalnız gösterim olduğu için Python karşılığı yok; sayıları zaten çizelge ve kol hesabı veriyor.

Tarayıcıda denedik (Bağlıca, 20 araç): SP + 4 dk 57 sn anında 19 araç yolda, 6'sı gözlemciye görünür, 1'i SP'de bekliyor.

### Kol aracının 3B modeli

Kol animasyonundaki araçlar eskiden kutuydu; artık açık lisanslı bir askerî jip modeli.

- **Kaynak:** "Jeep-like Vehicle with Mounted Gun", crookedmouth, OpenGameArt. Lisans CC0 (kamu malı); yine de
  "Veri bilgileri"nde yazıyor. Neden bu? Belirli bir ülkenin aracını çağrıştırmayan, hesap istemeden indirilebilen ve
  dokusu düzgün tek aday buydu (Humvee ve Land Rover modelleri ya ülkeye özgüydü ya da hesap istiyordu).
- **Dosya:** `service/static/models/jip/JeepWithGun.dae` (Collada) ve dokuları. three.js'in resmî
  `ColladaLoader.js`'i (r171) `lib/` altında.
- **Ölçtüklerimiz:** 3,37 × 1,69 × 1,76 m, 46.555 üçgen, 426 parça. Burun −X ucunda (farlar boyun %7'sinde,
  stop lambası %95'inde).
- **Çizim:** 426 parça aynı malzemeyi kullananlar birleştirilerek malzeme sayısı kadar `InstancedMesh`'e indirilir;
  20 ya da 200 aracın hepsi malzeme başına tek çizim çağrısında çizilir.
- **Yön ve eğim:** Aracın 2 sn sonraki yeri ile şimdiki yerinin farkı yönü verir; molada son yön korunur. Aracın
  yarım hücre önündeki ve arkasındaki zemin yüksekliği burnu kaldırır ya da indirir (yükseklik abartısı da dahil).
- **Renk:** Gözlemciye görünen araç kırmızıya boyanır. Lejanttaki eski "Araç (molada)" yazısı yanlıştı:
  kırmızı her zaman "gözlemciye görünür" demekti; düzeltildi.
- **Ölçek:** Uzaktan seçilsin diye jip çok büyük çizilir: `AN_LEN = 0,32 × SC` sahne birimi (km). 9,1 km'lik
  arazi alanında bu yaklaşık 94 m, yani gerçek boyun (3,37 m) yaklaşık 28 katı.
- Model yüklenemezse eski kutular kullanılır.

### Uzaktan bakınca: APP-6 simgesi

Uzaktan bakınca jip birkaç piksele iner ve bir lekeden farksız görünür. Profesyonel sistemlerde bu durumda
**ayrıntı düzeyi (LOD)** değiştirilir: uzakta standart askerî simge, yakında 3B model gösterilir.

- **Kütüphane:** milsymbol 3.0.6 (MIT, `lib/milsymbol.js`, 862 KB). APP-6 ve MIL-STD-2525 simgelerini standarttaki
  kodla (SIDC) çizer. Simgeler sayfa açılırken bir kez resme çevrilir.
- **Kod:** `SFGPEVUX`. Harfler sırayla şunu söyler: savaş simgesi · **dost** (mavi) · kara · mevcut · teçhizat ›
  kara aracı › **arazi kabiliyetli hizmet aracı**. Dost teçhizatın çerçevesi dairedir. Kodu kütüphanenin kendi
  doğrulamasıyla (`isValid`) ve çizip göze bakarak seçtik. `EVUL` "kısıtlı arazi kabiliyetli" demek; `EVAA` zırhlı
  personel taşıyıcı demek. İkisi de jipimize uymaz.
- **Geçiş kuralı:** Jipin ekrandaki boyu yaklaşık *gerçek boy × odak uzaklığı / kamera uzaklığı* ile hesaplanır.
  Odak uzaklığı piksel cinsinden *ekran yüksekliği / (2·tan(görüş açısı/2))*. Boy 40 pikselin altındaysa simge,
  üstündeyse jip çizilir. Kamera her hareket ettiğinde yeniden karar verilir.
- **Gruplama:** Genel görünümde 20 simge üst üste biniyordu. Ekranda birbirine simge boyunun 1,1 katından yakın
  ardışık araçlar tek simgede toplanır. Adet, APP-6'nın "miktar" alanına (C alanı) yazılır, örneğin 4. Grupta
  gözlemciye görünen araç varsa simgenin çevresi kırmızı olur.
- **Ölçtüklerimiz:** 20 araçlık kol genel görünümde üst üste binmeyen 5 simgeye indi.
- **Kontrol edemediğimiz:** 30 piksellik simgede adet yazısının okunup okunmadığını ekran görüntüsünde
  doğrulayamadık; ekran görüntüsü küçültülmüş geliyordu.

### Akordeon etkisi (IDM)
Basit kol modeli her aracı baş aracın τ sn gecikmeli kopyası sayıyor: kol hiç esnemiyor. Gerçekte öndeki araç
yavaşlayınca arkadaki bunu geç görür, fren yapar, sonra yeniden hızlanır. Bu dalga kolun sonuna doğru büyür; aralıklar
daralıp açılır (akordeon), kuyruk geç kalır. Doktrindeki "ek pay" bu yüzden var.

**Model:** IDM (Intelligent Driver Model; Treiber, Hennecke, Helbing 2000), trafik mühendisliğinde yaygın kullanılan bir
sürücü modeli. Her araç her 0,5 sn'de ivmesini şöyle seçer:
`ivme = a · [1 − (v / v0)⁴ − (s* / s)²]`,  `s* = s0 + max(0, v·T + v·Δv / (2√(a·b)))`.
1. terim "istediğim hıza çık", 2. terim "o hıza yaklaşınca hızlanmayı bırak", 3. terim "önümdekine istediğim mesafeden
yakınsam (ya da ona hızla yaklaşıyorsam) fren yap". Baş aracın önünde araç yok: rotanın hız profilini izler (artık
anında değil, a ivmesiyle hızlanır). Arkadakilerin istediği hız yetişme hızıdır (rota hızı × k). T, doktrindeki aralık
ortalama hızda tam dengede kalsın diye aralıktan türetilir. Molada bütün kol durur ve sıfırdan hızlanır.

**Parametreler** (`convoy.ACC`, her birinin kaynağı yanında): a = 0,7 m/sn² (varsayım; kitaptaki otomobil değeri 1,0),
b = 1,5 m/sn², s0 = 2 m, δ = 4 (Treiber ve Kesting 2013 kitap değerleri), yetişme hızı ×1,2 (varsayım), fren sınırı
8 m/sn² (varsayım).

**Python = tarayıcı:** 40 rastgele kolda (molalı ve molasız) bütün konumlar ve varış saatleri bit bit aynı. Bunun için
iki ayrıntı gerekti: üs alma (`pow`) yerine çarpma (dillerin `pow`'u son basamakta farklı olabilir) ve adım sürelerini
sırayla toplamak (`np.sum` ikili toplar). Tarayıcıda 40 kol 66 ms, Python'da 1,3 sn.

**Ölçtüklerimiz:**
- Testteki yapay rota (3 km, ortada 500 m'lik yavaş bölüm, 20 araç, 50 m aralık): aralık 12,7 m'ye kadar daralıyor,
  kol 1.090 m'den 1.592 m'ye uzuyor, kuyruk basit modelden 23 sn geç varıyor.
- Arazi alanı, 6,7 km, 20 araç, 100 m aralık:

| Tempo | Kuyruk (basit → IDM) | En küçük aralık | En uzun kol (düzgün kol 2.040 m) |
|---|---|---|---|
| 24 km/sa (taktik yürüyüş) | 22 dk → 22 dk (−1 sn) | 77 m | 2.471 m |
| sınırsız | 11 dk → 13 dk (+2 dk 19 sn) | 88 m | 5.269 m |

**Okuması:** Tempo tavanı akordeonu büyük ölçüde yok ediyor. Hız her yerde tavanda kalınca yavaşlayıp hızlanacak yer
pek olmuyor; doktrinin yürüyüş hızını aracın yapabileceğinin altında tutmasının sebeplerinden biri de bu. Tempo
sınırsızken rota hızı arazide çok değiştiği için kol 2,6 kat uzuyor ve kuyruk 2 dk'dan fazla gecikiyor (görev
profilindeki ek pay 1 dk).

**Sınırlar:** Model dönemeçte yavaşlamayı hâlâ bilmiyor (rota hız profilinde yok); sürücü tepki gecikmesi IDM'de
ayrıca yok; parametreler askeri araçla ölçülmedi. Şehirde (Bağlıca, tempo 24) fark −2 sn çıktı: rota hızı her yerde
tempo tavanında.

## 6.11 Görev profilleri: aynı araç, farklı görev

### Neden?

Kol boyu ve tempo her harekâtta aynı değil. FM 71-123 bile iki türü baştan ayırıyor:
- **İdari intikal:** Düşmanla temas beklenmez, öncelik verimliliktir.
- **Taktik yol yürüyüşü:** Birlik muharebeye hazır düzende gider; yolda ya da varışta temas mümkündür.

Kurtarmaya giden bir birlik süreyi, keşif birliği görünmemeyi, temastan ayrılan birlik rotanın sağlamlığını
öne alır. Bunları tek bir sabit modelle temsil edemeyiz.

### İki ayrı katman

| Dosya | Soru | Göreve göre değişir mi? |
|---|---|---|
| `config/mobility.json` | Araç ne **yapabilir**? (tırmanma sınırı, yol ve arazi hızı) | Hayır; aynı araç her görevde aynı |
| `config/missions.json` | Birlik bu görevde nasıl hareket etmeyi **seçer**? (tempo, aralık, araç sayısı, mola, ek pay) | Evet |

`missions.json`'da her değer `{"deger": ..., "kaynak": "..."}` biçiminde. Kaynağı olmayan değer "varsayım" diye
yazılıyor. `terrain/mission.py → load_missions` kaynağı boş bir değer görürse dosyayı reddediyor: kaynağı
yazılmamış bir sayı sessizce kullanılamaz. Servis profilleri `GET /api/missions` ile veriyor. Dosya her istekte
yeniden okunduğu için değiştirip sayfayı yenilemek yetiyor.

### Şimdilik iki profil

- **Kısıtsız:** Tempo yok; araç her yerde arazinin izin verdiği en yüksek hızla gider; tek yön kuralı yok (ters
  şerit serbest, refüj yine aşılmaz). Karşılaştırma için taban çizgisi.
- **Taktik yol yürüyüşü** (FM 71-123 Ek A, gündüz için verilen örnek birlik talimatı):
  - tempo 24 km/sa,
  - araç aralığı 100 m,
  - 2 saatte bir 10 dk mola,
  - her 25 araç için geçiş süresine +1 dk ek pay (artan 13 ve üstü araç için de +1 dk).
  - Araç sayısı (20) varsayım; kitap sayı vermiyor.
  - Tek yön kuralına uyulur. Bu da **varsayım**: kitapta tek yönlü yollar için açık bir hüküm bulamadık.

Bu değerler kitapta "örnek talimat" olarak geçiyor ve eski bir ABD el kitabından. Sayfada her değerin kaynağı
yazıyor; kullanıcı değiştirirse "elle değiştirildi" diye işaretleniyor.

### Tempo nasıl uygulanıyor?

Kitap hız ile tempoyu ayırıyor: hız aracın o anki hızı, tempo ise baştaki aracın belirlediği düzenlenmiş hız.
Modelde tempo bir tavan: her hücrede `hız = min(arazinin izin verdiği hız, tempo)`. Yavaş yerler aynen kalıyor,
hızlı yerler kırpılıyor. Bu rota seçimini de değiştiriyor: ana yolun ara sokağa üstünlüğü kalkınca A* daha kısa
yolu seçiyor.

Mola ve ek pay kol hesabına giriyor (bkz. 6.10):
- **Mola:** Bütün kol aynı anda durur. Başın varışına eklenir.
- **Ek pay:** Kuyruğun varışına ve işgal süresine eklenir.

### Ölçtüklerimiz

İki şehir alanında 20'şer rastgele araç rotası (kuş uçuşu en az 800 m), kısıtsız ve 24 km/sa:

| Alan | Baş, kısıtsız (medyan) | Baş, 24 km/sa | Süre oranı (medyan) | Kuyruk (20 araç, 100 m, ek pay dahil) | Rota uzunluğu (medyan) |
|---|---|---|---|---|---|
| Hasanoğlan | 3,4 dk | 4,1 dk | 1,24 | 10,2 dk | 1.678 → 1.623 m |
| Bağlıca | 3,1 dk | 5,9 dk | 1,87 | 12,0 dk | 2.450 → 2.225 m |

- **Hasanoğlan'da fark az:** Köy yolları zaten yavaş (yerel yol 30 km/sa); tempo az yeri kırpıyor.
- **Bağlıca'da fark büyük:** Ana yollar (60–80 km/sa) 24'e iniyor.
- **Rotalar kısaldı:** 40 rotanın 40'ında da rota değişti. Uzunluk medyanı iki alanda da kısaldı: hız farkı
  kalkınca A* kısa yolu seçiyor.
- **Python = JS:** Rota süreleri ve kuyruk varışları arasında en büyük fark 1,8 × 10⁻¹² sn.
- **3D sayfadaki Bağlıca rotası:**
  - Kısıtsız: baş 2 dk 30 sn, kuyruk 3 dk 39 sn.
  - Taktik yol yürüyüşü: baş 5 dk 43 sn, kuyruk 12 dk. Kol bir noktayı 6 dk 6 sn işgal ediyor; gözlemci kolu
    9 dk 12 sn görüyor.

### Sıradaki profiller

Kurtarma / hızlı tepki, keşif ve temastan ayrılış profilleri eklenecek. Her biri için önce açık kaynak araştırması
yapılacak, değerler birlikte seçilecek. Bu profiller yalnız tempo ve aralığı değil, rota tercihini de
değiştirecek (gizlilik ağırlığı, darboğaz toleransı). Bunun için profile yeni alanlar eklenecek.

## 6.12 Yol ağı grafı: refüjden geçme, ters şerit, köprüden inme yok

### Sorun
Şehir modunda araç rotası 10 m'lik ızgarada aranıyordu: "hücre yolsa geçilir, 8 komşudan yol olana gidilir".
Bu kural yolun şeklini bilir ama **hangi yolun hangisine bağlı olduğunu** bilmez. Sonuç:

- **Refüj.** Bölünmüş bulvarın gidiş ve dönüş şeridi OSM'de iki ayrı yoldur. Aralarında 10–15 m'lik refüj varsa
  ızgarada komşu hücrelere düşerler; araç refüjün üstünden karşı şeride "atlar".
- **Ters şerit.** Izgara tek yönlülüğü (`oneway`) bilmez; araç dönüş şeridinden ters yönde gidebilir.
- **Köprü.** Üst üste geçen iki yol aynı hücreye düşer; araç köprüden alttaki yola "iner".

Askeri intikalde zırhlı araç trafik kuralına uymaz ama refüjü aşamaz, köprüden atlayamaz. Ters şerit kararı ise
fizik değil kural; şimdilik tek yönlü yolları gerçek yönleriyle kullanıyoruz (aşağıda "Dürüst notlar").
Ölçüm: Bağlıca'da ızgarada birbirine değen ama gerçekte bağlı olmayan **841** yol çifti saydık (89'u refüj,
44'ü köprü/alt geçit). Bağlıca'daki 738 araç yolunun 196'sı tek yönlü.

### Çözüm: graf (`terrain/analysis/roadnet.py`)
Graf = düğümler + kenarlar. Düğüm yol üzerinde bir nokta, kenar iki düğüm arasındaki kısa yol parçası (uzunluğu ve
hızı var). Kenarlar **yönlüdür**: u → v kenarı, v → u'ya gitmeye izin vermez.

- İki yol ancak **ortak bir noktaları** varsa bağlıdır. OSM'de kavşakta birleşen yollar aynı noktayı paylaşır;
  köprü alttaki yolla, bulvarın iki şeridi birbiriyle nokta paylaşmaz. Overpass bize nokta numarası değil koordinat
  verdiği için kural "aynı koordinat (7 basamak) = aynı düğüm".
- Tek yönlü yolda yalnız gidiş yönünde kenar eklenir (`oneway=yes`, `-1`, ayrıca etiketsiz otoyol ve döner kavşak).
- Yollar en fazla 1 hücre (10 m) boyunda parçalara bölünür: görünürlük hücre hücre okunabilsin, kesinti dairesi
  yolu mutlaka kessin. Ara noktalar başka yolla paylaşılmaz.
- Hız ızgaradakiyle aynı kural: yol sınıfının hızı × eğim çarpanı (eğim yolun kendi boyunca, 150 m pencere).

Hiçbir şeyi ayrıca "yasaklamadık"; doğru veri yapısı üç hatayı kendiliğinden ortadan kaldırıyor. Testler
(`tests/test_roadnet.py`) yapay bir bulvarda bunu kontrol ediyor: 12 m'lik refüjün karşısına gitmek 612 m (uçtan
dönerek), tek yönlü şeritte 100 m geri gitmek 924 m (bütün halkayı dolanarak), köprüden alttaki yola geçmek imkânsız.

Graf her şehir alanı için `roadnet.json` olarak tarayıcıya gider (dosya sürümü 5). Tarayıcıdaki `engine.js →
graphAstar` Python'daki `graph_astar`'ın birebir karşılığı. Eski bir alanda dosya yoksa araç ızgaraya geri düşer
ve başlıkta bu yazılır.

### Ana parça
Bazı düğümlere girilir ama oradan alanın içinde geri çıkılamaz. Tipik örnek: alanın sınırından dışarı çıkan tek
yönlü yol (dışarısı haritada yok, yol çıkmaza döner). Başlangıç oraya konursa rota "ulaşılamıyor" der. Bu yüzden
tıklamalar **ana parçaya** (her düğümünden her düğümüne gidilebilen en büyük küme; Kosaraju algoritması) yapışır.

| Alan | Araç yolu (tek yönlü) | Düğüm | Kenar | Ana parça | Kurulum | Dosya |
|---|---|---|---|---|---|---|
| Hasanoğlan | 194 (2) | 4.320 | 8.727 | %98,6 | 0,05 sn | 254 KB |
| Bağlıca | 738 (196) | 14.391 | 24.771 | %92,4 | 0,13 sn | 783 KB |
| 39.871, 32.645 | 906 (215) | 17.036 | 29.589 | %95,7 | 0,15 sn | 937 KB |

Bağlıca'da ana parça dışındaki 1.090 düğüm 788 küçük parçaya dağılıyor; %29'u sınıra 5 hücreden yakın, 61'i
sınırdan 50 hücreden uzak (bunlar muhtemelen OSM'deki yön hataları ya da çıkmaz tek yönlü sokaklar).

### Ölçtüklerimiz
**Python = tarayıcı.** Üç alanda 60'ar rastgele rota (180 rota): süre, uzunluk ve tempo 24 km/sa ile süre en fazla
10⁻¹¹ mertebesinde farklı (yalnız kayan nokta yuvarlaması). 12 rotada 365 darboğaz kesintisi: yerleri ve
maliyetleri aynı (65 + 158 + 142; 59'u "ulaşılamaz"). Graf A* rota başına 0,3–0,6 ms (Node).

**Izgara ne kadar yanılıyordu?** Aynı başlangıç ve hedefle 40'ar rota (en az 500 m), graf süresi / ızgara süresi:

| Alan | Medyan | %90'lık | En büyük | Izgaranın %5'ten fazla "kısa" bulduğu |
|---|---|---|---|---|
| Hasanoğlan (neredeyse hiç tek yönlü yok) | 1,00 | 1,02 | 1,25 | 2 / 40 |
| Bağlıca | 1,37 | 1,97 | 2,36 | 33 / 40 |
| 39.871, 32.645 | 1,14 | 1,62 | 2,35 | 26 / 40 |

Yani bulvarlı, tek yönlü yolu bol bir semtte ızgara, araç süresini tipik olarak üçte bir, kötü durumda yarıdan fazla
**kısa** gösteriyordu: o kısalık yasak kısayollardan (refüj, ters şerit, köprü) geliyordu. Oran 1'in biraz altına da
düşebiliyor (en küçük 0,94): ızgarada yol 8 yönlü basamaklarla zikzak çizer, grafta yol kendi çizgisini izler.

Tarayıcıda Bağlıca'da denedik: araç rotası, darboğaz analizi (57 nokta), "Burayı kes" ve kol hesabı grafta
çalışıyor; kesilen parçanın kartta görünen maliyeti (+1 dk 15 sn) darboğaz listesindeki tahminle aynı.

### Dürüst notlar
- **Ters şerit bir görev kararı.** Ayrıntısı aşağıda, "Tek yön kuralı" başlığında.
- **Kavşaktaki yeşil alan / refüjde açıklık.** Sıcak temasta kavşak yeşilliğinden geçmek bir görev izni olacak (bkz.
  6.11); şimdilik yok. OSM'de çizilmiş U-dönüş cepleri zaten yol olarak grafa giriyor.
- **OSM'nin doğruluğuna bağlıyız.** Ortak nokta eksikse (çizimde yollar birleştirilmemişse) graf bağlantıyı göremez;
  yanlış `oneway` etiketi yanlış yön demek. Ana parça dışındaki iç düğümler bunun bir işareti.
- **Yalnız şehir modunda.** Arazi modunda (30 m) araç arazide de gidebildiği için ızgara kalıyor.

### Tek yön kuralı: görev seçer
Gerçekte bir zırhlı kol boş bir caddede ters şeride girebilir; bu bir **kural**. Refüj ise **fiziksel** bir engel.
Bu yüzden ikisini ayırdık. Görev profilindeki `tek_yon_kurali` (config/missions.json) ya da sayfadaki onay kutusu:

- **Uyulur:** tek yönlü yolda yalnız gidiş yönünde kenar var (yukarıdaki graf).
- **Uyulmaz:** `roadnet.two_way` (tarayıcıda `engine.js → twoWay`) tek yönlü yoldan gelen her u → v kenarına v → u
  kenarını ekler. Yalnız **var olan** kenarların tersi eklenir; bulvarın iki şeridi arasında yeni bağlantı kurulmaz.
  Araç gidiş şeridinde ters yöne gidebilir ama refüjün üstünden karşı şeride yine geçemez, köprüden yine inemez.

Test (`tests/test_roadnet.py`): yapay bulvarda kural kapalıyken 100 m geri gitmek 100 m (açıkken 924 m); karşı şeride
geçmek ise yine uçtaki bağlantıdan dönmeyi gerektiriyor: 412 m (açıkken 612 m), doğrudan 12 m değil.

Ölçtüklerimiz (tempo 24 km/sa, her alanda 60 rastgele rota; Python ile tarayıcı kural kapalıyken de birebir aynı,
en büyük fark 10⁻¹² sn mertebesinde; 943 darboğaz kesintisi de aynı):

| Alan | Tek yönlü kenar | Süre oranı (uyulur / uyulmaz) medyan | %90'lık | En büyük | Kuralın %5'ten fazla uzattığı | Ana parça (uyulur → uyulmaz) |
|---|---|---|---|---|---|---|
| Hasanoğlan | 95 / 8.727 | 1,00 | 1,02 | 1,76 | 3 / 60 | %98,6 → %98,6 |
| Bağlıca | 4.751 / 24.771 | 1,06 | 1,29 | 1,98 | 31 / 60 | %92,4 → %99,3 |
| 39.871, 32.645 | 5.343 / 29.589 | 1,06 | 1,32 | 1,90 | 30 / 60 | %95,7 → %99,4 |
| Fatih Sultan – Konutkent | 5.046 / 29.256 | 1,07 | 1,59 | 3,21 | 31 / 60 | %91,9 → %95,8 |

Okuması: tek yönlü yolu bol semtlerde kurala uymak rotaların yarısını %5'ten fazla uzatıyor; tipik fark %6–7, kötü
durumda 2–3 kat (tek yönlü bir sokak ağının içinde dolanmak). Izgaranın hatası (bölüm başında: Bağlıca'da medyan
1,37 kat) bundan çok büyük; demek ki ızgaranın kısalığının çoğu ters şeritten değil, **refüjün üstünden atlamaktan
ve kopuk yolları birleştirmekten** geliyordu. Kural kapalıyken de bu ikisi yasak kalıyor.

Tarayıcıda Bağlıca'da denedik: aynı başlangıç ve hedefte kural açıkken 2,4 km / 6 dk, kapalıyken 2,0 km / 5 dk;
kartta "tek yön kuralı yok (ters şerit serbest)", kaynak listesinde "elle değiştirildi" yazıyor. Darboğaz analizi
kural kapalı grafta da çalışıyor (40 nokta, 186 ms).

## 6.13 Pusuya elverişlilik

### Ne ölçüyoruz, ne ölçmüyoruz?
Açık veriyle "burada pusu var" ya da "pusu olasılığı %37" diyemeyiz: düşmanın yerini bilmiyoruz, böyle bir olasılığı
doğrulayacak veri de yok. Söylediğimiz şey: **arazi burada pusuya elverişli, çünkü şu sebepler var.** Sonuç bir sayı
değil, gerekçeli bir düzey. (Kod: `terrain/analysis/ambush.py`, tarayıcıda `engine.js`; eşikler `config/threats.json`.)

### Kural
Pusucunun üç şeye ihtiyacı var: (1) aracı **gören** bir mevzi, (2) mevzinin **örtülü** olması (ağaç, çalı, bina; açık
tarlada bekleyen hedeftir), (3) silahın **menzili**. Rotanın her ~50 m'sinde bir nokta alıp şunu soruyoruz: bu noktadaki
aracı gören örtülü hücre var mı, kaç tane, ne kadar uzakta?

| Düzey | Kural | Eşiğin kaynağı |
|---|---|---|
| Yakın | ≤ 35 m'de en az bir örtülü mevzi | "Yakın pusu" el bombası menzili içindedir (React to Ambush tatbikatı); ortalama atış 35 m (FM 3-23.30, 2000) |
| Uzak | ≤ 300 m'de en az bir örtülü mevzi | Zırhlıya karşı tipik silah RPG-7; hareketli hedefe etkili menzil 300 m (PBS Frontline, defense-update; kaynaklar 150–330 m arası değer veriyor) |
| Yok | hiçbiri | |

Varsayımlar (threats.json'da "varsayım" diye işaretli): araç tepesi 2,5 m, nişancı (diz çökmüş) 1,0 m; bitki örtüsü =
WorldCover 10 (ağaç) ve 20 (çalı); yapı = şehirde bina katmanı, arazide WorldCover 50 (yapılaşmış alan).
Aynı düzeydeki parçalar örtülü mevzi **sayısına** göre sıralanıyor; gerekçede en yakın mevzinin uzaklığı ve mevzinin
yoldan ne kadar yüksek olduğu da yazıyor. Tarayıcı ayrıca baş aracın ve kolun o parçada ne kadar kaldığını gösteriyor
(kol: baş + (n − 1)τ, bölüm 6.10).

### "Ters görüş"
Her nokta için görüşü (R2) tersine çalıştırıyoruz: göz aracın tepesinde, hedef nişancının gözünde. Görüş hattı iki
yönlüdür (aynı iki yükseklik için A, B'yi görüyorsa B de A'yı görür); böylece TEK bir görüş hesabı, o noktayı gören
bütün olası mevzileri verir. R2 ızgarada yaklaşık yürüdüğü için iki yön hücre hücre birebir aynı olmayabilir; fark ufuk
çizgisindeki tek tük hücrelerde kalır.

### Ölçtüklerimiz
**Python = tarayıcı.** 5 alanda 40 rota, 1.851 örnek nokta: düzey, sayılar, en yakın mevzi ve yükseklik üstünlüğü
hepsinde aynı; parça listeleri ve sıraları da aynı. Bunu sağlamak için iki dilde de rota boyu mesafe `hypot` yerine
`√(a² + b²)` ile hesaplanıyor (karekök IEEE'de her dilde tam yuvarlanır, `hypot` yuvarlanmaz; ilk denemede bir rotada
son örnek noktası bu yüzden bir tarafta var, öbüründe yoktu).

**Pencereli görüş (hızlandırma).** İlk sürümde her örnek nokta için görüş BÜTÜN alanda hesaplanıyordu (nokta başına
2–3 ms). Oysa 300 m'den ötesi zaten sayılmıyor. Şimdi görüş yalnız noktanın çevresindeki 300 m'lik kare pencerede
hesaplanıyor (şehirde 61 × 61, arazide 21 × 21 hücre); ışınlar alanın değil pencerenin kenarına gidiyor. Ölçtük:
tarayıcıda nokta başına şehirde 0,2 ms, arazide 0,03 ms; Python'da 0,6 ms. Python ile tarayıcı yine 5 alanda 1.851
noktada birebir aynı. R2 bir yaklaşım olduğu için ışın hedefleri değişince sonuç tam görüşle hücre hücre aynı olmayabilir;
arazi alanında düzeyler biraz kaydı (aşağıdaki tablo pencereli sürümle).

| Alan | Örnek nokta | Yakın | Uzak | Yok |
|---|---|---|---|---|
| Hasanoğlan (şehir) | 244 | %68 | %32 | %0 |
| Bağlıca (şehir) | 384 | %70 | %30 | %0 |
| 39.871, 32.645 (şehir) | 376 | %65 | %35 | %0 |
| Fatih Sultan – Konutkent (şehir) | 374 | %57 | %43 | %0,3 |
| 41.199, 42.700 (arazi, 30 m) | 473 | %7 | %32 | %61 |

**Okuması:** Şehirde neredeyse her sokak "yakın pusuya elverişli": hemen her yol noktasının 35 m içinde onu gören bir
bina var. Bu, kentsel arazinin gerçek bir özelliği (şehir pusuya elverişlidir), ama düzey tek başına şehirde AYIRT
ETMİYOR; asıl bilgi mevzi sayısında ve yükseklik üstünlüğünde (Bağlıca'da çok katlı binaların çatıları yoldan 30–50 m
yüksek). Arazide ise kural ayırt edici: denenen rotada 59 noktadan 34'ü "yok", riskli parçalar köye yaklaşılan kısım.

Tarayıcıda denedik: Bağlıca'da 52 nokta 177 ms (42 yakın, 10 uzak); arazi alanında 59 nokta 210 ms (4 yakın, 21 uzak,
34 yok). Rotanın üstünde renkli küreler, ilk 5 parçanın en yakın mevzisinde ters piramit ve ona yoldan bir çizgi çiziliyor.

### Pusudan kaçınan araç rotası
Tarama "bu rotanın neresi tehlikeli?" sorusunu cevaplıyor. Bir sonraki soru: **"daha az tehlikeli bir rota var mı, kaça
mal olur?"** Yayadaki "gözlemciden saklı rota" ile aynı fikir, üç adımda:

1. **Pusu haritası** (`ambush.exposure_map`, tarayıcıda `exposureMap`): aracın gidebileceği HER hücre için yukarıdaki
   kural çalıştırılır. Şehirde yol ağı düğümlerinin düştüğü hücreler (3–12 bin), arazide aracın geçebildiği bütün
   hücreler (arazi aracı yoldan da çıkabilir; 65 bin). Sonuç: hücre başına 2 yakın / 1 uzak / 0 yok / 255 yol değil.
   Bütün ağ taranmak zorunda, çünkü rota henüz bilinmiyor; pencereli görüş bu yüzden gerekliydi.
2. **Maske** (`ambush_mask`): kullanıcı seçer. Ya yalnız yakın pusuya elverişli yollar, ya yakın ve uzak.
3. **Cezalı A*:** işaretli hücreye varan her adım (1 + ceza) kat pahalı sayılır:
   `maliyet(adım) = süre(adım) × (1 + ceza × işaret)`. Ceza ≥ 0 olduğu için sezgisel hâlâ iyimser, A* yine en ucuz
   yolu bulur. Graf için `graph_astar(..., vis, penalty)` eklendi; ızgara A* bunu zaten gizlilik cezası için yapıyordu.
   **Ceza bir ölçüm değil, kullanıcının tercihidir** ("işaretli yolda 1 dakika = işaretsiz yolda 4 dakika").

Ekranda dördüncü rota kartı çıkar: **"Araç · pusudan kaçınan"** (mavi). Kartta en hızlı araç rotasına göre ek süre ve
"pusuya elverişli yolda geçen süre: en hızlıda X → kaçınanda Y" yazar.

**Python = tarayıcı.** Pusu haritası 5 alanda (3.498 – 65.290 hücre) hücre hücre aynı; 4 şehir alanında 320 cezalı/cezasız
graf rotasının düğüm dizileri aynı, süre farkı en çok 7·10⁻¹³ sn. Haritanın süresi: tarayıcıda şehirde 0,7–2,6 sn,
arazide 1,7 sn; Python'da 2–12 sn.

**Etkisi (her alanda 40 rastgele rota, ceza ×4 yani `ceza = 3`):**

| Alan | Kaçınılan | Süre oranı (medyan / en çok) | İşaretli yolda süre payı (medyan) | İşaretli yoldan tamamen kurtulan |
|---|---|---|---|---|
| Hasanoğlan (şehir) | yakın | 1,01 / 1,19 | %73 → %67 | 0 / 40 |
| Bağlıca (şehir) | yakın | 1,00 / 1,39 | %70 → %60 | 0 / 40 |
| Fatih Sultan (şehir) | yakın | 1,00 / 1,64 | %68 → %57 | 0 / 40 |
| Şehir alanlarının üçü | yakın + uzak | 1,00 / 1,00 | %100 → %100 | 0 / 40 |
| 41.199, 42.700 (arazi) | yakın | 1,03 / 1,25 | %4 → %0 | 18 / 31 |
| 41.199, 42.700 (arazi) | yakın + uzak | 1,07 / 1,65 | %24 → %5 | 12 / 34 |

(Arazide paydalar 40'tan küçük: bazı rotalar zaten hiç işaretli yoldan geçmiyordu.) Ceza ×11'de arazide "yakın"dan
kaçınırken 31 rotanın 29'u tamamen temizleniyor, süre medyanı 1,04.

**Okuması:** Arazide işe yarıyor: birkaç yüzde ek süreyle tehlikeli parçalar çoğu zaman tamamen atlanıyor. **Şehirde
neredeyse işe yaramıyor.** Yol hücrelerinin %74–80'i "yakın", geri kalanının hemen hepsi "uzak", "yok" binde birler
düzeyinde. "Yakın ve uzak"tan kaçınmak bu yüzden rotayı hiç değiştirmiyor; "yakın"dan kaçınmak ise payı ancak %70'ten
%60'a indiriyor. Bu bir hata değil, ölçüm: ikili düzey şehirde "hangi sokak DAHA AZ tehlikeli" sorusunu ayırt edemiyor.
Sayfa bu durumu kendisi söylüyor (işaretli yollar %90'ı aşınca uyarı). Şehir için gereken, düzey yerine **sayılara**
dayalı bir ceza (mevzi sayısı, yükseklik üstünlüğü, kaçış imkânı); bu ayrı bir adım.

**İki rotayı aynı ölçüyle karşılaştırmak:** "Rotayı tara" düğmesinin yanındaki seçimle en hızlı araç rotası ya da
pusudan kaçınan rota taranır. Arazi alanında bir denemede (ceza ×4, yakından kaçın) en hızlı rota 59 noktada 11 yakın,
35 uzak, 13 yok; kaçınan rota 0 yakın, 43 uzak, 16 yok çıktı. Yani kaçınan rota yakın parçaları tamamen atlamış, ama
bunu yaparken uzak pusuya elverişli noktaları artmış (yalnız yakından kaçınması istendiği için beklenen bir sonuç).

Tarayıcıda denedik. Bağlıca'da 11.027 yol hücresi 1,5 sn'de tarandı; kaçınan rota en hızlıdan 53 sn uzun ve işaretli yolda
geçen süre 6 dk 56 sn'den 6 dk 3 sn'ye indi. Arazi alanında 65.290 hücre 2,7 sn'de tarandı; kaçınan rota 12 sn uzun ve
işaretli yolda geçen süre 2 dk 41 sn'den 0'a indi.

### Görünüm
- **Renkli şerit:** Tarama sonucu rotanın üstüne küre olarak değil, rotayı saran renkli bir kılıf olarak çizilir.
  Her örnek nokta, iki komşu örnekle arasındaki yolun ortasına kadar olan parçayı temsil eder. Renkler: yakın koyu
  kırmızı, uzak turuncu, yok yeşil-mavi. Rotanın hangi kısmının tehlikeli olduğu tek bakışta okunur.
- **Pusu haritası katmanı:** "Pusu haritasını göster" kutusu, yolları pusu düzeyinin renkleriyle boyar. Görüş
  katmanıyla aynı yöntemle çizilir: ayrı bir saydam kat, hücre hücre. Harita henüz hesaplanmadıysa kutu işaretlenince
  hesaplanır.
  - **Neden değişti?** Eskiden "Kaçınan rotayı bul" ilk kez çalışınca bu kutu kendiliğinden açılıyor ve bütün yolları
    boyuyordu. Şehirde yolların yarıdan fazlası "yakın pusu" çıkıyor. Bu yüzden harita baştan sona kırmızı çizgiyle
    doluyor, rotanın kendisi kalabalıkta kayboluyordu. Kullanıcı bunu "her yere güzergâh çizmiş" diye okudu.
  - **Şimdi:** Kutu kendiliğinden açılmıyor. Kaçınan rota ve rotanın üstündeki renkli şerit tek başına yeterli.
    Kutu işaretlenince yalnız araç rotalarının (en hızlı ve kaçınan) **250 m** çevresindeki yollar boyanıyor.
    250 m bir varsayım: hafif silahların etkili menzili mertebesinde, ölçülmüş bir değer değil. Rota değişince
    koridor da yeniden çiziliyor. Bütün ağı görmek isteyen "Bütün yollarda göster"i işaretler.
- **Tasarım düzeni (2. tur, Codex'in arayüz eleştirisi üzerine):** Yazı boyutları tek ölçeğe bağlandı. Önce 11–22 px
  arası 10 farklı boyut vardı; şimdi 4 tane var: 22 alan adı, 17 öne çıkan sayı, 14 gövde, 12,5 yardımcı metin.
  Form kenarlığı beyaza karşı kontrastı 1,57:1'den 3,48:1'e çıkacak şekilde koyulaştırıldı. Soluk gri yardımcı metin
  (3,33:1) ikincil renge (5,71:1) çekildi. Düğmeler üç ağırlıkta: ana eylem koyu dolgulu (Darboğazları bul, Rotayı
  tara, Kaçınan rotayı bul, Oynat), ikincil eylem çerçeveli, temizleme ve sıfırlama sade. Seçim kutularına ve katlanır
  başlıklara da klavye odak çerçevesi eklendi. Başlığın altında kısa bir özet var; veri kaynakları ve mod kuralları
  katlanır "Veri bilgileri"nde. Sayı kartlarında değer ile birim bölünmez. Dar sahnede kullanım ipucu kaynak yazısının
  üstüne çıkar.
- **Panel:** Sol paneldeki her başlık katlanır bir bölüm oldu.
- **Görev sekmeleri:** 10 bölüm alt alta uzayıp gidiyordu. Şimdi, planlamacının o an sorduğu soruya göre 3 sekmeye
  ve haritanın üstündeki bir menüye ayrıldılar:
  - **Plan** ("nereden nereye?"): Haritaya tıklayınca koy, Rotalar, Gizlilik cezası.
  - **Kol** ("kol bu yolu nasıl geçer?"): Görev ve kol, Darboğazlar.
  - **Tehdit** ("nerede tehlike var?"): Pusuya elverişlilik, Gözlemci yüksekliği.
  - **Katmanlar menüsü** ("haritayı nasıl göreyim?"): Katman, Üstüne çiz, Dikey abartma. Bu üçü panelde değil,
    haritanın sol üst köşesindeki açılır menüde durur. Neden? Haritanın görünüşünü değiştiren düğme haritanın
    üstünde olmalı, hangi sekmede olunursa olsun ulaşılabilmeli. Menü açılınca yalnız "Katman" bölümü açık gelir,
    öteki ikisi kapalı (menü haritayı kapatmasın diye). Menünün dışına tıklanınca kendiliğinden kapanır.

  Bir sekmede en fazla 3 bölüm kaldığı için bölümler başta açık gelir. Sekme yalnız neyin görüneceğini değiştirir:
  gizli sekmedeki hesaplar ve düğmeler çalışmaya devam eder. Panel kayarken sekme çubuğu üstte sabit kalır. Son
  seçilen sekme tarayıcıda hatırlanır (`localStorage`). Sekmeler arasında sağ ve sol ok tuşlarıyla geçilebilir.
  Ölçtüklerimiz: 10 bölümün 10'u da bir sekmeye düştü, konsolda hata yok. Dar ekranda ve Safari'de denemedim.
- **Tek renk dili:** Sıcak renkler (kırmızı, turuncu, altın sarısı) tehdidi ve dikkat edilecek yeri gösterir. Soğuk
  renkler (mavi, mor, yeşil, camgöbeği) bizim rotalarımızdır. Gri "sorun yok" demektir. Bu yüzden araç rotası turuncudan
  yeşile, pusudan kaçınan rota maviden camgöbeğine, "örtülü mevzi yok" da deniz yeşilinden griye geçti. Eski hâlde araç
  rotası "uzak pusu" ile, pusudan kaçınan rota da yaya rotasıyla karışıyordu.
- **Harita lejantı:** Sağ altta duran kutu yalnız o an haritada görünenleri sayar: rotalar, görüş alanı, pusu renkleri,
  darboğazlar, kol araçları.
- **Özet şeridi:** Haritanın üstündeki tek satırda rota adı, süresi ve uzunluğu yazar. Rota tarandıysa yakın pusuya açık
  yüzde, kol kurulduysa araç sayısı ve kol boyu da eklenir. Şerit önce taranan rotayı, yoksa kolun rotasını, o da yoksa
  görünen ilk rotayı gösterir. İkisini de 300 ms'de bir çalışan küçük bir fonksiyon günceller (`renderHud`). Durum
  değişmediyse sayfaya dokunmaz.

### Dürüst notlar
- **DSM:** Yükseklik modeli ağaç tepelerini ölçer; ormandaki nişancı modelde ağaçların üstünde duruyor gibi hesaplanır,
  ormandan görüş biraz fazla çıkar. Binada ise çatı gerçekten bir mevzi.
- **30 m ızgarada yakın bant kaba:** 35 m, arazi modunda yalnız yoldaki hücrenin hemen komşularını kapsıyor.
- **Henüz düzeye girmeyenler:** kaçış imkânı (yolun iki yanı kapalı mı), aracın o noktadaki hızı (gerekçede süre olarak
  yazıyor ama düzeyi değiştirmiyor), mevzinin kendisinin gizli yaklaşma yolu.
- **Pusudan kaçınan rota şehirde ayırt edici değil** (yukarıdaki tablo).
- **Örtü sınıfları kaba:** WorldCover 10 m çözünürlüklü uydu sınıflaması; yol kenarındaki tek sıra ağaç çoğu zaman yok.

## 6.14 Plan karşılaştırma: kurmayın birden çok hareket tarzı

### Neden?
Uygulama şimdiye kadar tek bir soruyu cevaplıyordu: "A'dan B'ye nasıl giderim?" Kurmayın asıl işi ise birkaç
hareket tarzı (plan) çizip bunları aynı ölçütlerle karşılaştırmak ve komutana önermek. Bu bölüm o işi yapıyor.

### Ara nokta: planın ekseni
Aynı başlangıç ve hedef için A* hep aynı rotayı bulur. Farklı bir eksen denemek için "Haritaya tıklayınca koy"
bölümüne **Ara nokta** düğmesi eklendi. Rota başlangıç → 1. ara nokta → 2. ara nokta → … → hedef sırasıyla geçer.
En çok 4 ara nokta konabilir. Aynı yere tekrar tıklanınca ara nokta kalkar.

**Nasıl çalışıyor?** Rota parça parça bulunur, sonra `engine.js → joinRoutes` bu parçaları tek bir rota gibi
birleştirir. Sonuç, A*'ın döndürdüğü alanların aynısını taşır. Bu yüzden kol, yürüyüş çizelgesi, pusu taraması
ve çizim hiç değişmeden çalışır. Darboğaz hesabı da (`cutCost`, `graphCutCost`) kesinti sonrası yeni yolu
ara noktalardan geçirerek arar. Kesinti dairesi bir ara noktayı kapsıyorsa o nokta sayılmaz, çünkü ara noktayı
kesmek planı değiştirmek demektir.

### Plan kaydetme ve tablo
"Bu planı kaydet" o anki ayarların kopyasını alır: başlangıç, hedef, ara noktalar, kesintiler, gözlemci, görev
profili ve kol ayarları. Ölçütleri aynı anda **araç rotası** üstünde hesaplar. En çok 4 plan (A–D) kaydedilir.

| Ölçüt | Nereden |
|---|---|
| Baş araç varış, kuyruk varış | kol hesabı (`convoy`), mola ve ek pay dahil |
| Yol uzunluğu | rota |
| Gözlemci kolu görür | kol hesabı, o anki gözlemciye göre |
| Yakın pusuya elverişli | rota ~50 m'de bir taranır; "yakın" çıkan noktaların yüzdesi |
| Kesilirse yolu koparan nokta | darboğaz analizi: kesilince hedefe hiç ulaşılamayan nokta sayısı |
| En kötü darboğaz | yolu koparmayan kesintilerin en pahalısı (ek süre) |

- Bütün ölçütlerde küçük değer iyidir. Her satırdaki en küçük değer yeşil yazılır ("en iyi plan" anlamına gelmez).
- **Ağırlık vermiyoruz.** Hangi ölçütün daha önemli olduğu (hız mı, gizlilik mi) komutanın kararı.
  Eskiden en alt satır her planın "kaç ölçütte en iyi" olduğunu sayıyordu; bu gizli bir toplam puandı ve 6.21'de
  kaldırıldı. Yerine kullanıcının kendi öncelik, sınır ve gerekçe alanları geldi.
- "Göster" planın bütün ayarlarını haritaya geri yükler. "×" planı siler (önce onay sorar).
- Planlar diske yazılır; sayfa yenilenince geri gelir (ayrıntı: 6.18).

### Ölçtüklerimiz (Hasanoğlan, şehir modu, 20 araç)

| | Plan A (ara noktasız) | Plan B (1 ara nokta) |
|---|---|---|
| Baş araç varış | 4 dk 19 sn | 5 dk 43 sn |
| Kuyruk varış | 10 dk | 12 dk |
| Yol uzunluğu | 1,7 km | 2,3 km |
| Gözlemci kolu görür | 9 dk 10 sn | 11 dk |
| Yakın pusuya elverişli | %62 | **%58** |
| Kesilirse yolu koparan nokta | **0** | 9 |
| En kötü darboğaz | +2 dk 45 sn | +3 dk 47 sn |

Plan B daha az pusuya açık, ama ara noktaya giden tek yol 9 yerde kesilebilir. İşte tam da kurmayın tartmak
zorunda olduğu türden bir takas. Her plan kaydı bu alanda birkaç saniye sürdü; ölçmedik.

### Henüz yok
- Planları dosyaya kaydetme ve brifing çıktısı.
- Planlar arasında farklı gözlemci ya da tehdit konumu: şimdilik her plan kaydedildiği andaki gözlemciyle
  puanlanır.
- Yaya rotaları puanlanmıyor; tablo yalnız araç rotası üstünde.

## 6.15 Kilit arazi: hâkim tepeler

### Neden?
Kurmayın arazi analizindeki ilk sorulardan biri: "Bu bölgede tutan tarafa üstünlük sağlayan yer neresi?"
Buna **kilit arazi** denir; en sık örneği çevresini gören tepedir. Bizim rotamızı gören bir tepe, karşı tarafın
gözetleyeceği yerdir: ya tutulmalı ya da kontrol altında olmalı.

### Nasıl buluyoruz? (Tehdit sekmesi → "Kilit araziyi bul")
1. **Tepe adayları** (`terrain/analysis/keyterrain.py → hill_tops`; tarayıcıda birebir aynısı `engine.js → hillTops`):
   - Bir hücre, çevresindeki 300 m'lik karenin en yüksek noktasıysa ve aynı karenin en alçak noktasından en az
     20 m yüksekse tepe adayıdır.
   - Düz bir tepe üstünde aynı yükseklikte birçok hücre olur. Daha yüksek bir tepeye 600 m'den yakın aday atılır,
     böylece her tepe bir kez sayılır.
   - 300 m ve 20 m **varsayım**. Yükseklik modeli bina ve ağaç tepelerini de ölçtüğü için eşik, tek bir binayı
     tepe saymayacak kadar büyük seçildi.
2. **Görüş:** her adaydan görüş hesaplanır (1,7 m göz, 20 km). İki şey ölçülür: kaç km² görüyor ve araç rotasının
   geçtiği hücrelerin yüzde kaçı görünüyor.
3. **Sıralama:** araç rotası varsa rotayı en çok gören tepe başa gelir, yoksa en geniş alanı gören. İlk 5 tepe
   haritada KA1, KA2… diye işaretlenir. "Gözlemciyi buraya koy" o tepeyi gözlemci yapar; görüş alanı ve rotaların
   gizlilik hesabı ona göre yenilenir.

### Ölçtüklerimiz (Hasanoğlan, 2,2 × 1,9 km)
4 tepe adayı bulundu, toplam süre 71 ms.

| | Yükseklik | Çevresinden | Görülen alan | Rotanın görünen kısmı |
|---|---|---|---|---|
| KA1 | 1.288 m | +36 m | 1,5 km² | %78 |
| KA2 | 1.338 m | +69 m | 2,0 km² | %72 |
| KA3 | 1.284 m | +87 m | 1,5 km² | %71 |
| KA4 | 1.189 m | +22 m | 1,9 km² | %23 |

En yüksek tepe (KA2) rotayı en çok gören tepe değil. Eskiden gözlemciyi varsayılan olarak "en yüksek noktaya"
koyuyorduk; bu analiz o varsayımın neden yetmediğini gösteriyor.

### Dürüst notlar
- Tepe = görüş üstünlüğü. Engel, yaklaşma yolu, örtü gibi öteki kilit arazi türleri (köprü, kavşak, geçit) henüz yok.
- Görüş 1,7 m gözle hesaplanıyor; bina ve ağaçlar yüzey modelinin içinde (docs/06 §6.5'teki DSM notu burada da geçerli).
- Python ile tarayıcının aynı sonucu verdiğini yalnız yapay bir arazide (iki tepe) karşılaştırdık; gerçek alanda
  karşılaştırmadık.

## 6.16 Brifing çıktısı

**Ne?** Plan sekmesindeki "Brifing çıktısı" düğmesi, komutana sunulacak tek sayfalık bir özet açar ve yazdırma
penceresini getirir. "PDF olarak kaydet" de bu pencereden yapılır.

**İçinde ne var?** Ekranda o an ne varsa o; sayfa yeni bir hesap yapmaz:
- Haritanın o anki görüntüsü ve lejantı.
- Seçili rotanın özeti: süre, uzunluk, kol.
- Görev profili, kol ayarları, ara nokta ve kesinti sayısı, kol notu.
- Yürüyüş çizelgesi (SP, CP'ler, RP).
- Plan karşılaştırma tablosu, kilit arazi adayları, pusu ve darboğaz özeti. Bunlar yalnız hesaplandıysa eklenir.
- Veri kaynakları.
- Üstte bir uyarı: "Eğitim ve planlama amaçlıdır; sayılar model tahminidir, arazide doğrulanmalıdır."

**Nasıl?** `viewer.html → briefing()`. Harita görüntüsü, sahne çizildikten hemen sonra tuvalden okunur
(`canvas.toDataURL`). WebGL tuvali bir sonraki kareden önce temizlendiği için okuma çizimle aynı anda yapılmalı;
yoksa görüntü siyah çıkar.

**Ölçtüklerimiz (Hasanoğlan):** Sayfanın ürettiği HTML'i yakalayarak kontrol ettik. 6 bölüm geldi, harita görüntüsü
1348 × 1536 piksel ve siyah değil (ortalama parlaklık 148/255). Yazdırma penceresinin kendisini ve PDF çıktısını
otomatik denemedik; Safari'de denemedik.

## 6.17 Yaklaşma yolları: hedefe kaç ayrı koridordan gidilir?

**Ne?** Plan sekmesindeki "Yaklaşma yollarını bul" düğmesi, başlangıçtan hedefe birbirinden olabildiğince ayrı
en çok 3 araç koridoru çizer. Kurmay "tek rota" yerine "hangi yollardan yaklaşılabilir?" sorusunu görür
(OAKOC'taki "A": avenues of approach). Her koridorun yanında "Plan olarak kullan" düğmesi var; koridorun orta
noktasını ara nokta yapar, böylece o koridor Plan karşılaştırmaya eklenebilir.

**Nasıl?** `viewer.html → findAvenues()`:
1. Önce en hızlı araç rotası bulunur (Koridor 1).
2. Bu rotanın çevresindeki 300 m'lik şerit işaretlenir. Bir sonraki aramada o şeritteki her adım 10 kat pahalı
   sayılır (ceza ×9 eklenir). A* bu yüzden mümkünse başka bir yoldan gider, ama gerekirse (tek köprü, tek geçit)
   yine de oradan geçebilir. Yasak değil, pahalı.
3. Yeni rotanın %80'inden fazlası eski şeritlerin içindeyse "ayrı bir koridor yok" deyip durur.
4. Arazi modunda her koridorun **en dar yeri** de hesaplanır: her hücrenin en yakın geçilmez hücreye uzaklığı
   (`engine.js → clearance`, iki geçişli chamfer uzaklık dönüşümü) ×2 ≈ o noktadaki geçit genişliği.
   Başlangıç ve hedefin hemen yanındaki 5 hücre sayılmaz. Şehir modunda araç zaten yalnız yolda gittiği için
   genişlik gösterilmez. Python karşılığı: `terrain/analysis/clearance.py`, `tests/test_clearance.py`.

**Varsayımlar:** 300 m şerit, ×10 maliyet ve %80 ortaklık sınırı bizim seçtiğimiz sayılar; bir doktrin
kaynağından gelmiyor.

**Ölçtüklerimiz:**
- Hasanoğlan (şehir modu, 10 m): 2 koridor, 91 ms. Koridor 1: 4 dk, 1,7 km. Koridor 2: 7 dk, 2,7 km,
  öncekiyle %50 ortak.
- Arazi alanı (9,1 × 6,5 km, 30 m): 3 koridor, 95 ms. 25 dk / 9,7 km; 29 dk / 10,3 km (%14 ortak);
  32 dk / 11,8 km (%21 ortak). Tarayıcı konsolunda hata yok.

**Dürüst not (en dar yer):** Arazi alanında üç koridorun da en dar yeri "≈ 60 m" çıktı. 30 m ızgarada
ölçülebilen en küçük değer bu (geçilmez bir hücrenin hemen yanından geçmek = 30 m × 2). Yani 60 m "gerçek genişlik
60 m" demek değil, "bir yerde engelin dibinden geçiyor" demek. Daha ince sonuç için daha sık ızgara gerekir.
Python ile tarayıcı sonucunu gerçek bir alanda karşılaştırmadık; Safari'de denemedik.

## 6.18 Planlar kalıcı: sayfayı yenileyince kaybolmuyor

### Neden?
Eskiden "Bu planı kaydet" planı yalnız sayfanın belleğine koyuyordu. Sayfa yenilenince hepsi gidiyordu; yani
"kaydet" düğmesi tutamadığı bir söz veriyordu. Kullanıcı geri bildiriminde (10 Aralık) ilk istek buydu.

### Nasıl?
- Her değişiklikte (kaydet, ×, "Planları sil") tarayıcı listenin **son halini** servise gönderir:
  `PUT /api/areas/<alan>/plans`. Servis bunu `data/plans/<alan>.json` dosyasına yazar.
  Sayfa açılınca `GET` ile okunur ve tablo geri gelir.
- Dosya **alan klasörünün dışında** durur. Neden? Alan yeniden hazırlanınca (dosya düzeni sürümü değişince)
  `data/areas/<alan>/` silinip baştan yazılıyor; planlar içinde olsaydı onlar da giderdi. Bunu bir test kontrol ediyor.
- Önce geçici dosyaya yazılıp sonra adı değiştirilir. Yazma yarıda kesilirse eski dosya sağlam kalır.
- Her plan, hangi dosya düzeni sürümüyle ve ne zaman puanlandığını taşır (`fv`, `at`). Sürüm bugünkünden farklıysa
  planın başlığında "eski sürümle puanlandı" yazar: o sayılar bugünkü modelle karşılaştırılamaz.
- Sınırlar: en çok 4 plan, dosya en çok 200 KB (bir plan ~0,3 KB).

### Durumlar ayrı ayrı gösteriliyor
| Durum | Ekranda |
|---|---|
| Hiç plan kaydedilmemiş | tablo boş, mesaj yok (bu bir hata değil) |
| Okunuyor | "Kayıtlı planlar okunuyor…" |
| Geri yüklendi | "3 kayıtlı plan geri yüklendi (son kayıt …)" |
| Okunamadı (servis kapalı, dosya bozuk) | hata + "Yeniden dene". Boş tablo "hiç plan yok" sanılmasın diye açıkça yazar |
| Kaydedildi | "Kaydedildi (saat): N plan diskte" |
| Yazılamadı | hata + "Yeniden dene"; planlar sayfada durur, sayfadan çıkarken tarayıcı uyarır |
| Puanlanıyor | "Plan puanlanıyor…" (6 km'lik rotada ~20-30 sn sürdü; önceden ekranda hiçbir şey yazmıyordu) |

Önemli bir ayrıntı: diskteki planlar **okunamadıysa** yeni plan diske **yazılmaz**. Yazılsaydı, okuyamadığımız eski
planların üstüne yazılır ve onlar sessizce kaybolurdu. "Yeniden dene" önce diskteki planları okur, bu sayfada
eklenenleri sona ekler, sonra hepsini birlikte yazar.

### Denediklerimiz (arazi alanı 42322767801b, tarayıcıda)
- Plan kaydedildi → sayfa yenilendi → plan ve 7 ölçütü aynen geri geldi; "Göster" aynı rotayı verdi (araç 17 dk).
- Servis kapalıyken kaydet → "servise ulaşılamadı" + "Yeniden dene"; servis açılıp basılınca 2 plan diske yazıldı.
- Plan dosyası bilerek bozuldu → "okunamadı" mesajı; o haldeyken yeni plan kaydı diske yazılmadı; dosya düzeltilip
  "Yeniden dene"ye basılınca 2 eski + 1 yeni = 3 plan yazıldı.
- Bir planın sürümü elle 9 yapıldı → o planın başlığında "eski sürümle puanlandı" çıktı.
- pytest: 4 yeni servis testi (kaydet/oku, alan yeniden hazırlanınca kaybolmaz, sınırlar, bozuk dosya); toplam 135 test geçiyor.

### Denemediklerimiz / dürüst notlar
- Silme onayları (× ve "Planları sil") ve sayfadan çıkış uyarısı tarayıcının kendi pencereleri; otomatik testte
  onlara tıklayamadım, elle denenmedi.
- Aynı alan iki sekmede açıksa **son yazan kazanır**; iki sekmenin planları birleşmez.
- Safari'de denenmedi.
- Planın gerekçesi, amacı ve öncelikler henüz kaydedilmiyor (geri bildirimdeki 4. adım).

## 6.19 Hata durumları: "boş" ile "okunamadı" artık ayrı

### Neden?
Bazı yükleme hataları sessizce yutuluyordu. Kullanıcı boş bir liste ya da boş bir satır görünce bunun "veri yok" mu,
yoksa "okunamadı" mı olduğunu anlayamıyordu. Kullanıcı geri bildiriminde (10 Aralık) ikinci istek buydu.

### Ne değişti?
**Harita sayfası (`index.html`)**
- Hazırlanmış alanlar listesi dört durumu ayırıyor: "Liste yükleniyor…", liste, "Henüz hazırlanmış alan yok.",
  hata. Hata olunca "Liste alınamadı: … Bu, hiç alan yok demek değil." ve **Yeniden dene** düğmesi çıkıyor.
  Eskiden servis kapalıyken de "Henüz yok." yazıyordu.
- **Hata düzeltildi:** hazırlık sürerken servis yeniden başlatılırsa, yarım iş bellekten gidiyor ve servis bu işe 404
  dönüyor. Sayfa cevapta `state` bulamadığı için **sonsuza kadar** soruyor ve hiçbir şey yazmıyordu. Şimdi
  "Servis yeniden başlatılmış ve yarım kalan hazırlık kaybolmuş" diyor ve "Analiz et" düğmesini geri açıyor.
- Servis bir an cevap vermezse hemen vazgeçmiyor: "Servisten cevap gelmiyor, bekleniyor (4/10)…" yazıyor,
  10 deneme (~10 sn) sonra hata veriyor.
- "Failed to fetch" gibi teknik mesajlar yerine "servise ulaşılamadı (servis kapalı olabilir…)" yazıyor.

**Görüntüleyici (`viewer.html`)**
- Sayfanın açılması için şart olmayan ama sonucu etkileyen dosyalar var: görev profilleri, tehdit eşikleri, yol ağı,
  yol/bina çizimleri. Bunlardan biri yüklenemezse panelin başında kırmızı bir **Eksik veri** kutusu çıkıyor.
  Kutuda her eksik için üç şey yazıyor: **ne** eksik, **neden** (servisin kendi mesajı) ve **ekrana etkisi**.
  Örnek: tehdit eşikleri yoksa "pusu taraması kapalı; plan tablosunda 'Yakın pusuya elverişli' satırı – görünür".
- Ağ hatasında 2 kez daha deniyor (0,5 sn ve 1 sn bekleyerek). "Dosya bozuk" gibi cevaplarda beklemenin faydası
  olmadığı için hemen bildiriyor.
- Şehir modunda `roadnet.json` hiç yoksa (eski alan) bu bilinen bir durum, kutuya yazılmıyor; "Veri bilgileri"nde
  zaten yazıyor. Dosya var ama okunamıyorsa kutuya yazılıyor.

### Denediklerimiz (tarayıcıda)
Gerçek ayar dosyalarına dokunmamak için 8001 portunda ayrı bir deneme servisi açtık. Bu servis tehdit
eşiklerini bozuk saydı, `roads.json`'ı gizledi ve alan hazırlığını hiç bitirmedi (betik proje dışında,
geçici klasörde).
- Arazi alanında kutu 2 eksik gösterdi: tehdit eşikleri (servisin mesajıyla) ve `roads.json sunucuda yok`.
  Pusu düğmesi kapalıydı.
- Hazırlık sürerken servisi kapattık: "bekleniyor (4/10)" yazdı. Servisi yeniden açınca "hazırlık kaybolmuş"
  mesajı çıktı ve düğme açıldı.
- Alan listesi 500 döndü: "Liste alınamadı: HTTP 500 … Yeniden dene" çıktı.
- Gerçek serviste (her şey yerindeyken) kutu çıkmadı; şehir alanında yol ağı grafı yüklendi.
- pytest: 135 test geçiyor (bu adımda yalnız tarayıcı dosyaları değişti; yeni Python testi yok).

### Denemediklerimiz / dürüst notlar
- **"Sayfayı yeniden yükle" haritaya koyduğun noktaları siler** (kayıtlı planlar kalır). Eksik bir dosyayı sayfayı
  yenilemeden yeniden yüklemek, o dosyaya bağlı her şeyi baştan kurmayı gerektiriyor; şimdilik yapmadık.
  Kutuda bu açıkça yazıyor.
- Hazırlık sırasında 10 saniyeden uzun süren kesintide sayfa vazgeçiyor. Servis arka planda hazırlığı sürdürmüş
  olabilir; "Analiz et"e yeniden basınca kaldığı yerden durumu gösterir (servis kapanmadıysa).
- Harita karolarının (OpenTopoMap) inememesi ele alınmadı; o Leaflet'in kendi davranışı.
- Safari'de denenmedi.

## 6.20 Çalışma künyesi: bu sonuç hangi koşullarda üretildi?

### Neden?
Bir alanı haftalar sonra açtığında sonuç farklı çıktıysa, farkın nereden geldiğini ayırt edebilmelisin:
senin değişikliğinden mi, kod güncellemesinden mi, model ayarlarından mı, verinin kendisinden mi?
Eskiden `meta.json` yalnız dosya düzeni sürümünü tutuyordu; bu tek başına bir şey anlatmıyordu.
Kullanıcı geri bildiriminde (10 Aralık) üçüncü istek buydu.

### Parmak izi nedir?
Bir dosyanın içeriğinden SHA-256 ile hesaplanan kısa bir kod (ilk 12 harf). İçerikte tek karakter değişse kod
tamamen değişir; içerik aynıysa aynı kalır. Bu yüzden yalnız **"değişti mi?"** sorusuna cevap verir, **neyin**
değiştiğini söylemez. Projede git olmadığı için kod sürümünü böyle takip ediyoruz.

### Neler kaydediliyor?
**Alan hazırlanırken** (`terrain/provenance.py` → `meta.json` → `provenance`):
- `created`: alanın hazırlandığı an.
- `code`: alan dosyalarını üreten Python kodunun (`terrain/`) parmak izi.
- `mobility`: `config/mobility.json`'ın parmak izi. Ayar sözlüğünden hesaplanır; dosyada yalnız boşluk ya da
  sıra değişirse iz değişmez.
- `sources`: her veri kaynağının bilgisayara indiği tarih (önbellek dosyasının tarihi). Yükseklik karoları,
  WorldCover, OSM yolları; şehir modunda binalar (Overture/Overpass ve sürümü).

**Şu anki durum** (`GET /api/version`): alan kodu, görüntüleyici kodu (`engine.js` + `viewer.html`), servisin
kullandığı `mobility.json`, dosyadaki `mobility.json`, `missions.json`, `threats.json` ve servisin açılış saati.

**Her kayıtlı planla birlikte** (`env`): alanın hazırlanma anı, hız modeli, görüntüleyici kodu, görev profilleri,
tehdit eşikleri. Plan puanlanırken hangileri geçerliyse onlar yazılır.

### İki ayrı kod parmak izi: neden?
İlk denemede tek bir iz kullandık ve `viewer.html`'e küçük bir düzeltme yapınca bütün alanlar
"eski kodla hazırlanmış" görünmeye başladı. Oysa alan dosyalarını (yükseklik, hız haritaları, yol ağı) Python
kodu üretiyor. Rota, görüş, pusu ve darboğaz ise tarayıcıda, **şimdiki** görüntüleyici koduyla hesaplanıyor. Bu
yüzden iki ayrı iz tutuyoruz. Alan künyesi Python koduyla, plan künyesi görüntüleyici koduyla karşılaştırılıyor.

### Ekranda
- **"Künye" bölümü** (panelde, "Veri bilgileri"nin altında): alanın künyesi, her satırın yanında "şimdiki
  kodla aynı" ya da kırmızıyla "şimdiki kod farklı (…)". Künyesi olmayan eski alanlarda "künye yok" yazar.
- **Dikkat kutusu** (6.19'daki kutu; başlığı artık "Dikkat"):
  - Alan farklı bir `mobility.json` ile hazırlanmışsa uyarır, çünkü hız haritaları buna bağlı.
  - `mobility.json` servis açıldıktan sonra değişmişse "servisi yeniden başlat" der.
  - Bu iki uyarıda "Sayfayı yeniden yükle" düğmesi çıkmaz; yenilemek bu sorunları çözmez.
- **Plan başlığı**: "puanlandı: tarih". Plan puanlandığından beri bir şey değiştiyse kırmızıyla
  "o günden beri değişen: tehdit eşikleri, hesap kodu…" yazar.
- **Brifing**: başlıkta alan kimliği, alanın hazırlanma anı ve kod izi yazar. Sonunda "Künye" ve varsa
  "Dikkat" bölümleri var.

### Denediklerimiz
- Yeni bir arazi alanı hazırlattık ("Künye denemesi 2", 6,0 × 5,2 km). Künye doğru çıktı: kod ve hız
  modeli "şimdiki ile aynı". Veri tarihleri: yükseklik 05.12.2026 (önbellekten), WorldCover ve OSM 10.12.2026.
- Alanın künyesinde kod ve hız modeli izlerini elle değiştirdik. Kod satırı kırmızıyla "farklı" dedi, hız
  modeli Dikkat kutusuna düştü. Dosyayı sonra yedekten geri koyduk.
- Bir plan kaydettik, plan dosyasında tehdit eşiği ve görüntüleyici izlerini değiştirdik. Başlıkta "o günden
  beri değişen: hesap kodu (görüntüleyici), tehdit eşikleri" çıktı. Sonra eski değerler geri yazıldı.
- Brifing HTML'ini pencere açmadan yakaladık: "Künye" bölümü ve başlıktaki alan kimliği / kod izi yerinde.
- Parmak izinin hesaplanması ~1 ms sürdü.
- pytest: 139 test geçiyor. Yeni testler `tests/test_provenance.py` (3 test), `test_export` ve `test_service`'te.
  Sıra değişince ayar izinin aynı kaldığı, tek karakter değişince kod izinin değiştiği, görüntüleyici değişince
  alan kodu izinin DEĞİŞMEDİĞİ kontrol ediliyor.

### Dürüst notlar
- **Dosya tarihi indirme anıdır, verinin üretim tarihi değil.** Örneğin Copernicus DEM'in kendisi 2011-2015
  uydu ölçümlerinden üretildi; biz yalnız bilgisayara iniş tarihini biliyoruz. Ekranda da bu yazıyor.
- Mevcut alanların hiçbirinde künye yok (bu özellikten önce hazırlandılar). Dosya düzenini değiştirmediği için
  `FORMAT_VERSION` artırılmadı; artırsaydık bütün alanlar baştan indirilirdi. Alan yeniden hazırlanınca künye eklenir.
- `missions.json` ve `threats.json` alanın içine işlenmiyor (her istekte okunuyor), o yüzden alan künyesinde
  değil, plan künyesinde yer alıyorlar.
- Görev profilinin ve tehdit eşiklerinin **değerleri** kaydedilmiyor, yalnız parmak izi. Değiştiğini söyler,
  eski değeri geri getiremez.
- Hangi ölçümün hangi model sürümüne ait olduğu `docs/04-dogrulama.md` §13'te tablo halinde.

## 6.21 Karar çerçevesi: önceliklerim, sınırlarım, gerekçem

### Neden?
Kullanıcı geri bildiriminde (10 Aralık) üç şikâyet vardı:
1. Uygulama neye karar verildiğini sormuyor.
2. Bir ölçütte iyi olan seçenek kullanıcı için en iyi olmayabilir; tek bir toplam puan ya da yeşil hücre onun
   önceliklerinin yerine geçmemeli.
3. "Bu sayı neden böyle çıktı?" ile "bu planı neden seçtim?" ayrı sorular; ikincisinin yeri yoktu.

Bu adımda uygulamaya **yeni bir hesap eklemedik**. Kullanıcının kendi değerlendirmesini yazabileceği ve sonra
yeniden okuyabileceği bir yer açtık.

### Ne var?
**1 · Karar çerçevesi** (Plan karşılaştırma bölümünde, katlanır kutu):
- **Amaç:** "neye karar veriyorum, başarı neye bağlı?" (serbest metin).
- **Ölçüt listesi:** her ölçütün ne ölçtüğü tek cümleyle yazıyor (ör. "gözlemcinin koldan en az bir aracı
  görebildiği toplam süre") ve hepsinde "küçük değer iyi" olduğu açıkça belirtiliyor.
- **Öncelik:** belirtilmedi / önemli / ikincil / dikkate alma. Yalnız tablodaki **sırayı** ve görünümü değiştirir:
  önemli satırlar üstte, "dikkate alma" satırları soluk ve en altta. Hesaba girmez, ağırlık değildir.
- **Sınır:** kullanıcının zorunlu koşulu (ör. baş araç en çok 15 dk). Kendi biriminde girilir (dk, km, %, adet).
  Aşan değer tabloda kırmızı ✗ olur. Plan elenmez; elemek yine kullanıcının işi.

**Tabloda değişenler:**
- "En iyi olduğu ölçüt: 3/7" satırı **kaldırıldı**. Her ölçüte eşit ağırlık veren gizli bir puandı.
- Yerine, sınır girildiyse "Sınırlarım (n)" satırı geliyor. Her plan için "hepsine uyuyor", "1 sınırı aşıyor"
  ya da "1 ölçülemedi" yazıyor (ör. pusu eşikleri yüklenemediyse o ölçüt boştur).
- Tablonun altında yeşilin anlamı yazıyor: "o satırdaki en küçük değer; en iyi plan anlamına gelmez".
- Seçilen planın başlığında "seçtiğim" etiketi.

**2 · Kararım ve gerekçem:**
- Seçtiğim plan (ya da "henüz seçmedim").
- Neden bu planı seçtim?
- Kabul ettiğim eksik bilgi ve riskler.
- Her plan için kısa bir not (neden seçtim / neden eledim).

### Nasıl saklanıyor?
Planlarla aynı dosyaya, `data/plans/<alan>.json` → `decision` alanına yazılıyor. Yazarken her tuşta değil,
son değişiklikten 0,8 sn sonra bir kez yazılıyor. Notlar planın adına değil kalıcı **kimliğine** bağlı, çünkü
plan silinince adlar (A, B, C) yeniden sıralanıyor. Plan silinince notu da siliniyor; seçilen plan silinirse
seçim boşalıyor. "Planları sil" amaç, öncelik ve sınırları bırakıyor; notları ve seçimi siliyor (onay penceresi
bunu söylüyor). Servis içeriğe karışmıyor, olduğu gibi saklıyor.

### Brifinge ne giriyor?
Üç ayrı bölüm var:
- **"Karar çerçevesi"**: amaç ile öncelik ve sınırlar.
- **"Plan karşılaştırma"**: tablo ve altında okuma notu ("yeşil = en küçük; uygulama ağırlık vermez, toplam puan
  üretmez, plan önermez").
- **"Karar ve gerekçe (kullanıcının değerlendirmesi)"**: seçilen plan, gerekçe, kabul edilen eksikler, plan notları.

Hesap ile kullanıcının cümleleri bilerek ayrı bölümlerde duruyor.

### Denediklerimiz (arazi alanı 42322767801b, 3 kayıtlı plan)
Formu şöyle doldurduk:
- Amaç yazıldı.
- Baş araç "önemli", sınırı 15 dk. Yol uzunluğu "ikincil", gözlemci "dikkate alma".
- Plan C seçildi; gerekçe, kabul edilen riskler ve Plan A için not yazıldı.

Sonuçlar:
- Tabloda Plan A ve B'nin baş araç değeri (17 dk) kırmızı ✗ oldu, Plan C (11 dk) yeşil kaldı. "Sınırlarım (1)"
  satırı A ve B için "1 sınırı aşıyor", C için "hepsine uyuyor" dedi.
- Satırlar önce önemli, sonra ikincil, sonra belirtilmedi sırasıyla dizildi; "Gözlemci kolu görür" soluk ve en altta.
- "Kaydedildi: 3 plan ve karar notların diskte" mesajı çıktı. Sayfa yenilenince her alan aynen geri geldi.
- Brifing HTML'i pencere açmadan yakalandı. Üç bölüm de yerindeydi, Plan A'nın notu dahil.
- Amaç kutusunun ortasına klavyeyle yazıldı. Yazarken tablo yeniden çiziliyor ama imleç zıplamadı.
- pytest: 140 test geçiyor (yeni: kararın planlarla birlikte saklanıp okunması).

### Denemediklerimiz / dürüst notlar
- Formun değerleri tarayıcıda olay tetiklenerek dolduruldu; klavyeyle yalnız amaç kutusu denendi. Seçim
  kutularıyla klavyeyle gezinme ve ekran okuyucu denenmedi.
- Panel dar; çok planlı tablo sığmıyordu. 6.23'te tablo kendi içinde yana kayar hale getirildi.
- Gerekçe metni serbest; uygulama gerekçe ile seçim arasındaki tutarlılığı denetlemiyor (ör. "dikkate alma"
  dediğin ölçütü gerekçede kullanman). Bunu bilerek yapmadık: değerlendirme kullanıcının.
- Kararın geçmişi tutulmuyor: değiştirince eskisinin üstüne yazılır. "Kayıtlı" tarihi son değişikliği gösterir.

## 6.22 Bilgi türü etiketleri ve "Dayanak" bölümü

### Neden?
Kullanıcı geri bildiriminde (10 Aralık) dördüncü madde: varsayımlar ve sınırlar belgede yazıyor, ama kesin
görünümlü sayılar, dayandıkları bilginin izin verdiğinden fazla güven uyandırabiliyor. İstenen üç şey:
- Bilinen, varsayılan ve bilinmeyen bilgi sonuçlara bakarken ayırt edilebilsin.
- Dayanağı olmayan yüzdeler üretilmesin.
- Hangi bilgi eksikliğinin değerlendirmeyi sınırladığı anlaşılır dille yazsın.

### Beş etiket
| Etiket | Anlamı | Örnek |
|---|---|---|
| **veri** | açık veriden doğrudan okunan; kaynağın kendi hatası olabilir | yükseklik, arazi örtüsü, yolun varlığı |
| **model** | veriyi bir formülle işleyip çıkan tahmin; arazide doğrulanmadı | süreler, görüş, pusu elverişliliği |
| **varsayım** | bizim seçtiğimiz sabit; bir kaynağa dayanır ama yere göre değişir | 35 / 300 m pusu bantları, 300 m tepe yarıçapı |
| **senin seçimin** | kullanıcının girdiği ya da değiştirdiği değer | elle değiştirilen tempo |
| **bilinmiyor** | modelde hiç olmayan ama sonucu etkileyebilecek şey | trafik, köprü kapasitesi, düşmanın yeri |

Üzerine gelince (title) etiketin tek cümlelik açıklaması çıkıyor.

### Nerede görünüyor?
- **Her analiz bölümünün başında** bir "dayanak" satırı var: Rotalar, Görev ve kol, Yaklaşma yolları, Darboğazlar,
  Pusu, Kilit arazi. Örnek: Darboğazlar → model: "her kesintiden sonra en hızlı yol yeniden aranır";
  bilinmiyor: "yol genişliği ve köprü kapasitesi".
- **Plan karşılaştırma:** karar çerçevesindeki her ölçütün yanında "model" etiketi ve "Dayanak: …" cümlesi
  (ör. görüş ölçütünde "30 m ızgara; küçük engeller görünmez").
- **İstatistik kartı:** "Gözlemciden görünen alan" model etiketli.
- **Yeni "Dayanak" bölümü** (panelin başında, Künye'nin altında). Dört liste var:
  - **Doğrudan açık veriden:** yükseklik (yüzey modeli, ağaç tepesi), WorldCover 2021, OSM. Şehir modunda
    binaların kaçının yüksekliğinin ölçülmüş olduğu.
  - **Tahminler ve bilinen sapmaları:** araç süreleri için bugünkü 7 sınıflı tabloyla ölçülmüş GPS oranları,
    Uludağ 1,27 ve Ankara doğusu 1,01 (04 §12). "Yalnız bu iki bölge ölçüldü; bu alandaki sapma bilinmiyor"
    diye yazıyor. Yayada "bugünkü sürümle yeniden ölçüldüğü kayıtlı değil" diyor. Görüş için "arazide doğrulanmadı".
  - **Varsayımlar ve seçimler:** göz yüksekliği, pusu bantları, tepe ve koridor sabitleri, görev profili.
    Kullanıcının elle değiştirdiği kutular "senin seçimin" etiketiyle ayrı satırda.
  - **Bilinmeyenler:** trafik, hava / zemin / mevsim / gece, yol genişliği ve köprü kapasitesi, düşman. Arazi
    modunda binalar, şehir modunda binaların görüşe etkisi. Varsa sayfada yüklenemeyen veriler.
  - Alt satır: "Belirsizliği yüzde olarak vermiyoruz: dayanağı olan bir hata payımız yok."
- **Brifing:** Dayanak bölümü ve etiketler basılıyor (bölüm başlarındaki dayanak satırları basılmıyor; brifingde
  tek bir Dayanak bölümü var).

### Neden belirsizlik yüzdesi yok?
Bir "±%20" yazabilmek için bu alanda, bu modelle ölçülmüş bir hata dağılımı gerekir. Elimizde yalnız iki bölgede
GPS ile ölçülmüş oranlar var. Bunları başka bir alana yüzde olarak taşımak, geri bildirimin istemediği "dayanağı
olmayan yüzde" olurdu. Bu yüzden ölçülmüş sayıları, nerede ve hangi sürümle ölçüldükleriyle birlikte yazıyoruz;
bu alan için tahmin yapmıyoruz.

### Denediklerimiz (arazi alanı 42322767801b, tarayıcıda)
- Sayfada 30 etiket ve 6 bölüm dayanak satırı çıktı; doldurulmamış yer tutucu kalmadı. Yeni konsol hatası yok.
- Dayanak bölümü açıldı. Dört liste doğru doldu; arazi modunda "Binalar … hesaba girmez" satırı çıktı.
- Tempo kutusu 30 yapılınca Dayanak'ta "senin seçimin · Elle değiştirdiğin: tempo" satırı çıktı.
- Brifing pencere açılmadan yakalandı: Dayanak bölümü ve 5 etiket yerinde.
- Erişilebilirlik ağacında etiket ile başlık bitişik okunuyordu ("veriDoğrudan"); etiketten sonra boşluk eklendi,
  artık "veri Doğrudan açık veriden".
- pytest: 140 test geçiyor (bu adımda yalnız `viewer.html` değişti).

### Denemediklerimiz / dürüst notlar
- Şehir modunda (binalı alanda) Dayanak bölümü denenmedi.
- Etiketlerin anlamı `title` ile veriliyor; dokunmatik ekranda üzerine gelme olmadığı için o açıklama görünmez.
  Açıklamaların hepsi Dayanak bölümünde de yazıyor.
- Etiketler elle yazıldı. Yeni bir analiz eklenince etiketini de elle eklemek gerekir; bunu bir test denetlemiyor.
- Rota kartlarındaki, kol çizelgesindeki ve pusu listesindeki tek tek sayılara etiket koymadık; bölümün başındaki
  dayanak satırı o bölümün bütün sayıları için geçerli.

## 6.23 Dar pencere, %200 büyütme ve klavye

### Neden?
Kullanıcı geri bildiriminin 9. maddesi: arayüz dar pencerede, %200 büyütmede ve klavyeyle de kullanılabilmeli.
%200 büyütme, tarayıcıda sayfanın yarı genişlikte açılmasıyla aynı şeydir: 1280 × 800 ekran 640 × 400 olur.
Bu yüzden sayfayı 640 × 400, 800 × 600 ve 375 × 812 (telefon) boyutlarında açıp ölçtük.

### Ne bulduk, ne yaptık?
| Sorun (ölçülen) | Düzeltme |
|---|---|
| Plan tablosu 3 planla bile panelden taşıyor (356 px tablo, 305 px yer) | Tablo kendi içinde yana kayar. Ölçüt adı sütunu sabit kalır, altta "← tablo yana kayar →" yazar. Taşıyorsa kutu Tab ile odaklanır, ← → ile kaydırılır |
| "Dayanak" başlığı tek satırda kalıp panelden taşıyor | Başlık alt satıra geçebiliyor |
| 800 px'te harita açıklaması haritanın sağ yarısını kaplıyor | Açıklama katlanır oldu ("Harita açıklaması ▸"). Dar (≤ 1100 px) ya da kısa (≤ 600 px) pencerede kapalı başlar |
| Alt köşede kullanım ipucu ile uydu kaynak yazısı üst üste | Dar haritada ipucu gizlenir. Kaynak yazısı lisans gereği zorunlu, o kalır. İpucunun bilgisi tuvalin erişilebilir adında var |
| Durum satırı ile üstteki özet çubuğu çakışıyor | Dar haritada özet çubuğu tam genişlik ve 1–2 satır. Katmanlar ile açıklama onun altına, durum satırı alta iner |
| 640 × 400'de harita 240 px yükseklikte ve kaplamalarla dolu | Tek sütun düzende harita en az 340 px |
| Bazı başlıklar ve düğmeler 19 px yükseklikte | 24 px'e çıkarıldı (WCAG 2.5.8 alt sınırı) |
| Bilgi etiketleri 10 px | 11 px |

### Klavye
Yer koymak sadece fareyle yapılabiliyordu. Klavyeyle kullanmanın asıl açığı buydu.
- **3B görünüm (viewer.html):** Tuvale Tab ile gelinir; kırmızı bir çerçeve odağı gösterir.
  - Ok tuşları haritada mavi bir halka (imleç) gezdirir. Bir basış haritanın ~1/40'ı kadar gider, Shift + ok tek
    hücre. Yukarı ok kuzeye gider.
  - Enter ya da Boşluk, o an seçili modun noktasını koyar (başlangıç, hedef, gözlemci, kesinti ya da ara nokta).
    Fare tıklaması da aynı fonksiyondan geçer (`placeAt`); iki yolun sonucu aynı.
  - Durum satırı (ekran okuyucunun okuduğu `role="status"`) şunları söyler:
    - imlecin yeri: "kuzey kenardan 3,5 km, batı kenardan 5,3 km, 1.965 m";
    - ne konduğu ve sıradaki Enter'ın ne yapacağı, ör. "Başlangıç kondu. Sıradaki Enter: hedef."
- **Giriş sayfası (index.html):** Alan sürükleyerek çiziliyordu. Yeni "Ortadaki kareyi seç" düğmesi, haritanın o
  anki ortasına seçilen boyda (3 / 4,9 / 10 / 20 km) bir kare koyar. Harita ok tuşlarıyla kaydırılır.
  Km'den dereceye çevirme `sideKm`'in tersi: 1° enlem ≈ 110,57 km, 1° boylam ≈ 111,32 km × cos(enlem).
  Şehir modu seçeneği bilerek 4,9 km: tam 5 km, ondalık yuvarlamayla 5,0000001 çıkıp arazi moduna düşebilirdi.

### Denediklerimiz
- 640 × 400, 800 × 600 ve 375 × 812'de bütün katlanır bölümler açıkken panelden taşan öğe sayısı: 0
  (plan tablosu kendi içinde kayıyor).
- 81 odaklanabilir öğenin hepsinin erişilebilir adı var.
- 3B görünümde gerçek tuş basışlarıyla, fare kullanmadan:
  - Tuvale odaklanıldı. ← ← ← ↑ ↑ Enter ile başlangıç kondu.
  - Sonra → ×9, ↓ ×3, Enter ile hedef kondu. Rota çizildi (araç: 6 dk, 2,5 km). Durum satırı her adımı yazdı.
- Giriş sayfasında harita ok tuşlarıyla kaydırıldı. "Ortadaki kareyi seç"e Enter basılınca 10,0 × 10,0 km kare
  seçildi; 4,9 km seçeneği şehir modunu verdi. "Analiz et"e basmadık, yeni iş başlatılmadı.
- pytest: 140 test geçiyor.

### Denemediklerimiz / dürüst notlar
- Gerçek tarayıcı büyütmesini (Cmd +) değil, aynı genişlikte pencereyi denedik. Pratikte eşdeğer ama birebir aynı değil.
- Safari'yi ve gerçek bir ekran okuyucuyu (VoiceOver) denemedik. Ekran okuyucu davranışı yalnız erişilebilirlik
  ağacından okundu.
- Giriş sayfasında + / − ile yakınlaşmayı otomasyon tuş basışıyla tetikleyemedik. Leaflet'in kendi özelliği, bizim
  kodumuz değil; kare seçimi zaten yakınlaşmadan bağımsız.
- Klavyeyle **kamera döndürme ve yakınlaşma** yok. Haritayı farklı açıdan görmek hâlâ fare ister. Görünümü sıfırla
  düğmesi klavyeyle çalışıyor.
- Dokunmatik ekranda alan çizimi denenmedi.
- Renk karşıtlığı ölçülmedi.

## 6.24 Logo

Ergunekon'un logosu **dağdan çıkan bozkurt**: yandan çizilmiş bir kurt başı; boynu bir sıradağa
dönüşür, gözü kırmızıdır. Ergenekon destanındaki "dağların arasından yolu gösteren kurt" fikrine dayanır.

- Dosyalar `service/static/logo/` klasöründe, hepsi elle yazılmış vektör (SVG, ~1 KB, dış kaynak yok):
  - `logo-acik.svg`: krem kurt, koyu fonlar için (açılış ekranı).
  - `logo-koyu.svg`: koyu kurt, açık fonlar için (harita ve 3D sayfasının sol paneli).
  - `logo-tek-renk.svg`: tek renk, göz oyuk; baskı ve kabartma için.
  - `favicon.svg`: tarayıcı sekmesindeki simge.
- Harita (`index.html`) ve 3D (`viewer.html`) sayfalarında sol panelin en üstünde logo + "ERGUNEKON"
  satırı var; iki sayfanın sekme simgesi de bu logo.
- Taslaklar `service/static/ornek-logo.html` dosyasında duruyor (karşılaştırma için).
- Açılış sahnesi artık uygulamanın girişi: `service/static/acilis.html` (bkz. aşağıda "Uygulamanın girişi").

### Açılıştaki başlık ekranı: kitabe arka planı

Hedef vurulduktan sonra gelen ERGUNEKON ekranının arkası düz siyah değil, **koyu bazalt taş üstüne oyulmuş Göktürk yazısı**:

- **Metin gerçek:** Bilge Kağan yazıtının 36–38. satırları; içinde "Türk" (𐱅𐰇𐰼𐰰) kelimesi de geçiyor. Unicode
  Göktürk harfleriyle bitig.kz okumasından alındı. Aynı metin Wikipedia'da da var; ikisini bir betikle harf harf
  karşılaştırdık. Rastgele harf dizmedik, ezbere de çevirmedik. Taşın kırık, okunamayan yerleri atıldı.
- **Diziliş yazıttaki gibi:** Satırlar dikey; yukarıdan aşağı okunur, sağdan sola dizilir.
- **Yazı tipi:** Noto Sans Old Turkic, OFL lisanslı. Projede `lib/fonts/` içinde duruyor; yalnız Göktürk harfleri
  olduğu için 3,8 KB. Kaynak ve lisans notu `lib/fonts/KAYNAK.txt` dosyasında.
- **Okunurluk için:** Yazıt %10 görünürlükte. Başlığın ve logonun arkasında daha da soluk; kenarlara doğru belirginleşiyor.
- **Taş dokusu bir fotoğraf değil:** Tarayıcının ürettiği rastgele leke deseni (SVG "feTurbulence" gürültüsü).
  Yani dosya yok, lisans derdi yok.
- **Sırayla beliriyor:** Önce taş geliyor, sonra yazıt yavaşça çıkıyor, en son ERGUNEKON harfleri.

### Açılış sahnesindeki tabanca: hazır açık model

Kodla çizdiğimiz tabanca fazla basit duruyordu. Onun yerine **hazır, açık lisanslı bir 3B model** kullanıyoruz:

- **Model:** "High Poly Glock-18", yazarı locarem, OpenGameArt'tan. Lisansı **CC0**, yani kamu malı. Polimer gövdeli,
  yaklaşık 15 bin köşeli bir model; marka yazısı ya da logosu yok. Dosyası `lib/models/glock.obj`, kaynak notu
  `lib/models/KAYNAK.txt` içinde.
- **Dokusuz geliyor; malzemeyi biz veriyoruz:**
  - Sürgü: koyu, yarı mat kaplamalı çelik.
  - Gövde, tetik ve şarjör tabanı: mat siyah polimer.
  - Namlu: daha açık renkli çelik.
  - Model sürgüyle gövdeyi tek parça vermişti; ikisini yükseklik sınırına göre ayırdık.
- **OBJ okuyucusunu kendimiz yazdık (~25 satır).** OBJ düz metin bir dosya:
  - `v` satırları köşe noktalarıdır.
  - `vn` satırları yüzey yönleridir; ışığın nasıl yansıyacağını bunlar belirler.
  - `f` satırları yüzlerdir.
  - Bu kadar basit olduğu için ek bir kütüphane indirmedik.
- **Eksen ve ölçek:** Modelin ekseni bizimkinden farklıydı; onu çevirdik. Namlu ağzındaki halkanın merkezini ölçüp
  namlu eksenini kurşunun yoluna oturttuk. Ölçeği de namlu deliği 9 mm kurşuna tam otursun diye seçtik
  (1 birim ≈ 2,7 cm). Bu ölçekte sürgü gerçeğe yakın, yaklaşık 2,5 cm geniş; silah ise gerçeğinden biraz uzun,
  yaklaşık 24 cm.
- **Yivler aynı kaldı:** Namlu içindeki yivleri hâlâ kendimiz çiziyoruz.
- **Yedek çizim:** Model dosyası yüklenemezse eski, kodla çizilmiş tabanca görünür.

### Atış mekaniği: sürgü geri kayar, kovan fırlar

Gerçek bir tabancada atış yalnızca kurşunun çıkması değildir. Barut gazı kurşunu ileri iterken, aynı kuvvet silahı geri
iter (Newton'un 3. yasası). Bu enerjiyi sürgü alır. Sahnede bu döngüyü sırasıyla gösteriyoruz:

1. **Kilitli geri gidiş:** Sürgü ve namlu birlikte yaklaşık 3 mm geri gider. Kurşun bu sırada namludan çıkmış olur.
2. **Namlu eğilir:** Namlunun arkası aşağı düşer ve namlu sürgüden ayrılır. Buna Browning'in eğik namlu kilidi denir;
   Glock da bu sistemi kullanır.
3. **Sürgü geri kayar:** Sürgü tek başına yaklaşık 4 cm geri gider. Sürgü önden çekildiği için namlu açıkta görünür.
   Boş kovan sağ üstteki fişek atma penceresinden takla atarak fırlar ve yerçekimiyle düşer.
4. **Sürgü yerine döner:** Yay sürgüyü ileri iter, sürgü yerine oturur.

Bunun yanında silah, kabzası etrafında hafifçe yukarı kalkıp geri iner (namlu kalkışı).

**Nasıl yaptık?**
- Model sürgüyü, namluyu ve gövdeyi ayrı kapalı parçalar olarak çizmiş. Ortak köşesi olan üçgenleri tek parça sayan
  bir yöntemle (birleşim-bulma, "union-find") bu parçaları birbirinden ayırdık. Sonra her takımı ayrı hareket ettirdik.
- **Fişek atma penceresi** modelde yoktu, biz ekledik. Önce sürgünün üstüne koyu bir yüzey çizmiştik; yakından
  sahte duruyordu. Şimdi gerçek bir delik gibi görünüyor:
  - Yöntem "şablon tamponu" (stencil buffer). Ekrandaki her nokta için ayrıca bir sayı tutulur; çizim "bu sayı
    şuysa çiz/çizme" kuralına uyar.
  - Pencerenin ağzını görünmez çizip o bölgeye "1" yazıyoruz. Sürgü "1 olan yere çizme" kuralıyla çiziliyor; yani
    orada sürgünün yüzeyi hiç yok.
  - Deliğin içinden sürgünün koyu iç duvarlarını ve modelin kendi namlusunu görüyoruz.
  - Modeli kesmek (CSG) için ek bir kütüphane gerekirdi; bu yolla gerekmedi. Composer'ın ara görüntüsüne şablon
    tamponunu biz açtık, çünkü varsayılan olarak kapalı.
- **Pencere dumanı:** Sürgü açılınca pencereden kısa, ince bir duman yükselip dağılıyor.
- **Kovan pencereden çıkar:**
  - İlk sürümde kovanın çıkış noktası sabitti; sürgü geri kayınca kovan pencerenin önündeki düz yüzeyden çıkıyordu.
  - Gerçekte kovan sürgünün yüzüne takılı olarak onunla geri gelir.
  - Şimdi çıkış noktası, atış anında pencerenin bulunduğu yerden hesaplanıyor.
  - Kovan hiçbir an yoktan var olmuyor. Yolu kopmadan birbirine bağlanan üç parçadan oluşuyor:
    1. Ateşten önce fişek yatağında, namlunun içinde duruyor.
    2. Ateşten sonra çıkarıcı tırnak onu sürgünün yüzünde tutuyor; kovan sürgüyle birlikte geri çekiliyor. Bu
       sırada pencereden pirinç görünüyor.
    3. Atıcıya çarptığı anda, tam bulunduğu yerden dönerek dışarı fırlıyor.
- **Odak silahta:** Atış döngüsü sırasında kameranın odağı fişek atma penceresinde; sürgü, namlu ve kovan net. Önceden
  odak uzaktaki kurşunda kaldığı için silah bulanık çıkıyordu.
- **Daha mat sürgü:** Sürgüyü biraz daha mat yaptık; tepedeki ışık artık sert patlamıyor.
- Boş kovanı da biz çizdik: 9×19 mm pirinç kovan, gerçek ölçüleriyle. Tabanında tırnak oluğu ve kapsül var.

**Kamera:**
- Atış anında kamera geri ve yukarı çekilir; silahı sağ ön üstten gösterir. Böylece sürgü, açıktaki namlu ve
  fırlayan kovan aynı karede görünür.
- Döngü bitince kamera kurşuna döner ve ona yaklaşır.

**Dürüst not:** Gerçekte bütün döngü yaklaşık 0,1 saniye sürer. Kurşun da sürgünün tam geri gidişinden çok önce
kadrajdan çıkar. Burada döngüyü, kurşunun ağır çekimine uysun diye uzatıp sırayla gösteriyoruz; yani gerçek zaman
oranları korunmuyor.

### Açılıştaki Atatürk fotoğrafı

Açılışta bayrak açılınca Atatürk'ün üniformalı bir fotoğrafı görünecek. Seçim şöyle yapıldı:
- Wikimedia Commons'taki yıllara ayrılmış Atatürk arşivi (1912–1937) tarandı: 616 fotoğraf, bunların 260'ı hem
  en az 900 piksel genişlikte hem kamu malı.
- İstenen: Cumhuriyet dönemi, bıyıklı, üniformalı. Bu üçünü birden taşıyan tek iyi kare Ağustos 1925 portresi
  (siperlikli şapka, ay-yıldızlı arma). Kaynağı Genelkurmay Başkanlığı yayını, lisansı PD-Turkey.
- Dosya: `service/static/lib/ataturk/ataturk-1925.jpg` (1280×1360 piksel), künyesi yanındaki `KAYNAK.txt`.

**Dürüst not:** Commons'taki kopya yapay zekâyla netleştirilmiş; dosya açıklaması bunu söylüyor. Poz gerçek, ama
ince ayrıntıların bir kısmı yazılımın tamamlaması. İşlenmemiş aslını bulamadık. Bu not ekranda gösterilmiyor (sahne sade
kalsın diye); `KAYNAK.txt`'de ve burada yazılı. İnternette dolaşan renkli hâli ise ayrıca
renklendirilmiş; onu kullanmadık.

### Açılıştaki bayrak: ters ay-yıldız ve kararma

Kodu `service/static/acilis.html`'in başında. Sıra şöyle (saniye):
- **0–1,2:** Bayrak olduğu gibi durur. Dalgalanmaz.
- **1,2–3,6:** Ay-yıldız soldan sağa geçer ve aynalanır, yani ters ay-yıldız olur. Ters ay-yıldız zulme karşı
  direniş (mukavemet) anlamı taşır.
- **3,6–4,4:** Ters hâliyle bir an durur.
- **4,4–6,0:** Ekran kararır.
- **6,0–8,0:** Atatürk fotoğrafı karanlıktan belirir. Ekranda açıklama yazısı yok; künye `lib/ataturk/KAYNAK.txt`'de.

**Bayrağın çizimi:** Ölçüler Türk Bayrağı Kanunu'ndan alındı. G bayrağın eni olmak üzere:
- boy 1,5 G;
- dış ay dairesinin çapı 0,5 G, iç ay dairesinin çapı 0,4 G;
- iki dairenin merkezleri arası 1/16 G;
- yıldızın çevrel dairesinin çapı 0,25 G.

Kırmızı `#E30A17`. Bayrak SVG ile, yani resim dosyası olmadan çizilir; her ekranda keskin kalır.

**Tam ekran:** Bayrak ekranı tamamen doldurur. SVG'de `preserveAspectRatio="xMidYMid slice"` kullanılıyor: en-boy
oranı (1,5) korunur, ekrana sığmayan kısım kırpılır. Yatay ekranda üstten ve alttan biraz kırpılır. Dikey ekranda
(telefon) sağdan ve soldan çok kırpılır; ay ekranın kenarına taşabilir. (Önceden altın saçak vardı, kaldırıldı.)

**Geçişin matematiği:** Amblem (ay + yıldız) tek bir grup. Her karede üç dönüşüm uygulanır:
1. Amblemin ortası başlangıç noktasına (sıfıra) kaydırılır.
2. Yatayda cos(π·g) ile ölçeklenir. g, geçişin ilerlemesi (0→1); ölçek 1'den −1'e iner.
3. Amblem, bayrağın ortasına göre simetrik yerine taşınır.

Ölçek −1, ayna görüntüsü demek. Yarı yolda ölçek 0 olur ve amblem bir an incecik görünür; dönen bir madalyon
gibi.

**Silah sahnesine bağlanması:** Bu açılış `acilis.html`'in en önünde, sayfa açılınca kendiliğinden oynar.
- 8–10,5 sn: Atatürk fotoğrafı ekranda kalır. 10,5–12 sn: bütün açılış katmanı silinir, altındaki silah sahnesi
  görünür. Fotoğraf silaha çözülerek geçer.
- Sağ alttaki **Geç** düğmesi doğrudan bu son silinmeye atlar.
- **Kaydırma yok.** Silah sahnesi önceden kaydırmaya bağlıydı. Artık açılış bitince kendiliğinden oynar: q, 8
  saniyede 0'dan 1'e çıkar. Ağır çekim yerlerini (ateş, vuruş) ve hızlı uçuşu ayarlayan q → p eşlemesi (WARP) aynı.
- Altındaki açıklama yazıları, "AŞAĞI KAYDIR" ipucu ve "Oynat" düğmesi kaldırıldı.
- Silahın 3B modeli (2 MB) açılış oynarken arkada yüklenir. Açılış bittiğinde 3B kod henüz yüklenmediyse, yüklendiği
  an kendisi başlar (`window.__acilisBitti` işareti).
- Açılışın kodu ayrı bir fonksiyonun içinde. Böylece adları (seg, ease…) 3B kodun adlarıyla karışmaz.

**Dürüst not:** Bayrak ölçülerini yaygın kullanılan resmî çizimin koordinatlarıyla kurduk. Kanun metnini satır satır
bununla karşılaştırmadık.

### Uygulamanın girişi

Ana adres (`http://127.0.0.1:8000/`) artık açılış sahnesini veriyor. Akış:
1. Bayrak.
2. Ters ay-yıldız.
3. Atatürk.
4. Atış.
5. ERGUNEKON başlık ekranı.
6. "Uygulamaya gir" düğmesi.
7. Harita (`index.html`).

- **Dosya:** Örnek sayfa `ornek-kursun.html`'in adı `acilis.html` oldu. Taslak izleri temizlendi: başlık "Ergunekon"
  oldu, baştaki açıklama yorumu yeniden yazıldı. Eski yorum "dışarıdan model ve fotoğraf yok" diyordu; artık
  tabanca modeli, stüdyo ışığı ve fotoğraf dışarıdan geldiği için bu yanlıştı.
- **Servis:** `service/app.py` içinde `acilis()` fonksiyonu `/` adresine `acilis.html`'i verir.
  - Bu yol, statik dosya bağlamasından (`app.mount("/", …)`) önce tanımlanmak zorunda. FastAPI yolları sırayla dener;
    bağlama önce gelseydi `/` için `index.html` (harita) verilirdi.
- **Harita yerinde:** Harita `/index.html` adresinde kaldı. 3D sayfadaki "geri" bağlantısı da yine haritaya gider.
- **Test:** `test_ana_adres_acilisi_verir_harita_yerinde_kalir` iki şeyi denetler:
  - `/` açılışı veriyor ve içinde haritaya giden bağlantı var;
  - `/index.html` haritayı veriyor.
- **Not:** Açılış her ana adres ziyaretinde baştan oynar (≈20 sn). "Geç" düğmesi yalnız bayrak kısmını atlar.
  Doğrudan haritaya gitmek isteyen `/index.html` adresini açabilir.

## 6.25 Binalar görüş hesabında

Şehir modunda binalar artık görüşü kesiyor. Gözlemci bir apartmanın arkasını göremez.

**Nasıl?**
- Bina, arazinin üstüne konmuş bir kutu sayılır: görüş yüzeyi = arazi yüksekliği + o hücredeki binanın boyu.
- Aynı R2 görüş algoritması bu yüzeyde çalışır. Binanın arkası saklanır, çatısı görünebilir.
- Bina boyları hücrelere şu kuralla yazılır: hücrenin **merkezi** bina tabanının içindeyse o hücre binadır.
  Üst üste binen binalarda yüksek olan kazanır.
- "Merkez içeride mi?" sorusunun cevabı çift-tek kuralıyla bulunur. Merkezden sağa bir ışın çekilir; ışın tabanın
  kenarlarını tek sayıda kesiyorsa merkez içeridedir.
- Gözlemci bir binanın üstüne konursa gözü çatının 1,7 m üstündedir (çatıdaki gözcü).

**İki kere saymıyor muyuz?** Copernicus bir yüzey modeli (DSM), yani binaları zaten ölçüyor olabilir. Dört Ankara
alanında (10 m ızgara) ölçtük:
- Bina hücresinin yüksekliği, 70 m çevresindeki bina olmayan en alçak hücreden medyan 3,0–3,5 m fazla.
- Bina **olmayan** hücrelerde de bu fark zaten 3,3–5,1 m.
- Boyu yazılı, medyan 22–24 m'lik apartmanlarda bile fark yalnız 2,9–3,3 m.

Yani 30 m çözünürlüklü Copernicus binaları neredeyse hiç görmüyor: bir hücrede bina ile bahçe ortalanıp siliniyor.
Bina boyunu eklemek çift sayım sayılmaz.

**Dürüst olmak: üç sınıf.** Boyların çoğu tahmin. Ankara alanlarında boyların yalnız %0–4'ü yazılı; kalanı 6 m
varsayım. Bu yüzden iki ayrı görüş hesaplanır, biri yalnız arazi, biri arazi + binalar. Binalar yalnız
saklayabilir: yerdeki bir hedef binalar yüzünden görünür hâle gelemez. Bu yüzden ikinci görüş birincinin
içindedir. Hücreler üç sınıfa ayrılır:
- **Altın, görünür:** Binalarla da görünüyor.
- **Mor, bina arkasında:** Araziye göre görünür ama binalar saklıyor. Bu sınıfın sınırı bina boylarına bağlı.
- **Renksiz, görünmez:** Arazi saklıyor. Bina boyundan bağımsız; en güvenilir sınıf.

Gerçek apartmanlar 6 m'den yüksek olduğu için gerçekte binalar daha çok yer saklar. Altın alan büyük ihtimalle
biraz fazladır. Bu not sayfanın "Dayanak" kutusunda da yazıyor.

**Neyi etkiliyor?**
- Görüş alanı ve "görünen alan" sayısı (mor alan ayrıca yazılır).
- Gizli yaya rotası (binalı görüşe göre kaçınır).
- Hakim nokta önerisi ve kilit arazi karşılaştırması.

Arazi modunda da aynı hesap çalışır (6.31'den beri), ama 30 m hücrede binaların çoğu atlanır.

**Kod:**
- Python (referans): `terrain/analysis/viewshed.py` içinde `building_heights` ve `visibility_classes`.
- Tarayıcı: `engine.js` içinde `buildingHeights` ve `visibilityClasses`. İkisi de aynı `buildings.json`'ı okur.

**Ölçtüklerimiz:**
- **Python ile tarayıcı aynı mı?** Bağlıca ve Konutkent'te 12 gözlemcide (ikisi çatıda) karşılaştırdık:
  - bina boyu farklı çıkan hücre: 0;
  - görüş sınıfı farklı çıkan hücre: 0 (62.622 ve 74.836 hücrede).
- **Süre (tarayıcı, Node 22):** bir gözlemci için iki görüş 7–8 ms; bina boylarının ızgaraya yazılması 3–18 ms.
- **Bağlıca'da açılıştaki gözlemci:** 0,7 km² görünür, 0,63 km² bina arkasında.
- **Testler:** `tests/test_viewshed.py`'ye 6 yeni test eklendi:
  - dikdörtgen ve L biçimli taban;
  - üst üste binen binalar;
  - üç sınıf;
  - "binalar yalnız saklar" kuralı;
  - çatıdaki gözcü.

**Denemediklerimiz:** Sonucu sahada ya da gerçek bir fotoğrafla doğrulamadık. Ağaçlar, duvarlar, pencereler hesapta yok.

## 6.27 Rota süresinin aralığı: "4 dk" değil "3–7 dk"

**Ne değişti?** Rota kartında süre artık tek bir sayı değil. Büyük sayının altında küçük bir aralık var, örneğin
**4 dk / 3–7 dk**. Fare ile üstüne gelince aralığın nereden geldiği yazıyor. "Dayanak" bölümünde de ayrı bir satırı
var.

**Aralık nereden geliyor?** Tahmin değil, ölçüm. 05 §5.5'te anlatıldı:
- GPS izlerinde modelin şaşma payı ölçüldü. İzlerin ~10'da 8'inde gerçek süre modelin şu katı oldu:
  - araç: **0,61–1,65** kat (Uludağ + Ankara, 26 iz, hareket süresi);
  - yaya: **0,79–1,17** kat (yalnız Uludağ, 13 iz).
- Kart, modelin süresini bu iki katla çarpıyor.

**Tempo sınırı:** Görev profili tempo koyduysa (ör. ≤ 24 km/sa), aralığın alt ucu bu tempodan hızlı olamaz. Birlik o
hızı aşmamayı seçmiş. Hasanoğlan denemesinde (39.980, 33.178) araç rotası 1,4 km, 3 dk 39 sn sürüyordu. Alt uç 0,61 × 3,65 ≈ 2,2 dk
olurdu, ama 24 km/sa tempoyla 1,4 km en az 3,5 dk sürer; alt uç orada kaldı.

**Yuvarlama dışa doğru:** Alt uç aşağı, üst uç yukarı yuvarlanır (`bandText`). İlk denemede yakın yuvarlama
kullanmıştık ve kol notu "3 dk 39 sn'de varır (muhtemelen 4–6 dk)" dedi. Modelin kendi sayısı aralığın dışında
görünüyordu. Şimdi "3–7 dk" yazıyor; aralık modelin sayısını hep içine alıyor.

**Kol, çizelge, özet ve brifing:**
- **Kol notu:** Baş ve kuyruk varışının yanında "(muhtemelen …)" yazıyor. Kol baştan hesaplanıyor (`kolCalc` →
  `band`), varış süresi düz bir oranla çarpılmıyor. Neden? Hız değişince iki aracın aynı noktadan geçme arası (τ) ve
  mola sayısı da değişir.
- **Yürüyüş çizelgesi:** Altında RP'ye varışın saat aralığı var.
- **Harita üstündeki özet çubuğu:** Aralığı gösteriyor.
- **Brifing:** Bu üçünü ekrandan olduğu gibi kopyaladığı için aralık brifinge de giriyor.

**Kod:**
- Hesap `terrain/analysis/uncertainty.py` içinde; sonuç `config/belirsizlik.json` dosyasına yazılır.
- Servis bunu `GET /api/uncertainty` ile veriyor. Dosyanın parmak izi `/api/version`'a (künyeye) eklendi.
- `viewer.html` içinde `timeBand` aralığı hesaplıyor, `bandText` kısa yazıya çeviriyor.
- Dosya yüklenemezse "Dikkat" kutusu bunu söylüyor ve kartta yalnız tek sayı kalıyor.

**Tarayıcıda denendi (Hasanoğlan, 10 Aralık, 20 araçlık kol, SP 08:00):**
- yaya en hızlı: 13 dk → 10–16 dk;
- yaya saklı: 17 dk → 13–20 dk;
- araç: 4 dk → 3–7 dk;
- kol: baş 3 dk 39 sn (3–7 dk), kuyruk 9 dk 50 sn (9–16 dk);
- RP: baş 08:03–08:07, kuyruk 08:09–08:16.

Konsolda hata çıkmadı. Brifing düğmesini tarayıcıda açıp denemedim: yeni pencere ve yazdırma penceresi açıyor.
Brifing, aralık yazan alanları kodda doğrudan kopyalıyor.

**Henüz yok:** Plan karşılaştırma tablosundaki "Baş araç varış" ve "Kuyruk varış" sütunları hâlâ tek sayı.
Kaydedilmiş planlar aralık bilgisini saklamıyor.

## 6.28 Yakınlaşınca işaretler küçülür

**Sorun (10 Aralık, kullanıcı ekran görüntüsü):** 6,1 × 4,1 km'lik bir alanda sokak ölçeğine yaklaşınca başlangıç
küresi, hedef işareti ve rota tüpleri bütün mahalleyi kaplıyordu.
- Sebep: bunların boyu **metre** cinsinden ve alanın büyüklüğüne bağlı (`SC = alan / 31 km`). Bu alanda başlangıç
  küresinin çapı ~60 m, rota tüpünün kalınlığı ~20 m çıkıyordu.
- Alanın tamamına bakarken bu boylar uygun. Ama 10 m'lik sokakların yanında devasa kalıyorlar.

**Çözüm:** Yakınlaştırma çarpanı `MK` (`viewer.html`):
- `MK` = kameranın hedefe uzaklığı / açılış görünümündeki uzaklık. 0,1 ile 1 arasına sıkıştırılır.
- Uzaklaşınca işaretler büyümez; açılıştaki boy en büyüğü.
- Şunlar `MK` ile küçülür: başlangıç, hedef ve gözlemci işaretleri, gözlemci direği, darboğaz küreleri ve rota
  tüplerinin kalınlığı.
- İşaretin yerden yüksekliği de `MK` ile küçülür. Yoksa küçülen küre havada asılı kalırdı.
- `frame()` her karede `MK`'yi hesaplıyor. %15'ten çok değişirse tüpleri ve işaretleri yeniden çiziyor. Bunu her
  karede değil, tekerlek durduktan 120 ms sonra bir kez yapıyor: tüp geometrisini her karede kurmaya değmez.
- SP, CP ve RP gibi yazılı etiketler zaten ekranda sabit boyda. Onları da %25 küçülttük.

**Henüz küçülmeyenler:** pusu tüpü ve yaklaşma koridoru tüpleri. Bunlar hâlâ açılış boyunda.

**Denendi:** Aynı alanda (36.297, 41.832) yakınlaşınca tüpler ince kaldı, işaretler küçüldü. Konsolda hata çıkmadı.

**Bu alanda binaların 3B görünmemesi ayrı bir konu.** Alan 5 km'den büyük olduğu için "arazi" modunda (30 m)
hazırlandı. Bu modda binalar hiç indirilmiyor (6.25, `terrain/area.py` → `mode_for`).

## 6.29 Bina indirmesinde süre sınırı

**Sorun:** Overture aynı alanı (Hasanoğlan) bir gün 25 sn'de, bir gün 6 dk 28 sn'de verdi. Kullanıcı o sırada
"Binalar" adımında ne olduğunu bilmeden bekledi. Bir de daha kötüsü vardı: Overture düşer ve yedek yol Overpass da
düşerse **bütün alan hazırlığı başarısız oluyordu**.

**Önce ölçtük (14 Aralık, önbelleksiz):**

| Alan | Overture | Overpass (yedek yol) |
|---|---|---|
| Kızılay, 4,95 × 5 km (şehir modunun en büyüğü) | 18.080 bina, **7,3 sn** | 149 sn uğraştı, **başarısız** (3 sunucu, 3 tur) |
| Hasanoğlan, 2,1 × 1,9 km | 1.228 bina, **6,6 sn** | 73 bina, 47 sn |

Daha önceki ölçümler: Hasanoğlan 25 sn ve 6 dk 28 sn, Bağlıca 85 sn (6.7).

**Okuma:**
- Overture normal günde saniyeler, yavaş günde 1–1,5 dk sürüyor. 5 km'lik alan için 1 dk sınır, yavaş ama
  çalışan bir günü keserdi.
- Yedek yol (Overpass) zayıf. Hasanoğlan'da Overture'daki binaların yalnız ~%6'sını verdi, Kızılay'da hiç cevap
  veremedi. Overpass, Overture'un yerini tutmuyor.

**Karar: 3 dakika** (`buildings.py` → `OVERTURE_LIMIT_S = 180`). Normal en yavaş ölçümün (85 sn) iki katından fazla.
Yavaş ama çalışan bir günü kesmez, 6,5 dakikalık takılmayı keser. Harita sayfasındaki adım yazısı da "en çok 3 dk
beklenir" diyor.

**Nasıl çalışıyor?** Kod: `terrain/sources/buildings.py` → `fetch_buildings`, `_with_limit`.
1. Önbellekte dosya varsa süre sınırı yok: diskten okunur.
2. Yoksa Overture ayrı bir iş parçacığında indirilir, en çok 3 dk beklenir.
   - Python'da çalışan bir iş parçacığını dışarıdan güvenle durdurmanın yolu yok. Süre dolunca onu **bırakıyoruz**.
   - Arka planda inmeyi bitirir ve önbelleğe yazar. Alan sonra yeniden hazırlanırsa binalar diskten gelir.
3. Overture olmazsa (süre doldu ya da hata) Overpass denenir. Gelirse `meta.json → buildings.warning` dolar:
   "binalar yalnız OSM'den geldi, çoğu eksik olabilir".
4. Overpass da olmazsa alan **binasız** hazırlanır (`provider: "yok"`). Eskiden burada bütün iş başarısız oluyordu.
   Binasız bir alan, hiç alan olmamasından iyidir: yollar, arazi ve görüş yine çalışır.
5. 3B sayfa `buildings.warning` doluysa bunu "Dikkat" kutusuna yazıyor, etkisiyle birlikte. Etkisi: rotalar bina
   içinden geçebilir, görüş alanı gerçekte daha dar. Bina bilgi paragrafında da "Eksik:" satırı çıkıyor.

**Denendi:**
- **Testler** (`tests/test_buildings.py`):
  - Overture 5 sn takılınca 0,2 sn'lik sınırla Overpass'a dönülüyor (2 sn içinde).
  - İki kaynak da düşünce alan binasız hazırlanıyor.
  - Önbellek varsa sınır uygulanmıyor.
- **Uçtan uca:** Hasanoğlan iki kaynağı da bozuk gibi davranan sahte fonksiyonlarla hazırlandı. Gerçek yükseklik,
  arazi örtüsü ve yol verisi kullanıldı, sonuç geçici klasöre yazıldı. Alan hatasız hazırlandı. 3B sayfada
  "Dikkat (1) · Binalar (eksik)" çıktı, konsolda hata olmadı.
- **Denenmedi:** Gerçek bir 3 dakikalık Overture takılması. Bugün Overture hızlıydı, takılmayı sahte bir yavaş
  fonksiyonla taklit ettik.

**Eksik:**
- Overpass'ın kendi bekleme süresi uzun: sunucu başına 240 sn, üç tur. Overture takılır ve Overpass da yavaşsa
  toplam bekleme 3 dk'yı aşabilir. Kızılay'daki başarısız deneme 149 sn sürdü.
- ~~Alanı "yeniden hazırla" düğmesi yok.~~ Eklendi, aşağıdaki 6.30.

## 6.30 "Yeni veriler hazır. Harita yeniden oluşturulsun mu?"

**Neden?** 6.29'da Overture süre sınırını aşınca alan eksik binalarla hazırlanıyor, Overture ise arka planda inmeye
devam ediyor. İndirme bitince eksik binalar diskte hazır olur, ama alan onlarsız kalırdı. Şimdi kullanıcıya soruluyor.
Sorunun metni kullanıcının kendi isteği: **"Yeni veriler hazır. Harita yeniden oluşturulsun mu?"**

**Nasıl çalışıyor?**
1. **Servis yeni veriyi fark ediyor.** `service/app.py` → `update_ready` şuna bakıyor: alanın binaları Overture'dan
   gelmemiş mi (`meta.json → buildings.provider`) ve Overture dosyası önbellekte var mı? İkisi de doğruysa alanın
   durumunda (`GET /api/areas/{id}`) `"update": {"buildings": true}` döner.
2. **3B sayfa soruyor.** Binaları eksik bir alanda sayfa açıkken servise 20 sn'de bir soruluyor. Yeni veri gelince
   kutu çıkıyor: **Evet / Hayır**. Altında küçük yazı var: "Kayıtlı planlar korunur; haritaya koyduğun noktalar
   gider." Sayfa sonradan açılırsa soru hemen çıkar.
3. **"Evet":**
   - `POST /api/areas/{id}/rebuild` alanı baştan hazırlar. Kutu ve başlık alanın kendi `meta.json`'ından okunur.
   - Her şey önbellekte olduğu için kısa sürer. Hasanoğlan denemesinde birkaç saniye sürdü.
   - Kutu adımları gösterir ("Adım 9/10: Uydu görüntüsü…"). Bitince sayfa kendini yeniler.
4. **"Hayır":** Kutu kapanır, o sayfada bir daha sorulmaz.

**Güvenlik önlemleri:**
- **Eski harita yerinde kalır.** Yeni dosyalar önce geçici klasöre yazılır; bitince eskisinin yerine geçer. Hazırlık
  başarısız olursa eski harita yerinde kalır ve kutu bunu söyler.
- **Yarım dosya hazır sayılmaz.** Overture dosyası önbelleğe **atomik** yazılıyor: önce geçici dosyaya, sonra tek
  hamlede yeni adına (`os.replace`). Servis dosyanın varlığına baktığı için yarım yazılmış dosyayı hazır sanmaz.
- **Hazırlık sırasında durum doğru görünür.** Yeniden hazırlanan alan bu sırada eski dosyalarıyla "hazır"
  görünüyordu. Alanın durumu artık önce çalışan işe bakıyor; tarayıcı ilerlemeyi görüyor.
- **Tek iş.** Aynı alan için ikinci bir "Evet" ikinci bir iş başlatmaz.
- **Planlar korunur.** Kayıtlı planlar ayrı klasörde (`data/plans`), etkilenmez.

**Denendi:**
- **Testler** (`tests/test_service.py`, 4 yeni test):
  - Overture inmeden soru gelmiyor, inince geliyor.
  - Binaları zaten Overture'dan gelen alanda sorulmuyor.
  - Yeniden hazırlık kutuyu `meta.json`'dan alıyor ve planlar korunuyor.
  - Olmayan alan yeniden hazırlanamıyor.
- **Uçtan uca (14 Aralık):** 6.29'daki binasız Hasanoğlan alanı geçici klasörde, ayrı bir servisle (8001 portu)
  açıldı. Hasanoğlan'ın Overture dosyası önbellekteydi. Sayfada soru çıktı; "Evet"e basıldı. Kutu adımları gösterdi,
  sayfa yenilendi. Alan **1.207 Overture binasıyla** geldi, "+0,28 km² bina arkasında" göründü. "Dikkat" kutusu ve
  soru kayboldu, konsolda hata çıkmadı. Asıl `data/areas` klasörüne dokunulmadı.

**Sınır:** Arka plandaki Overture indirmesi servisin belleğinde yaşıyor. Servis indirme bitmeden yeniden başlatılırsa
indirme kaybolur ve soru hiç gelmez. Bu durumda alan, binaları eksik hâliyle kalır.

## 6.31 Arazi modunda da binalar

**Sonuç:** 5 km'den büyük alanlarda da binalar artık iniyor. 3B sayfada çiziliyor, görüşü kesiyor ve bina hücresinden
kimse geçemiyor. Ama 30 m hücre kaba: binaların ancak bir kısmı hesaba giriyor (aşağıdaki tablo).

**Ne değişti?**
- `terrain/area.py → build_area`: bina adımı (adım 5) artık iki modda da çalışıyor. Aynı 3 dk süre sınırı, aynı
  Overpass yedeği ve aynı "yeniden oluşturulsun mu?" sorusu geçerli (6.29–6.30).
- Yeni fonksiyon `apply_building_rules`: bina hücresi, üstünden yol geçmiyorsa yaya ve araca kapalı. Arazi modunda
  araç yine yol dışına çıkabiliyor (arazi aracı); yalnız binanın içinden geçemiyor.
- Pusu örtüsü (`ambush.cover_raster`, tarayıcıda `coverGrid`): bina katmanı varsa yapı = bina hücresi. Hiç bina
  gelmediyse WorldCover'ın "yapılaşmış alan" sınıfına geri dönülüyor.
- `FORMAT_VERSION` 10 → 11. Eski sürümle hazırlanmış alanlar listeden kalkıyor; kendiliğinden yenilenmiyor.
  Aynı kutu haritada yeniden seçilince baştan hazırlanıyor ve binaları da geliyor. Kayıtlı planlar silinmiyor.
- 3B sayfa: bina çiziminde tür başına 30.000 sınırı vardı ve fazlası **sessizce** atlanıyordu. Şimdi toplam
  80.000 sınır var; aşılırsa "Dikkat" kutusu söylüyor. Hesaplar her durumda bütün binaları kullanıyor.

**Bina nasıl hücreye düşüyor?** Bir hücrenin **ortası** bir binanın içindeyse o hücre bina sayılıyor. Hem
geçilebilirlik hem görüş bu kuralı kullanıyor. 10 × 10 m'lik bir ev, 30 m'lik hücrelerin hiçbirinin ortasına denk
gelmeyebilir; o zaman hesapta yok, yalnız 3B çizimde var.

**Ölçtük (14 Aralık, Overture 2026-11-18):** en az bir hücreye giren binaların oranı

| Alan | Bina | 30 m (arazi modu) | 10 m (şehir modu olsaydı) |
|---|---|---|---|
| Kuzeydoğu köyleri (41,20 K, 42,70 D), 9,1 × 6,5 km | 1.293 | %10 | %58 |
| 5f87bcf3e5d4 (36,30 K, 41,83 D), 6,1 × 4,1 km | 6.659 | %17 | %76 |
| Ankara, Mamak–Dikimevi parçası, 10,3 × 8,9 km | 52.156 | %32 | %89 |

Yani seyrek köyde binaların 10'da 9'u hesaba girmiyor. Sık şehirde bloklar giriyor. Bu, "hücrenin yarısından çoğu
bina mı?" sorusuna kaba bir cevap: 30 m'lik hücrede tek bir ev hücrenin %11'i, araç çoğu zaman yanından geçer.
Görüşte ise küçük evlerin saklama etkisi eksik kalıyor. "Dayanak" kutusu bunu söylüyor.

**Büyük alanın maliyeti (Ankara parçası, 52.156 bina):**
- Hazırlık 55 sn. Bunun 12,5 sn'si Overture indirmesi; kalan çoğu uydu görüntüsü.
- `buildings.json` 5,3 MB (uydu.jpg 5,4 MB ile aynı boyda).
- Tarayıcı belleği 146 MB'tan (30.000 sınırıyla) 174 MB'a çıktı (hepsi çizilince). Sayfa hatasız açıldı.
- Üç rota 9 ms'de hesaplandı; araç rotası 4,3 km, 11 dk (muhtemelen 10–18 dk).
- Kare hızını güvenilir ölçemedim: bu tarayıcı panelinde binasız alan bile saniyede 12 kare çiziyor. Normal bir
  tarayıcıda dönüp yakınlaşırken akıcılık denenmedi.

**Denenmeyenler:** Overpass o sırada yol verisi vermiyordu (502 hatası). Bu yüzden Ankara parçası, Ankara doğusunun
önbellekteki OSM dosyasıyla hazırlandı. Gerçek servis akışıyla (harita sayfasından kutu çizip) büyük bir şehir
alanı hazırlanmadı.

## 6.26 Henüz olmayanlar

- **Dönüşte yavaşlama (şimdilik gerekmiyor, 10 Aralık).** Araç keskin dönüşte yavaşlar, sonra yeniden hızlanır.
  - Dönüşteki hız sınırı v = √(a·r) formülünden gelir: a yanal ivme sınırı, r dönüş yarıçapı.
  - Kaba fizik hesabı (ölçüm değil) şu varsayımlarla yapıldı: yanal ivme 2,5 m/sn², fren 2 m/sn², hızlanma
    1 m/sn², kavşak yarıçapı 10–25 m. Bu varsayımlarla dönüş başına kayıp:
    - 30 km/sa yolda 0–1 sn;
    - 50 km/sa'te 2–4 sn;
    - 70 km/sa'te 5–8 sn.
  - Şehir rotalarında (6.9) medyan 3–4, en çok 10–12 keskin dönüş var. Medyan rota (2,7–3,3 dk) için bu kabaca
    4–17 sn eder, yani sürenin **%2–9**'u. En kötü rotada ~50 sn, ~%13.
  - Karşılaştırma: aracın bilinen hatası daha büyük. En iyi ayarla bile görülmemiş izlerde %14–20, ayarsız
    %24–53 (05 §5.4).
  - Hareket süresi hakemi kavşaktaki yavaşlamayı zaten "hareket" sayıyor. Yani gerçek dönüş kaybı, ölçülen sürelerin
    içinde var.
  - **Karar:** Araç hatası %10'un altına inmeden bu terimi eklemek ölçülebilir bir fark yaratmaz.
- **Darboğaz analizinde yol genişliği ve köprü kapasitesi yok.** OSM'de bu bilgiler neredeyse hiç yok
  (Hasanoğlan'da 194 yol parçasının hiçbirinde, Bağlıca'da 920 parçanın 1'inde genişlik var; ağırlık sınırı
  ikisinde de yok). Kesintiyi şimdilik kullanıcı koyuyor.
- **Kolun bölünmesi** yok; akordeon etkisi IDM ile var (bkz. 6.10). Araç hızları da henüz zırhlı araca göre değil.
- **Bina boyları çoğunlukla tahmin.** Binalar görüşe giriyor (6.25), ama Ankara alanlarında boyların yalnız %0–4'ü
  ölçülmüş. Gerçek boylar için açık bir kaynak bulunursa (ör. kat sayısı) "bina arkasında" sınıfı daralır.
- **Overture geç kalınca binalar bir süre eksik.** 3 dk süre sınırı var (6.29). Aşılırsa binalar önce yalnız OSM'den
  gelir. Overture arka planda inince sayfa "Yeni veriler hazır. Harita yeniden oluşturulsun mu?" diye sorar (6.30).
  Servis bu arada yeniden başlatılırsa indirme kaybolur.
- **Doğrulama servis içinde yok.** GPS izleriyle karşılaştırma (bölüm 4) uzun sürüyor ve her
  alanda yeterli iz yok. Şimdilik `run_pipeline.py` ile ayrıca yapılıyor.
- **Kalibrasyon uygulanmadı.** Ayar iki bölge arasında taşınmıyor (05 §5.3–5.4). Servis `config/mobility.json`'daki
  mevcut katsayıları kullanıyor; bunun yerine ölçülmüş süre aralığını gösteriyor (6.27).
- **Doğrulama iki bölgede.** GPS ile doğrulama ve kalibrasyon hattı Uludağ ve Ankara doğusunda çalıştırıldı. Servis
  her yerde alan hazırlıyor, ama başka bir bölgenin sapması ölçülmedi.
