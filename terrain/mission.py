"""
Görev profilleri: birliğin bir görevde NASIL hareket etmeyi seçtiği.             (paket: terrain, modül: mission)

İKİ AYRI SORU, İKİ AYRI DOSYA
  config/mobility.json → araç ne YAPABİLİR? (tırmanma sınırı, yolda ve arazide en yüksek hız)
                         Bu göreve göre değişmez: aynı araç her görevde aynı araçtır.
  config/missions.json → birlik bu görevde nasıl hareket etmeyi SEÇER? (tempo, araç aralığı, mola, ek pay)
                         İdari bir intikal, taktik bir yol yürüyüşü, bir kurtarma ya da keşif birbirinden farklıdır.

  Bu ayrımı yapmazsak her görev için aracın hız tablosunu değiştirmek zorunda kalırdık; "araç 60 km/sa gidemez mi?"
  ile "birlik 60 km/sa gitmeyi mi seçti?" birbirine karışırdı. Açıklanabilirlik için ikisi ayrı tutulmalı.

HER DEĞERİN BİR KAYNAĞI VAR
  missions.json'da her parametre {"deger": ..., "kaynak": "..."} şeklinde. Kaynağı olmayan değer "varsayım" diye
  yazılır. Sayfa bu kaynakları kullanıcıya gösteriyor: "24 km/sa nereden çıktı?" sorusunun cevabı ekranda.

TEMPO NEDİR, NASIL UYGULANIR?
  Kitap (FM 71-123) hız ile tempoyu ayırır: hız aracın o anki hızıdır; tempo ise baştaki aracın belirlediği,
  DÜZENLENMİŞ hızdır. Kol araçların çıkabildiği en yüksek hızla değil, tempoyla gider. Modelde bu bir tavan:

      hücredeki araç hızı = min(arazinin/yolun izin verdiği hız, tempo)

  Hızı tempodan zaten düşük olan yerler (yokuş, toprak yol) aynen kalır; sadece hızlı yerler kırpılır.
  Bu, rota seçimini de değiştirebilir: 80 km/sa'lik ana yolun 30 km/sa'lik ara sokağa üstünlüğü, tempo 24 km/sa
  iken ortadan kalkar. A* artık daha KISA yolu tercih eder, çünkü her yerde hemen hemen aynı hızla gidilir.

TEK YÖN KURALI (tek_yon_kurali: true / false)
  true  → tek yönlü yollarda yalnız gidiş yönünde gidilir (trafik düzenine uyulur).
  false → tek yönlü yollar iki yönlü sayılır (roadnet.two_way). Zırhlı bir kol boş caddede ters şeride girebilir.
  İkisinde de REFÜJ aşılmaz ve köprüden inilmez: bunlar kural değil fiziksel engel; graf onlara zaten kenar vermiyor
  (docs/06, bölüm 6.12). Bu parametre yalnız şehir modundaki yol ağı grafını etkiler.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

PARAMS = ("tempo_kmh", "aralik_m", "arac_sayisi", "mola", "ek_pay_dk_25_arac", "tek_yon_kurali")


def load_missions(path: str | Path) -> dict:
    """
    missions.json'ı oku ve denetle: her profilde her parametre var mı, her birinin kaynağı yazılmış mı?
    Eksik bir şey varsa ValueError: kaynağı yazılmamış bir sayının sessizce kullanılmasını istemiyoruz.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    profiles = data.get("profiles", {})
    if data.get("default") not in profiles:
        raise ValueError(f"varsayılan profil '{data.get('default')}' tanımlı değil")
    for key, p in profiles.items():
        if not p.get("title"):
            raise ValueError(f"{key}: başlık (title) yok")
        for name in PARAMS:
            v = p.get(name)
            if not isinstance(v, dict) or "deger" not in v or not str(v.get("kaynak", "")).strip():
                raise ValueError(f"{key}.{name}: {{'deger': ..., 'kaynak': '...'}} biçiminde olmalı, kaynak boş olamaz")
    return data


def value(profile: dict, name: str):
    """Bir parametrenin sayısal değeri (kaynağı olmadan)."""
    return profile[name]["deger"]


def apply_tempo(speed_kmh: np.ndarray, tempo_kmh: float | None) -> np.ndarray:
    """
    Hız haritasına tempo tavanı uygula: her hücrede min(hız, tempo). tempo None ise harita aynen döner.
    Geçilmez hücreler (hız 0) 0 kalır: min(0, 24) = 0.
    """
    if tempo_kmh is None:
        return speed_kmh
    return np.minimum(speed_kmh, float(tempo_kmh)).astype(speed_kmh.dtype)


def extal_minutes(n: int, per_25: float) -> float:
    """
    Geçiş süresine eklenen pay (dakika). FM 71-123 Ek A: her 25 araç için 1 dk; artan 13 ve üstü araç için de 1 dk.
    Neden? Kol hiçbir zaman kâğıttaki kadar düzgün akmaz: araçlar açılır, sıkışır, biri geç kalkar. Bu pay o
    düzensizliğin karşılığı. Örnekler: 20 araç → 0 tam grup, kalan 20 ≥ 13 → 1 dk.  60 araç → 2 grup + kalan 10 → 2 dk.
    """
    groups, rest = divmod(max(0, n), 25)
    return per_25 * (groups + (1 if rest >= 13 else 0))


def halt_seconds(moving_s: float, every_min: float | None, halt_min: float) -> float:
    """
    Yolda verilen kısa molaların toplam süresi (sn). Her `every_min` dakikalık yürüyüşten sonra `halt_min` dakika mola.
    Varıştan önceki molalar sayılır: 2 saatte bir mola, 4 saat 30 dk'lık yürüyüş → 2 mola; tam 4 saat → 1 mola
    (ikinci mola anında zaten varılmış olur). Formül: ceil(süre / aralık) − 1, en az 0.
    """
    if not every_min or moving_s <= 0:
        return 0.0
    return max(0, math.ceil(moving_s / (every_min * 60)) - 1) * halt_min * 60
