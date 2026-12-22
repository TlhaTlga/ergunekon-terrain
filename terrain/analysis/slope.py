"""
Eğim, bakı ve gölgelendirme (hillshade).                          (paket: terrain.analysis, modül: slope)

BU DOSYA NE YAPIYOR, KİM KULLANIYOR?
  Yükseklik ızgarasından (terrain/grid.py) üç yeni katman üretir:
    - EĞİM  : bu hücrede arazi ne kadar dik? (derece)       → yaya ve araç hızını belirler (mobility.py)
    - BAKI  : yamaç hangi yöne bakıyor? (pusula açısı)       → raporlar için (run_pipeline.py)
    - GÖLGE : kuzeybatıdan ışık vurunca hücre ne kadar aydınlık? (0–1) → haritalarda kabartma görüntüsü
  Kullananlar: terrain/area.py (servis), run_pipeline.py, dolaylı olarak export.py (slope.jpg).

  Fonksiyonlar "saf"tır (pure): bir numpy dizisi alıp yeni bir dizi döndürürler; dosya okumaz, ekrana yazmaz,
  coğrafi kütüphaneye ihtiyaç duymazlar. Faydası: test etmesi kolay (cevabını bildiğimiz yapay bir rampa ver,
  sonucu kontrol et: tests/test_slope.py) ve başka yerde (ör. ileride bir Java servisinin çağırdığı Python
  servisinde) aynen kullanılabilir.

IZGARANIN YÖNÜ (bütün işaretler buna göre seçildi, dikkat!)
  dem[satır, sütun]: satır numarası AŞAĞI (güneye), sütun numarası SAĞA (doğuya) doğru artar.
  dem[0, 0] haritanın sol üst (kuzeybatı) köşesidir. Matematikteki alışkanlığın tersine, "y" (satır) güneye artar.

1) EĞİM NEDİR? (TÜREV)
  Bir yamaçta yürüdüğünü düşün. Doğuya 1 m gidince 0,2 m yükseliyorsan, doğu yönündeki "değişim hızı" 0,2'dir.
  Matematikte buna KISMİ TÜREV denir: ∂z/∂x (x doğu yönü). Aynısı kuzey için: ∂z/∂y.
  Bu iki sayı yan yana yazılınca bir vektör olur: GRADYAN, ∇z = (∂z/∂x, ∂z/∂y).
  Gradyanın iki güzel özelliği var:
    - YÖNÜ: arazinin en hızlı yükseldiği yön (topun yuvarlanacağı yönün tam tersi).
    - BÜYÜKLÜĞÜ: |∇z| = √( (∂z/∂x)² + (∂z/∂y)² ), o en dik yöndeki "metre başına yükselme", yani tan(eğim).
  Eğim açısı = arctan(|∇z|).
    |∇z| = 0    → 0°   (dümdüz)
    |∇z| = 0,27 → 15°  (her 100 m'de 27 m yükselme; "%27 eğim")
    |∇z| = 1    → 45°  (her metrede 1 metre; "%100 eğim")
  Not: yüzde ve derece aynı şey değil. Yüzde = tan(açı) × 100. %100 eğim 45°'dir, 90° değil.

2) TÜREVİ BİR IZGARADA NASIL HESAPLARIZ? (SONLU FARKLAR)
  Elimizde formül değil, sadece 30 m arayla ölçülmüş yükseklikler var. Türevi FARKLA yaklaşık hesaplarız:
    ∂z/∂x ≈ (doğudaki komşu − batıdaki komşu) / (2 × hücre)
  "2 × hücre" çünkü doğu komşusu ile batı komşusunun arası iki hücre. Buna "merkezi fark" denir.
  Sorun: sadece iki komşuya bakmak gürültüye çok duyarlıdır; tek bir hatalı hücre eğimi bozar.

  HORN (1981) YÖNTEMİ: merkezi farkı üç satırda ayrı ayrı alıp ağırlıklı ortalamasını kullan.
  3×3 pencere ve harfler:
        a b c        kuzeybatı  kuzey   kuzeydoğu
        d e f   =    batı       MERKEZ  doğu
        g h i        güneybatı  güney   güneydoğu
      ∂z/∂x (doğu)  = [ (c + 2f + i) − (a + 2d + g) ] / (8 × hücre)
      ∂z/∂y (güney) = [ (g + 2h + i) − (a + 2b + c) ] / (8 × hücre)
  Neden 1-2-1 ağırlıkları? Merkez satır (d, f) hücreye en yakın olduğu için 2 kat sayılır; üst ve alt satır
  (a-c, g-i) birer kat. Toplam ağırlık 1 + 2 + 1 = 4.
  Neden 8? Dört farkın ağırlıklı ortalamasını alıyoruz (÷ 4) ve her fark 2 hücrelik mesafede ölçülmüş (÷ 2 × hücre):
  4 × 2 × hücre = 8 × hücre.
  (Görüntü işlemeyle uğraştıysan tanıdık gelir: bu, kenar bulmada kullanılan Sobel filtresinin aynısı.)

  GERÇEK ÖRNEK (Hasanoğlan, 30 m ızgara, satır 35 sütun 16, yükseklikler metre):
        1198,6  1203,9  1206,8
        1205,8  1211,5  1214,2
        1209,2  1217,6  1221,3
    doğu  payı = (1206,8 + 2·1214,2 + 1221,3) − (1198,6 + 2·1205,8 + 1209,2) = 37,22   → ∂z/∂x = 37,22 / 240 = 0,155
    güney payı = (1209,2 + 2·1217,6 + 1221,3) − (1198,6 + 2·1203,9 + 1206,8) = 52,45  → ∂z/∂y(güney) = 0,219
    kuzeye doğru değişim bunun tersi: −0,219 (kuzeye gidince alçalıyor)
    |∇z| = √(0,155² + 0,219²) = 0,268 → eğim = arctan(0,268) = 15,0°
  Fonksiyonun bu hücre için verdiği değerler de aynı (0,1551; −0,2186; 15,0°).

3) DÜRÜSTLÜK NOTLARI
  - KENAR HÜCRELERİ: kenardaki bir hücrenin dışarıda komşusu yok; aşağıda komşu olarak hücrenin kendi değerini
    kopyalıyoruz (np.pad, mode="edge"). Bu, kenarda farkı YARIYA indirir ama hâlâ 2 hücreye bölüyoruz; yani
    kenar hücrelerinin eğimi olduğundan düşük çıkar. Ölçtük: 45°'lik düzgün bir rampada iç hücreler 45°, kenar
    hücresi 26,6° (tan = 0,5) veriyor. Sadece alanın en dıştaki tek hücrelik çerçevesini etkiler.
  - YÜZEY MODELİ: Copernicus bina ve ağaç tepelerini de ölçer (DSM). Bir orman kenarında ya da binanın yanında
    "eğim" aslında ağacın/binanın kenarıdır, toprağın kendisi değil.
  - VERİ YOKSA (NaN): bir hücre NaN ise, onu 3×3 penceresinde gören 9 hücrenin eğimi de NaN olur.
"""
from __future__ import annotations

