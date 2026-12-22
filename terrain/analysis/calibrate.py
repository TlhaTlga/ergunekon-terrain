"""
Kalibrasyon: modelin katsayılarını gerçek GPS izlerinden ayarlamak.   (paket: terrain.analysis, modül: calibrate)

NEYİ AYARLIYORUZ?
  Araç : her yol sınıfı için bir SÜRE ÇARPANI k_c. Ayarlı süre = model süresi × k_c.
         k_c = (gerçek toplam süre) / (model toplam süresi), o sınıftaki bütün parçalar üzerinden.
         Süreleri topladığımız için duruşlar (ışık, kavşak, yavaşlama) da hesaba girer: bu "kapıdan kapıya"
         ayardır. Hız cinsinden karşılığı: önerilen yol hızı = şimdiki hız / k_c.
  Yaya : Tobler formülünün üç sayısı:  hız = a · e^(−b · |eğim + c|) × zemin çarpanı
         (Tobler'in kendi değerleri: a = 6, b = 3,5, c = 0,05.)
         İki aşamada: ŞEKİL (b, c) hareket hâlindeki parçalardan — eğim hızı ne kadar düşürüyor?
                       DÜZEY (a) bütün parçaların toplam süresinden — molalar, yavaşlamalar dahil.

KENDİNİ KANDIRMAMAK: ÇAPRAZ DOĞRULAMA
  Katsayıyı bir veriye göre ayarlayıp hatayı AYNI veride ölçersen hata her zaman küçük çıkar; bu bir
  şey kanıtlamaz (aşırı uyum, overfitting). Doğrusu: izleri 5 gruba böl. Her seferinde 4 grupla ayarla,
  ayarlamada HİÇ kullanılmamış 5. grupta ölç. 5 kez döndür; her iz tam bir kez "görülmemiş" olur.
  Önemli: bölme PARÇA değil İZ düzeyinde. Aynı yürüyüşün parçaları birbirine çok benzer; bir izin yarısı
  ayarda yarısı testte olursa test yine "görülmüş" sayılır.

  Rapor iki sütun: şimdiki katsayılarla hata ve ayarlı katsayılarla GÖRÜLMEMİŞ izlerde hata.
  İkincisi birinciden küçükse ayar gerçekten işe yarıyor demektir.

DAHA SERT SINAV: BAŞKA BÖLGE (transfer)
  Çapraz doğrulamada test izleri görülmemiş, ama AYNI bölgeden: aynı yollar, aynı sürücü alışkanlıkları.
  Asıl soru şu: "Uludağ'da ayarlanan sayılar Ankara'da da işe yarıyor mu?" Bunun için bir bölgede bütün veriyle
  ayarlanmış katsayılar (validation.json → calibration) öbür bölgenin izlerine HİÇ değiştirilmeden uygulanır
  (evaluate_vehicle_transfer, evaluate_walking_transfer). Burada da hata düşüyorsa katsayı genel bir şeyi
  yakalamış demektir; düşmüyorsa bölgeye özgüdür ve config'e yazılmamalı.

Bu modül saf numpy: girdi validate.gps_segments'in çıktısı (parça tablosu) ve iz türleri.
"""
from __future__ import annotations

import numpy as np

from ..sources.osm import FOOTPATH, ROAD_CLASSES
from .route import tobler_signed_kmh

VEHICLE_ROAD_CODES = tuple(k for k in ROAD_CLASSES if k != FOOTPATH)   # araç yolları (patika hariç): osm.ROAD_CLASSES

MIN_TRACK_S = 600          # süre hatası en az 10 dakikalık izlerde ölçülür
MIN_CLASS_SEGS = 20        # bir yol sınıfı için ayrı çarpan, eğitimde en az bu kadar parça varsa
C_GRID = np.round(np.arange(-0.15, 0.1001, 0.01), 3)   # Tobler c için denenecek değerler


# ---------------------------------------------------------------- ortak araçlar

