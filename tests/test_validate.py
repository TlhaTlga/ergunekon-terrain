"""
Doğrulama kodunun kendisini doğrulamak: cevabını bildiğimiz sahte GPS izleri üretip
ölçümün o cevabı bulup bulmadığına bakıyoruz.
"""
import numpy as np
import pytest

from terrain.analysis import validate as V
from terrain.analysis.route import costs_from, edge_times, tobler_signed_kmh
from terrain.sources.gpstraces import parse_gpx


def walker(speed_kmh, n=600, dt=5.0, noise=0.0, seed=0):
    """Doğuya düz yürüyen biri: sabit hız, isteğe bağlı GPS gürültüsü (m)."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) * dt
    x = 1000 + t * speed_kmh / 3.6 + rng.normal(0, noise, n)
    y = -1000 + rng.normal(0, noise, n)
    return x, y, t


def test_parca_hizi_gercek_hizi_bulur():
    x, y, t = walker(4.0)
    seg = V.segments(x, y, t)
    sp = [L / d * 3.6 for _, _, L, d in seg]
    assert np.median(sp) == pytest.approx(4.0, rel=0.02)


def test_gps_gurultusu_hizi_sisirmez():
    x, y, t = walker(4.0, dt=1.0, n=3000, noise=4.0)       # 1 sn örnek, 4 m gürültü: adım toplamı yanıltırdı
    seg = V.segments(x, y, t)
    sp = [L / d * 3.6 for _, _, L, d in seg]
    assert np.median(sp) == pytest.approx(4.0, rel=0.08)


def test_ayni_saniyedeki_noktalar_kopma_sayilmaz():
    # saniyede 4 nokta, zaman tam saniyeye yuvarlanmış (OSM'deki gerçek durum)
    x, y, t = walker(4.0, n=2400, dt=0.25)
    seg = V.segments(x, y, np.floor(t))
    sp = [L / d * 3.6 for _, _, L, d in seg]
    assert len(seg) > 5 and np.median(sp) == pytest.approx(4.0, rel=0.05)


def test_sinyal_kopmasi_parcayi_boler():
    x, y, t = walker(4.0, n=200)
    t[100:] += 600                                          # 10 dakikalık boşluk
    seg = V.segments(x, y, t)
    assert all(not (a < 100 <= b) for a, b, _, _ in seg)    # hiçbir parça boşluğun üstünden geçmez


def _grid_and_tracks(factor):
    """Düz bir arazi; yürüyüşçü modelin hızının `factor` katıyla yürüyor."""
    h, w = 40, 400
    dem = np.zeros((h, w), np.float32)
    surface = np.full((h, w), 0.8, np.float32)
    car = np.full((h, w), 20.0, np.float32)
    roads = np.zeros((h, w), np.uint8)
    lc = np.full((h, w), 30, np.uint8)
    v = 0.8 * float(tobler_signed_kmh(np.array(0.0))) * factor
    tracks = []
    for k in range(4):
        x, y, t = walker(v, n=1500, seed=k)
        x = x - 900
        y = y + 1000 - 15 - 30 * (5 + 5 * k)
        tracks.append({"x": x, "y": y, "t": t, "row": np.floor(-y / 30).astype(int), "col": np.floor(x / 30).astype(int)})
    return dem, surface, car, roads, lc, tracks


def test_model_sapmasini_olcer():
    dem, surface, car, roads, lc, tracks = _grid_and_tracks(0.8)   # gerçek insanlar modelden %20 yavaş
    seg = V.gps_segments(tracks, dem, surface, car, roads, lc)
    rep, ok, _ = V.walking_report(seg, V.classify_tracks(seg))
    assert rep["median_ratio"] == pytest.approx(0.8, rel=0.03)
    # model süresi = gerçek süre × 0,8  →  (model − gerçek) / gerçek = −0,2: model fazla iyimser
    assert rep["track_time_bias_median"] == pytest.approx(-0.2, abs=0.03)


def test_iz_turu_hiza_gore_ayrilir():
    seg = {"track": np.array([0, 0, 1, 1, 2, 2]), "speed": np.array([4, 5, 40, 60, 12, 14.0])}
    assert V.classify_tracks(seg) == {0: "yaya", 1: "arac", 2: "belirsiz"}


def test_osrm_raporu():
    model = np.array([[np.nan, 600.0], [1200.0, np.nan]])
    osrm = np.array([[np.nan, 500.0], [1500.0, np.nan]])
    rep = V.osrm_report(model, osrm)
    assert rep["pairs"] == 2 and rep["within_25pct"] == 1.0


def test_gpx_okuma_sadece_zamanli_noktalar():
    gpx = """<?xml version="1.0"?><gpx version="1.0" xmlns="http://www.topografix.com/GPX/1/0">
    <trk><trkseg><trkpt lat="40.1" lon="29.1"><time>2019-06-26T14:27:58Z</time></trkpt>
    <trkpt lat="40.1001" lon="29.1002"><time>2019-06-26T14:28:03Z</time></trkpt></trkseg></trk>
    <trk><trkseg><trkpt lat="40.2" lon="29.2"/><trkpt lat="40.3" lon="29.3"/></trkseg></trk></gpx>"""
    tracks, total = parse_gpx(gpx)
    assert total == 4 and len(tracks) == 1 and tracks[0][1][2] - tracks[0][0][2] == 5


def test_tek_kaynaktan_butun_hucrelere_sure():
    speed = np.full((10, 10), 3.6, np.float32)                     # 1 m/sn
    g, _ = costs_from(edge_times(30.0, speed), (0, 0))
    assert g[0, 9] == pytest.approx(270.0) and g[9, 9] == pytest.approx(270.0 * np.sqrt(2))


# ---- Hareket süresi (duruşlar çıkarılmış; validate.moving_duration) ----
def drive_with_stop(stop_s=60, v_kmh=36.0, jitter=2.0, seed=0):
    """Saniyede bir nokta: 300 m sabit hızla git, stop_s saniye dur (GPS yerinde titrer), 300 m daha git."""
    rng = np.random.default_rng(seed)
    v = v_kmh / 3.6
    x1 = np.arange(0, 300, v)
    xs = np.r_[x1, 300 + rng.normal(0, jitter, stop_s), 300 + v + np.arange(0, 300, v)]
    return xs, np.zeros_like(xs), np.arange(xs.size, dtype=float)


def test_sabit_hizda_hareket_suresi_toplam_sureye_esit():
    x = np.arange(0, 600, 10.0)                              # 10 m/sn, durma yok
    t = np.arange(x.size, dtype=float)
    assert V.moving_duration(x, np.zeros_like(x), t, 0, x.size - 1) == pytest.approx(t[-1], rel=0.01)


def test_durus_hareket_suresinden_cikar_gps_titremesi_hareket_sayilmaz():
    x, y, t = drive_with_stop(stop_s=60)
    total, moving = t[-1], V.moving_duration(x, y, t, 0, x.size - 1)
    # Gerçek hareket süresi: 600 m / 10 m/sn = 60 sn. Toplam ~121 sn. Duran araçtaki ±2 m'lik titreme hareket sayılmamalı.
    assert total > 115
    assert moving == pytest.approx(60, abs=6)


def test_hic_hareket_yoksa_nan():
    rng = np.random.default_rng(1)
    x = 50 + rng.normal(0, 2, 120)                            # 2 dk boyunca yerinde
    t = np.arange(x.size, dtype=float)
    assert np.isnan(V.moving_duration(x, np.zeros_like(x), t, 0, x.size - 1))
