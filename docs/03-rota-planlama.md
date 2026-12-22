# Bölüm 3: Rota planlama (A*)

Önce `02-gecilebilirlik.md`'yi bitirmiş olmalısın. Bu bölümün sonunda şunları anlatabilmelisin:
- Bir haritanın nasıl **graf** hâline getirildiğini.
- Dijkstra ile A* arasındaki farkı ve A*'ın neden yine de en iyi yolu bulduğunu.
- "Gizli rota"nın aslında sadece bir **maliyet** değişikliği olduğunu.

---

## 1. Harita = graf

Graf, düğümler ve onları bağlayan kenarlardan oluşur. Bizde:
- **düğüm** = bir hücre (30 m × 30 m),
- **kenar** = bir hücreden 8 komşusundan birine adım,
- **kenar maliyeti** = o adımın kaç **saniye** sürdüğü.

```
  ↖ ↑ ↗        düz adım:    30 m
  ← ● →        çapraz adım: 30·√2 ≈ 42,4 m
  ↙ ↓ ↘        süre = mesafe / hız
```

Neden 4 değil 8 komşu? 4 komşuyla çapraz gitmek zorunda kalan bir rota merdiven gibi zikzak çizer ve
gerçekte olduğundan %41'e kadar uzun ölçülür.

"En kısa yol" artık **kenar maliyetleri toplamı en küçük olan adım dizisi** demek. Bu, bilgisayar
biliminin en çok çalışılmış problemlerinden biri.

## 2. Kod iki aşamalı: önce tablo, sonra arama

```
edge_times()  →  (8, 803, 1042) dizisi: her hücreden her yöne geçiş süresi     numpy, ~0,2 sn
astar()       →  bu tabloyu okuyarak en ucuz yolu arar                          Python döngüsü
```

Fizik (Tobler, eğim, hız) **numpy ile tek seferde** hesaplanıyor. Python döngüsü sadece toplama
ve karşılaştırma yapıyor. Neden? Python'da bir döngü adımı, numpy'nin bir dizi elemanını
işlemesinden yüz kat yavaş. Ağır işi vektörel yap, döngüyü yalın tut. Bu, 1. bölümdeki görüş
analizinde de kullandığımız kural.

Geçilmez kenarın süresi `inf` (sonsuz). Harita kenarının dışına giden adım da `inf`. Böylece döngüde
"harita dışına çıktım mı?" diye ayrıca kontrol etmeye gerek kalmıyor.

## 3. Dijkstra: dalga gibi yayılmak

Başlangıçtan dışarı doğru bir su dalgası düşün. Dalga her zaman **en ucuz ulaşılan** noktadan
genişler. Bir hücreye dalga ilk ulaştığında, oraya giden en ucuz yol kesinleşmiş olur.

```
g[hücre] = başlangıçtan buraya bilinen en ucuz maliyet
kuyruk   = "sırada bekleyen" hücreler, en küçük g önde   (heapq: öncelikli kuyruk)

döngü:
  en küçük g'li hücreyi kuyruktan al, "kesinleşti" işaretle
  hedefse dur
  her komşu için: g[şimdiki] + kenar < g[komşu] ise  → g[komşu]'yu güncelle, kuyruğa ekle
```

Sorun: dalga **her yöne** eşit yayılır. Hedef doğudaysa batıya da boşuna gider.

## 4. A*: dalgaya pusula vermek

A* aynı algoritma. Tek fark kuyruktaki sıralama:

```
Dijkstra:  sıra = g                     (buraya kadar ne harcadım)
A*:        sıra = g + h                 (+ buradan hedefe en az ne kalır)
           h = kuş uçuşu mesafe / haritadaki en yüksek hız
```

`h`'ye **sezgisel (heuristic)** denir. Kritik nokta: `h` gerçek kalan maliyeti **asla aşmamalı**
(*kabul edilebilir* sezgisel). Kuş uçuşu her yoldan kısadır, en yüksek hız da her hızdan büyüktür.
Bu yüzden `h` hep iyimser kalır ve A* en iyi yolu bulmayı garanti eder.

Bunu testlerle ve gerçek veriyle doğruladık: `--dijkstra` seçeneğiyle iki algoritma aynı rotayı
hesaplar, maliyetler **birebir aynı** çıkar.

### A* ne kadar kazandırdı? Durum değişiyor

Uludağ verisiyle burada ölçtüğüm değerler (sen kendi çalıştırmanla tekrar ölç):

| Rota | A* incelenen düğüm | Dijkstra | Oran |
|---|---|---|---|
| Ova geçişi, yaya | ~131 bin | ~322 bin | %41 |
| Kentten platoya, yaya | ~692 bin | ~782 bin | %88 |

Neden ikincisinde kazanç az? `h`, "6 km/sa'lik düz yolda kuş uçuşu" kadar iyimser. Ama dağa
tırmanırken gerçek hız 1-2 km/sa. Tahmin gerçeğin çok altında kaldıkça A*, Dijkstra'ya benzer.
**Sezgisel ne kadar gerçeğe yakınsa A* o kadar hızlıdır; ama gerçeği aşarsa en iyi yolu kaçırabilir.**

