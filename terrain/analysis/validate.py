"""
Doğrulama: model ile gerçek hareketi karşılaştırmak.

İKİ SORU
  1. Yaya: Gerçek insanlar (GPS izleri) şu eğimde, şu zeminde ne hızla yürümüş; model ne diyor?
  2. Araç: Aynı iki nokta arasında bizim süremiz, bağımsız bir yol motorunun (OSRM) süresine yakın mı?

GPS İZİNİ PARÇALARA BÖLMEK
  GPS noktaları gürültülü: cihaz duruyorken bile konum birkaç metre oynar. İki ardışık noktadan hız
  hesaplamak bu yüzden çok oynak çıkar. Bunun yerine izi en az ~90 m ve en az 10 sn süren parçalara
  bölüyoruz; parçanın hızı = (25 m aralıkla seyreltilmiş) yol boyu / geçen süre (ayrıntı: segments). Sinyal kopmaları (120 sn'den uzun boşluk ya da
  300 m'den uzun sıçrama) izi ayrı parçalara ayırır.

  Eğimi GPS'in yüksekliğinden değil, DEM'den alıyoruz: (bitişteki yükseklik − baştaki) / uzunluk.
  GPS yüksekliği yatay konumdan çok daha hatalıdır.

İZİN TÜRÜ: YAYA MI, ARAÇ MI?
  Yüklenen izin yürüyüş mü bisiklet mi araba mı olduğunu bilmiyoruz. İzin ortanca hızına bakıyoruz:
      ≤ 7 km/sa → yaya,   ≥ 20 km/sa → araç,   arası → belirsiz (bisiklet olabilir), kullanılmaz.
  Yaya izlerinde mola (0,5 km/sa altı) ve koşu/sıçrama (10 km/sa üstü) parçaları atılır: Tobler
  hareket hâlindeki hızı tahmin eder, molaları değil.

ÖLÇTÜĞÜMÜZ ŞEYLER
  oran = gerçek hız / model hızı      1 = mükemmel, 0,8 = model %25 fazla iyimser
  süre hatası = (model süresi − gerçek süre) / gerçek süre, her iz için ayrı
  "model geçilmez diyor ama biri geçmiş" sayısı: modelin en tehlikeli hatası
"""
from __future__ import annotations

import numpy as np

from ..sources.osm import FOOTPATH, ROAD_CLASSES
from .route import tobler_signed_kmh

SEG_LEN = 90.0       # m; parça en az bu uzunlukta (seyreltilmiş yol boyu)
MAX_GAP_S = 120.0     # sn; bundan uzun boşluk = sinyal kopması (seyrek kaydeden cihazlara pay)
MAX_JUMP_M = 300.0    # m; tek adımda bundan uzun sıçrama = GPS hatası
MIN_SEG_S = 10.0      # sn; parça en az bu kadar sürmeli (zaman damgaları tam saniye)
THIN_M = 25.0         # m; uzunluk ölçerken noktalar arası en az mesafe (GPS gürültüsünü bastırır)
STOP_KMH = 5.0        # km/sa; 25 m'lik bir pencere bundan yavaş geçildiyse araç orada DURMUŞ sayılır (moving_duration)


def segments(x: np.ndarray, y: np.ndarray, t: np.ndarray, seg_len: float = SEG_LEN) -> list[tuple[int, int, float, float]]:
    """
    Bir izi parçalara böl. Dönüş: [(baş indeks, son indeks, uzunluk m, süre sn)].

    UZUNLUK: noktalar SEYRELTİLEREK toplanır: bir nokta, son alınan noktadan en az THIN_M (25 m) uzaktaysa
    alınır. Neden? GPS her noktada birkaç metre sapar. Sık örneklenmiş bir izde bütün adımları toplarsan
    sapmalar birikir, yol olduğundan çok uzun, hız şişik çıkar. 25 m aralıkla sapmanın etkisi birkaç
    yüzdeye iner; virajlar da 25 m çözünürlükle izlenir (düz kiriş virajda yolu kısa ölçerdi).

    PARÇA SONU: uzunluk ≥ seg_len VE süre ≥ MIN_SEG_S. İkisi birden: zaman damgaları tam saniye olduğu
    için çok kısa sürede hız güvenilmez; ama "90 m'de kes, 10 sn'den kısaysa at" demek hızlı araçların
    parçalarını sistematik olarak atardı (seçim yanlılığı). Bunun yerine kısa kalan parça uzamaya devam eder.
    """
    out = []
    if len(x) < 2:
        return out
    step = np.hypot(np.diff(x), np.diff(y))
    dt = np.diff(t)
    i0 = last = 0
    length = 0.0
    for k in range(len(step)):
        # dt == 0 normal: cihaz saniyede birkaç nokta kaydediyor, OSM zamanı tam saniyeye yuvarlıyor.
        # Sadece geriye giden zaman, uzun boşluk ya da büyük sıçrama kopma sayılır.
        if dt[k] < 0 or dt[k] > MAX_GAP_S or step[k] > MAX_JUMP_M:
            i0 = last = k + 1
            length = 0.0
            continue
        d = float(np.hypot(x[k + 1] - x[last], y[k + 1] - y[last]))
        if d < THIN_M:
            continue
        length += d
        last = k + 1
        dur = float(t[k + 1] - t[i0])
        if length >= seg_len and dur >= MIN_SEG_S:
            out.append((i0, k + 1, length, dur))
            i0 = last = k + 1
            length = 0.0
    return out


