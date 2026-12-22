"""
SÜRE BELİRSİZLİĞİ: "Model 2 dk diyor; gerçekte ne kadar sürebilir?"

1. NEDEN?
   Rota kartı tek bir sayı gösteriyordu. Oysa modelin süreleri gerçek GPS izleriyle karşılaştırıldığında belli bir
   payla şaşıyor (docs/05 §5.3–5.4). Planlayan kişi bu payı görmeli: "2 dk" ile "1–4 dk arası" çok farklı kararlar
   doğurur. Bu modül, ÖLÇÜLMÜŞ hatalardan bir aralık çıkarır; tahmin ya da varsayım eklemez.

2. NEREDEN?
   Hat (run_pipeline.py) her bölgede, her GPS izi için bugünkü modelin süre hatasını validation.json'a yazıyor:
       e = (model süresi − gerçek süre) / gerçek süre        (calibration → errors_before)
   - Araç: HAREKET süresi hakemi (calibration.vehicle_moving): askeri model ışıkta beklemez, duruşları saymayız.
   - Yaya: toplam süre (calibration.walking); yaya izlerinde duruş zaten molanın parçası.
   Kalibrasyon config'e uygulanmadığı için "ayardan ÖNCEKİ" hatalar, servisin şu an kullandığı modelin hatalarıdır.

3. NASIL?
   Her iz için gerçek/model oranı:   o = gerçek / model = 1 / (1 + e)
   Bütün bölgelerin izleri tek havuzda toplanır, oranların %10 ve %90'lık dilimleri alınır:
       alt = model × o_%10,  üst = model × o_%90
   Anlamı: ölçtüğümüz izlerin kabaca 10'da 8'inde gerçek süre bu aralığa düştü.
   - Aralık modelin etrafında simetrik DEĞİL: model bir bölgede süreyi uzun, öbüründe kısa buluyor; aralık bunu
     olduğu gibi taşır.
   - Neden havuz? Kullanıcının seçtiği alan iki bölgeden hiçbiri olmayabilir. Bölgeler arası fark da belirsizliğin
     bir parçası; havuz onu aralığın içine katar.
   - İz sayısı az (onlarca). Dilimler bu yüzden kaba; MIN_TRACKS'ten az iz varsa aralık hiç verilmez.

4. ÇIKTI: config/belirsizlik.json. Servis bunu /api/uncertainty ile verir, rota kartı aralığı gösterir.
   Üretmek için:
       python -m terrain.analysis.uncertainty data/output/uludag/validation.json data/output/ankara_dogu/validation.json
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np

LOW_Q, HIGH_Q = 0.10, 0.90     # aralığın alt ve üst dilimi: izlerin ~10'da 8'i içinde
MIN_TRACKS = 8                 # bundan az izle aralık vermeyiz: iki-üç izin dilimi anlamsız
SOURCES = {                    # mod → validation.json içindeki kalibrasyon anahtarı ve hakem
    "arac": ("vehicle_moving", "hareket süresi (duruşlar çıkarılmış)"),
    "yaya": ("walking", "toplam süre"),
}


def time_band(errors: list[float] | np.ndarray, low_q: float = LOW_Q, high_q: float = HIGH_Q) -> dict | None:
    """
    İz hatalarından (e) gerçek/model oranının aralığı. Az iz varsa None.
    Dönüş: {"low", "median", "high", "tracks"}; süre aralığı = model × low … model × high.
    """
    e = np.asarray(errors, dtype=float)
    e = e[np.isfinite(e) & (e > -1)]                  # e ≤ −1 olamaz (model süresi ≤ 0 demek); bozuk değer
    if e.size < MIN_TRACKS:
        return None
    ratio = 1.0 / (1.0 + e)                           # gerçek / model
    lo, med, hi = np.quantile(ratio, [low_q, 0.5, high_q])
    return {"low": round(float(lo), 3), "median": round(float(med), 3), "high": round(float(hi), 3),
            "tracks": int(e.size)}


def build(validations: dict[str, dict]) -> dict:
    """
    validations: {bölge adı: validation.json içeriği}. Her mod için bölgelerin izlerini havuzlayıp aralık çıkarır.
    """
    out = {"aciklama": "Rota süresinin ölçülmüş belirsizliği: gerçek/model oranının %10–%90 dilimleri, "
                       "bölgelerin GPS izleri havuzlanarak (terrain/analysis/uncertainty.py, docs/05 §5.5).",
           "uretildi": date.today().isoformat(), "dilim": [LOW_Q, HIGH_Q], "modes": {}}
    for mode, (key, target) in SOURCES.items():
        pooled, per_region = [], {}
        for name, v in validations.items():
            errs = list((v.get("calibration", {}).get(key, {}).get("errors_before") or {}).values())
            if errs:
                per_region[name] = len(errs)
                pooled += errs
        band = time_band(pooled)
        out["modes"][mode] = {"hakem": target, "bolgeler": per_region, "band": band}
    return out


def load_uncertainty(path: str | Path) -> dict:
    """belirsizlik.json'ı oku ve denetle: her modun aralığı ya düzgün olmalı ya da açıkça null."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for mode in SOURCES:
        m = data.get("modes", {}).get(mode)
        if not isinstance(m, dict) or "band" not in m:
            raise ValueError(f"{mode}: 'band' yok")
        b = m["band"]
        if b is not None and not (0 < b["low"] <= b["median"] <= b["high"]):
            raise ValueError(f"{mode}: aralık sırası bozuk (0 < low ≤ median ≤ high olmalı)")
    return data


if __name__ == "__main__":
    paths = [Path(p) for p in sys.argv[1:]]
    if not paths:
        sys.exit("kullanım: python -m terrain.analysis.uncertainty <validation.json> [<validation.json> ...]")
    vals = {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in paths}
    res = build(vals)
    dst = Path(__file__).resolve().parents[2] / "config" / "belirsizlik.json"
    dst.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for mode, m in res["modes"].items():
        b = m["band"]
        print(f"{mode}: " + (f"gerçek/model %10–%90 = {b['low']}–{b['high']} (ortanca {b['median']}, {b['tracks']} iz: {m['bolgeler']})"
                             if b else f"yeterli iz yok ({m['bolgeler']})"))
    print(f"yazıldı: {dst}")