def track_folds(track_ids: np.ndarray, k: int = 5, seed: int = 0) -> list[np.ndarray]:
    """İz kimliklerini k gruba böl (karıştırarak, tohum sabit: her çalıştırmada aynı bölme)."""
    ids = np.unique(track_ids)
    rng = np.random.default_rng(seed)
    rng.shuffle(ids)
    return [ids[i::k] for i in range(k)]


def track_errors(track: np.ndarray, real_s: np.ndarray, model_s: np.ndarray, mask: np.ndarray) -> dict[int, float]:
    """Her iz için (model süresi − gerçek süre) / gerçek süre. Sadece mask'teki parçalar, en az 10 dk'lık izler."""
    out = {}
    for t in np.unique(track[mask]):
        m = mask & (track == t)
        real = real_s[m].sum()
        if real >= MIN_TRACK_S:
            out[int(t)] = float((model_s[m].sum() - real) / real)
    return out


def summarize(errs: dict[int, float]) -> dict:
    """Hata özetini çıkar: kaç iz, ortanca mutlak hata, ortanca yön (+ model uzun, − model kısa tahmin ediyor)."""
    e = np.array(list(errs.values()))
    if e.size == 0:
        return {"tracks": 0, "median_abs_error": None, "median_bias": None}
    return {"tracks": int(e.size), "median_abs_error": round(float(np.median(np.abs(e))), 3),
            "median_bias": round(float(np.median(e)), 3)}


def _kinds_mask(seg: dict, kinds: dict[int, str], kind: str) -> np.ndarray:
    return np.array([kinds[int(t)] == kind for t in seg["track"]], dtype=bool)


# ---------------------------------------------------------------- araç

def vehicle_masks(seg: dict, kinds: dict[int, str]) -> tuple[np.ndarray, np.ndarray]:
    """
    Araç parçaları: yolda (hücrelerin yarısından fazlası yol), modelin bir hızı var, GPS sıçraması yok.
    DİKKAT: yavaş parçaları (duruş, ışık) bilerek AT-MI-YO-RUZ; kapıdan kapıya süre onları da içerir.
    Dönüş: (maske, parça başına model süresi sn).
    """
    mask = (_kinds_mask(seg, kinds, "arac") & (seg["road"] >= 0.5)
            & np.isfinite(seg["car_inv_road"]) & (seg["speed"] <= 150))
    model_s = np.where(mask, seg["length"] * 3.6 * np.where(mask, seg["car_inv_road"], 0.0), 0.0)
    return mask, model_s


# Hakem: gerçek süre olarak hangisi? İkisi de validate.gps_segments'in sütunu.
#   "toplam":  parçanın saatteki süresi (ışık, trafik, park duruşları dahil): "kapıdan kapıya"
#   "hareket": duruşlar çıkarılmış süre (validate.moving_duration). Askeri araç modeli ışıkta beklemediği için
#              şehir içinde doğru hakem bu (docs/05 §5.4).
TARGETS = {"toplam": "duration", "hareket": "moving"}


def target_mask(seg: dict, mask: np.ndarray, target: str) -> np.ndarray:
    """Hareket hakeminde hareket süresi hesaplanamayan (baştan sona durulmuş) parçaları da çıkar."""
    return mask & np.isfinite(seg["moving"]) if target == "hareket" else mask


def fit_vehicle(seg: dict, train: np.ndarray, model_s: np.ndarray, target: str = "toplam") -> dict[int, float]:
    """Yol sınıfı başına süre çarpanı k_c = Σ gerçek / Σ model. Az veri olan sınıfa genel çarpan."""
    real = seg[TARGETS[target]]
    k_all = float(real[train].sum() / model_s[train].sum())
    out = {}
    for c in VEHICLE_ROAD_CODES:
        m = train & (seg["road_cls"] == c)
        out[c] = float(real[m].sum() / model_s[m].sum()) if m.sum() >= MIN_CLASS_SEGS else k_all
    out[0] = k_all                                                     # sınıfı belirsiz parça
    return out


def apply_vehicle(seg: dict, model_s: np.ndarray, k: dict[int, float]) -> np.ndarray:
    mult = np.array([k.get(int(c), k[0]) for c in seg["road_cls"]])
    return model_s * mult