def moving_duration(x: np.ndarray, y: np.ndarray, t: np.ndarray, a: int, b: int) -> float:
    """
    Parçanın (a..b noktaları) HAREKET süresi: duruşlar (ışık, trafik, park) çıkarılmış süre, saniye.

    NEDEN? Araç modeli askeri intikal içindir: trafik ışığında beklemeyi bilerek içermez. Sivil GPS izinin toplam
    süresi ise bu beklemeleri içerir. Modeli toplam süreyle sınarsak, şehir içinde modelin bilerek dışarıda
    bıraktığı şeyi ölçmüş oluruz (docs/05 §5.3). Hareket süresi daha doğru bir hakem.

    NASIL? segments()'teki gibi noktaları 25 m'lik pencerelere ayırıyoruz (THIN_M). Her pencerenin hızı:
    pencere uzunluğu / pencere süresi.
      - Pencere STOP_KMH'den (5 km/sa) hızlı geçildiyse: süresi olduğu gibi hareket süresi.
      - Yavaşsa: araç o pencerede bir süre durmuş. Durduğu süreyi atmak istiyoruz, ama o 25 m'yi de bir şekilde
        geçti. Varsayım: o mesafeyi parçanın geri kalanındaki ortalama HAREKET hızıyla geçti. Yani
            hareket süresi = Σ hızlı pencerelerin süresi + (Σ yavaş pencerelerin uzunluğu) / hareket hızı
        hareket hızı = Σ hızlı pencere uzunluğu / Σ hızlı pencere süresi.
      - Parçada hiç hızlı pencere yoksa (araç baştan sona durmuş ya da sürünmüş) NaN döner: bu parça hareket
        süresiyle sınanamaz.
    Neden ham nokta nokta bakmıyoruz? Duran bir araçta GPS her saniye birkaç metre "titrer"; 3 m / 1 sn = 11 km/sa
    gibi sahte bir hız çıkar. 25 m'lik pencere bu titremeyi bastırır.
    Bu tanımda kavşak öncesi yavaşlama ve kalkıştaki hızlanma (5 km/sa'in üstünde kalan kısmı) HAREKET sayılır;
    bunlar fiziksel yavaşlamalardır ve askeri araç için de geçerlidir.
    """
    fast_d = fast_t = slow_d = 0.0
    last = a
    for k in range(a, b):
        d = float(np.hypot(x[k + 1] - x[last], y[k + 1] - y[last]))
        if d < THIN_M and k + 1 < b:
            continue
        dt = float(t[k + 1] - t[last])
        if dt > 0 and d / dt * 3.6 >= STOP_KMH:
            fast_d += d
            fast_t += dt
        else:
            slow_d += d
        last = k + 1
    if fast_t <= 0:
        return float("nan")
    return fast_t + slow_d / (fast_d / fast_t)