## 5. Yön önemli: Tobler'e geri dönüş

2. bölümde haritada yön bilmediğimiz için her eğimi "çıkış" saymıştık. Rotada yönü biliyoruz:

```
eğim s = (yükseklik_B − yükseklik_A) / mesafe       iniş: negatif
hız    = 6 · e^(−3,5 · |s + 0,05|) × zemin çarpanı   (zemin çarpanı: orman 0,6, yol 1,0, …)
```

En hızlı yürüyüş hafif inişte (%5). Bu yüzden A'dan B'ye gitmek ile B'den A'ya dönmek **farklı
sürer**. Dağa çıkmak inmekten uzun sürer, tıpkı gerçekte olduğu gibi. Bunun için
`mobility.py`'deki yaya modelini ikiye ayırdık: `foot_surface_factor` (zemin) ve Tobler (eğim).

Araç için yönsüz hız haritasını kullanıyoruz. Bu bir sadeleştirme.

## 6. Gizli rota: algoritma aynı, maliyet farklı

```
görünür hücreye giren adımın maliyeti = süre × (1 + ceza)          ceza = 4
```

"Gözlemcinin gördüğü yerde geçen 1 dakika, saklı geçen 5 dakika kadar kötü" demek. A*'a hiç
dokunmadık. Sadece neyi küçülteceğini değiştirdik.

Bu, **çok amaçlı** bir problemi (hem hızlı ol, hem görünme) tek bir sayıya indirmek. Ceza değeri
bir **komutan tercihi**: 0 ise gizlilik umursanmaz, çok büyükse rota ne pahasına olursa olsun saklanır.

Rapor ederken cezalı maliyeti değil **gerçek süreyi** gösteriyoruz (`real_times`). Kullanıcı
"5 kat ceza" görmek istemez, "17 dakika daha uzun ama 92 dakika daha az görünür" görmek ister.

Ova senaryosunda (burada ölçtüğüm): en hızlı yaya rotası 232 dk sürüyor, 97 dk'sı görünür. Gizli rota
249 dk sürüyor, sadece 5 dk'sı görünür. **Bedeli: 17 dakika.**

## 7. Bilinen sınırlar (dürüst liste)

- **Görüş hattı tespit demek değil.** 20 km uzaktaki bir insan geometrik olarak "görünür" olabilir ama
  çıplak gözle fark edilmez. Gerçek sistemde mesafeye ve algılayıcıya göre bir tespit olasılığı kullanılır.
- **Tek gözlemci, sabit nokta.** Birden çok gözlemci, devriye ya da hareketli algılayıcı yok.
- **Bitki örtüsü gizlemiyor.** Görüş analizi DSM üzerinde. Ağaç tepeleri dahil, ama ormanın içinden
  geçen birinin gizlendiği ayrıca modellenmedi.
- **Yan eğim cezası yok.** Dik bir yamacı yanlamasına geçen yaya, Tobler'e göre düzde yürür gibi
  hızlı çıkar. Gerçekte yanlamasına yürümek de yorar.
- **30 m ızgara.** Rota hücre merkezlerinden geçen kırık bir çizgi. Patika ölçeğinde ayrıntı yok.
- **Python döngüsü.** 837 bin hücrede 1-3 sn. Çok daha büyük haritalar için ya C ile yazılmış bir
  kütüphane (scikit-image `MCP`, `networkx` değil) ya da Java/C++ tarafında bir uygulama gerekir.

## 8. Kodun haritası

```
terrain/analysis/route.py   NEIGHBORS, edge_times (kenar tablosu), astar, nearest_passable, exposure
config/routes.json          Senaryolar (başlangıç/hedef) ve varyantlar (profil, gizlilik cezası, renk)
tests/test_route.py         Düz zemin, çapraz adım, duvardaki kapı, ulaşılamaz hedef, A* = Dijkstra,
                            iniş < çıkış, gizlilik, geçilmez noktayı kaydırma
run_pipeline.py             9. adım: tabloları hazırla, her rota × varyant için A*, PNG + GeoJSON
```

Çıktılar: `8_rota_<rota>.png` ve `routes.geojson`. GeoJSON'u QGIS'e sürükle bırak, ya da
[geojson.io](https://geojson.io)'ya yapıştır. Rotalar gerçek haritanın üstünde görünür.

## 9. Kendini dene

1. `python run_pipeline.py --dijkstra` çalıştır. Kendi bilgisayarındaki düğüm sayılarını ve
   sürelerini yukarıdaki tabloyla karşılaştır.
2. `config/routes.json`'da `yaya_gizli`'nin cezasını 4'ten 1'e, sonra 20'ye çıkar. Rota ve
   "görünür dk" nasıl değişti? Hangi noktadan sonra ceza artırmak artık işe yaramıyor?
3. Ova rotasının başlangıç ve hedefini yer değiştir. Yaya süresi değişti mi? Neden?
4. Kendi rotanı ekle: haritadan iki nokta seç (Google Maps'te sağ tık → koordinat), yeni bir
   `routes` girdisi yaz.
