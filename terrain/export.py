"""
Görüntüleyici dosyaları: katmanları tarayıcının açabileceği resimlere çevirmek.   (paket: terrain, modül: export)

NEDEN RESİM?
  Tarayıcı PNG ve JPG'yi kendisi açar; ek kütüphane gerekmez. Bir PNG pikselinde üç renk kanalı vardır
  (kırmızı R, yeşil G, mavi B), her biri 0–255 arası bir tam sayı tutar. Sayısal veriyi bu kanallara
  yerleştirip "resim" diye gönderiyoruz; tarayıcı tarafında (engine.js) geri sayıya çeviriyoruz.

  PNG kayıpsızdır: koyduğumuz sayıyı aynen geri alırız. JPG kayıplıdır (sıkıştırırken renkleri biraz
  bozar); o yüzden JPG'yi sadece GÖZE gösterilen renkli katmanlarda kullanıyoruz, hesapta asla.

YÜKSEKLİK NASIL SIĞIYOR?
  Bir kanal 0–255 tutar; Türkiye'de yükseklik 0–5137 m. İki kanalı birleştirince 0–65535 olur (16 bit):
      değer = R × 256 + G
  Yüksekliği desimetre (10 cm) cinsinden, alanın en alçak noktasından itibaren yazıyoruz:
      değer = (yükseklik − en_alçak) × 10        → 6553 m'ye kadar yükseklik farkı, 10 cm hassasiyet
  Örnek: en alçak 82 m, nokta 1234,5 m → (1234,5 − 82) × 10 = 11525 → R = 45, G = 5 (45 × 256 + 5 = 11525).

ÜRETİLEN DOSYALAR (bir klasöre)
  meta.json     boyutlar, en alçak/en yüksek, varsayılan gözlemci, alanın koordinatları, künye (provenance)
  grid1.png     R,G = yükseklik · B = yaya zemin çarpanı × 200           (hesap için, 30 m, kayıpsız)
  grid2.png     R,G = araç hızı × 100 (km/sa) · B = ESA WorldCover sınıfı, bina hücresi 255 (pusu analizinin
                örtü katmanı bundan çıkar: analysis/ambush.py → cover_raster)                 (hesap için, kayıpsız)
  heights.png   R,G = yükseklik, seyreltilmiş                          (3D yüzeyin şekli için)
  shade.jpg     gölgelendirme; tarayıcı görüş alanını bunun üstüne boyar
  relief.jpg, slope.jpg, landcover.jpg, mob_yaya.jpg, mob_arac.jpg    (gösterilecek renkli katmanlar)
  layers.json   sınıfların yüzdeleri (lejant için)
  uydu.jpg      uydu fotoğrafı, ızgaranın kapsadığı dikdörtgene oturtulmuş (indirilebildiyse)
  roads.json    yol çizgileri, hücre koordinatında (3D'de çizmek için)
  buildings.json bina tabanları, hücre koordinatında (iki modda da; sürüm 11'den beri). Her bina:
                 h = yükseklik (m), s = kaynak türü ("osm" | "ml" | "diger"), m = 1 ise yükseklik ölçülmüş
                 (yoksa 6 m tahmin), p = taban köşeleri
  roadnet.json  araç için yol ağı grafı (yalnız şehir modu; analysis/roadnet.py → RoadNet.to_json):
                 rc = düğümlerin [satır, sütun, ...] koordinatı, z = yükseklikleri, e = [u, v, uzunluk_m, hız_kmh, ...]
                 kenarları. Kenarlar YÖNLÜ: tek yönlü yolda yalnız gidiş yönü var. ow = tek yönlü yoldan gelen
                 kenarların sırası (görev "tek yön kuralına uyma" derse tersleri eklenir), off / off2 = ana parça
                 dışındaki düğümler (kural açık / kapalı).

HÜCRE KOORDİNATI
  roads.json ve buildings.json'daki noktalar (sütun, satır) olarak yazılır, ondalıklı: (0, 0) sol üst
  hücrenin ORTASI. Tarayıcı zaten her şeyi hücre numarasıyla konumlandırıyor; UTM metreyi göndermeye gerek yok.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from matplotlib import colormaps
from matplotlib.colors import LinearSegmentedColormap, to_rgb
from PIL import Image

from .analysis.mobility import CLASS_COLORS, CLASS_TR, classify
from .provenance import stamp

FORMAT_VERSION = 11         # dosya düzeni değişince artır: servis eski sürümle hazırlanmış alanları yeniden hazırlar
                            # 11: arazi modunda da binalar (buildings.json, meta.buildings)
MESH_MAX = 600              # 3D yüzey en fazla bu kadar nokta genişliğinde (daha fazlası tarayıcıyı yavaşlatır)

# Arazi örtüsü renkleri (ESA WorldCover sınıf kodu → Türkçe ad, renk)
LANDCOVER = {10: ("Ağaç örtüsü", "#2f6b2f"), 20: ("Çalılık", "#d9a13a"), 30: ("Çayır", "#d8d36a"),
             40: ("Tarım", "#c98fc9"), 50: ("Yapılaşmış", "#c0392b"), 60: ("Çıplak / seyrek", "#a9a49a"),
             70: ("Kar", "#f0f0f0"), 80: ("Su", "#2f6fb5"), 90: ("Sulak alan", "#2a8f95"),
             95: ("Mangrov", "#3a9a6a"), 100: ("Yosun / liken", "#c9d6a4")}

# Kabartma katmanının renkleri: alçaktan yükseğe (ova yeşili → dağ grisi)
RELIEF = LinearSegmentedColormap.from_list("relief", ["#4e7048", "#3c5834", "#665f42", "#807056", "#969088", "#d6d4ce"])


def pack16(value: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """0–65535 arası tam sayıyı iki kanala böl: üst bayt (R) ve alt bayt (G)."""
    v = np.clip(np.rint(value), 0, 65535).astype(np.uint16)
    return (v >> 8).astype(np.uint8), (v & 255).astype(np.uint8)


def blend(codes: np.ndarray, palette: dict, shade: np.ndarray, alpha: float = 0.8) -> tuple[np.ndarray, dict]:
    """
    Sınıf haritasını gölgelendirmenin üstüne renklendir. Gölge karışınca dağlar renkli haritada da "kabarık" görünür.
    Dönüş: (RGB resim 0–255, sınıf başına alan payı).
    """
    rgb = np.zeros(codes.shape + (3,), np.float32)
    share = {}
    for k, (_, color) in palette.items():
        m = codes == k
        if m.any():
            rgb[m] = to_rgb(color)
            share[k] = float(m.mean())
    s = shade[..., None]
    out = rgb * alpha * (0.55 + 0.45 * s) + (1 - alpha) * s
    return np.clip(out * 255, 0, 255).astype(np.uint8), share


def _save(img: np.ndarray, path: Path, quality: int = 88) -> None:
    mode = "L" if img.ndim == 2 else "RGB"
    if path.suffix == ".png":
        Image.fromarray(img, mode).save(path, optimize=True)
    else:
        Image.fromarray(img, mode).save(path, quality=quality)


def to_cells(xy: np.ndarray, x_left: float, y_top: float, cell: float) -> np.ndarray:
    """UTM metre (x, y) → ondalıklı (sütun, satır). (0, 0) = sol üst hücrenin ortası."""
    return np.column_stack([(xy[:, 0] - x_left) / cell - 0.5, (y_top - xy[:, 1]) / cell - 0.5])


def _inside(pts: np.ndarray, rows: int, cols: int, margin: float = 2) -> bool:
    """Çizginin/çokgenin en az bir noktası alanın içinde mi (alan dışında kalanları atmak için)."""
    return bool(((pts[:, 0] > -margin) & (pts[:, 0] < cols + margin) &
                 (pts[:, 1] > -margin) & (pts[:, 1] < rows + margin)).any())


def export_vectors(out_dir: Path, rows: int, cols: int, cell: float, x_left: float, y_top: float,
                   road_lines=None, building_polys=None) -> dict:
    """Yolları ve binaları JSON olarak yaz. Dönüş: kaç tane yazıldığı."""
    counts = {"roads": 0, "buildings": 0}
    if road_lines is not None:
        out = []
        for xy, code in road_lines:
            p = to_cells(xy, x_left, y_top, cell)
            if _inside(p, rows, cols):
                out.append({"c": int(code), "p": np.round(p, 2).tolist()})
        (out_dir / "roads.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
        counts["roads"] = len(out)
    if building_polys is not None:
        out = []
        for xy, h, kind, measured in building_polys:
            p = to_cells(xy, x_left, y_top, cell)
            if _inside(p, rows, cols, margin=0):
                b = {"h": round(float(h), 1), "s": kind, "p": np.round(p[:-1], 2).tolist()}   # son nokta = ilk, tekrarlama
                if measured:
                    b["m"] = 1
                out.append(b)
        (out_dir / "buildings.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
        counts["buildings"] = len(out)
    return counts


def export_viewer(out_dir: Path, *, dem: np.ndarray, cell: float, slope: np.ndarray, shade: np.ndarray,
                  landcover: np.ndarray, foot_surface: np.ndarray, speed_yaya: np.ndarray, speed_arac: np.ndarray,
                  mcfg: dict, bbox: dict, title: str, mode: str = "arazi", satellite: np.ndarray | None = None,
                  satellite_info: dict | None = None, vectors: dict | None = None,
                  building_stats: dict | None = None, buildings: np.ndarray | None = None,
                  provenance: dict | None = None) -> dict:
    """Görüntüleyicinin bütün dosyalarını out_dir'e yaz. Dönüş: meta.json'un içeriği."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, cols = dem.shape
    valid = np.isfinite(dem)
    zmin, zmax = float(np.nanmin(dem)), float(np.nanmax(dem))
    z = np.where(valid, dem, zmin)                         # boş hücre (çok nadir): en alçak değerle doldur
    sh = np.nan_to_num(shade, nan=0.5).astype(np.float32)

    # 1) Hesap katmanları (kayıpsız PNG)
    r, g = pack16((z - zmin) * 10)
    fq = np.clip(np.rint(np.nan_to_num(foot_surface) * 200), 0, 255).astype(np.uint8)  # 0..1 → 0..200
    _save(np.dstack([r, g, fq]), out_dir / "grid1.png")
    cr, cg = pack16(np.nan_to_num(speed_arac) * 100)       # 0,01 km/sa hassasiyet
    # B kanalı: arazi örtüsü sınıfı (WorldCover kodları 10…100 bir bayta sığar), bina hücresi 255. Örtüyü (bitki /
    # yapı) tarayıcı threats.json'daki sınıflarla kendisi hesaplar: eşikler değişince alanı yeniden hazırlamak gerekmez.
    lcb = np.nan_to_num(landcover).astype(np.uint8)
    if buildings is not None:
        lcb = np.where(buildings, 255, lcb).astype(np.uint8)
    _save(np.dstack([cr, cg, lcb]), out_dir / "grid2.png")

    # 2) 3D yüzey: büyük alanlarda her `step` hücreden birini al (seyreltme)
    step = max(1, math.ceil(max(rows, cols) / MESH_MAX))
    zm = z[::step, ::step]
    mr, mg = pack16((zm - zmin) * 10)
    _save(np.dstack([mr, mg, np.zeros_like(mr)]), out_dir / "heights.png")

    # 3) Göze gösterilen katmanlar (JPG)
    _save(np.clip(sh * 255, 0, 255).astype(np.uint8), out_dir / "shade.jpg", 90)
    t = (z - zmin) / max(zmax - zmin, 1.0)                 # 0 (en alçak) .. 1 (en yüksek)
    relief = RELIEF(t)[..., :3] * (0.35 + 0.65 * sh[..., None])
    _save((relief * 255).astype(np.uint8), out_dir / "relief.jpg")
    _save((colormaps["magma"](np.clip(np.nan_to_num(slope) / 45, 0, 1))[..., :3] * 255).astype(np.uint8),
          out_dir / "slope.jpg")
    img, lshare = blend(landcover, LANDCOVER, sh)
    _save(img, out_dir / "landcover.jpg")
    pal = {i: (CLASS_TR[i], CLASS_COLORS[i]) for i in range(5)}
    shares = {"landcover": {LANDCOVER[k][0]: [LANDCOVER[k][1], round(v, 4)]
                            for k, v in sorted(lshare.items(), key=lambda x: -x[1])}}
    for key, sp in (("yaya", speed_yaya), ("arac", speed_arac)):
        p = mcfg["profiles"][key]
        cls = classify(np.nan_to_num(sp), mcfg["classes"], p.get("class_scale", 1.0))
        img, sh_k = blend(cls, pal, sh)
        _save(img, out_dir / f"mob_{key}.jpg")
        shares[key] = {CLASS_TR[k]: [CLASS_COLORS[k], round(v, 4)] for k, v in sh_k.items()}
    (out_dir / "layers.json").write_text(json.dumps({"shares": shares}, ensure_ascii=False), encoding="utf-8")

    # 4) meta.json: tarayıcının dosyaları doğru okuması için gereken her şey
    top = np.unravel_index(int(np.nanargmax(np.where(valid, dem, -np.inf))), dem.shape)
    if satellite is not None:
        _save(satellite, out_dir / "uydu.jpg", 85)
    meta = {
        "version": FORMAT_VERSION, "mode": mode,
        "imagery": satellite_info if satellite is not None else None,
        "vectors": vectors or {"roads": 0, "buildings": 0},
        "buildings": building_stats,                       # kaynak ve kapsama (iki modda da)
        "title": title, "bbox": bbox,
        "full": {"rows": rows, "cols": cols, "cell_m": cell},
        "rows": int(zm.shape[0]), "cols": int(zm.shape[1]), "cell_m": cell * step, "mesh_step": step,
        "dem_min": round(zmin, 1), "dem_max": round(zmax, 1),
        "observer": {"row": int(top[0]), "col": int(top[1]), "ground": round(float(dem[top]), 1)},
        "size_km": [round(cols * cell / 1000, 2), round(rows * cell / 1000, 2)],
        # Künye (terrain/provenance.py): ne zaman, hangi kodla, hangi model ayarlarıyla, hangi tarihli veriyle.
        # Yeni bir alan; dosya düzenini değiştirmediği için FORMAT_VERSION artmadı (eski alanlarda bu alan yok,
        # görüntüleyici "künye yok" der). Verilmezse burada üretilir: veri tarihleri olmadan.
        "provenance": provenance or stamp(mcfg),
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta


def export_area(area, out_dir: Path, mcfg: dict, title: str) -> dict:
    """terrain.area.Area nesnesinden görüntüleyici dosyalarını üret (servis bunu çağırır)."""
    b, g = area.bbox, area.grid
    rows, cols = g.shape
    out_dir.mkdir(parents=True, exist_ok=True)
    vectors = export_vectors(out_dir, rows, cols, g.cell, g.transform.c, g.transform.f,
                             road_lines=area.road_lines, building_polys=area.building_polys)
    if getattr(area, "roadnet", None) is not None:
        net = area.roadnet
        (out_dir / "roadnet.json").write_text(json.dumps(net.to_json(), separators=(",", ":")), encoding="utf-8")
        vectors["roadnet"] = {"nodes": int(net.n), "edges": int(len(net.src))}   # meta.json → vectors
    return export_viewer(out_dir, dem=g.dem, cell=g.cell, slope=area.slope, shade=area.shade,
                         landcover=area.landcover, foot_surface=area.foot_surface, speed_yaya=area.speed_yaya,
                         speed_arac=area.speed_arac, mcfg=mcfg,
                         bbox={"west": b.west, "south": b.south, "east": b.east, "north": b.north}, title=title,
                         mode=area.mode, satellite=area.satellite, satellite_info=area.satellite_info,
                         vectors=vectors, building_stats=area.building_stats, buildings=area.buildings,
                         provenance=stamp(mcfg, getattr(area, "sources", None)))
