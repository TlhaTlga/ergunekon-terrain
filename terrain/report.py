"""Doğrulama grafikleri. Hesap yok, sadece çizim: veriler analysis/validate.py'den gelir."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .analysis.route import tobler_signed_kmh

INK, MUTE, BLUE, ORANGE = "#1f2328", "#6b6f76", "#1f6fd1", "#f77f00"


def plot_walking(path: Path, seg: dict, ok: np.ndarray, curve: list[dict], rep: dict, title: str) -> None:
    """Eğime göre gerçek yürüyüş hızı (noktalar ve ortancalar) ile modelin eğrisi."""
    fig, ax = plt.subplots(figsize=(9, 5.6), dpi=110)
    g = seg["grade"][ok] * 100
    road = seg["road"][ok] >= 0.5
    ax.scatter(g[~road], seg["speed"][ok][~road], s=6, alpha=0.3, color="#7a8b6a", label="GPS parçası · arazide", lw=0)
    ax.scatter(g[road], seg["speed"][ok][road], s=6, alpha=0.3, color="#8a8fa8", label="GPS parçası · yol / patikada", lw=0)
    if curve:
        x = [c["grade"] * 100 for c in curve]
        ax.errorbar(x, [c["median"] for c in curve],
                    yerr=[[c["median"] - c["q1"] for c in curve], [c["q3"] - c["median"] for c in curve]],
                    fmt="o", color=INK, ms=6, capsize=3, lw=1.4, label="Gerçek hız ortancası (çeyrekler)", zorder=5)
    gg = np.linspace(-0.4, 0.4, 200)
    ax.plot(gg * 100, tobler_signed_kmh(gg), color=BLUE, lw=2.2, label="Model · yol (zemin çarpanı 1,0)")
    f_off = float(np.median(seg["f"][ok][~road])) if (~road).any() else 0.6
    ax.plot(gg * 100, f_off * tobler_signed_kmh(gg), color=BLUE, lw=2.2, ls="--",
            label=f"Model · arazi (ortanca zemin çarpanı {f_off:.2f})")
    ax.set_xlim(-40, 40)
    ax.set_ylim(0, 8)
    ax.set_xlabel("Eğim (%)  ← iniş · çıkış →")
    ax.set_ylabel("Hız (km/sa)")
    ax.grid(alpha=0.25)
    err = rep.get("track_time_error_median_abs")
    sub = (f"{rep['tracks']} iz · {rep['segments']} parça · {rep['km']} km · {rep['hours']} saat"
           + (f"   |   iz süresi hatası (ortanca): %{err * 100:.0f}" if err is not None else ""))
    ax.set_title(f"{title}\n{sub}", fontsize=11, color=INK)
    ax.legend(fontsize=8, loc="upper right", frameon=False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def plot_osrm(path: Path, model_min: np.ndarray, osrm_min: np.ndarray, rep: dict, title: str) -> None:
    """Model süresi ile OSRM süresi; köşegen = tam uyum, gri bant = ±%25."""
    m = np.isfinite(model_min) & np.isfinite(osrm_min) & (osrm_min > 1)
    fig, ax = plt.subplots(figsize=(6.2, 6.2), dpi=110)
    top = float(max(model_min[m].max(), osrm_min[m].max()) * 1.08) if m.any() else 60
    xx = np.array([0, top])
    ax.fill_between(xx, xx * 0.75, xx * 1.25, color="#e8e5dc", label="±%25")
    ax.plot(xx, xx, color=MUTE, lw=1, label="Tam uyum")
    ax.scatter(osrm_min[m], model_min[m], s=22, color=ORANGE, edgecolor="white", lw=0.5, label="Nokta çifti", zorder=3)
    ax.set_xlim(0, top)
    ax.set_ylim(0, top)
    ax.set_aspect("equal")
    ax.set_xlabel("OSRM süresi (dk)")
    ax.set_ylabel("Bizim araç modeli, sadece yol (dk)")
    r = rep.get("median_ratio")
    ax.set_title(f"{title}\n{rep['pairs']} çift · ortanca oran {r:.2f} · ±%25 içinde %{rep['within_25pct'] * 100:.0f}"
                 if r is not None else title, fontsize=11, color=INK)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8, loc="upper left", frameon=False)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def plot_driving(path: Path, rep: dict, osrm: dict | None, title: str) -> None:
    """Yol sınıfına göre gerçek sürüş hızı (GPS) ile modelin yol hızı."""
    cls = rep.get("by_road_class", {})
    names = [v["name"] for v in cls.values()]
    real = [v["real_kmh"] for v in cls.values()]
    model = [v["model_kmh"] for v in cls.values()]
    x = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(8, 5), dpi=110)
    b1 = ax.bar(x - 0.2, real, 0.38, color=INK, label="Gerçek sürüş (GPS ortancası)")
    b2 = ax.bar(x + 0.2, model, 0.38, color=ORANGE, label="Model")
    for bars in (b1, b2):
        for b in bars:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 1, f"{b.get_height():.0f}", ha="center", fontsize=9)
    ax.set_xticks(x, [f"{n}\n(n={v['n']})" for n, v in zip(names, cls.values())])
    ax.set_ylabel("Hız (km/sa)")
    ax.grid(axis="y", alpha=0.25)
    sub = f"{rep['tracks']} araç izi · {rep['segments']} parça · {rep['km']} km · gerçek/model oranı {rep['median_ratio']:.2f}"
    if osrm and osrm.get("median_ratio") is not None:
        sub += f"\nOSRM ile süre karşılaştırması: model/OSRM {osrm['median_ratio']:.2f} ({osrm['pairs']} çift)"
    ax.set_title(f"{title}\n{sub}", fontsize=10.5, color=INK)
    ax.legend(fontsize=9, frameon=False, loc="upper right")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def plot_calibration(path: Path, vehicle: dict, walking: dict, title: str) -> None:
    """
    Her iz için süre hatası: şimdiki katsayılar (solda) → ayarlı katsayılar, GÖRÜLMEMİŞ izlerde (sağda).
    Bir çizgi = bir iz. Çizgi aşağı iniyorsa ayar o izde hatayı küçültmüş demektir. Kalın çizgi = ortanca.
    """
    fig, axes = plt.subplots(1, 2, figsize=(9, 5), dpi=110, sharey=True)
    for ax, (name, r, color) in zip(axes, (("Arazi aracı", vehicle, ORANGE), ("Yaya", walking, BLUE))):
        b, a = r.get("errors_before", {}), r.get("errors_after", {})
        ids = [t for t in b if t in a]
        for t in ids:                                                   # iz başına bir çizgi
            ax.plot([0, 1], [abs(b[t]) * 100, abs(a[t]) * 100], color=color, alpha=0.35, lw=1, marker="o", ms=3)
        if ids:
            mb = np.median([abs(b[t]) for t in ids]) * 100
            ma = np.median([abs(a[t]) for t in ids]) * 100
            ax.plot([0, 1], [mb, ma], color=INK, lw=3, marker="o", ms=7, label=f"Ortanca: %{mb:.0f} → %{ma:.0f}")
            ax.legend(fontsize=9, frameon=False, loc="upper right")
        ax.set_xticks([0, 1], ["Şimdiki\nkatsayılar", "Ayarlı\n(görülmemiş izler)"])
        ax.set_xlim(-0.3, 1.3)
        ax.set_title(f"{name} · {len(ids)} iz", fontsize=11, color=INK)
        ax.grid(axis="y", alpha=0.25)
    axes[0].set_ylabel("Toplam süre hatası (%)")
    fig.suptitle(title, fontsize=11.5, color=INK)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
