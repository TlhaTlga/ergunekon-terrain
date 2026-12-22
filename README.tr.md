# ergunekon-terrain

[English](README.md) · **Türkçe**

Ergunekon'un gerçek arazi motoru. Açık kaynaklı yükseklik verisinden (Copernicus DEM, 30 m)
analiz katmanları üretir: eğim, bakı, gölgelendirme, görüş analizi ve (arazi örtüsü + yollarla
birlikte) yaya ve araç için geçilebilirlik haritası A* ile en kısa süreli / gözlemciden saklı rotalar ve modelin gerçek veriyle (OSM GPS izleri, OSRM) doğrulanması.

**Yeni başlıyorsan sırayla oku:**
0. [docs/00-genel-bakis.md](docs/00-genel-bakis.md): projenin bütünü tek dosyada
1. [docs/01-temeller.md](docs/01-temeller.md): yükseklik, eğim, görüş analizi
2. [docs/02-gecilebilirlik.md](docs/02-gecilebilirlik.md): arazi örtüsü, yollar, hız ve sınıflar
3. [docs/03-rota-planlama.md](docs/03-rota-planlama.md): graf, Dijkstra, A*, gizli rota
4. [docs/04-dogrulama.md](docs/04-dogrulama.md): model gerçeğe uyuyor mu? GPS izleri ve OSRM ile karşılaştırma
5. [docs/05-kalibrasyon.md](docs/05-kalibrasyon.md): bulunan farkları kapatmak; önce model hatası, sonra katsayılar
6. [docs/06-servis.md](docs/06-servis.md): haritada seçilen her alanda çalışan servis

## Kurulum

