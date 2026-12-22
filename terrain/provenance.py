"""
Çalışma künyesi.                                                    (paket: terrain, modül: provenance)

NE İŞE YARAR?
  Bir alanı haftalar sonra yeniden açtığında sonuç farklı çıktıysa, farkın nereden geldiğini ayırt edebilmek
  istersin: senin değişikliğin mi, kodun güncellenmesi mi, model ayarları mı, yoksa verinin kendisi mi?
  Bunun için her alan hazırlanırken bir "künye" yazılır (meta.json → provenance):
    - created     : alan ne zaman hazırlandı
    - code        : alan dosyalarını ÜRETEN Python kodunun (terrain/) parmak izi (aşağıda)
    - mobility    : config/mobility.json'ın parmak izi (hız modeli katsayıları; hız haritaları bundan çıkar)
    - sources     : her veri kaynağının bilgisayara ne zaman indiği (önbellek dosyasının tarihi)

PARMAK İZİ (hash) NEDİR?
  Bir dosyanın içeriğinden SHA-256 ile hesaplanan kısa bir kod (burada ilk 12 harfi). İçerikte tek bir karakter
  değişse kod tamamen değişir; içerik aynıysa kod da aynıdır. Yani iki parmak izi eşitse içerikler (pratikte kesin)
  aynıdır; farklıysa bir şey değişmiştir. NE değiştiğini söylemez, yalnız DEĞİŞTİ Mİ'yi söyler.
  Bu projede git yok; kod sürümünü bu yüzden kod dosyalarının parmak iziyle takip ediyoruz.

DÜRÜST SINIR
  Dosya tarihi "bu veri bilgisayara ne zaman indi"yi söyler, verinin kaynağında ne zaman üretildiğini değil.
  Örneğin Copernicus DEM'in kendisi 2011-2015 uydu ölçümlerinden üretildi; biz yalnız indirme anını biliyoruz.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]           # proje klasörü

# İki ayrı kod parmak izi tutuyoruz, çünkü ikisi farklı şeyleri etkiler:
#   CODE_GLOBS   : alan dosyalarını (yükseklik, hız haritaları, yol ağı) üreten Python kodu. Alan hazırlanınca donar.
#   VIEWER_GLOBS : rotayı, görüşü, pusu ve darboğazı TARAYICIDA hesaplayan kod. Sayfa her açılışta şimdikini kullanır.
# İkisi tek bir izde olsaydı, arayüzdeki her küçük düzeltme bütün alanları "eski kodla hazırlanmış" gösterirdi
# (denerken tam olarak bu oldu) ve uyarı anlamını yitirirdi.
CODE_GLOBS = ("terrain/**/*.py",)
VIEWER_GLOBS = ("service/static/engine.js", "service/static/viewer.html")


def digest_bytes(chunks) -> str:
    h = hashlib.sha256()
    for c in chunks:
        h.update(c)
    return h.hexdigest()[:12]


def config_digest(obj) -> str:
    """
    Bir ayar sözlüğünün parmak izi. JSON'a anahtarlar SIRALANARAK çevrilir: dosyada satırların yeri ya da boşluklar
    değişse de değerler aynıysa parmak izi aynı kalır. Önemli olan biçim değil, değerlerdir.
    """
    return digest_bytes([json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")])


def code_digest(root: Path = ROOT, globs=CODE_GLOBS) -> str:
    """Kod dosyalarının hepsinden tek bir parmak izi. Dosya adı da katılır: adı değişen dosya da 'değişiklik'tir."""
    files = sorted({p for g in globs for p in root.glob(g) if p.is_file()})
    return digest_bytes(c for p in files for c in (str(p.relative_to(root)).encode(), p.read_bytes()))


def file_time(path: Path | None) -> str | None:
    """Dosyanın son yazılma zamanı (yerel saat, saat dilimiyle). Dosya yoksa None."""
    if path is None or not Path(path).exists():
        return None
    return datetime.fromtimestamp(Path(path).stat().st_mtime).astimezone().isoformat(timespec="seconds")


def files_span(paths) -> dict | None:
    """Birden çok dosya (ör. yükseklik karoları): en eski ve en yeni indirme zamanı."""
    times = sorted(t for t in (file_time(p) for p in paths) if t)
    return {"first": times[0], "last": times[-1], "files": len(times)} if times else None


def stamp(mcfg: dict, sources: dict | None = None) -> dict:
    """Alan hazırlanırken meta.json'a yazılan künye."""
    return {"created": datetime.now().astimezone().isoformat(timespec="seconds"),
            "code": code_digest(), "mobility": config_digest(mcfg), "sources": sources or {}}
