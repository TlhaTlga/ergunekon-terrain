# Ergunekon: projenin bütünü tek dosyada

Bu dosya projeyi baştan sona tek yerde anlatır: ne olduğunu, kullanıcının ne yaptığını, içerideki her parçayı,
hangi veriye dayandığını, neyi ölçtüğümüzü ve neyin eksik olduğunu.

Ayrıntılar bölüm bölüm 01–06 dosyalarında. Burada her konunun kısa özeti ve ayrıntısının nerede olduğu var.

Son güncelleme: 22 Aralık 2026.

---

## İçindekiler

1. [Tek paragrafta Ergunekon](#1-tek-paragrafta-ergunekon)
2. [Kullanıcı ne yapar? Baştan sona bir oturum](#2-kullanıcı-ne-yapar-baştan-sona-bir-oturum)
3. [Özellikler](#3-özellikler)
4. [Veri: hepsi açık, hepsi kaynaklı](#4-veri-hepsi-açık-hepsi-kaynaklı)
5. [Mimari: üç katman](#5-mimari-üç-katman)
6. [Modüller tek tek](#6-modüller-tek-tek)
7. [Algoritmalar: neyi nasıl hesaplıyoruz?](#7-algoritmalar-neyi-nasıl-hesaplıyoruz)
8. [Doğrulama ve kalibrasyon: model gerçeğe ne kadar uyuyor?](#8-doğrulama-ve-kalibrasyon-model-gerçeğe-ne-kadar-uyuyor)
9. [Açıklanabilirlik: projenin omurgası](#9-açıklanabilirlik-projenin-omurgası)
10. [Kalite: testler ve iki dil arasındaki eşlik](#10-kalite-testler-ve-iki-dil-arasındaki-eşlik)
11. [Kurulum ve çalıştırma](#11-kurulum-ve-çalıştırma)
12. [Klasör yapısı](#12-klasör-yapısı)
13. [Bilinen sınırlar ve henüz olmayanlar](#13-bilinen-sınırlar-ve-henüz-olmayanlar)
14. [Yol haritası](#14-yol-haritası)
15. [Proje kuralları](#15-proje-kuralları)
16. [Nereden okumaya başlamalı?](#16-nereden-okumaya-başlamalı)

---

## 1. Tek paragrafta Ergunekon

Ergunekon **açıklanabilir bir arazi karar destek sistemi**dir. Bir **eğitim ve planlama simülatörü** olarak
konumlanır. Kullanıcı dünya haritasında bir alan seçer. Sistem o alanın açık verisini (yükseklik, arazi örtüsü,
yollar, binalar, uydu görüntüsü) indirir ve 3B bir arazi modeli kurar. Sonra şu sorulara cevap verir:
- Buradan hedefe yaya ya da araçla ne kadar sürede gidilir?
- Gözlemci neresini görür, hangi rota ondan saklı kalır?
- 20 araçlık bir kolun kuyruğu ne zaman varır?
- Hangi yol kesilirse ne kadar geç kalınır?
- Pusuya elverişli yerler, hâkim tepeler nerede?

Her sayının yanında **neye dayandığı** yazar: açık veri mi, model tahmini mi, varsayım mı, bilinmiyor mu?
Proje savunma sanayiine yönelik bir portföy projesi. Yalnız **açık ve kamuya açık veri** kullanır.

---

## 2. Kullanıcı ne yapar? Baştan sona bir oturum

```
Açılış sahnesi ──► Dünya haritası ──► Kutu çiz, "Analiz et" ──► Alan hazırlanır ──► 3B sayfa
 (bayrak, Ata,      (index.html)                                (9 adım, ilerleme     (viewer.html)
  atış, logo)                                                     çubuğu)
```

1. **Açılış** (`acilis.html`, adres `/`)
   - Ekranı dolduran Türk bayrağı. Ay-yıldız sol köşeden sağa geçer; ters ay-yıldız zulme karşı mukavemeti anlatır.
   - Ekran kararır, Atatürk'ün 1925 portresi gelir.
   - Sonra 3B bir tabanca atış sahnesi ve ERGUNEKON logosu.
   - "Geç" düğmesiyle atlanabilir.
2. **Harita** (`index.html`)
   - Dünya haritasında bir dikdörtgen çizilir. Kenarı 1–40 km olabilir.
   - Daha önce hazırlanan alanlar listede durur; ikinci açılış anında olur.
3. **Hazırlık.** Servis arka planda 9 adımı çalıştırır:
   1. Yükseklik verisi
   2. Izgara
   3. Eğim ve gölgelendirme
   4. Arazi örtüsü
   5. Yollar ve akarsular
   6. Binalar
   7. Yol eğimi
   8. Geçilebilirlik
   9. Uydu görüntüsü

   Tarayıcı saniyede bir hangi adımda olunduğunu sorar ve ✓ / → işaretleriyle gösterir.
4. **İki mod.** Alanın boyu modu belirler (`terrain/area.py` → `mode_for`):
   - **Şehir modu** (uzun kenar ≤ 5 km):
     - 10 m ızgara.
     - Binalar iner ve 3B çizilir; bina hücresi geçilmez.
     - Araç yalnız yol ağı grafında gider.
   - **Arazi modu** (> 5 km):
     - 30 m ızgara. Binalar iner ve 3B çizilir; ortası bina içine düşen hücre geçilmez. Kaba: seyrek köyde
       binaların ancak %10'u, sık şehirde %32'si hesaba giriyor (06 §6.31).
     - Araç arazide de gidebilir (arazi aracı).
5. **3B sayfa** (`viewer.html`)
   - Haritaya tıklayarak **başlangıç**, **hedef** ve **gözlemci** konur. Görüş ve rotalar **tarayıcıda** hesaplanır.
   - Sol panelde üç sekme var:
     - **Plan:** nokta koyma, rotalar, yaklaşma yolları, plan karşılaştırma, gizlilik cezası.
     - **Kol:** görev ve kol, yürüyüş çizelgesi, kol animasyonu, darboğazlar.
     - **Tehdit:** pusuya elverişlilik, kilit arazi, gözlemci yüksekliği.
   - Harita üstündeki menüden katman (uydu, gölge, kabartma, eğim, arazi örtüsü, yaya / araç hızı), üstüne çizilenler
     ve dikey abartma seçilir.
6. **Plan, karar, brifing**
   - Kullanıcı birden çok hareket tarzını plan olarak kaydeder ve yan yana karşılaştırır.
   - Önceliklerini, sınırlarını ve gerekçesini yazar.
   - "Brifing çıktısı" ile tek sayfalık bir rapor alır; yazdırılabilir, PDF olarak kaydedilebilir.

---

## 3. Özellikler

Her satırın ayrıntısı yanındaki bölümde.

| Özellik | Ne yapar? | Ayrıntı |
|---|---|---|
| **Görüş analizi (viewshed)** | Gözlemcinin gördüğü hücreler. Dünya eğriliği ve ışık kırılması dahil, 20 km'ye kadar | 01 §5 |
| **Binalar görüşte** | Şehir modunda görüş üç sınıf: görünür (altın), bina arkasında (mor), arazi arkasında | 06 §6.25 |
| **Geçilebilirlik** | Her hücre için yaya ve araç hızı; 5 sınıf (Kolay … Geçilmez) | 02 |
| **En hızlı rota (A\*)** | Yaya ve araç için en kısa süreli yol | 03 |
| **Gözlemciden saklı rota** | Görünen hücreye ceza koyar; biraz daha uzun ama daha az görünen yol | 03 §6 |
| **Ara noktalar** | Rotayı en çok 4 noktadan geçmeye zorlar | 06 |
| **Yol ağı grafı** | Şehirde araç refüjden atlamaz, ters şeride girmez, köprüden inmez | 06 §6.12 |
| **Kol** | n araçlık kolun uzunluğu, baş ve kuyruk varışı, bir noktayı işgal süresi, gözlemcinin kolu gördüğü süre | 06 §6.10 |
| **Akordeon etkisi (IDM)** | Kolda araçların sıkışıp açılmasını araç-takip modeliyle simüle eder | 06 §6.10 |
| **Yürüyüş çizelgesi** | SP → CP'ler → RP: her noktada baş ve kuyruğun saati | 06 §6.10 |
| **Kol animasyonu** | Kol rotada oynatılır; gözlemcinin gördüğü araç kırmızıya döner | 06 §6.10 |
| **Görev profilleri** | Aynı araç, farklı görev: tempo, aralık, araç sayısı, mola, ek pay, tek yön kuralı. Her değerin kaynağıyla | 06 §6.11 |
| **Darboğaz analizi** | "Bu yol parçası kesilirse ne kadar geç kalırız?" Rotanın her parçası için yeniden A* | 06 §6.9 |
| **Kesinti koyma** | Kullanıcı yolu tıklayarak keser, rota yeniden hesaplanır | 06 §6.9 |
| **Pusuya elverişlilik** | Araç rotasının her ~50 m'sinde, aracı gören örtülü mevziler 35 m ve 300 m bantlarında sayılır | 06 §6.13 |
| **Kaçınan rota** | Pusuya elverişli yollardan kaçınan araç rotası | 06 §6.13 |
| **Kilit arazi** | 300 m çevresinden en az 20 m yüksek hâkim tepeler; neyi gördükleri | 06 §6.15 |
| **Yaklaşma yolları** | Hedefe birbirinden ayrı en çok 3 koridor | 06 §6.17 |
| **Hâkim nokta önerisi** | Gözlemci konunca yakında daha çok gören bir yer varsa sorar; taşıma kararı kullanıcının | 06 |
| **Plan karşılaştırma** | Kaydedilen planlar ölçüt ölçüt yan yana. Ağırlık vermez, puan üretmez, plan önermez | 06 §6.14 |
| **Karar çerçevesi** | Kullanıcının amacı, öncelikleri, sınırları ve gerekçesi | 06 §6.21 |
| **Kalıcı planlar** | Sayfa yenilenince planlar kaybolmaz (sunucuda saklanır) | 06 §6.18 |
| **Brifing çıktısı** | Harita görüntüsü, rota, kol, çizelge, planlar, karar, kaynaklar, dayanak, künye: tek sayfa | 06 §6.16 |
| **Süre aralığı** | "4 dk" yerine "4 dk, muhtemelen 3–7 dk". Aralık GPS izlerinde ölçülen hatadan gelir | 06 §6.27, 05 §5.5 |
| **Dayanak bölümü** | Her sonucun neye dayandığı: veri / model / varsayım / bilinmiyor | 06 §6.22 |
| **Künye** | Bu alan hangi kodla, hangi ayarla, ne zaman hazırlandı? Şimdikiyle aynı mı? | 06 §6.20 |
| **Uydu katmanı** | Esri World Imagery, yedek olarak Sentinel-2. Yalnız görüntü için | 06 §6.8 |
| **Askerî simgeler** | MIL-STD-2525C simgeleri (milsymbol kütüphanesi) | 06 |
| **Erişilebilirlik** | Dar pencere, %200 büyütme, klavyeyle kullanım | 06 §6.23 |
| **Yakınlaşınca küçülen işaretler** | Sokak ölçeğinde işaretler ve rota tüpleri mahalleyi kaplamaz | 06 §6.28 |

---

## 4. Veri: hepsi açık, hepsi kaynaklı

| Veri | Kaynak | Çözünürlük | Ne için? | Lisans |
|---|---|---|---|---|
| Yükseklik | Copernicus DEM GLO-30 (AWS Açık Veri) | 30 m | Eğim, görüş, hız, 3B yüzey | Copernicus |
| Arazi örtüsü | ESA WorldCover 2021 v200 | 10 m | Zemin çarpanı, pusu için örtü | CC BY 4.0 |
| Yollar, akarsular | OpenStreetMap (Overpass API) | çizgi | Araç hızı, yol ağı grafı | ODbL |
| Binalar | Overture Maps; ulaşılamazsa OSM (Overpass) | çokgen | Şehir modunda engel, görüşte bina | ODbL |
| GPS izleri | OpenStreetMap açık izleri (OSM API) | nokta | Doğrulama ve kalibrasyon | ODbL |
| Araç süresi karşılaştırması | OSRM demo sunucusu | — | Doğrulama | ODbL (OSM) |
| Uydu görüntüsü | Esri World Imagery; yedek Sentinel-2 cloudless 2024 (EOX) | ~0,5–1,5 m | **Yalnız görüntü** | Kaynak gösterimi zorunlu, ticari kullanım yok |

**Dikkat edilmesi gerekenler:**
- **Copernicus DEM bir yüzey modelidir (DSM).** Ağaç ve bina tepelerini de ölçer; ormanda "zemin" çoğu yerde
  ağaç tepesidir. Ama binaları neredeyse görmez. Bağlıca'da ölçtük: binalar ortalama 22–24 m, DEM'de yalnız
  2,9–3,3 m görünüyorlar. Bu yüzden binalar görüş hesabına ayrıca ekleniyor.
- **Bina boyları çoğunlukla bilinmiyor.** Ankara alanlarında binaların yalnız %0–4'ünün boyu ölçülmüş, kalanı
  6 m varsayım. Overture'daki binaların bir kısmı yapay zekâyla çıkarılmış (Microsoft); 3B sayfada ayrı renkte.
- **Önbellek.** Her kaynak bir kez indirilir: bölge hattı için `data/raw/`, servis alanları için `data/areas/`.

Lisans metinleri: [README.tr.md](../README.tr.md), "Veri kaynağı ve lisans".

---

## 5. Mimari: üç katman

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ TARAYICI (service/static/)                                                    │
│  acilis.html  →  index.html (harita, kutu çiz)  →  viewer.html (3B, three.js) │
│                                                   engine.js: görüş, A*, kol,  │
│                                                   pusu… (Python'un birebir    │
│                                                   JavaScript karşılığı)       │
└───────────────▲──────────────────────────────────────────────────────────────┘
                │ HTTP (JSON, PNG, JPG)
┌───────────────┴──────────────────────────────────────────────────────────────┐
│ SERVİS (service/app.py, FastAPI)                                              │
│  POST /api/areas → iş arka planda (tek iş parçacığı), durum sorgulanır        │
│  GET  /api/areas/{id}/files/{ad}, /plans, /api/missions, /api/threats,        │
│       /api/uncertainty, /api/version                                          │
└───────────────▲──────────────────────────────────────────────────────────────┘
                │ Python çağrısı
┌───────────────┴──────────────────────────────────────────────────────────────┐
│ ARAZİ MOTORU (terrain/, Python + numpy + rasterio)                            │
│  area.build_area: kutu → bütün katmanlar  ·  export: katmanlar → tarayıcı     │
│  analysis/: eğim, görüş, hız, A*, yol ağı, kol, darboğaz, pusu, kilit arazi,  │
│             doğrulama, kalibrasyon, belirsizlik                               │
│  sources/: Copernicus, WorldCover, OSM, Overture, GPS izleri, OSRM, uydu      │
└──────────────────────────────────────────────────────────────────────────────┘
        ▲
        │  ayrıca: run_pipeline.py: tek bölge için uçtan uca hat
        │  (analiz + rota + GPS/OSRM doğrulama + kalibrasyon raporu)
```

**Neden hesap tarayıcıda?** Kullanıcı her tıkladığında sunucuya gidip gelmek yavaş olurdu. Alan bir kez hazırlanır
ve tarayıcıya dosya olarak gider. Görüş, rota ve kol hesabı sonra milisaniyeler içinde tarayıcıda yapılır. Bunun
bedeli, her algoritmanın iki kez yazılması: Python'da ve JavaScript'te. İkisinin aynı sonucu verdiğini ayrıca
ölçüyoruz (§10).

**Sayılar tarayıcıya nasıl gidiyor?** Tarayıcı GeoTIFF okuyamaz, ama PNG'yi kayıpsız okur. Bu yüzden sayıları
resim piksellerine yazıyoruz:
- `grid1.png`:
  - R·256 + G = yükseklik (desimetre, en alçak noktadan itibaren);
  - B = yaya zemin çarpanı × 200.
- `grid2.png`: araç hızı (km/sa) × 100.
- Yollar ve binalar JSON dosyalarında (`roads.json`, `buildings.json`, `roadnet.json`).
- `meta.json` dosya düzeninin sürümünü taşır (`FORMAT_VERSION`, şu an 11). Sürüm değişince eski alanlar listeden
  kalkar; aynı kutu yeniden istenince baştan hazırlanır.

Ayrıntı: 06 §6.3.

---

## 6. Modüller tek tek

### 6.1 Python: `terrain` paketi

| Modül | Görevi |
|---|---|
| `terrain.config` | `BBox` (kutu), `load_config` (bölge dosyası) |
| `terrain.download` | Copernicus yükseklik karolarını indirir |
| `terrain.grid` | UTM dilimini otomatik seçer; karoları birleştirip kare ızgaraya çevirir (`Grid`, `build_grid`) |
| `terrain.area` | `build_area(bbox)`: haritada seçilen her alan için bütün katmanlar. `mode_for`, `apply_city_rules`, `check_bbox`, `area_key` |
| `terrain.export` | Katmanları tarayıcı dosyalarına çevirir (`export_area`) |
| `terrain.mission` | Görev profillerini okur ve denetler; kaynağı yazılmamış değer kabul etmez (`load_missions`, `apply_tempo`) |
| `terrain.provenance` | Künye: kodun ve ayarların parmak izleri (`code_digest`, `config_digest`) |
| `terrain.io` | Çıktıları diske yazar: GeoTIFF (QGIS için) ve PNG önizlemeler |
| `terrain.report` | Doğrulama grafikleri (yalnız çizim) |

### 6.2 Python: `terrain.analysis`

| Modül | Görevi |
|---|---|
| `slope` | Eğim, bakı, gölgelendirme |
| `viewshed` | Görüş (R2 algoritması), dünya eğriliği ve kırılma. Bina yükseklik ızgarası (`building_heights`) ve üç sınıflı görüş (`visibility_classes`) |
| `mobility` | Yaya: Tobler × zemin çarpanı. Araç: yol sınıfı hız tablosu + eğim. Hız → 5 sınıf |
| `roadgrade` | Yol eğimi yamacın değil, yolun kendi çizgisi boyunca ölçülür |
| `route` | A* (kabul edilebilir sezgisel), Dijkstra karşılaştırması, görünürlük cezası, yöne duyarlı Tobler |
| `roadnet` | OSM yollarından yol ağı grafı: ortak düğüm, tek yön, köprü/tünel katmanı |
| `convoy` | Kol formülleri, yürüyüş çizelgesi, IDM ile akordeon simülasyonu |
| `bottleneck` | Darboğaz: rotanın parçalarını tek tek kesip yeniden arama |
| `ambush` | Pusuya elverişlilik: ters görüş + örtü sınıfı + menzil bantları |
| `keyterrain` | Kilit arazi: hâkim tepe adayları |
| `clearance` | Açıklık: her hücrenin en yakın geçilmez hücreye uzaklığı; yaklaşma koridorunun genişliği için |
| `validate` | GPS izlerini parçalara böler, model hızıyla karşılaştırır; hareket süresi (`moving_duration`) |
| `calibrate` | 5 katlı, iz bazında çapraz doğrulamayla katsayı ayarı; bölgeler arası sınama (transfer) |
| `uncertainty` | Ölçülmüş hatalardan süre aralığı (`time_band`) → `config/belirsizlik.json` |

### 6.3 Python: `terrain.sources`

| Modül | Görevi |
|---|---|
| `landcover` | WorldCover'dan yalnız kutunun parçasını okur, ızgaraya oturtur |
| `osm` | Yollar, akarsular (Overpass); yol sınıfları (`ROAD_CLASSES`, 7 sınıf) |
| `buildings` | Overture binaları (yedek OSM); ızgaraya oturtma, boy tahmini |
| `gpstraces` | OSM'nin açık GPS izlerini indirir (GPX) |
| `osrm` | OSRM demo sunucusundan araç süreleri |
| `imagery` | XYZ uydu karolarını Web Mercator'dan UTM ızgaraya yeniden örnekler |

### 6.4 Servis ve tarayıcı

| Dosya | Görevi |
|---|---|
| `service/app.py` | FastAPI. Alan işleri (arka planda), dosyalar (izin listesiyle), planlar, görev profilleri, tehdit eşikleri, süre aralığı, sürüm bilgisi |
| `service/static/acilis.html` | Açılış sahnesi (SVG bayrak, fotoğraf, three.js atış sahnesi) |
| `service/static/index.html` | Leaflet harita sayfası: kutu çiz, ilerleme, hazır alanlar |
| `service/static/viewer.html` | 3B sayfa (three.js): bütün paneller, çizim, brifing |
| `service/static/engine.js` | Görüş, A*, yol ağı araması, kol, IDM, darboğaz, pusu: Python sürümlerinin birebir karşılığı |
| `service/static/lib/` | three.js, OrbitControls, milsymbol; açılış varlıkları (HDRI, font, tabanca modeli, Atatürk fotoğrafı). Her birinin yanında `KAYNAK.txt` |

### 6.5 Ayar dosyaları (`config/`)

| Dosya | İçerik | Kural |
|---|---|---|
| `mobility.json` | Model katsayıları: yaya zemin çarpanları, araç yol sınıfı hızları (90 / 80 / 50 / 40 / 30 / 20 km/sa, patika 0), azami eğim | **Kullanıcıyla konuşmadan değiştirilmez** |
| `missions.json` | Görev profilleri: "Kısıtsız" ve "Taktik yol yürüyüşü" (tempo 24 km/sa…). Her değer `{deger, kaynak}` | Kaynaksız değer yüklenmez |
| `threats.json` | Pusu eşikleri (yakın / uzak bant), örtü sınıfları, kaynaklarıyla | Kaynaksız değer yüklenmez |
| `belirsizlik.json` | Süre aralığı: araç 0,61–1,65, yaya 0,79–1,17 (gerçek / model) | `uncertainty.py` üretir, elle yazılmaz |
| `uludag.json`, `ankara_dogu.json` | Doğrulama bölgeleri (kutu, çözünürlük, gözlemci) | — |
| `routes.json` | Uludağ'a özel rota senaryoları (`"region": "uludag"`) | Başka bölgede atlanır |

---

## 7. Algoritmalar: neyi nasıl hesaplıyoruz?

Burada her algoritmanın fikri var. Matematik ve kod ayrıntısı ilgili bölümde.

### 7.1 Izgara ve koordinat (01 §1–3)
- Dünya eğri, ama metreyle hesap yapmak için düz bir ızgara lazım. Alanın ortasına göre **UTM dilimi otomatik
  seçilir**: Uludağ 35. dilim, Van 38. dilim. Yükseklik verisi o dilimde kare hücrelere (30 m ya da 10 m) çevrilir.

### 7.2 Eğim ve gölge (01 §4)
- Her hücrenin komşularından yükseklik farkı → eğim (derece) ve bakı (pusula yönü).
- Gölgelendirme (hillshade) yalnız görüntü içindir.

### 7.3 Görüş: R2 algoritması (01 §5, 06 §6.25)
- Gözlemciden ızgaranın kenarındaki hücrelere ışın atılır. Her ışın boyunca "şimdiye kadarki en dik görüş açısı"
  tutulur. Bir hücre ancak o açıdan yukarıdaysa görünür.
- Dünya eğriliği ve atmosferdeki ışık kırılması (k = 0,13) hesaba girer.
- **Binalar:** yüzey = arazi + bina boyu. Hesap iki kez yapılır:
  - önce yalnız araziyle;
  - sonra binalarla.

  Fark "bina arkasında" sınıfıdır (mor). Gözlemci bir çatıdaysa gözü çatının 1,7 m üstündedir.

### 7.4 Geçilebilirlik (02)
- **Yaya:** Tobler yürüyüş fonksiyonu
  - Formül: hız = 6 · e^(−3,5 · |eğim + 0,05|) km/sa. Düzde ~5 km/sa; hafif inişte en hızlı; dik yokuşta üstel düşer.
  - Bu hız **zemin çarpanıyla** (orman, çalı, su, bina…) çarpılır.
  - Rota planlamada yön bilindiği için iniş ve çıkış ayrı hesaplanır.
- **Araç:** yol sınıfına göre hız tablosu, yolun kendi eğimine göre düzeltilir. Arazi modunda yol dışında arazi
  aracı hızı kullanılır.
- **Sonuç:** her hücrede hız ve 5 sınıf: Kolay, Orta, Zor, Kısıtlı, Geçilmez.

### 7.5 Rota: A* (03)
- Izgara bir graftır: her hücre bir düğüm, komşulara 8 yön. Kenar maliyeti = süre.
- **Dijkstra** dalga gibi her yöne yayılır. **A\*** bu dalgaya hedefe doğru bir "pusula" verir.
- Sezgisel tahmin hiçbir zaman gerçek süreyi aşmaz (kabul edilebilir). Bu yüzden A* Dijkstra'yla **aynı** en iyi
  rotayı daha az aramayla bulur; pytest bunu her çalıştırmada yeniden kontrol eder.
- **Saklı rota:** algoritma aynı, maliyet farklı. Gözlemcinin gördüğü hücreye ek ceza konur.

### 7.6 Yol ağı grafı (06 §6.12)
- Şehirde araç ızgarada değil, OSM yollarından kurulan grafta gider. İki yol ancak ortak bir düğümleri varsa
  bağlıdır. Tek yönlü yollarda yalnız gidiş yönü vardır. Köprü ve tünel ayrı katmandır.
- Neden? Izgarada araç refüjün üstünden karşı şeride atlayabiliyordu. Bağlıca'da ızgara 40 rotanın 33'ünde süreyi
  %5'ten fazla kısa gösteriyordu (medyan 1,37 kat).
- Görev profili "tek yön kuralına uyulmaz" diyebilir: askerî araç ters şeride girebilir.

### 7.7 Kol ve akordeon (06 §6.10)
- **Kol uzunluğu** = n × araç boyu + (n − 1) × aralık. Örnek: 20 × 7 m + 19 × 50 m = 1.090 m.
- **Geçiş aralığı** τ = (araç boyu + aralık) / ortalama hız.
- **Kuyruk** = baş + (n − 1)·τ, artı mola ve ek pay.
- **Gözlemcinin kolu gördüğü süre:** araçların görünür aralıklarının **birleşimi**. Toplamları alınmaz; aynı anda
  görünen iki araç iki kez sayılmaz.
- **Akordeon:** IDM (Intelligent Driver Model, Treiber vd. 2000) ile simüle edilir. Öndeki fren yapınca arkadakiler
  daha çok yavaşlar, kol uzar.

### 7.8 Darboğaz (06 §6.9)
- Rota parçalara bölünür; her parça tek tek "kesilir" ve A* yeniden çalışır.
- Ek süreye göre renklenir: ulaşılamaz, +2 dk üstü, +30 sn – 2 dk, daha az.
- Bağlıca'da en kötü parça +41 sn; sık yol ağında hemen her kesintinin bir dolanma yolu var.

### 7.9 Pusuya elverişlilik (06 §6.13)
- Araç rotasının her ~50 m'sinde **ters görüş** hesaplanır: aracı hangi hücreler görüyor? Bunlardan örtülü olanlar
  (ağaç, çalı, bina) mevzi adayıdır.
- Adaylar menzil bantlarında sayılır: yakın 35 m, uzak 300 m (`threats.json`).
- Sonuç bir **olasılık değil**, gerekçeli bir elverişlilik düzeyidir.

### 7.10 Kilit arazi ve yaklaşma yolları (06 §6.15, §6.17)
- **Kilit arazi:** 300 m çevresinden en az 20 m yüksek tepeler; her birinin ne kadar alan ve rotanın ne kadarını
  gördüğü.
- **Yaklaşma yolları:**
  - Her yeni koridor, öncekilerin 300 m çevresini ×10 pahalı sayarak aranır.
  - Öncekilerle %80'den çok örtüşen koridor elenir.
  - En çok 3 koridor bulunur.

### 7.11 Süre belirsizliği (05 §5.5, 06 §6.27)
- GPS izlerinde her iz için gerçek / model oranı ölçülür. İki bölgenin izleri tek havuzda toplanır.
- Oranların %10 ve %90'lık dilimleri alınır: izlerin ~10'da 8'i bu aralıkta kaldı.
- Rota kartı, kol notu, yürüyüş çizelgesi, özet çubuğu ve brifing bu aralığı gösterir.
- Tempo sınırı varsa aralığın alt ucu tempodan hızlı olamaz.
- Aralık dışa doğru yuvarlanır, böylece modelin kendi sayısını hep içine alır.

---

## 8. Doğrulama ve kalibrasyon: model gerçeğe ne kadar uyuyor?

**İki ayrı "doğru" var** (04 §1):
- **Kod kurala uyuyor mu?** Testler bunu gösterir.
- **Model gerçeğe uyuyor mu?** Bunu ancak gerçek ölçümle karşılaştırma gösterir.

Bu bölüm ikincisi hakkında.

### 8.1 Ölçüm bölgeleri ve hakemler

| Bölge | Ne var? |
|---|---|
| **Uludağ** (Bursa, 31 × 23 km, dağ ve devlet yolu) | 16 yaya, 183 araç iz parçası; 90 OSRM rota çifti |
| **Ankara doğusu** (Hasanoğlan çevresi, 34 × 22 km, şehir içi ağırlıklı) | 4 yaya, 336 araç iz parçası; 90 OSRM rota çifti |

İki hakem kullanılıyor:
- OSM'nin açık **GPS izleri**: gerçek insanların gerçek yolculukları.
- **OSRM**: bir başka rota motorunun süresi.

### 8.2 Bugünkü modelle ölçülen sonuçlar (7 sınıflı yol tablosu, 10 Aralık)

| Ölçüm | Uludağ | Ankara doğusu | Nerede |
|---|---|---|---|
| Araç GPS: gerçek hız / model hızı (ortanca) | 1,27 | 1,01 | 04 §12 |
| OSRM: bizim süre / OSRM süresi (ortanca) | 0,85 | 0,92 | 04 §12 |
| Araç iz süresi hatası, toplam süre hakemi: şimdiki → kendi bölgesinde ayarlı (görülmemiş izlerde) | %32 → %22 | %50 → %18 | 05 §5.3 |
| Aynı, **öbür bölgenin ayarıyla** | %104 | %49 | 05 §5.3 |
| Araç, **hareket süresi** hakemi (duruşlar çıkarılmış): şimdiki → ayarlı | %53 → %14 | %24 → %20 | 05 §5.4 |
| Aynı, öbür bölgenin ayarıyla | %52 | %28 | 05 §5.4 |
| Araç parçalarında duruşa giden süre | %4 | %17 | 05 §5.4 |
| Yaya iz süresi hatası: şimdiki → ayarlı | %12 → %11 | yeterli iz yok (4 iz) | 05 §5.3 |

### 8.3 Bundan ne çıkardık?
- **Ayar bölge içinde iyi çalışıyor, bölgeden bölgeye taşınmıyor.** Uludağ'da araçlar modelden hızlı, Ankara'da
  yavaş. Yol sınıfı başına tek bir çarpan tablosu ikisini birden düzeltemiyor. Bu yüzden `mobility.json`
  **değiştirilmedi**.
- **Şehir içi sivil izlerde duruşlar büyük pay tutuyor.** Işık, trafik ve park beklemeleri süreye giriyor. Askerî
  araç modeli bunları **bilerek içermez**. Bu yüzden hakem "hareket süresi"ne çevrildi; Ankara'daki farkın yarısı
  bu duruşlarmış.
- **Ayarlamak yerine belirsizliği göstermek.** Ölçülen hatalar boşa gitmedi: kullanıcıya süre aralığı olarak
  gösteriliyor (§7.11).
- **Dönüşte yavaşlama eklenmedi.** Fizik hesabıyla tipik bir şehir rotasında sürenin %2–9'u ediyor. Bilinen araç
  hatası (%14–53) bundan büyük olduğu için şimdilik ölçülebilir bir fark yaratmaz (06 §6.26).

### 8.4 Sürüm kuralı
Model zaman içinde değişti: yol eğimi, yol sınıfları 5 → 6 → 7, hız değerleri. Eski bir sürümle ölçülmüş bir sayı
bugünkü modelin güvencesi değildir. Hangi ölçümün hangi sürüme ait olduğu 04 §13'teki tabloda yazılı. **Yanında
sürüm yazmayan bir sayıyı bugünkü modelin ölçümü sayma.**

---

## 9. Açıklanabilirlik: projenin omurgası

Ergunekon bir "kara kutu" değildir. Bunu sağlayan kurallar:

1. **Bilgi türü etiketleri** (06 §6.22). Her sonuç dört türden birine girer:
   - **veri:** açık veriden doğrudan;
   - **model:** formülle tahmin, arazide doğrulanmadı;
   - **varsayım:** seçilmiş bir değer;
   - **bilinmiyor:** hesapta yok.

   "Dayanak" bölümü bunları alana göre listeler.
2. **Her sayının kaynağı.** Görev profillerinde ve tehdit eşiklerinde her değer `{deger, kaynak}` biçimindedir.
   Kaynağı boş olan dosya yüklenmez. Şimdilik doktrin kaynağı FM 71-123 Ek A'daki örnek birlik talimatı; kaynağı
   olmayan değerler açıkça "varsayım" yazar.
3. **Elle değiştirilen değer işaretlenir.** Kullanıcı profildeki bir değeri değiştirirse "elle değiştirildi" yazar
   ve profildeki değer yanında görünür.
4. **Künye** (06 §6.20). Her alan hangi kodla ve hangi `mobility.json` ile hazırlandığını parmak iziyle taşır.
   Şimdiki kodla farklıysa sayfa bunu söyler.
5. **Karar kullanıcının.**
   - Plan karşılaştırma ağırlık vermez, toplam puan üretmez, plan önermez. Yeşil "o satırın en küçüğü" demektir,
     "en iyi plan" değil.
   - Hâkim nokta önerisinde taşıma kararını kullanıcı verir.
6. **"Boş" ile "okunamadı" ayrı** (06 §6.19). Bir veri yüklenemezse "Dikkat" kutusu bunu ve etkisini söyler; sonuç
   sessizce eksik kalmaz.
7. **Dürüst sınırlar.** Görüş 30 m hücrede küçük engelleri bilmez, pusu bir olasılık değildir, bina boyları çoğunlukla
   tahmindir. Bunlar sayfada ve brifingde yazar.

---

## 10. Kalite: testler ve iki dil arasındaki eşlik

- **pytest:** 22 test dosyası, **169 test**, hepsi geçiyor (22 Aralık).
  - Testler "cevabı bilinen" küçük dünyalar kurar. Örnekler:
    - Bilerek bozulmuş bir GPS dünyasında kalibrasyon bozulmayı geri buluyor mu?
    - 60 sn'lik duruş GPS titremesine rağmen bulunuyor mu?
    - L şeklinde bir bina doğru hücrelere oturuyor mu?
  - Testler **kodun kurallara uyduğunu** gösterir; modelin arazide doğru olduğunu göstermez (§8).
- **Python ↔ JavaScript eşliği:**
  - A*: 118 rastgele rotada A* = Dijkstra; tarayıcı ile Python arasında medyan fark %0,006. Bu karşılaştırma bir kez
    yapıldı, pytest'te değil.
  - Binalı görüş: 12 gözlemcide Python ile JavaScript arasında 0 farklı hücre.
  - Darboğaz: 304/304 aynı sonuç, en büyük süre farkı 0,0000 sn.
- **Kod boyu:** ana Python, JavaScript ve HTML dosyaları toplam ~11.100 satır. Kütüphaneler bu sayıya dahil değil.

---

## 11. Kurulum ve çalıştırma

Mac + zsh için:

```bash
cd ~/Desktop/ergunekon/ergunekon-terrain
```

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

Testler:

```bash
pytest
```

Servis (tarayıcıda http://127.0.0.1:8000 açılır; doğrudan harita için `/index.html`):

```bash
python service/app.py
```

Bölge hattı: analiz, rota, GPS/OSRM doğrulaması ve kalibrasyon raporu.

```bash
python run_pipeline.py --config config/uludag.json
```

```bash
python run_pipeline.py --config config/ankara_dogu.json --transfer data/output/uludag/validation.json
```

Süre aralığını yeniden üretmek (yeni bir bölgede hat çalıştırdıktan sonra):

```bash
python -m terrain.analysis.uncertainty data/output/uludag/validation.json data/output/ankara_dogu/validation.json
```

`run_pipeline.py` seçenekleri:
- `--dijkstra`: A*'ı saf Dijkstra ile karşılaştırır.
- `--transfer`: başka bölgenin kalibrasyonunu bu bölgede sınar.
- `--skip-validation`: doğrulamayı atlar.
- `--skip-mobility`: yalnız arazi analizi yapar.
- `--mobility`, `--routes`: başka ayar dosyası kullanır.

**Bağımlılıklar** (`requirements.txt`): numpy, rasterio, matplotlib, pillow, fastapi, uvicorn, overturemaps;
testler için pytest ve httpx. Tarayıcı tarafı: three.js, Leaflet, milsymbol (`service/static/lib/`).

---

## 12. Klasör yapısı

```
ergunekon-terrain/
├── README.md                  İngilizce tanıtım (GitHub vitrini)
├── README.tr.md               Türkçe tanıtım, kurulum, lisanslar
├── LICENSE                    MIT (yalnız kendi kodumuz)
├── requirements.txt
├── run_pipeline.py            tek bölge için uçtan uca hat
├── config/                    ayarlar (bkz. §6.5)
├── terrain/                   arazi motoru (Python paketi)
│   ├── area.py, export.py, grid.py, download.py, config.py, mission.py, provenance.py, io.py, report.py
│   ├── analysis/              slope, viewshed, mobility, roadgrade, route, roadnet, convoy, bottleneck,
│   │                          ambush, keyterrain, clearance, validate, calibrate, uncertainty
│   └── sources/               landcover, osm, buildings, gpstraces, osrm, imagery
├── service/
│   ├── app.py                 FastAPI servisi
│   └── static/                acilis.html, index.html, viewer.html, engine.js, lib/, logo/, models/
├── tests/                     22 dosya, 169 test
├── docs/                      00 (bu dosya) … 06; ayrıca iki PDF (teknik inceleme, matematik)
└── data/                      indirilenler ve çıktılar
    ├── raw/                   bölge hattının önbelleği
    ├── output/<bölge>/        GeoTIFF'ler, önizlemeler, validation.json, routes.geojson
    └── areas/<kimlik>/        servisin hazırladığı alanlar (grid1.png, meta.json, …)
```

`service/static/` içinde kullanılmayan üç dosya duruyor: `intro.js`, `ornek-logo.html`, `ornek-ataturk.html`.
Açılış tasarlanırken kalan denemeler. Yalnız bu bilgisayarda dururlar; `.gitignore` yüzünden GitHub'a gitmezler.

---

## 13. Bilinen sınırlar ve henüz olmayanlar

Tam liste 06 §6.26'da. Öne çıkanlar:

| Konu | Durum |
|---|---|
| **Arazi modunda binalar kaba** | 30 m hücrede küçük evler hesaba girmiyor (köyde %10, şehirde %32 giriyor); 3B çizimde hepsi var (06 §6.31) |
| **Bina boyları** | Çoğu 6 m varsayım; gerçek apartmanlar daha yüksek, yani "bina arkasında" alanı gerçekte daha geniş |
| **Overture geç kalırsa binalar bir süre eksik** | 3 dk süre sınırı var; aşılırsa binalar önce yalnız OSM'den gelir, "Dikkat" kutusu söyler. Overture arka planda inince sayfa "Yeni veriler hazır. Harita yeniden oluşturulsun mu?" diye sorar (06 §6.29–6.30). Servis arada yeniden başlarsa indirme kaybolur |
| **Kalibrasyon uygulanmadı** | Ayar bölgeden bölgeye taşınmıyor (§8.3) |
| **Doğrulama iki bölgede** | Başka bir yerin sapması ölçülmedi; yaya yalnız Uludağ'da (13 iz) |
| **Araç hızları sivil** | Zırhlı araç profili henüz yok |
| **Kolun bölünmesi** | Kol tek parça; yolda ikiye ayrılan kol modellenmiyor |
| **Yol genişliği, köprü kapasitesi** | OSM'de neredeyse hiç yok (Bağlıca'da 920 yolun 1'inde genişlik var); kesintiyi kullanıcı koyuyor |
| **Hava, mevsim, gece, trafik, düşman** | Hesapta yok. Görüş ve pusu yalnız arazinin elverişliliğini anlatır |
| **Plan tablosunda süre aralığı** | Kaydedilmiş planlarda baş/kuyruk varışı hâlâ tek sayı |
| **Pusu ve koridor tüpleri** | Yakınlaşınca küçülmüyor; yalnız rota tüpleri ve işaretler küçülüyor |
| **Görüşün arazide doğrulanması** | Yapılmadı |

---

## 14. Yol haritası

Konuşulmuş ama henüz yapılmamış işler, kabaca öncelik sırasıyla:

1. ~~Bina indirmesine süre sınırı ve "yeniden oluşturulsun mu?" sorusu~~ (yapıldı, 06 §6.29–6.30).
2. ~~Arazi modunda da bina~~ (yapıldı, 06 §6.31).
3. **Görev profilleri ve araç profili ayrımı.** Aracın fiziği (zırhlı araç hızları, boyu) ile görevin hareket tarzı
   (tempo, aralık) iki ayrı katman olacak.
4. **Plan karşılaştırmada süre aralığı.** Plan dosyasının biçimi değişecek.
5. **Kalibrasyonu ilerletmek:**
   - üçüncü bir bölge (dağlık, toprak yollu);
   - bölgeden bağımsız açıklayıcılar (hız sınırı, virajlılık);
   - iki bölgede ayarlayıp üçüncüde sınamak.
6. **Sadeleştirme:**
   - `run_pipeline.py`'yi `build_area` üzerine kurmak;
   - `routes.json`'ı bölgeden bağımsız yapmak.
7. **Spring tabanlı uygulama katmanı.** Ana Ergunekon projesiyle birleşme.

---

## 15. Proje kuralları

- Ana Ergunekon projesindeki veritabanı kimlik bilgisi dosyası (`application.properties`) okunmaz.
- Yalnız açık, kamuya açık veri kullanılır.
- Dosya silmeden önce sorulur.
- Her değişiklikten sonra testler çalıştırılır ve ilgili `docs/` dosyası sade dille güncellenir.
- `config/mobility.json` konuşmadan değiştirilmez.
- **Araç modeli askerî intikal içindir.** Trafik ışığı ya da trafik kuralı cezası eklenmez. Yalnız fiziksel
  yavaşlatıcılar eklenir (kavşak, dönüş) ve her biri fizikle gerekçelendirilir.
- Yalnız gerçekten ölçülen sayılar yazılır. Denenmeyen şey "denenmedi" diye söylenir.

---

## 16. Nereden okumaya başlamalı?

| Sıra | Dosya | Ne öğrenirsin? |
|---|---|---|
| 0 | **00-genel-bakis.md** (bu dosya) | Büyük resim |
| 1 | [01-temeller.md](01-temeller.md) | Raster, DEM/DSM, UTM, eğim, görüş analizi |
| 2 | [02-gecilebilirlik.md](02-gecilebilirlik.md) | Arazi örtüsü, yollar, hız modeli, sınıflar |
| 3 | [03-rota-planlama.md](03-rota-planlama.md) | Graf, Dijkstra, A*, gizli rota |
| 4 | [04-dogrulama.md](04-dogrulama.md) | GPS izleri ve OSRM ile karşılaştırma, iki bölge, sürüm tablosu |
| 5 | [05-kalibrasyon.md](05-kalibrasyon.md) | Yol eğimi, çapraz doğrulama, bölgeler arası sınama, hareket süresi, belirsizlik |
| 6 | [06-servis.md](06-servis.md) | Servis, şehir modu, binalar, kol, darboğaz, pusu, planlar, açıklanabilirlik, arayüz |
