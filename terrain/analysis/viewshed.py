"""
Görüş analizi (viewshed): bir gözlemci noktasından arazinin hangi hücreleri görülebiliyor?
                                                                   (paket: terrain.analysis, modül: viewshed)

BU DOSYA NE YAPIYOR, KİM KULLANIYOR?
  Bir gözlemci (ör. tepede duran bir kişi) ve yükseklik ızgarası ver; her hücre için "görünür mü?" cevabını
  (True/False) içeren bir harita döndürür. Kullananlar: run_pipeline.py (viewshed.tif) ve "gizli rota"
  hesabı (route.py, görünür hücreye ceza). Tarayıcıdaki 3D sayfa aynı algoritmanın JavaScript kopyasını
  çalıştırır (service/static/engine.js, viewshed fonksiyonu); bu dosya onun referansıdır.

1) GÖRÜŞ ÇİZGİSİ (LINE OF SIGHT)
  Gözünden hedefe gergin bir ip çektiğini düşün. Aradaki arazinin herhangi bir noktası ipin ÜSTÜNE çıkıyorsa
  hedef görünmez; hiçbir nokta çıkmıyorsa görünür. Bütün mesele bu kontrolü hızlı yapmak.

2) YÜKSEKLİK YERİNE "ORAN" KARŞILAŞTIRMAK (BENZER ÜÇGENLER)
  Her noktaya gözden bakış eğimiyle (oranıyla) bakalım:
      oran = (noktanın yüksekliği − göz yüksekliği) / yatay mesafe
  Bu, gözden o noktaya bakarken başını ne kadar kaldırdığın/indirdiğin demek (bakış açısının tanjantı).
  İddia: bir engel ancak ve ancak kendi oranı hedefin oranından BÜYÜKSE hedefi saklar. Neden?
    Göz yüksekliği z_g, hedef d_h mesafede z_h yüksekliğinde. İp düz bir çizgi; d_e mesafesindeki engelin
    hizasında ipin yüksekliği (benzer üçgenler):
        ip(d_e) = z_g + (z_h − z_g) × d_e / d_h
    Engel ipin üstünde mi?  z_e > ip(d_e)  ⇔  z_e − z_g > (z_h − z_g) × d_e / d_h
                                           ⇔  (z_e − z_g) / d_e > (z_h − z_g) / d_h      (iki yanı d_e'ye böl)
                                           ⇔  engelin oranı > hedefin oranı
  Sonuç: hedefle gözün arasındaki bütün noktaların oranlarının EN BÜYÜĞÜNÜ bilmek yeter. Buna "ufuk" diyoruz.
      hedef görünür  ⇔  hedefin oranı ≥ ufuk
  Gözden dışarı doğru yürürken ufku güncel tutarsak, her hücre için tek bir karşılaştırma yeterli olur.

  GERÇEK ÖRNEK (Hasanoğlan, 30 m ızgara, gözlemci alanın en yüksek noktasında, 1337,7 m, göz +1,7 m = 1339,4 m).
  Gözlemciden tam batıya giden ışın, adım adım:
      adım  mesafe  yükseklik  oran      ufuk (önce)  görünür?
       1     30 m   1333,7    −0,1916    −∞            evet  (ilk hücre her zaman görünür)
       2     60 m   1329,2    −0,1707    −0,1916       evet  (oran ufuktan büyük; YENİ UFUK −0,1707)
       3     90 m   1323,0    −0,1823    −0,1707       hayır (2. adımdaki omuzun arkasında kaldı)
      ...   (4–15. adımlar da hayır: yamaç bu açıdan daha hızlı alçalıyor)
      16    480 m   1260,4    −0,1647    −0,1707       evet  (arazi düzleşti, uzaktaki yer yine görünür oldu)
      20    600 m   1253,2    −0,1438    −0,1462       evet
      21    630 m   1248,7    −0,1441    −0,1438       hayır (az farkla: 20. adım yeni ufuk oldu)
  Ders: dışbükey (bombeli) bir yamaçta, hemen aşağıdaki yer görünmez ama daha uzaktaki yer görünebilir.
  Askerlikte buna "ölü alan" (dead ground) denir. Fonksiyonun bu satır için verdiği sonuç tabloyla aynı.

3) R3 VE R2: KESİN AMA YAVAŞ, YAKLAŞIK AMA HIZLI
  R3: her hücre için gözden o hücreye ayrı bir çizgi çek, çizgi üstündeki bütün noktalara bak.
      N × N ızgarada N² hücre, her çizgi ~N adım → ~N³ işlem. 1000 × 1000 için ~10⁹: çok yavaş.
  R2 (bizim kullandığımız): sadece ızgaranın KENARINDAKİ hücrelere ışın at (~4N ışın). Her ışın boyunca yürürken
      ufku güncel tut; yolda geçtiği her hücreye tek bir karşılaştırmayla karar ver. ~4N ışın × ~N adım → ~N²
      işlem. 1000 × 1000 için ~4 × 10⁶: R3'ün yaklaşık 250'de biri.
  Bedel: hücreler ışınların "geçtiği yerden" değerlendirilir, kendi tam çizgilerinden değil. Bazı hücrelerden
      birden fazla ışın geçer; birinde görünür çıkması yeter (aşağıda "VEYA" mantığı). Bu yüzden R2 görünürlüğü
      biraz FAZLA tahmin etmeye yatkın.
  ÖLÇTÜK (Hasanoğlan, 30 m, 64 × 72 = 4.608 hücre, aynı örnekleme kuralıyla yazılmış basit bir R3'le):
      R2 görünür oran %50,8, R3 %47,6. İki yöntem hücrelerin %96,6'sında aynı cevabı veriyor.
      Farkın 151 hücresi "R2 görüyor, R3 görmüyor", sadece 6'sı tersi. Hiç ışın uğramayan hücre yok;
      2.715 hücreden birden fazla ışın geçiyor.
  Hız/doğruluk dengesi bilinçli bir tercih: tarayıcıda gözlemciyi her taşıdığında anında cevap gerekiyor.

4) DÜNYANIN EĞRİLİĞİ VE KIRILMA
  Dünya düz olsaydı ovada sonsuza kadar görürdük. Eğrilik yüzünden uzaktaki yer, gözün hizasından aşağı "düşer".
  Ne kadar? Dünya yarıçapı R, yatay mesafe d. Pisagor: (R + δ)² = R² + d². Açınca 2Rδ + δ² = d²; δ, R'nin
  yanında çok küçük olduğu için δ² ihmal edilir:
      δ ≈ d² / (2R)
  Kırılma (refraksiyon): hava yoğunluğu yükseklikle azaldığı için ışık hafifçe aşağı bükülür; ufkun biraz
  ötesini görürüz. Pratikte bu, Dünya'yı biraz daha büyük kabul etmekle aynı. k = 0,13 (yaygın kabul) ile:
      δ ≈ (1 − k) × d² / (2R)
  Sayılar (bu formülle hesapladık): 1 km'de 0,07 m, 5 km'de 1,71 m, 20 km'de 27,3 m. Şehir ölçeğinde önemsiz,
  arazi ölçeğinde önemli. Düz ovada 1,7 m'lik gözle ufuk: d = √(2Rh / (1 − k)) ≈ 4.990 m, yani ~5 km.

5) DÜRÜSTLÜK NOTLARI
  - Copernicus bir YÜZEY modeli (DSM): ağaç ve bina tepelerini ölçer. Orman, görüşü kapatan bir engel olarak
    hesaba girer (bu iyi); ama gözlemci ormanın içindeyse gözü ağaçların tepesine konmuş olur (bu kötü).
  - Binalar şehir modunda hesaba giriyor (6. bölüm), ama yüksekliklerinin çoğu TAHMİN (6 m varsayım).
  - Hava, sis, gece, bitki örtüsünün mevsime göre değişmesi hesapta yok. Bu "geometrik görünürlük".

6) BİNALAR (yalnız şehir modu)
  Fikir: binayı arazinin üstüne konmuş bir kutu say. Görüş yüzeyi = arazi yüksekliği + o hücredeki binanın boyu.
  Sonra aynı R2 algoritmasını bu yüzeyde çalıştır. Bina hücresi arkasındakini saklar; çatısı da görülebilir.
  Gözlemci bir bina hücresindeyse gözü çatının 1,7 m üstündedir (çatıdaki gözcü).

  İKİ KERE SAYMIYOR MUYUZ? Copernicus bir yüzey modeli (DSM), binaları zaten ölçüyor olabilir. Ölçtük:
  dört Ankara alanında (Bağlıca, Konutkent ve iki komşu alan; 10 m ızgara) bina hücresindeki yükseklik, 70 m'lik
  pencerede bina olmayan en alçak hücreden medyan 3,0–3,5 m fazla; bina OLMAYAN hücrelerde bu fark zaten 3,3–5,1 m.
  Boyu yazılı (medyan 22–24 m'lik apartman) binalarda bile fark 2,9–3,3 m. Yani 30 m çözünürlüklü Copernicus
  binaları neredeyse hiç "görmüyor": tek bir hücrede binayla bahçe ortalanıp siliniyor. Boyu eklemek çift sayım
  sayılmaz (en fazla birkaç metrelik bir pay).

  DÜRÜST OLMAK: Ankara alanlarında binaların yalnız %0–4'ünün boyu yazılı; kalanı 6 m varsayım (buildings.py).
  Gerçek apartmanlar çoğunlukla daha yüksek. Bu yüzden sonucu iki ayrı görüşle veriyoruz (visibility_classes):
      görüş_arazi  : yalnız arazi (binasız)
      görüş_bina   : arazi + binalar
  Binalar yükseldikçe yerdeki bir hedefin görünürlüğü yalnız AZALABİLİR (engel büyüyor, göz aynı yerde). Yani
  görüş_bina ⊆ görüş_arazi. Hücreleri üç sınıfa ayırırız:
      2 = görünür          (binalarla da görünüyor)
      1 = bina arkasında   (araziye göre görünür, binalar saklıyor: sonuç bina boylarına bağlı, çoğu tahmin)
      0 = görünmez         (arazi saklıyor: bina boyundan bağımsız, en güvenilir sınıf)
  Not: bu "yalnız azalabilir" kuralı yerdeki hedef için geçerli. Bir bina hücresinin KENDİSİ (çatısı) bina
  hesabıyla görünür olup arazi hesabıyla görünmez olabilir; o hücreyi "görünür" sayarız (çatı görünüyor).
"""
from __future__ import annotations

