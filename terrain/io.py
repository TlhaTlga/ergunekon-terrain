"""
Sonuçları diske yazma.

İki tür çıktı üretiyoruz:
  - GeoTIFF (.tif): coğrafi konumu içinde taşıyan raster dosyası. QGIS gibi CBS programlarında
    doğrudan haritanın üstüne oturur; ileride Spring servisi de bunları okuyacak. "Makine için" çıktı.
  - PNG: insan gözü için önizleme. Haritada nerede olduğunu bilmez, sadece resimdir.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")   # ekran açmadan, doğrudan dosyaya çiz (sunucuda da çalışsın)
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import rasterio  # noqa: E402

from .grid import Grid  # noqa: E402


def write_geotiff(path: Path, array: np.ndarray, grid: Grid, nodata=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path, "w", driver="GTiff",
        height=array.shape[0], width=array.shape[1], count=1, dtype=array.dtype,
        crs=grid.crs, transform=grid.transform, nodata=nodata,
        compress="deflate", tiled=True,     # sıkıştırma ve karolama: daha küçük dosya, hızlı kısmi okuma
    ) as dst:
        dst.write(array, 1)


def save_png(path: Path, image: np.ndarray, title: str, cmap: str = "gray", vmin=None, vmax=None,
             overlay: np.ndarray | None = None, overlay_color=(0.95, 0.72, 0.25), marker=None,
             colorbar_label: str | None = None) -> None:
    """Önizleme resmi. overlay verilirse (True/False maskesi) zemin resminin üstüne renkli boyanır."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 10 * image.shape[0] / image.shape[1] + 0.6), dpi=110)
    im = ax.imshow(image, cmap=cmap, vmin=vmin, vmax=vmax, interpolation="nearest")
    if overlay is not None:
        rgba = np.zeros(overlay.shape + (4,))
        rgba[overlay] = (*overlay_color, 0.55)
        ax.imshow(rgba, interpolation="nearest")
    if marker is not None:
        ax.plot(marker[1], marker[0], marker="^", markersize=12, color="#e8412c", markeredgecolor="white")
    if colorbar_label:
        fig.colorbar(im, ax=ax, fraction=0.035, pad=0.02, label=colorbar_label)
    ax.set_title(title, fontsize=12)
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def save_categorical_png(path: Path, classes: np.ndarray, palette: dict[int, tuple[str, str]], title: str,
                         shade: np.ndarray | None = None, alpha: float = 0.8) -> None:
    """
    Kategorik bir katmanı (arazi örtüsü, geçilebilirlik sınıfı) renklendirip lejantıyla çiz.
    palette: kod -> (ad, renk). shade verilirse renkler kabartmanın üstüne yarı saydam bindirilir;
    böylece "neden burası zor?" sorusunun cevabı (dik yamaç mı, orman mı) aynı resimde görünür.
    """
    from matplotlib.colors import to_rgb
    from matplotlib.patches import Patch

    path.parent.mkdir(parents=True, exist_ok=True)
    rgb = np.zeros(classes.shape + (3,), dtype=np.float32)
    present = []
    for code, (name, color) in palette.items():
        m = classes == code
        if m.any():
            rgb[m] = to_rgb(color)
            present.append((name, color, float(m.mean())))
    if shade is not None:
        s = shade[..., None]
        rgb = rgb * alpha * (0.55 + 0.45 * s) + (1 - alpha) * s
    fig, ax = plt.subplots(figsize=(10, 10 * classes.shape[0] / classes.shape[1] + 1.2), dpi=110)
    ax.imshow(np.clip(rgb, 0, 1), interpolation="nearest")
    ax.legend(handles=[Patch(color=c, label=f"{n} (%{p * 100:.1f})") for n, c, p in present],
              loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=min(4, len(present)), fontsize=9, frameon=False)
    ax.set_title(title, fontsize=12)
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def save_routes_png(path: Path, shade: np.ndarray, visible: np.ndarray, routes: list[dict], title: str,
                    margin: int = 60) -> None:
    """
    Rotaları kabartmanın üstüne çiz. Gözlemcinin gördüğü alan turuncu; böylece "gizli" rotanın
    neden o kıvrımları yaptığı (görünür bölgeden kaçış) resimde okunur.
    routes: [{"path": (N,2) satır/sütun, "color": "#...", "label": "..."}]
    Resim, bütün rotaları içine alan bölgeye (+ kenar payı) kırpılır.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    allp = np.vstack([r["path"] for r in routes])
    r1, c1 = np.maximum(allp.min(axis=0) - margin, 0)
    r2, c2 = np.minimum(allp.max(axis=0) + margin + 1, shade.shape)
    sh, vis = shade[r1:r2, c1:c2], visible[r1:r2, c1:c2].astype(bool)

    fig, ax = plt.subplots(figsize=(10, 10 * sh.shape[0] / sh.shape[1] + 1.0), dpi=110)
    ax.imshow(sh, cmap="gray", interpolation="nearest")
    rgba = np.zeros(vis.shape + (4,))
    rgba[vis] = (0.95, 0.6, 0.15, 0.45)
    ax.imshow(rgba, interpolation="nearest")
    for i, r in enumerate(routes):
        p = r["path"]
        same = any(np.array_equal(p, q["path"]) for q in routes[:i])   # önceki bir rotayla birebir aynı mı?
        ax.plot(p[:, 1] - c1, p[:, 0] - r1, color="white", linewidth=4.2, alpha=0.9)   # beyaz kontur: okunurluk
        ax.plot(p[:, 1] - c1, p[:, 0] - r1, color=r["color"], linewidth=2.4, linestyle=(0, (4, 3)) if same else "-",
                label=r["label"] + (" (aynı rota)" if same else ""))
    s, e = routes[0]["path"][0], routes[0]["path"][-1]
    ax.plot(s[1] - c1, s[0] - r1, "o", markersize=11, color="#2b2b2b", markeredgecolor="white")
    ax.plot(e[1] - c1, e[0] - r1, "*", markersize=17, color="#2b2b2b", markeredgecolor="white")
    from matplotlib.patches import Patch
    handles, _ = ax.get_legend_handles_labels()
    handles.append(Patch(color=(0.95, 0.6, 0.15, 0.6), label="Gözlemcinin gördüğü alan"))
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=2, fontsize=9, frameon=False)
    ax.set_title(title, fontsize=12)
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def write_routes_geojson(path: Path, features: list[dict], grid: Grid) -> None:
    """
    Rotaları GeoJSON olarak yaz: web haritalarının (Leaflet, OpenLayers, three.js tarafı) ve
    QGIS'in doğrudan okuduğu standart vektör formatı. Koordinatlar GeoJSON kuralı gereği WGS84 (boylam, enlem).
    features: [{"path": (N,2) satır/sütun, "properties": {...}}]
    """
    import json

    from rasterio.warp import transform as warp_transform

    t = grid.transform
    out = []
    for f in features:
        rows, cols = f["path"][:, 0] + 0.5, f["path"][:, 1] + 0.5          # hücre merkezleri
        xs = t.c + t.a * cols + t.b * rows                                  # afin dönüşüm: hücre → UTM metre
        ys = t.f + t.d * cols + t.e * rows
        lons, lats = warp_transform(grid.crs, "EPSG:4326", xs.tolist(), ys.tolist())
        out.append({"type": "Feature",
                    "geometry": {"type": "LineString",
                                 "coordinates": [[round(x, 6), round(y, 6)] for x, y in zip(lons, lats)]},
                    "properties": f["properties"]})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "FeatureCollection", "features": out}, ensure_ascii=False), encoding="utf-8")