import numpy as np


def gradients(dem: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray]:
    """
    Her hücrede yüksekliğin DOĞUYA ve KUZEYE doğru değişim hızı (metre/metre), Horn yöntemiyle.
    Dönüş: (∂z/∂doğu, ∂z/∂kuzey), ikisi de dem ile aynı boyda diziler. Formül dosyanın başında (2. bölüm).
    """
    # Kenardaki hücrelerin de 8 komşusu olsun diye diziyi her yönden 1 hücre genişletiyoruz. mode="edge":
    # yeni eklenen hücreye en yakın kenar hücresinin değerini kopyala. (Bedeli: başta "dürüstlük notları".)
    # Ör. [[1, 2], [3, 4]] → [[1,1,2,2], [1,1,2,2], [3,3,4,4], [3,3,4,4]]
    z = np.pad(dem, 1, mode="edge")

    # VEKTÖRLEŞTİRME: her hücre için ayrı ayrı 3×3 pencere almak yerine, BÜTÜN hücrelerin "kuzeybatı komşusunu"
    # tek seferde bir dizi olarak alıyoruz. Nasıl? Genişletilmiş diziyi kaydırarak dilimliyoruz:
    #   z[:-2, :-2]  → son 2 satırı ve son 2 sütunu at. Bu dizinin [r, c] elemanı z[r, c]'dir; genişletilmiş
    #                  dizide asıl hücre [r+1, c+1]'de durduğu için z[r, c] onun bir yukarı-bir solu, yani KUZEYBATISI.
    #   z[1:-1, 2:]  → bir satır aşağı kaydırılmamış (aynı satır), iki sütun sağa: asıl hücrenin DOĞUSU.
    # Sonuçta a, b, c, ... her biri dem ile aynı boyda; a[r, c] = hücre (r, c)'nin kuzeybatı komşusu.
    # Faydası: Python'da milyonlarca kez dönen bir döngü yerine, numpy'nin C dilinde yazılmış tek bir işlemi.
    # Ölçtük: Hasanoğlan boyunda (190 × 215 = 40.850 hücre) bir ızgarada eğimin tamamı ~0,35 milisaniye sürüyor.
    a, b, c = z[:-2, :-2], z[:-2, 1:-1], z[:-2, 2:]      # üst satır: kuzeybatı, kuzey, kuzeydoğu
    d, f = z[1:-1, :-2], z[1:-1, 2:]                     # orta satır: batı, doğu (merkez e gerekmiyor)
    g, h, i = z[2:, :-2], z[2:, 1:-1], z[2:, 2:]         # alt satır: güneybatı, güney, güneydoğu
    # Bu satırlardaki +, −, × işlemleri dizilerin HER elemanına aynı anda uygulanır (eleman eleman işlem).
    dz_east = ((c + 2 * f + i) - (a + 2 * d + g)) / (8 * cell)
    dz_south = ((g + 2 * h + i) - (a + 2 * b + c)) / (8 * cell)
    # Satırlar güneye arttığı için ölçtüğümüz "güneye doğru değişim". Coğrafyada alışılmış olan kuzey yönü;
    # kuzeye doğru değişim, güneye doğrunun tam tersi (eksi işaretlisi).
    return dz_east, -dz_south