```bash
cd ergunekon-terrain
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

PyCharm: `ergunekon-terrain` klasörünü proje olarak aç; PyCharm `requirements.txt`'i görünce
sanal ortam kurmayı önerir, kabul et.

## Çalıştırma

```bash
pytest                                            # önce testler: algoritmalar doğru mu?
python run_pipeline.py --config config/uludag.json
python run_pipeline.py --config config/ankara_dogu.json --transfer data/output/uludag/validation.json
```

Rota kartlarındaki süre aralığı `config/belirsizlik.json`'dan gelir. Hattı yeni bir bölgede çalıştırdıktan sonra yeniden üretmek için:

```bash
python -m terrain.analysis.uncertainty data/output/uludag/validation.json data/output/ankara_dogu/validation.json
```

İlk çalıştırmada yükseklik verisi (~40 MB), WorldCover'dan bölgenin kesiti ve OpenStreetMap
yolları indirilir (`data/raw/`); sonrakilerde önbellekten okunur.

Seçenekler: `--mobility config/mobility.json` (model katsayıları), `--routes config/routes.json` (rota senaryoları),
`--dijkstra` (A*'ı saf Dijkstra ile karşılaştır), `--transfer` (başka bölgenin kalibrasyonunu bu bölgede sına, docs/05 §5.3), `--skip-validation` (doğrulamayı atla), `--skip-mobility` (yalnız arazi analizi).

## Servis: haritada istediğin alanı seç

```bash
python service/app.py                             # tarayıcıda http://127.0.0.1:8000 açılır
```

Önce açılış sahnesi oynar (bayrak, Atatürk, atış, ERGUNEKON); "Uygulamaya gir" haritaya götürür
(doğrudan harita: http://127.0.0.1:8000/index.html). Haritada bir dikdörtgen çiz (kenarı 1–40 km), "Analiz et"e bas. Servis o alanın verisini indirip
hazırlar (ilk sefer bir dakika kadar), sonra 3D sayfası açılır: tıklayarak başlangıç, hedef ve
gözlemci koyarsın; görüş ve rotalar tarayıcıda hesaplanır. Uzun kenarı 5 km ve altı olan alanlar
şehir modunda hazırlanır (10 m, binalar geçilmez, araç yalnız yolda). Binalar Overture'dan gelir
(OSM + yapay zekâ tahmini); 3D sayfada hangisinin tahmin olduğu ayrı renkte görünür. Üstüne uydu görüntüsü serilir
(Esri World Imagery, olmazsa Sentinel-2; sadece görüntü için). Hazırlanan alanlar `data/areas/` altında
saklanır, ikinci açılış anında olur. Ayrıntı: [docs/06-servis.md](docs/06-servis.md).

## Çıktılar (`data/output/uludag/`)

| Dosya | İçerik |
|---|---|
| `dem.tif` | Yükseklik ızgarası (UTM 35K, 30 m) |
| `slope.tif`, `aspect.tif` | Eğim (°) ve bakı (pusula açısı, düz = -1) |
| `viewshed.tif` | Görüş maskesi (1 = görünür) |
| `landcover.tif` | Arazi örtüsü (ESA WorldCover sınıf kodları) |
| `road_slope.tif` | Yolun kendi çizgisi boyunca ölçülen eğim (derece; yol dışı boş) |
| `roads.tif`, `waterways.tif` | Rasterleştirilmiş yollar (1 ana … 5 patika) ve akarsular (1 nehir, 2 dere) |
| `speed_yaya.tif`, `speed_arac.tif` | Tahmini hız (km/sa, 0 = geçilmez) |
| `mobility_yaya.tif`, `mobility_arac.tif` | Sınıf: 0 Kolay, 1 Orta, 2 Zor, 3 Kısıtlı, 4 Geçilmez |
| `validation.json`, `9_dogrulama_*.png` | Doğrulama: yaya ve araç GPS izleriyle hız karşılaştırması, OSRM ile süre karşılaştırması |
| `9_kalibrasyon.png` | Kalibrasyon önerisinin etkisi: iz başına süre hatası, şimdiki ↔ ayarlı (görülmemiş izlerde) |
| `routes.geojson` | Rotalar (WGS84 çizgiler; süre, uzunluk, görünürlük özellikleriyle) |
| `1_kabartma.png` … `8_rota_*.png` | İnsan için önizlemeler |
| `summary.json` | Sayısal özet ve adım süreleri |

GeoTIFF dosyaları QGIS'te doğrudan harita üstüne oturur.

## Veri kaynağı ve lisans

Copernicus DEM GLO-30, © DLR e.V. 2010-2014 ve © Airbus Defence and Space GmbH 2014-2018,
Avrupa Birliği Copernicus Programı kapsamında ESA tarafından sağlanmıştır; AWS Açık Veri
Kaydı üzerinden erişilir.

ESA WorldCover 10 m 2021 v200, © ESA WorldCover project 2021 / Contains modified Copernicus
Sentinel data (2021) processed by ESA WorldCover consortium. Lisans: CC BY 4.0.

Yol ve akarsu verisi ile açık GPS izleri © OpenStreetMap katkıcıları, ODbL lisansı altında (Overpass API, OSM API).
Araç süresi karşılaştırması OSRM demo sunucusuyla yapılır (bölge başına tek istek, önbellekli).

Servisteki binalar: Overture Maps Foundation, buildings teması (ODbL). İçinde OpenStreetMap katkıcılarının
çizdiği binalar ve Microsoft Global ML Building Footprints'in yapay zekâyla çıkardığı bina tabanları var.
Overture'a ulaşılamazsa binalar doğrudan OSM'den (Overpass) alınır.

Servisteki uydu katmanı: Esri World Imagery (Kaynak: Esri, Maxar, Earthstar Geographics ve GIS kullanıcı
topluluğu; ticari olmayan kullanım, kaynak gösterimi zorunlu) ya da Sentinel-2 cloudless 2024 by EOX IT
Services GmbH (Contains modified Copernicus Sentinel data 2024; CC BY-NC-SA 4.0).

Geçilebilirlik katsayıları (`config/mobility.json`) kalibre edilmemiş mühendislik varsayımlarıdır.
Görev profilleri (`config/missions.json`: tempo, araç aralığı, mola, tek yön kuralı) her değerin kaynağını yanında taşır; kaynağı olmayanlar "varsayım" diye işaretlidir. Şimdilik tek kaynak FM 71-123 Ek A'daki örnek birlik talimatıdır (bkz. docs/06, bölüm 6.11).

Şehir modunda araç, ızgarada değil OpenStreetMap yollarından kurulan bir **yol ağı grafında** gider (`terrain/analysis/roadnet.py`, tarayıcıya `roadnet.json`). İki yol ancak ortak bir noktaları varsa bağlıdır ve tek yönlü yollarda yalnız gidiş yönü vardır; böylece araç refüjün üstünden karşı şeride atlamaz, ters şeride girmez, köprüden alttaki yola inmez. Bağlıca'da ızgara 40 rotanın 33'ünde süreyi %5'ten fazla kısa gösteriyordu (medyan 1,37 kat; bkz. docs/06, bölüm 6.12).

Pusuya elverişlilik (`terrain/analysis/ambush.py`, eşikler ve kaynakları `config/threats.json`): araç rotasının her ~50 m'sinde ters görüşle, aracı gören örtülü (ağaç, çalı, bina) mevziler 35 m ve 300 m bantlarında sayılır. Sonuç olasılık değil, gerekçeli bir elverişlilik düzeyidir (bkz. docs/06, bölüm 6.13).
