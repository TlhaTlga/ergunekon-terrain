"""
Kol (konvoy) modeli: tek bir araç değil, arka arkaya giden n araç.

NEDEN?
  A* bize TEK bir aracın süresini veriyor: kolun BAŞI hedefe ne zaman varır? Ama birlik, son araç (KUYRUK) da
  varınca hedefe ulaşmış sayılır. Şehir alanlarımızda araç rotası tipik olarak 2-3 km ve 3 dakika; 20 araçlık
  bir kol ise yaklaşık 1 km uzunluğunda. Yani kuyruk, baştan dakikalarca sonra varır; bu, yolculuğun kendisiyle
  aynı büyüklükte bir fark (docs/06, bölüm 6.10).

KOLUN UZUNLUĞU
  n araç, her biri `boy` metre, aralarında `aralık` metre boşluk. n araç arasında n − 1 boşluk vardır
  (son aracın arkasında boşluk yok):

      uzunluk = n × boy + (n − 1) × aralık          ör. 20 × 7 + 19 × 50 = 140 + 950 = 1.090 m

  Bir aracın ÖNÜNDEN arkasındakinin önüne kadar mesafeye "baştan başa mesafe" diyelim: d = boy + aralık (57 m).

MODELİN ANA VARSAYIMI: ARAÇLAR ARASI ZAMAN FARKI SABİT
  Bütün araçlar aynı yoldan, aynı yerlerde aynı hızla gider (aynı yokuşta aynı yavaşlar). O zaman her araç,
  önündekinin geçtiği HER noktadan aynı τ (tau) saniye sonra geçer. τ'yu "aralık, ortalama hızda ölçülür"
  diyerek tanımlıyoruz:

      ortalama hız  v̄ = rota uzunluğu / baş aracın süresi
      τ = d / v̄                                    ör. 57 m / 5,56 m/sn (20 km/sa) ≈ 10,3 sn

  Güzel bir sonucu var: zaman farkı sabitken MESAFE değişir. Yavaş bir yerde (yokuş, dar sokak) araçlar τ saniyede
  daha az yol aldıkları için birbirine yaklaşır; hızlı bir yerde açılır. Gerçek kollardaki "akordeon etkisinin"
  kaba bir hali. Gerçekte bundan da kötüsü olur: öndeki fren yapınca arkadakiler tepki süresi yüzünden daha çok
  yavaşlar ve dalga kolun sonuna doğru büyür. Bunu modellemiyoruz.

ÜÇ SONUÇ
  1. Kuyruk gecikmesi = (n − 1) × τ     son araç, ilk aracın her yere (n − 1)τ sonra varır.
  2. Bir noktayı işgal süresi = uzunluk / v̄
     İlk aracın önü noktaya geldiği andan son aracın ARKASI noktayı geçene kadar: (n − 1)τ + boy / v̄.
     (n − 1)(boy + aralık) + boy = n·boy + (n − 1)·aralık = uzunluk olduğu için bu tam olarak uzunluk / v̄.
     Bir köprü ya da darboğaz bu kadar süre kolun altında kalır.
  3. Gözlemcinin kolu gördüğü süre: aşağıda (görünürlük aralıklarının birleşimi).

GÖREVDEN GELEN İKİ EK (terrain/mission.py, config/missions.json)
  - Kısa mola: ör. 2 saatte bir 10 dk. Bütün kol aynı anda durur; baş da kuyruk da aynı molaları verir.
    Bu yüzden mola süresi başın varışına eklenir, kuyruk yine (n − 1)τ geriden gelir.
  - Ek pay: her 25 araç için geçiş süresine ör. 1 dk (FM 71-123). Kuyruğun varışına ve işgal süresine eklenir.
  Mola sırasında kol duruyor ama görünürlük hesabı bunu bilmiyor (duran kol daha uzun görünür). Şehir alanlarında
  rotalar dakikalar sürdüğü için mola hiç verilmiyor; uzun arazi rotalarında bu bir eksik.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..mission import extal_minutes, halt_seconds


def column_length(n: int, vehicle_m: float, gap_m: float) -> float:
    """Kolun ortalama hızdaki fiziksel uzunluğu (m): n × boy + (n − 1) × aralık."""
    return n * vehicle_m + max(0, n - 1) * gap_m


def visible_intervals(step_seconds: np.ndarray, visible_steps: np.ndarray) -> list[tuple[float, float]]:
    """
    Baş aracın gözlemciye görünür olduğu ZAMAN aralıkları: [(başlangıç sn, bitiş sn), ...].

    Rota adım adım ilerliyor; i. adım [t_i, t_i + süre_i] zaman aralığını kaplıyor (t_i = önceki adımların toplamı).
    Adımın vardığı hücre görünürse (route.py → exposure ile aynı kural) o zaman aralığı "görünür".
    Art arda görünür adımları tek aralıkta birleştiriyoruz: [0, 4] ve [4, 9] → [0, 9].
    """
    t = np.concatenate([[0.0], np.cumsum(step_seconds)])     # t[i] = i. adımın başladığı an
    out: list[tuple[float, float]] = []
    for i, v in enumerate(visible_steps):
        if not v:
            continue
        a, b = float(t[i]), float(t[i + 1])
        if out and out[-1][1] == a:                          # bir önceki görünür adımın hemen devamı
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def column_visible_seconds(intervals: list[tuple[float, float]], n: int, tau: float) -> float:
    """
    Kolun EN AZ BİR aracının görünür olduğu toplam süre (sn).

    Baş araç [a, b] aralığında görünürse, k. araç aynı yerden k·τ sonra geçtiği için [a + kτ, b + kτ]'da görünür.
    Gözlemci için önemli olan "kolda görünen bir şey var mı?": bütün bu aralıkların BİRLEŞİMİNİN uzunluğu.
    Toplamları değil: iki araç aynı anda görünüyorsa o saniyeleri iki kez saymayız.

    Birleşim nasıl bulunur? (klasik "aralık birleştirme" algoritması)
      1. Bütün aralıkları başlangıçlarına göre sırala.
      2. Soldan sağa yürü; sıradaki aralık eldekiyle çakışıyorsa (başı, eldekinin sonundan önce) eldekini uzat,
         çakışmıyorsa eldekini bitir (uzunluğunu toplama ekle) ve yenisine geç.
    Örnek: tek aralık [0, 10], 3 araç, τ = 4 → [0,10], [4,14], [8,18] → hepsi çakışır → [0, 18] → 18 sn.
           τ = 20 olsaydı [0,10], [20,30], [40,50] → çakışma yok → 30 sn (her araç ayrı ayrı görünür).
    """
    if not intervals or n <= 0:
        return 0.0
    allv = sorted((a + k * tau, b + k * tau) for k in range(n) for a, b in intervals)
    total, (ca, cb) = 0.0, allv[0]
    for a, b in allv[1:]:
        if a <= cb:                       # çakışıyor ya da uç uca değiyor: eldekini uzat
            cb = max(cb, b)
        else:                             # boşluk var: eldekini kapat
            total += cb - ca
            ca, cb = a, b
    return total + (cb - ca)


@dataclass
class Convoy:
    length_m: float          # kol uzunluğu (ortalama hızda)
    tau_s: float             # ardışık iki aracın aynı noktadan geçişi arasındaki süre
    move_s: float            # baş aracın yürüyüş süresi (A*'ın bulduğu, molasız)
    halts_s: float           # yoldaki molaların toplamı
    extal_s: float           # ek pay (her 25 araç için)
    head_s: float            # baş aracın varışı = yürüyüş + molalar
    tail_s: float            # son aracın varışı = baş + (n − 1)τ + ek pay
    occupy_s: float          # kolun bir noktayı işgal süresi (uzunluk / ortalama hız)
    visible_head_s: float    # baş araç gözlemciye ne kadar görünür
    visible_column_s: float  # kolun en az bir aracı ne kadar görünür


def convoy(route_seconds: float, route_length_m: float, n: int, vehicle_m: float, gap_m: float,
           intervals: list[tuple[float, float]] | None = None, halt: dict | None = None,
           extal_per_25_min: float = 0.0) -> Convoy:
    """
    Tek aracın rotasından kolun varış, işgal ve görünürlük sürelerini hesapla (formüller dosya başında).
    halt: {"her_dk": 120, "sure_dk": 10} gibi mola kuralı ya da None. extal_per_25_min: her 25 araç için ek pay (dk).
    """
    vbar = route_length_m / route_seconds if route_seconds > 0 else 0.0      # ortalama hız (m/sn), molasız
    L = column_length(n, vehicle_m, gap_m)
    tau = (vehicle_m + gap_m) / vbar if vbar > 0 else 0.0
    iv = intervals or []
    halts = halt_seconds(route_seconds, halt["her_dk"], halt["sure_dk"]) if halt else 0.0
    extal = extal_minutes(n, extal_per_25_min) * 60 if n > 1 else 0.0
    head = route_seconds + halts
    return Convoy(length_m=L, tau_s=tau, move_s=route_seconds, halts_s=halts, extal_s=extal,
                  head_s=head, tail_s=head + max(0, n - 1) * tau + extal,
                  occupy_s=(L / vbar if vbar > 0 else 0.0) + extal,
                  visible_head_s=sum(b - a for a, b in iv),
                  visible_column_s=column_visible_seconds(iv, n, tau))


def march_table(pts: np.ndarray, step_seconds: np.ndarray, cell: float, n: int, vehicle_m: float, gap_m: float,
                cp_every_m: float = 1000.0, halt: dict | None = None, extal_per_25_min: float = 0.0) -> list[dict]:
    """
    YÜRÜYÜŞ ÇİZELGESİ (march table): askeri yürüyüş planının standart tablosu. Her satır bir noktadır:
      SP (Start Point, çıkış noktası) → CP1, CP2 … (Checkpoint, kontrol noktaları) → RP (Release Point, dağılma noktası)
    ve her noktaya kolun BAŞI ile KUYRUĞU kaçıncı saniyede varır, o noktadan geçiş ne kadar sürer.

    Doktrinde CP'ler kolay tanınan arazi noktalarına (kavşak, köprü) konur. Biz rotayı henüz böyle yorumlamıyoruz:
    CP'ler rota boyunca her cp_every_m metrede bir otomatik konur (VARSAYIM; ekranda da öyle yazar).

    Hesap (bu dosyanın başındaki kol formülleriyle aynı):
      d_i    = rota boyunca birikimli mesafe (m): √(Δsatır² + Δsütun²) × hücre      (cut_positions ile aynı kural)
      t_i    = baş aracın o noktaya kadarki hareket süresi (sn) = adım sürelerinin toplamı
      CP tam bir adımın ORTASINA düşebilir: zaman o adımın içinde doğrusal ara değerle bulunur,
               t = t_i + (D − d_i) / (d_{i+1} − d_i) × adım süresi
      baş    = t + mola(t)          mola(t) = halt_seconds(t, …): t'ye kadar verilen molaların toplamı
      τ      = (araç boyu + aralık) / ortalama hız          ortalama hız = toplam mesafe / toplam hareket süresi
      geçiş  = (n − 1)·τ + ek pay       (pass time: kolun bir noktadan geçmesi; kuyruk = baş + geçiş)
    pts: (N, 2) satır, sütun; step_seconds: N − 1 adım süresi. Dönüş: satırlar; i, f = noktanın rotadaki yeri
    (i. adımın f kesrinde), çizim için.
    """
    pts = np.asarray(pts, dtype=float)
    st = np.asarray(step_seconds, dtype=float)
    d = np.diff(pts, axis=0)
    seg = np.sqrt(d[:, 0] * d[:, 0] + d[:, 1] * d[:, 1]) * cell
    cum_m = np.concatenate([[0.0], np.cumsum(seg)])
    cum_s = np.concatenate([[0.0], np.cumsum(st)])
    total_m, total_s = float(cum_m[-1]), float(cum_s[-1])
    tau = (vehicle_m + gap_m) / (total_m / total_s) if total_m > 0 and total_s > 0 else 0.0
    extal = extal_minutes(n, extal_per_25_min) * 60 if n > 1 else 0.0
    pass_s = max(0, n - 1) * tau + extal

    def row(name, along, i, f):
        t = float(cum_s[i] + f * st[i]) if i < len(st) else float(cum_s[i])
        head = t + (halt_seconds(t, halt["her_dk"], halt["sure_dk"]) if halt else 0.0)
        return {"name": name, "along_m": float(along), "move_s": t, "head_s": head, "tail_s": head + pass_s,
                "pass_s": pass_s, "i": int(i), "f": float(f)}

    rows = [row("SP", 0.0, 0, 0.0)]
    k = 1
    while cp_every_m > 0 and k * cp_every_m < total_m:
        D = k * cp_every_m
        i = int(np.searchsorted(cum_m, D, side="right")) - 1      # D'nin düştüğü adım: cum_m[i] ≤ D < cum_m[i+1]
        rows.append(row(f"CP{k}", D, i, (D - cum_m[i]) / seg[i]))
        k += 1
    rows.append(row("RP", total_m, len(pts) - 1, 0.0))
    return rows


# ---- AKORDEON ETKİSİ: IDM ile kol simülasyonu ----
# Basit kol modeli (yukarıda) her aracı baş aracın τ sn gecikmeli KOPYASI sayar: kol hiç esnemez. Gerçekte öndeki araç
# yokuşta ya da dönemeçte yavaşlayınca arkadaki bunu biraz geç görür, sert fren yapar; sonra yeniden hızlanır. Bu dalga
# kolun sonuna doğru büyür: aralıklar daralıp açılır (akordeon), kuyruk hesaptan GEÇ varır. Doktrindeki "ek pay"
# (25 araçta 1 dk) tam da bunun için konmuş bir emniyet payı.
#
# MODEL: IDM (Intelligent Driver Model; Treiber, Hennecke, Helbing 2000, Physical Review E 62, 1805). Her araç her an:
#   ivme = a · [ 1 − (v / v0)^δ − (s* / s)² ]
#   s*   = s0 + max(0, v·T + v·Δv / (2·√(a·b)))
#     v  = aracın hızı, v0 = istediği hız, s = önündeki araçla tampon arası boşluk, Δv = v − öndekinin hızı
#   1. terim "istediğim hıza çık", 2. terim "istediğim hıza yaklaştıkça hızlanmayı bırak",
#   3. terim "önümdeki araca istediğim mesafeden (s*) yakınsam fren yap; ona hızla yaklaşıyorsam (Δv > 0) daha sert".
# Baş aracın önünde araç yok: yalnız rotanın hız profilini (v0 = o yerdeki hız) izler, ama artık anında değil a ivmesiyle
# hızlanır. Arkadakilerin v0'ı yetişme hızıdır: k × rotanın hızı (aralık açılınca kapatabilsinler; aşağıda).
# T (zaman aralığı) doktrindeki aralıktan türetilir: ortalama hızda dengedeki boşluk TAM aralık_m olsun diye
#   denge: s = (s0 + v·T) / √(1 − (v / v0)^δ)  →  T = (aralık · √(1 − k^−δ) − s0) / v̄
ACC = {
    "a":     {"deger": 0.7, "kaynak": "varsayım: IDM kitap değeri otomobil için 1,0 m/sn² (Treiber ve Kesting, Traffic Flow Dynamics, 2013); ağır askeri araç için daha düşük alındı"},
    "b":     {"deger": 1.5, "kaynak": "IDM kitap değeri, rahat fren 1,5 m/sn² (Treiber ve Kesting, 2013)"},
    "delta": {"deger": 4,   "kaynak": "IDM kitap değeri δ = 4 (Treiber ve Kesting, 2013)"},
    "s0":    {"deger": 2.0, "kaynak": "IDM kitap değeri, durunca bırakılan en az boşluk 2 m (Treiber ve Kesting, 2013)"},
    "k":     {"deger": 1.2, "kaynak": "varsayım: yetişme hızı yürüyüş hızının %20 fazlası (yürüyüş emirlerinde 'catch-up speed' verilir; değer birliğe göre değişir)"},
    "b_max": {"deger": 8.0, "kaynak": "varsayım: fiziksel fren sınırı ≈ 0,8 g"},
}


def accordion(pts: np.ndarray, step_seconds: np.ndarray, cell: float, n: int, vehicle_m: float, gap_m: float,
              halt: dict | None = None, dt: float = 0.5, rec_s: float = 1.0, params: dict | None = None) -> dict:
    """
    Kolu IDM ile adım adım (dt sn) yürüt. Rota hız profili: her adımın hızı = uzunluğu / süresi (tempo dahil).
    Çıkış: araç j, SP'den j·τ sn sonra VE öndeki araç SP'den aralık_m uzaklaştıktan sonra çıkar.
    Mola: baş aracın hareket süresi her E dk'ya ulaşınca BÜTÜN kol H dk durur, sonra hepsi sıfırdan hızlanır.
    Dönüş: frames (kayıt × araç; rota boyunca metre; −1 = henüz çıkmadı, toplam+1 = vardı), varış saatleri,
    gözlenen en küçük boşluk, en uzun kol boyu ve parametreler.
    """
    P = {k: v["deger"] for k, v in (params or ACC).items()}
    a, b, delta, s0, kf, bmax = P["a"], P["b"], P["delta"], P["s0"], P["k"], P["b_max"]
    pts = np.asarray(pts, dtype=float)
    st = np.asarray(step_seconds, dtype=float)
    d = np.diff(pts, axis=0)
    seg = np.sqrt(d[:, 0] * d[:, 0] + d[:, 1] * d[:, 1]) * cell
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total, total_s = float(cum[-1]), float(np.cumsum(st)[-1])   # sırayla toplam (JS ile aynı; np.sum ikili toplar)
    vseg = np.where(seg > 0, seg / np.where(st > 0, st, 1.0), np.inf)    # her adımın hızı (m/sn)
    vbar = total / total_s
    tau = (vehicle_m + gap_m) / vbar
    if delta != 4:
        raise ValueError("Bu uygulama δ = 4 varsayar (hız terimi (v/v0)² · (v/v0)² diye hesaplanır)")
    k4 = kf * kf * kf * kf                              # k^δ; pow yerine çarpma: Python ve JS'te bit bit aynı sonuç
    T = max(0.1, (gap_m * math.sqrt(1 - 1 / k4) - s0) / vbar)
    sqab = math.sqrt(a * b)
    E, H = (halt["her_dk"] * 60, halt["sure_dk"] * 60) if halt and halt.get("her_dk") else (math.inf, 0.0)
    x, v = np.zeros(n), np.zeros(n)
    state = np.zeros(n, dtype=int)                    # 0 SP'de bekliyor, 1 yolda, 2 vardı
    arrive = np.full(n, np.nan)
    t = mv = 0.0
    halt_until, next_halt = -1.0, E
    every = max(1, round(rec_s / dt))
    frames = [np.full(n, -1.0)]
    min_gap, max_len, k = math.inf, 0.0, 0
    limit = 10 * (total_s + n * tau) + (total_s / E + 2) * H * 2 if E < math.inf else 10 * (total_s + n * tau)
    nseg = len(seg)
    while state.min() < 2 and t < limit:
        halted = t < halt_until
        if not halted:
            w = np.flatnonzero(state == 0)
            if len(w):                                  # sıradaki aracı SP'den çıkar (en fazla biri)
                j = int(w[0])
                if t >= j * tau - 1e-9 and (j == 0 or state[j - 1] == 2 or x[j - 1] - vehicle_m >= gap_m):
                    state[j] = 1
                    v0s = float(vseg[0])
                    v[j] = v0s if j == 0 or state[j - 1] != 1 else min(v0s, float(v[j - 1]))
            mov = state == 1
            idx = np.clip(np.searchsorted(cum, x, side="right") - 1, 0, nseg - 1)
            v0 = vseg[idx] * np.where(np.arange(n) == 0, 1.0, kf)        # baş: rota hızı; diğerleri: yetişme hızı
            r = v / v0
            r2 = r * r
            acc = a * (1 - r2 * r2)                     # δ = 4: (v/v0)^4 = (r²)²
            pair = (state[:-1] == 1) & (state[1:] == 1)                  # önündeki araç da yolda
            g = x[:-1] - x[1:] - vehicle_m
            dv = v[1:] - v[:-1]
            ss = s0 + np.maximum(0.0, v[1:] * T + v[1:] * dv / (2 * sqab))
            sg = np.maximum(g, 0.1)
            q = ss / sg
            acc[1:] = np.where(pair, acc[1:] - a * q * q, acc[1:])
            acc = np.maximum(acc, -bmax)
            if pair.any():
                min_gap = min(min_gap, float(g[pair].min()))
            vn = np.maximum(0.0, v + acc * dt)
            x = np.where(mov, x + (v + vn) / 2 * dt, x)
            v = np.where(mov, vn, v)
            done = mov & (x >= total)
            arrive[done] = t + dt
            state[done] = 2
            x[done] = total
            if mov.any():
                on = np.flatnonzero(state == 1)
                if len(on) > 1:
                    max_len = max(max_len, float(x[on[0]] - x[on[-1]] + vehicle_m))
            if state[0] == 1 or done[0]:
                mv += dt
                if mv >= next_halt and state[0] == 1:  # baş aracın hareket süresi mola zamanına geldi: kol durur
                    halt_until, next_halt = t + dt + H, next_halt + E
                    v = np.zeros(n)
        t += dt
        k += 1
        if k % every == 0:
            frames.append(np.where(state == 1, x, np.where(state == 0, -1.0, total + 1)))
    return {"frames": np.array(frames), "rec_s": every * dt, "arrive": arrive, "head_s": float(arrive[0]),
            "tail_s": float(arrive[-1]), "tau": tau, "T": T, "min_gap_m": min_gap, "max_len_m": max_len,
            "total_m": total, "end_s": t}