def slope_degrees(dem: np.ndarray, cell: float) -> np.ndarray:
    """
    Eğim, derece cinsinden. 0 = dümdüz, 45 = her metre ilerlemede 1 metre yükselme.
    Formül: eğim = arctan( √(gx² + gy²) ). Neden böyle? Dosyanın başında 1. bölüm.
    """
    gx, gy = gradients(dem, cell)
    # np.hypot(gx, gy) = √(gx² + gy²): gradyanın büyüklüğü (Pisagor). Ayrı yazmak yerine hypot kullanmanın
    # küçük bir faydası var: çok büyük/küçük sayılarda taşma yapmadan hesaplar.
    # np.arctan: tan'ın tersi, sonucu RADYAN verir; np.degrees radyanı dereceye çevirir (× 180 / π).
    # float32: 4 baytlık ondalık sayı; eğim için yeterli hassasiyet, float64'ün yarı belleği.
    return np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)


def aspect_degrees(dem: np.ndarray, cell: float, flat_threshold: float = 1e-3) -> np.ndarray:
    """
    Bakı: yamacın baktığı, yani AŞAĞI İNDİĞİ yön, pusula açısı olarak.
    0 = kuzey, 90 = doğu, 180 = güney, 270 = batı. Düz yerlerde yön olmadığı için −1.

    Neden önemli? Güneye bakan yamaç daha çok güneş alır (kar erken erir, zemin kurur); kuzeye bakan yamaç
    gölgede kalır. Raporlarda ve ileride geçilebilirlik modelinde kullanılabilir.

    Gerçek örnek (dosya başındaki hücre): yükseliş yönü (0,155 doğu, −0,219 kuzey), yani güneydoğuya doğru
    yükseliyor. İniş yönü bunun tersi: kuzeybatı. Fonksiyon 324,6° veriyor (kuzey ile batının arası, kuzeye yakın).
    """
    gx, gy = gradients(dem, cell)
    # Gradyan yükselişi gösterir; aşağı iniş yönü onun tersi: (−gx, −gy).
    # atan2(y, x) matematikte açıyı x ekseninden (doğudan) saat yönünün TERSİNE ölçer. Pusula ise kuzeyden
    # saat yönünde ölçer. İkisini eşlemenin hilesi: argümanların yerini değiştirmek → atan2(doğu, kuzey).
    #   kuzeye iniş (0, +1)  → atan2(0, 1)  = 0°    ✓ kuzey
    #   doğuya iniş (+1, 0)  → atan2(1, 0)  = 90°   ✓ doğu
    #   batıya iniş (−1, 0)  → atan2(−1, 0) = −90°  → +360 → 270° ✓ batı
    # "+ 360 ... % 360": atan2'nin −180..180 aralığındaki sonucunu 0..360'a taşır (% = bölümden kalan).
    asp = (np.degrees(np.arctan2(-gx, -gy)) + 360.0) % 360.0
    # Neredeyse düz hücrede (eğim < ~0,06°) yön anlamsızdır: küçük ölçüm gürültüsü yönü rastgele çevirir.
    # Bu hücrelere "yön yok" anlamında −1 yazıyoruz. (asp[koşul] = değer: koşulu sağlayan hücrelere değer yaz.)
    asp[np.hypot(gx, gy) < flat_threshold] = -1.0
    return asp.astype(np.float32)