def calibrate_vehicle(seg: dict, kinds: dict[int, str], road_speed_kmh: dict, k_folds: int = 5,
                      target: str = "toplam") -> dict:
    """
    Araç: şimdiki hata, görülmemiş izlerde ayarlı hata, ve bütün veriyle ayarlanmış önerilen yol hızları.
    target: hakem, "toplam" ya da "hareket" süresi (yukarıdaki TARGETS).
    """
    mask, model_s = vehicle_masks(seg, kinds)
    mask = target_mask(seg, mask, target)
    real = seg[TARGETS[target]]
    if mask.sum() < 50:
        return {"segments": int(mask.sum()), "note": "yeterli araç verisi yok"}
    before = track_errors(seg["track"], real, model_s, mask)
    after = {}
    for test_ids in track_folds(seg["track"][mask], k_folds):
        test = mask & np.isin(seg["track"], test_ids)
        k = fit_vehicle(seg, mask & ~test, model_s, target)              # SADECE eğitim izleriyle ayarla
        after.update(track_errors(seg["track"], real, apply_vehicle(seg, model_s, k), test))
    k_final = fit_vehicle(seg, mask, model_s, target)                    # öneri: bütün veriyle
    names = {k: ROAD_CLASSES[k][0] for k in VEHICLE_ROAD_CODES}
    speeds = {names[c]: {"now_kmh": float(road_speed_kmh.get(str(c), 0)), "time_factor": round(k_final[c], 3),
                         "suggested_kmh": round(float(road_speed_kmh.get(str(c), 0)) / k_final[c], 1)}
              for c in VEHICLE_ROAD_CODES}
    return {"target": target, "segments": int(mask.sum()), "before": summarize(before), "after_cv": summarize(after),
            "suggested_road_speeds": speeds, "time_factor_all": round(k_final[0], 3),
            "errors_before": before, "errors_after": after}


def evaluate_vehicle_transfer(seg: dict, kinds: dict[int, str], source: dict, target: str = "toplam") -> dict:
    """
    Başka bir bölgede ayarlanmış araç çarpanlarını BU bölgenin izlerine uygula, hiç yeniden ayarlamadan.
    source: öbür bölgenin calibrate_vehicle çıktısı (validation.json → calibration → vehicle).
    Sınıf adları koda geri çevrilir (osm.ROAD_CLASSES); bilinmeyen sınıfa öbür bölgenin genel çarpanı.
    """
    mask, model_s = vehicle_masks(seg, kinds)
    mask = target_mask(seg, mask, target)
    real = seg[TARGETS[target]]
    if mask.sum() < 50 or "suggested_road_speeds" not in source:
        return {"segments": int(mask.sum()), "note": "yeterli veri yok"}
    code_of = {ROAD_CLASSES[c][0]: c for c in VEHICLE_ROAD_CODES}
    k = {code_of[name]: v["time_factor"] for name, v in source["suggested_road_speeds"].items() if name in code_of}
    k[0] = source.get("time_factor_all", float(np.median(list(k.values()))))
    before = track_errors(seg["track"], real, model_s, mask)
    after = track_errors(seg["track"], real, apply_vehicle(seg, model_s, k), mask)
    return {"target": target, "segments": int(mask.sum()), "before": summarize(before), "after_transfer": summarize(after),
            "errors_before": before, "errors_after": after}


# ---------------------------------------------------------------- yaya

def walking_masks(seg: dict, kinds: dict[int, str]) -> tuple[np.ndarray, np.ndarray]:
    """
    Yaya parçaları. all_: model geçilebilir diyor, koşu/sıçrama yok (≤ 10 km/sa); yavaş parçalar DAHİL (süre için).
    moving: bunların hareket hâlindeki olanları (≥ 0,5 km/sa); eğrinin ŞEKLİ bunlardan çıkar.
    """
    all_ = _kinds_mask(seg, kinds, "yaya") & (seg["speed"] <= 10) & (seg["f_min"] > 0)
    return all_, all_ & (seg["speed"] >= 0.5)


