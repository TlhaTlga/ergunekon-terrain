"""
terrain/export.py testleri.                                           (paket: tests, modül: test_export)

Görüntüleyici sayıları resim dosyalarının içinde taşır (bkz. terrain/export.py). Burada şunu kontrol ediyoruz:
dosyaya yazdığımız sayıyı, tarayıcının yaptığı hesabın aynısıyla geri okuyunca aynı sayıyı buluyor muyuz?
"""
import json

import numpy as np
from PIL import Image

from terrain.export import export_vectors, export_viewer, pack16, to_cells

MCFG = {
    "classes": [[0, "gecilmez"], [0.25, "zor"], [0.5, "orta"], [0.75, "kolay"]],
    "profiles": {"yaya": {"class_scale": 0.25}, "arac": {}},
}


def test_pack16_iki_kanala_bolup_geri_birlestirir():
    v = np.array([0, 1, 255, 256, 12345, 65535])
    r, g = pack16(v)
    assert np.array_equal(r.astype(int) * 256 + g, v)          # tarayıcıdaki formül: R·256 + G


def test_pack16_sinir_disini_kirpar():
    r, g = pack16(np.array([-5.0, 70000.0]))
    assert list(r.astype(int) * 256 + g) == [0, 65535]


def _synthetic(rows=50, cols=70):
    """Eğik bir yamaç + bir tepe: gerçek veri gerekmeden dışa aktarımı denemek için."""
    y, x = np.mgrid[0:rows, 0:cols].astype(float)
    dem = 300 + 2.0 * x + 400 * np.exp(-((x - 50) ** 2 + (y - 20) ** 2) / 80)
    slope = np.zeros_like(dem) + 10
    shade = np.full(dem.shape, 0.7)
    lc = np.full(dem.shape, 10, dtype=np.uint8)
    foot = np.where(x < 5, 0.0, 0.85)                           # sol şerit geçilmez (su gibi)
    yaya = foot * 5.0
    arac = np.where(y == 25, 60.0, 12.5)                        # ortada bir yol
    return dem, slope, shade, lc, foot, yaya, arac


def test_disa_aktarim_degerleri_kayipsiz_geri_okunur(tmp_path, monkeypatch):
    import terrain.export as E
    monkeypatch.setattr(E, "classify", lambda sp, classes, scale=1.0: (sp > 0).astype(np.uint8))   # sınıflama ayrı test edildi
    dem, slope, shade, lc, foot, yaya, arac = _synthetic()
    meta = export_viewer(tmp_path, dem=dem, cell=30.0, slope=slope, shade=shade, landcover=lc, foot_surface=foot,
                         speed_yaya=yaya, speed_arac=arac, mcfg=MCFG,
                         bbox={"west": 1, "south": 2, "east": 3, "north": 4}, title="deneme")

    g1 = np.asarray(Image.open(tmp_path / "grid1.png").convert("RGB")).astype(int)
    g2 = np.asarray(Image.open(tmp_path / "grid2.png").convert("RGB")).astype(int)
    assert g1.shape[:2] == dem.shape

    # Tarayıcının (viewer.html) yaptığı hesap, birebir:
    z = (g1[..., 0] * 256 + g1[..., 1]) / 10 + meta["dem_min"]
    f = g1[..., 2] / 200
    car = (g2[..., 0] * 256 + g2[..., 1]) / 100
    assert np.abs(z - dem).max() <= 0.1                         # 10 cm hassasiyet (desimetre saklıyoruz)
    assert np.abs(f - foot).max() <= 0.003
    assert np.abs(car - arac).max() <= 0.006

    # meta.json gözlemciyi en yüksek noktaya koyar ve boyutları doğru yazar
    m = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    top = np.unravel_index(np.argmax(dem), dem.shape)
    assert (m["observer"]["row"], m["observer"]["col"]) == tuple(int(t) for t in top)
    assert m["full"] == {"rows": 50, "cols": 70, "cell_m": 30.0}
    assert m["title"] == "deneme"
    # künye: ne zaman, hangi kodla, hangi hız modeli ayarıyla (terrain/provenance.py)
    from terrain.provenance import config_digest
    assert m["provenance"]["mobility"] == config_digest(MCFG)
    assert len(m["provenance"]["code"]) == 12 and m["provenance"]["created"]
    for name in ("heights.png", "shade.jpg", "relief.jpg", "slope.jpg", "landcover.jpg",
                 "mob_yaya.jpg", "mob_arac.jpg", "layers.json"):
        assert (tmp_path / name).exists(), name


def test_hucre_koordinati_sol_ust_hucrenin_ortasi():
    # 10 m hücre, sol üst köşe (1000, 5000). Sol üst hücrenin ortası (1005, 4995) → (0, 0)
    p = to_cells(np.array([[1005.0, 4995.0], [1035.0, 4975.0]]), 1000.0, 5000.0, 10.0)
    assert np.allclose(p, [[0, 0], [3, 2]])


def test_yol_ve_bina_dosyalari(tmp_path):
    roads = [(np.array([[1005.0, 4995.0], [1095.0, 4995.0]]), 3),          # alanın içinde
             (np.array([[9000.0, 9000.0], [9100.0, 9000.0]]), 1)]          # tamamen dışında: atılır
    sq = np.array([[1020.0, 4980.0], [1040.0, 4980.0], [1040.0, 4960.0], [1020.0, 4980.0]])
    blds = [(sq, 9.0, "osm", True), (sq + [60.0, 0.0], 6.0, "ml", False)]
    n = export_vectors(tmp_path, 20, 20, 10.0, 1000.0, 5000.0, road_lines=roads, building_polys=blds)
    assert n == {"roads": 1, "buildings": 2}
    r = json.loads((tmp_path / "roads.json").read_text())
    assert r == [{"c": 3, "p": [[0.0, 0.0], [9.0, 0.0]]}]
    b = json.loads((tmp_path / "buildings.json").read_text())
    assert b[0]["h"] == 9.0 and len(b[0]["p"]) == 3                      # kapanış noktası tekrar yazılmaz
    assert b[0]["s"] == "osm" and b[0]["m"] == 1                         # kaynak ve "yükseklik ölçülmüş" işareti
    assert b[1]["s"] == "ml" and "m" not in b[1]                         # ML tahmini, yükseklik 6 m varsayım