def hillshade(dem: np.ndarray, cell: float, azimuth: float = 315.0, altitude: float = 45.0,
              z_factor: float = 1.0) -> np.ndarray:
    """
    Gölgelendirme: araziyi kuzeybatıdan (315°), ufkun 45° üstünden gelen bir ışıkla aydınlatıp her hücrenin
    ne kadar aydınlık olduğunu 0..1 arasında verir. Haritalardaki "kabartma" hissi buradan gelir; 3D sayfadaki
    "Gölge" katmanı ve görüş alanının boyandığı zemin bu.

    Neden kuzeybatı? Haritacılık geleneği. İnsan gözü ışığın üstten-soldan geldiğini varsayar; ışık güneydoğudan
    gelirse tepeler çukur, vadiler tepe gibi görünür (bir fotoğrafı ters çevirince olan göz yanılması).

    FİZİK (Lambert'in kosinüs kanunu): mat bir yüzeyin aydınlığı, ışığın yüzeye geliş açısının kosinüsüyle
    orantılıdır. Işık yüzeye dik gelirse (açı 0°) cos = 1, tam aydınlık; yandan sıyırarak gelirse cos ≈ 0, karanlık.
    İki BİRİM vektörün iç çarpımı = aralarındaki açının kosinüsü. Yani:
        aydınlık = yüzey_normali · ışık_yönü          (normal = yüzeye dik, uzunluğu 1 olan vektör)

    Gerçek örnek (dosya başındaki hücre): yamaç kuzeybatıya bakıyor, ışık da kuzeybatıdan geliyor → 0,863 (aydınlık).

    Sınır: bu yöntem sadece "yüzey ışığa dönük mü?" sorusuna bakar. Bir dağın ARKASINDA kalıp gölgede kalan yeri
    (düşen gölge) bilmez; onun için ışın takibi gerekirdi. Kabartma görüntüsü için bu yeterli.

    z_factor: yükseklikleri büyütmek için çarpan (ör. 2 → tepeler iki kat dik görünür). Varsayılan 1, yani gerçek.
    """
    gx, gy = gradients(dem * z_factor, cell)
    az, alt = np.radians(azimuth), np.radians(altitude)          # trigonometri fonksiyonları radyan ister
    # Işık yönü birim vektörü (doğu, kuzey, yukarı). Küresel koordinattan dik koordinata çeviri:
    #   yukarı bileşen = sin(yükseklik açısı)                     → 45° için 0,707
    #   yatay bileşenin boyu = cos(yükseklik açısı), bu da pusula açısına göre doğu ve kuzeye bölünür:
    #     doğu = sin(azimut) × cos(yük.), kuzey = cos(azimut) × cos(yük.)
    #   315° için sin = −0,707 (batı), cos = +0,707 (kuzey) → ışık vektörü ≈ (−0,5; 0,5; 0,707)
    light = np.array([np.sin(az) * np.cos(alt), np.cos(az) * np.cos(alt), np.sin(alt)])
    # Yüzey normali: z = f(x, y) yüzeyinde doğuya giden teğet vektör (1, 0, ∂z/∂x), kuzeye giden (0, 1, ∂z/∂y).
    # İki teğetin vektörel çarpımı ikisine de diktir: (1, 0, gx) × (0, 1, gy) = (−gx, −gy, 1).
    # Birim uzunluğa getirmek için boyuna bölüyoruz: boy = √(gx² + gy² + 1).
    norm = np.sqrt(gx ** 2 + gy ** 2 + 1.0)
    # İç çarpım: (−gx)·ışık_doğu + (−gy)·ışık_kuzey + 1·ışık_yukarı, sonra normalin boyuna böl.
    # Örnek hücre: (0,0776 + 0,1093 + 0,7071) / 1,0353 = 0,863
    shade = (-gx * light[0] - gy * light[1] + light[2]) / norm
    # Negatif sonuç: yüzey ışıktan tamamen öbür yana bakıyor (kosinüs < 0). Işık eksi olamaz → 0'a kırp.
    return np.clip(shade, 0.0, 1.0).astype(np.float32)