def walking_model_seconds(seg: dict, a: float, b: float, c: float) -> np.ndarray:
    """Parça başına model süresi: uzunluk / (a · e^(−b|g + c|) · zemin çarpanı)."""
    v = a * np.exp(-b * np.abs(seg["grade"] + c)) * np.maximum(seg["f"], 1e-6)
    return seg["length"] * 3.6 / v


def fit_walking(seg: dict, train_all: np.ndarray, train_moving: np.ndarray) -> tuple[float, float, float]:
    """
    ŞEKİL: her c için log(hız / zemin) = A − b·|g + c| doğrusal regresyonu; artığı en küçük c seçilir.
    DÜZEY: a, bütün eğitim parçalarının gerçek toplam süresi model toplam süresine eşit olacak şekilde.
    """
    g = seg["grade"][train_moving]
    y = np.log(seg["speed"][train_moving] / np.maximum(seg["f"][train_moving], 1e-6))
    best = None
    for c in C_GRID:
        x = np.abs(g + c)
        X = np.column_stack([np.ones_like(x), -x])
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)                    # [A, b]
        sse = float(np.sum((y - X @ coef) ** 2))
        if best is None or sse < best[0]:
            best = (sse, float(np.clip(coef[1], 0.5, 8.0)), float(c))
    _, b, c = best
    unit = walking_model_seconds(seg, 1.0, b, c)                           # a = 1 iken süreler
    a = float(unit[train_all].sum() / seg["duration"][train_all].sum())     # süre ∝ 1/a
    return a, b, c


def calibrate_walking(seg: dict, kinds: dict[int, str], k_folds: int = 5) -> dict:
    """Yaya: Tobler'in kendi sayılarıyla hata, görülmemiş izlerde ayarlı hata, ve önerilen a, b, c."""
    all_, moving = walking_masks(seg, kinds)
    if moving.sum() < 50:
        return {"segments": int(moving.sum()), "note": "yeterli yaya verisi yok"}
    base = walking_model_seconds(seg, 6.0, 3.5, 0.05)
    before = track_errors(seg["track"], seg["duration"], base, all_)
    after = {}
    for test_ids in track_folds(seg["track"][all_], k_folds):
        test = np.isin(seg["track"], test_ids)
        a, b, c = fit_walking(seg, all_ & ~test, moving & ~test)
        after.update(track_errors(seg["track"], seg["duration"], walking_model_seconds(seg, a, b, c), all_ & test))
    a, b, c = fit_walking(seg, all_, moving)
    return {"segments": int(all_.sum()), "before": summarize(before), "after_cv": summarize(after),
            "tobler_now": {"a": 6.0, "b": 3.5, "c": 0.05},
            "tobler_suggested": {"a": round(a, 2), "b": round(b, 2), "c": round(c, 3)},
            "flat_speed_kmh": {"now": round(float(tobler_signed_kmh(np.array(0.0))), 2),
                               "suggested": round(a * float(np.exp(-b * abs(c))), 2)},
            "errors_before": before, "errors_after": after}


def evaluate_walking_transfer(seg: dict, kinds: dict[int, str], source: dict) -> dict:
    """Başka bölgede ayarlanmış Tobler a, b, c'yi bu bölgenin yaya izlerine uygula (yeniden ayarlamadan)."""
    all_, moving = walking_masks(seg, kinds)
    if moving.sum() < 50 or "tobler_suggested" not in source:
        return {"segments": int(moving.sum()), "note": "yeterli veri yok"}
    t = source["tobler_suggested"]
    before = track_errors(seg["track"], seg["duration"], walking_model_seconds(seg, 6.0, 3.5, 0.05), all_)
    after = track_errors(seg["track"], seg["duration"], walking_model_seconds(seg, t["a"], t["b"], t["c"]), all_)
    return {"segments": int(all_.sum()), "before": summarize(before), "after_transfer": summarize(after),
            "errors_before": before, "errors_after": after}