def _sample(a: np.ndarray, rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
    return a[rows, cols]


def gps_segments(tracks: list[dict], dem: np.ndarray, surface: np.ndarray, car_speed: np.ndarray,
                 roads: np.ndarray, landcover: np.ndarray) -> dict:
    """
    tracks: [{"x","y","t","row","col"}] (UTM metre, unix sn, ızgara indeksleri; hepsi numpy dizisi)
    Dönüş: her parça için sütunlar (numpy dizileri) — hepsi aynı uzunlukta.
    """
    cols = {k: [] for k in ("track", "length", "duration", "moving", "speed", "grade", "f", "f_min",
                            "car_inv", "car_inv_road", "car_min", "road", "road_cls", "lc")}
    for ti, tr in enumerate(tracks):
        for a, b, length, dur in segments(tr["x"], tr["y"], tr["t"]):
            r, c = tr["row"][a:b + 1], tr["col"][a:b + 1]
            f = _sample(surface, r, c)
            v = _sample(car_speed, r, c)
            lc = _sample(landcover, r, c)
            cols["track"].append(ti)
            cols["length"].append(length)
            cols["duration"].append(dur)
            cols["moving"].append(moving_duration(tr["x"], tr["y"], tr["t"], a, b))   # duruşlar çıkarılmış süre
            cols["speed"].append(length / dur * 3.6)
            cols["grade"].append((float(dem[r[-1], c[-1]]) - float(dem[r[0], c[0]])) / length)
            cols["f"].append(float(f.mean()))
            cols["f_min"].append(float(f.min()))
            cols["car_inv"].append(float(np.mean(np.where(v > 0, 1.0 / np.maximum(v, 1e-6), np.inf))))
            cols["car_min"].append(float(v.min()))
            rd = _sample(roads, r, c)
            vr = v[(rd > 0) & (v > 0)]                  # sadece yol hücreleri: GPS yolun bir hücre yanına düşebilir
            cols["car_inv_road"].append(float(np.mean(1.0 / vr)) if vr.size else np.inf)
            cols["road"].append(float((rd > 0).mean()))
            rv, rn = np.unique(rd[rd > 0], return_counts=True)
            cols["road_cls"].append(int(rv[np.argmax(rn)]) if rv.size else 0)
            vals, cnt = np.unique(lc, return_counts=True)
            cols["lc"].append(int(vals[np.argmax(cnt)]))
    return {k: np.array(v) for k, v in cols.items()}


def classify_tracks(seg: dict) -> dict[int, str]:
    """Her izin türü: ortanca parça hızına göre 'yaya', 'arac' ya da 'belirsiz'."""
    kinds = {}
    for ti in np.unique(seg["track"]):
        m = float(np.median(seg["speed"][seg["track"] == ti]))
        kinds[int(ti)] = "yaya" if m <= 7 else ("arac" if m >= 20 else "belirsiz")
    return kinds


def _track_time_errors(seg: dict, keep: np.ndarray, pred_s: np.ndarray, min_seconds: float = 600) -> np.ndarray:
    """Her iz için (model süresi − gerçek süre) / gerçek süre. Çok kısa izler (10 dk altı) atlanır."""
    errs = []
    for ti in np.unique(seg["track"][keep]):
        m = keep & (seg["track"] == ti)
        real = seg["duration"][m].sum()
        if real >= min_seconds:
            errs.append((pred_s[m].sum() - real) / real)
    return np.array(errs)


def walking_report(seg: dict, kinds: dict[int, str]) -> tuple[dict, np.ndarray, np.ndarray]:
    """Yaya izleri: model hız ve süre tahminlerinin gerçekle karşılaştırması. Dönüş: (rapor, kullanılan parçalar, model hızı)."""
    walk = np.array([kinds[int(t)] == "yaya" for t in seg["track"]]) if len(seg["track"]) else np.zeros(0, bool)
    moving = walk & (seg["speed"] >= 0.5) & (seg["speed"] <= 10)
    blocked = moving & (seg["f_min"] <= 0)                      # model "geçilmez" diyor, ama biri geçmiş
    ok = moving & ~blocked
    pred = seg["f"] * tobler_signed_kmh(seg["grade"])           # km/sa
    ratio = np.where(ok, seg["speed"] / np.maximum(pred, 1e-6), np.nan)
    pred_s = np.where(ok, seg["length"] / np.maximum(pred, 1e-6) * 3.6, 0.0)
    terr = _track_time_errors(seg, ok, pred_s)

    by_lc = {}
    for code in np.unique(seg["lc"][ok]) if ok.any() else []:
        m = ok & (seg["lc"] == code) & (seg["road"] < 0.5)
        if m.sum() >= 30:
            by_lc[int(code)] = {"n": int(m.sum()), "median_ratio": round(float(np.nanmedian(ratio[m])), 3)}
    on, off = ok & (seg["road"] >= 0.5), ok & (seg["road"] < 0.5)
    rep = {
        "tracks": int(len({int(t) for t in seg["track"][ok]})),
        "segments": int(ok.sum()),
        "km": round(float(seg["length"][ok].sum() / 1000), 1),
        "hours": round(float(seg["duration"][ok].sum() / 3600), 1),
        "blocked_segments": int(blocked.sum()),
        "median_ratio": round(float(np.nanmedian(ratio)), 3) if ok.any() else None,
        "median_ratio_road": round(float(np.nanmedian(ratio[on])), 3) if on.sum() >= 30 else None,
        "median_ratio_offroad": round(float(np.nanmedian(ratio[off])), 3) if off.sum() >= 30 else None,
        "track_time_error_median_abs": round(float(np.median(np.abs(terr))), 3) if terr.size else None,
        "track_time_bias_median": round(float(np.median(terr)), 3) if terr.size else None,
        "tracks_for_time_error": int(terr.size),
        "by_landcover_offroad": by_lc,
    }
    return rep, ok, pred


def driving_report(seg: dict, kinds: dict[int, str]) -> dict:
    """
    Araç izleri: yolda gerçek sürüş hızı ↔ modelin o hücrelerdeki araç hızı, yol sınıfına göre.
    Duraklamalar (5 km/sa altı: ışık, trafik) hız karşılaştırmasından çıkarılır; 150 üstü GPS hatası sayılır.
    Model hızı = parçanın geçtiği YOL hücrelerinin hızlarının harmonik ortalaması (süreler toplanır, hızlar
    değil). Yol 1 hücre genişliğinde çizildiği için GPS noktası yanındaki orman hücresine düşebilir; o hücrenin
    arazi hızını almak modeli haksız yere yavaş gösterirdi.
    """
    if not len(seg["track"]):
        return {"segments": 0}
    drive = np.array([kinds[int(t)] == "arac" for t in seg["track"]])
    pred = np.where(np.isfinite(seg["car_inv_road"]), 1.0 / np.maximum(seg["car_inv_road"], 1e-9), 0.0)
    ok = drive & (seg["speed"] >= 5) & (seg["speed"] <= 150) & (seg["road"] >= 0.5) & (pred > 0)
    ratio = seg["speed"] / np.maximum(pred, 1e-9)
    names = {k: v[0] for k, v in ROAD_CLASSES.items() if k != FOOTPATH}   # patika araç için yol değil
    by_cls = {}
    for code, name in names.items():
        m = ok & (seg["road_cls"] == code)
        if m.sum() >= 20:
            by_cls[code] = {"name": name, "n": int(m.sum()),
                            "real_kmh": round(float(np.median(seg["speed"][m])), 1),
                            "model_kmh": round(float(np.median(pred[m])), 1),
                            "median_ratio": round(float(np.median(ratio[m])), 3)}
    return {
        "tracks": int(len({int(t) for t in seg["track"][ok]})),
        "segments": int(ok.sum()),
        "km": round(float(seg["length"][ok].sum() / 1000), 1),
        "median_ratio": round(float(np.median(ratio[ok])), 3) if ok.any() else None,
        "by_road_class": by_cls,
    }


def grade_curve(seg: dict, ok: np.ndarray, edges=np.arange(-0.40, 0.4001, 0.05)) -> list[dict]:
    """Eğim aralıklarına göre gerçek hızın ortancası ve çeyrekleri (grafik için)."""
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = ok & (seg["grade"] >= lo) & (seg["grade"] < hi)
        if m.sum() >= 15:
            q1, q2, q3 = np.percentile(seg["speed"][m], [25, 50, 75])
            out.append({"grade": round(float((lo + hi) / 2), 3), "n": int(m.sum()),
                        "q1": round(float(q1), 2), "median": round(float(q2), 2), "q3": round(float(q3), 2)})
    return out


def osrm_report(model_s: np.ndarray, osrm_s: np.ndarray) -> dict:
    """Aynı çiftler için süre karşılaştırması. NaN = o çift hesaplanamadı (atlanır)."""
    m = np.isfinite(model_s) & np.isfinite(osrm_s) & (osrm_s > 60)
    ratio = model_s[m] / osrm_s[m]
    return {
        "pairs": int(m.sum()),
        "median_ratio": round(float(np.median(ratio)), 3) if m.any() else None,
        "median_abs_error": round(float(np.median(np.abs(ratio - 1))), 3) if m.any() else None,
        "within_25pct": round(float(np.mean(np.abs(ratio - 1) <= 0.25)), 3) if m.any() else None,
    }