import numpy as np

EARTH_RADIUS_M = 6_371_000.0     # Dünya'nın ortalama yarıçapı (metre)
REFRACTION_K = 0.13              # atmosferik kırılma katsayısı (jeodezide yaygın kabul edilen değer)


def _perimeter(h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    """
    Izgaranın kenarındaki bütün hücrelerin (satır, sütun) listesi; köşeler iki kez sayılmadan.
    Bunlar ışınların hedefleri. Ör. 4 × 5 ızgarada: üst satır 5, alt satır 5, sol ve sağ sütunların ortası 2'şer
    → 14 hücre (= 2·5 + 2·(4 − 2)).
    """
    # np.stack([...], 1): iki listeyi yan yana koyup (satır, sütun) çiftlerinden oluşan bir tablo yap.
    top = np.stack([np.zeros(w, int), np.arange(w)], 1)                  # satır 0, sütun 0..w−1
    bottom = np.stack([np.full(w, h - 1), np.arange(w)], 1)              # son satır, sütun 0..w−1
    # Sol ve sağ kenar için satır 1'den h−2'ye kadar: köşeler zaten üst/alt satırda sayıldı.
    left = np.stack([np.arange(1, h - 1), np.zeros(h - 2, int)], 1)      # sütun 0
    right = np.stack([np.arange(1, h - 1), np.full(h - 2, w - 1)], 1)    # son sütun
    p = np.concatenate([top, bottom, left, right])                       # dört kenarı alt alta ekle
    return p[:, 0], p[:, 1]                                              # satırlar ayrı, sütunlar ayrı dizi


def viewshed(dem: np.ndarray, cell: float, observer_rc: tuple[int, int],
             observer_height: float = 1.7, target_height: float = 0.0,
             max_distance: float | None = None, curvature: bool = True) -> np.ndarray:
    """
    Görünürlük haritası döndürür: True = gözlemciden görülebilir. Yöntem: R2 (dosyanın başında 3. bölüm).

    dem             : yükseklik ızgarası (metre). NaN = veri yok (deniz, boşluk).
    cell            : hücre boyu (metre). Izgara metre cinsinden, kare hücreli olmalı (UTM; bkz. grid.py).
    observer_rc     : gözlemcinin (satır, sütun) konumu.
    observer_height : gözün zeminden yüksekliği. 1,7 m = ayakta bir insan.
    target_height   : hedefin zeminden yüksekliği. 0 = zeminin kendisi görünüyor mu? 2 = 2 m boyunda bir şey
                      (ör. ayakta bir insan) görünüyor mu? Aynı yer için cevap farklı olabilir: yerde yatan biri
                      bir tümseğin arkasında saklanır, ayakta duran biri görünür.
    max_distance    : bu mesafeden uzağa bakılmaz (None = sınırsız). Gerçekte çıplak göz birkaç km'den sonra
                      insan büyüklüğündeki bir şeyi seçemez; geometrik görünürlük bunu bilmez.
    curvature       : Dünya'nın eğriliği ve kırılma hesaba katılsın mı (dosyanın başında 4. bölüm).
    """
    h, w = dem.shape
    r0, c0 = observer_rc
    if not (0 <= r0 < h and 0 <= c0 < w) or np.isnan(dem[r0, c0]):
        raise ValueError("Gözlemci ızgaranın dışında ya da verisi olmayan bir hücrede.")

    z_eye = dem[r0, c0] + observer_height                # gözün deniz seviyesinden yüksekliği
    visible = np.zeros((h, w), dtype=bool)               # başta hiçbir yer görünmüyor; ışınlar "görünür" işaretler
    visible[r0, c0] = True                                # gözlemci kendi durduğu yeri görür

    # ---- IŞINLARI HAZIRLA ----
    # Her kenar hücresi için gözlemciden oraya giden vektör: (dr, dc) = (satır farkı, sütun farkı).
    pr, pc = _perimeter(h, w)
    dr, dc = (pr - r0).astype(np.float64), (pc - c0).astype(np.float64)
    # Bir ışın hedefine kaç adımda varsın? Satır farkı ile sütun farkının BÜYÜĞÜ kadar adımda.
    # Neden? Her adımda ışın, uzun yönde tam 1 hücre, kısa yönde 1'den az ilerler. Böylece hiçbir adımda bir
    # hücreyi atlamaz. Ör. hedef 10 satır yukarı, 4 sütun sağda → 10 adım; her adımda 1 satır, 0,4 sütun.
    # (Bu ölçüye "Chebyshev mesafesi" denir: satrançta şahın bir kareden ötekine kaç hamlede gittiği.)
    # Güzel bir sonuç: k. adımda bütün ışınlar gözlemcinin etrafındaki k. "kare halka"nın üstünde olur.
    steps = np.maximum(np.abs(dr), np.abs(dc))
    keep = steps > 0                                      # gözlemci kenardaysa kendi hücresine giden "ışın" 0 adım: at
    dr, dc, steps = dr[keep], dc[keep], steps[keep]

    # Her ışının ufku: o ana kadar yolda gördüğü en büyük oran. Başta hiçbir engel yok → −∞
    # (her oran −∞'dan büyük olduğu için ilk hücre her zaman görünür).
    horizon = np.full(dr.shape, -np.inf)
    max_steps = int(steps.max())                          # en uzun ışının adım sayısı = döngünün tur sayısı
    # Eğrilik düzeltmesinin sabit kısmı: δ = curv × d². (1 − k) / (2R) ≈ 6,8 × 10⁻⁸ /metre.
    curv = (1.0 - REFRACTION_K) / (2.0 * EARTH_RADIUS_M) if curvature else 0.0

    # ---- BÜTÜN IŞINLARI AYNI ANDA YÜRÜT ----
    # Python döngüsü IŞINLAR üzerinde değil ADIMLAR üzerinde dönüyor. Her turda bütün ışınlar birer adım atar ve
    # bu, tek bir numpy işlemi (vektörleştirme; slope.py'deki fikrin aynısı). Döngü ~1000 kez döner, binlerce ışın
    # her turda birlikte işlenir. Işın ışın gitseydik binlerce × binlerce Python adımı olurdu.
    for k in range(1, max_steps + 1):
        active = steps >= k                               # hedefine henüz varmamış (hâlâ yolda olan) ışınlar
        if not active.any():
            break
        # Işının ne kadarı yüründü (0..1 arası). Ör. 10 adımlık ışında k = 4 → 0,4.
        t = k / steps[active]
        # Işının bu adımda durduğu yer: başlangıç + yön × oran. Sonuç ondalıklı (ör. satır 26,4); en yakın hücreye
        # yuvarlıyoruz (np.rint). Bu, düz bir çizgiyi piksellere döken Bresenham çizgi algoritmasının fikrine benzer.
        rr = np.rint(r0 + dr[active] * t).astype(int)
        cc = np.rint(c0 + dc[active] * t).astype(int)
        # Yatay mesafe (metre): hücre cinsinden Pisagor, sonra hücre boyuyla çarp.
        dist = np.hypot(rr - r0, cc - c0) * cell
        if max_distance is not None:
            near = dist <= max_distance
        else:
            near = np.ones_like(dist, dtype=bool)         # sınır yoksa hepsi "yakın"

        # Bu adımda her ışının üstünde durduğu hücrenin yüksekliği. dem[rr, cc]: iki dizinin aynı sıradaki
        # elemanlarını (satır, sütun) çifti olarak kullan; ışın başına bir yükseklik ("fancy indexing").
        z = dem[rr, cc].astype(np.float64)
        z = z - curv * dist ** 2                          # eğrilik: uzaktaki nokta δ kadar daha alçakta "görünür"
        valid = ~np.isnan(z) & (dist > 0)                 # verisi olan ve gözlemcinin kendisi olmayan hücreler

        hz = horizon[active]                              # yoldaki ışınların şu anki ufku
        # İki ayrı oran hesaplıyoruz, çünkü iki ayrı soru soruyoruz:
        #   rate_target: "bu hücrede duran HEDEF (zemin + target_height) görünüyor mu?"
        #   rate_ground: "bu hücrenin ZEMİNİ, arkasındaki hücreler için bir engel mi?"
        # Hedefin boyu engel olmaz: ayakta bir insan arkasındaki yeri saklamaz, onu saklayan toprak.
        # np.where(dist > 0, dist, 1.0): sıfıra bölmeyi önle (dist = 0 olan hücre zaten valid = False).
        rate_target = (z + target_height - z_eye) / np.where(dist > 0, dist, 1.0)
        rate_ground = (z - z_eye) / np.where(dist > 0, dist, 1.0)

        # Kural (2. bölüm): hedefin oranı ≥ ufuk ise görünür. "≥": tam ufuk çizgisindeki nokta görünür sayılır.
        seen = valid & near & (rate_target >= hz)
        # Sadece True yazıyoruz, hiç False yazmıyoruz: bir hücreden birden çok ışın geçerse BİRİNİN görmesi yeter
        # (VEYA mantığı). R2'nin görünürlüğü biraz fazla tahmin etmesinin sebebi bu (3. bölümdeki ölçüm).
        visible[rr[seen], cc[seen]] = True
        # Ufku güncelle: bu hücrenin zemini ufuktan yüksekse, bundan sonraki hücreler için yeni ufuk o olur.
        # Verisi olmayan hücre ufku değiştirmez (np.where: valid ise yeni değer, değilse eskisi).
        horizon[active] = np.where(valid, np.maximum(hz, rate_ground), hz)

    return visible


# ---------------------------------------------------------------------------------------------------------------
# Binalar (dosyanın başında 6. bölüm)
# ---------------------------------------------------------------------------------------------------------------
def building_heights(buildings: list[dict], rows: int, cols: int) -> np.ndarray:
    """
    Bina boylarını ızgaraya yazar: her hücrede, MERKEZİ bir binanın içinde kalan en yüksek binanın boyu (metre),
    bina yoksa 0.

    buildings: export'un buildings.json'daki biçimi: [{"h": boy_m, "p": [[sütun, satır], ...]}, ...]. Noktalar hücre
               koordinatında, (0, 0) sol üst hücrenin ORTASI; halka kapalı yazılmaz (son nokta ilkinin tekrarı değil).
    Tarayıcıdaki engine.js → buildingHeights bunun birebir karşılığı; ikisi aynı dosyayı aynı kuralla okur.

    "Nokta çokgenin içinde mi?" sorusu: ÇİFT-TEK KURALI (ışın atma). Noktadan sağa doğru yatay bir ışın çek,
    çokgenin kenarlarını kaç kez kestiğini say. Tek sayıda kesiyorsa içeride, çift sayıda kesiyorsa dışarıda.
    (Bir kutunun içinden sağa yürürsen bir duvardan çıkarsın: 1. Dışından yürürsen ya hiç duvar yoktur ya da
    girip çıkarsın: 0 ya da 2.) Bir kenarın ışını kesmesi için iki şart:
      1) kenarın bir ucu noktanın üstünde, öbürü altında olmalı:   (y1 > py) != (y2 > py)
      2) kesişme noktası noktanın SAĞINDA olmalı:                  px < x1 + (py − y1) · (x2 − x1) / (y2 − y1)
    İkinci formül kenar doğrusunun py yüksekliğindeki x değeri (iki nokta arasında doğrusal ara değer).
    Rasterio'nun "hücre merkezi içerideyse boya" kuralıyla aynı fikir.
    """
    hgt = np.zeros((rows, cols), dtype=np.float64)
    for b in buildings:
        p = np.asarray(b["p"], dtype=np.float64)
        if len(p) < 3:
            continue
        # Yalnız binanın çevresindeki kutuya bak (bütün ızgarayı her bina için taramak çok yavaş olurdu)
        c0, r0 = np.maximum(np.ceil(p.min(axis=0)).astype(int), 0)
        c1, r1 = np.minimum(np.floor(p.max(axis=0)).astype(int), [cols - 1, rows - 1])
        if c1 < c0 or r1 < r0:
            continue
        py, px = np.mgrid[r0:r1 + 1, c0:c1 + 1].astype(np.float64)   # kutudaki hücre merkezleri
        inside = np.zeros(px.shape, dtype=bool)
        x1, y1 = p[:, 0], p[:, 1]
        x2, y2 = np.roll(x1, -1), np.roll(y1, -1)        # her noktanın bir sonrakiyle kenarı; sonuncu ilkine bağlanır
        for k in range(len(p)):
            cross = (y1[k] > py) != (y2[k] > py)
            # cross False iken bölmenin sonucu kullanılmıyor; sıfıra bölme uyarısı çıkmasın diye paydayı 1 yapıyoruz
            dy = y2[k] - y1[k] if y2[k] != y1[k] else 1.0
            inside ^= cross & (px < x1[k] + (py - y1[k]) * (x2[k] - x1[k]) / dy)   # ^ = "tersine çevir" (tek/çift)
        blk = hgt[r0:r1 + 1, c0:c1 + 1]
        blk[inside] = np.maximum(blk[inside], float(b["h"]))   # üst üste binen binalarda yüksek olan kazanır
    return hgt


def visibility_classes(dem: np.ndarray, heights: np.ndarray, cell: float, observer_rc: tuple[int, int],
                       observer_height: float = 1.7, target_height: float = 0.0,
                       max_distance: float | None = None, curvature: bool = True) -> np.ndarray:
    """
    Binalı görüşün üç sınıfı (dosyanın başında 6. bölüm): 2 = görünür, 1 = bina arkasında, 0 = görünmez.
    heights: building_heights'ın çıktısı (bina yoksa 0).
    """
    kw = dict(target_height=target_height, max_distance=max_distance, curvature=curvature)
    # Gözlemci çatıdaysa iki hesapta da göz aynı yükseklikte olmalı; yoksa "binasız" hesap gözü yere indirir ve
    # iki sonucu karşılaştırmak anlamsızlaşır. Bu yüzden binasız hesapta da göze o hücredeki bina boyunu ekliyoruz.
    roof = float(heights[observer_rc])
    terrain_only = viewshed(dem, cell, observer_rc, observer_height=observer_height + roof, **kw)
    with_bld = viewshed(dem + heights, cell, observer_rc, observer_height=observer_height, **kw)
    out = np.zeros(dem.shape, dtype=np.uint8)
    out[terrain_only] = 1                  # araziye göre görünür...
    out[with_bld] = 2                      # ...binalarla da görünür (çatısı görünen bina hücresi dahil)
    return out
