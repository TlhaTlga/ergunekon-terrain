"""
terrain/sources/imagery.py testleri.                                (paket: tests, modül: test_imagery)

İnternete çıkmadan deniyoruz: karoları biz üretiyoruz. Gri bir dünyanın bilinen bir enlem/boylamına kırmızı
bir kare koyuyoruz; uydu resmi ızgaraya oturtulduktan sonra kırmızı kare beklenen pikselde mi?
"""
import io
import math

import numpy as np
from PIL import Image

from terrain.sources import imagery as I


def test_mercator_dunya_ortasi_ve_kose():
    x, y = I.lonlat_to_px(0.0, 0.0, 0)
    assert (float(x), float(y)) == (128.0, 128.0)                  # zoom 0: tek karo, ortası (0°, 0°)
    x, y = I.lonlat_to_px(-180.0, 0.0, 1)
    assert float(x) == 0.0


def test_zoom_secimi_istenen_ayrintiya_yeter():
    z = I.pick_zoom(40.0, 1.0, 19)
    assert I.m_per_px(40.0, z) <= 1.0 < I.m_per_px(40.0, z - 1)
    assert I.pick_zoom(40.0, 0.01, 15) == 15                       # kaynağın sınırını aşmaz


def _fake_world(lon_t, lat_t, z):
    """Gri karolar; (lon_t, lat_t) noktasının etrafında 9×9 piksellik kırmızı kare."""
    tx, ty = I.lonlat_to_px(lon_t, lat_t, z)

    def fetch(url):
        zz, yy, xx = (int(v) for v in url.rsplit("/", 3)[1:])      # .../tile/{z}/{y}/{x}
        img = np.full((256, 256, 3), 120, np.uint8)
        c0, r0 = int(tx) - xx * 256, int(ty) - yy * 256
        rs, cs = slice(max(0, r0 - 4), max(0, r0 + 5)), slice(max(0, c0 - 4), max(0, c0 + 5))
        img[rs, cs] = (255, 0, 0)
        b = io.BytesIO(); Image.fromarray(img).save(b, "PNG"); return b.getvalue()
    return fetch


def test_uydu_resmi_izgaraya_dogru_oturur(tmp_path):
    lat0, lon0 = 40.0, 29.0
    k = 111320 * math.cos(math.radians(lat0))                      # 1° boylam kaç metre (bu enlemde)

    def to_lonlat(x, y):                                           # basit yerel izdüşüm: metre → derece
        return lon0 + np.asarray(x) / k, lat0 + np.asarray(y) / 110574

    # 2 km × 1 km'lik alan; kırmızı nokta alanın sol üstünden 500 m doğu, 300 m güney
    x_left, y_top, W, Hm = 0.0, 1000.0, 2000.0, 1000.0
    lon_t, lat_t = to_lonlat(500.0, 700.0)
    img, info = I.satellite_for_area("esri", to_lonlat, x_left, y_top, W, Hm, lat0, tmp_path,
                                     max_px=1000, min_m=2.0, fetch=_fake_world(lon_t, lat_t, 16))
    assert img.shape == (500, 1000, 3)                             # 2 m/piksel
    red = np.argwhere((img[..., 0] > 200) & (img[..., 1] < 80))
    cy, cx = red.mean(axis=0)
    assert abs(cx - 250) <= 2 and abs(cy - 150) <= 2               # 500 m / 2 = 250. sütun, 300 m / 2 = 150. satır
    assert info["source"] == "esri" and "Esri" in info["attribution"]


def test_karolar_onbellekten_okunur(tmp_path):
    calls = []
    fake = _fake_world(29.0, 40.0, 15)

    def counting(url):
        calls.append(url); return fake(url)

    args = ("esri", lambda x, y: (29 + np.asarray(x) / 85000, 40 + np.asarray(y) / 110574), 0, 500, 500, 500, 40, tmp_path)
    I.satellite_for_area(*args, max_px=200, min_m=2.5, fetch=counting)
    n = len(calls)
    I.satellite_for_area(*args, max_px=200, min_m=2.5, fetch=counting)
    assert n > 0 and len(calls) == n                               # ikinci sefer hiç indirmedi
