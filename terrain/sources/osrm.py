"""
Bağımsız bir karşılaştırma: OSRM (Open Source Routing Machine).

OSRM, OpenStreetMap yol ağı üzerinde araç rotası hesaplayan açık kaynaklı, yaygın kullanılan bir
motor. Yolların hız sınırlarını, kavşakları, dönüş cezalarını hesaba katan "araç profili" var.
Bizim modelimizden tamamen bağımsız yazılmış. Aynı nokta çiftleri için iki sistemin süresini
karşılaştırırsak, araç modelimizin yol hızlarının makul olup olmadığını görürüz.

"table" servisi tek istekte N noktanın bütün çiftleri arasındaki süreyi verir:
  GET /table/v1/driving/boylam,enlem;boylam,enlem;...?annotations=duration,distance

Herkese açık sunucu bir DEMO; ağır kullanım yasak. Biz bölge başına tek istek atıyor ve
sonucu önbelleğe yazıyoruz. Ciddi kullanımda OSRM Docker ile kendi bilgisayarında çalıştırılır.
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

URL = "https://router.project-osrm.org/table/v1/driving/"
HEADERS = {"User-Agent": "ergunekon-terrain/0.3 (ogrenci portfoy projesi)"}


def fetch_table(lonlats: list[tuple[float, float]], cache: Path) -> dict:
    """Noktalar arası süre (sn) ve mesafe (m) matrisi. Dönüş: OSRM'in cevabı (JSON)."""
    if cache.exists():
        print(f"  [önbellek] {cache.name}")
        return json.loads(cache.read_text(encoding="utf-8"))
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lon, lat in lonlats)
    url = f"{URL}{coords}?annotations=duration,distance"
    print("  [OSRM] süre tablosu isteniyor …", flush=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
        data = json.loads(r.read().decode("utf-8"))
    if data.get("code") != "Ok":
        raise RuntimeError(f"OSRM hata döndü: {data.get('code')} {data.get('message', '')}")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data), encoding="utf-8")
    return data
