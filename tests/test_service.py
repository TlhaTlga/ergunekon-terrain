"""
service/app.py testleri.                                              (paket: tests, modül: test_service)

Gerçek veri indirmeden servisin "trafik kurallarını" deniyoruz:
  - alan isteği sıraya giriyor mu, bitince "hazır" oluyor mu?
  - çok büyük / ters kutu reddediliyor mu?
  - dosya adresinden yalnızca izinli dosyalar mı veriliyor ("../" kaçışı kapalı mı)?
Ağır işi yapan build_area ve export_area sahteleriyle değiştiriliyor (monkeypatch).
fastapi kurulu değilse test atlanır.
"""
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")                         # fastapi'nin test istemcisi bunu kullanır
from fastapi.testclient import TestClient            # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service"))
import app as service                                # noqa: E402  (service/app.py)

UL = {"west": 29.02, "south": 40.03, "east": 29.38, "north": 40.24, "title": "Uludağ"}


class SyncWorker:
    """Arka plan iş parçacığı yerine işi hemen çalıştırır: test beklemeden sonucu görür."""
    def submit(self, fn, *args):
        fn(*args)


@pytest.fixture
def client(tmp_path, monkeypatch):
    import terrain.area
    import terrain.export

    calls = []

    def fake_build(bbox, data_dir, mcfg, progress=lambda i, m: None, **kw):
        for i, s in enumerate(service.STEPS):
            progress(i, s)
        calls.append(bbox)
        return "alan"

    def fake_export(area, out_dir, mcfg, title):
        out_dir.mkdir(parents=True)
        (out_dir / "meta.json").write_text(json.dumps({"version": service.FORMAT_VERSION, "title": title, "bbox": {},
                                                    "size_km": [1, 1]}), encoding="utf-8")
        (out_dir / "grid1.png").write_bytes(b"png")

    monkeypatch.setattr(terrain.area, "build_area", fake_build)
    monkeypatch.setattr(terrain.export, "export_area", fake_export)
    monkeypatch.setattr(service, "AREAS", tmp_path)
    monkeypatch.setattr(service, "PLANS", tmp_path / "plans")
    monkeypatch.setattr(service, "worker", SyncWorker())
    monkeypatch.setattr(service, "jobs", {})
    c = TestClient(service.app)
    c.calls = calls
    return c


def test_alan_hazirlanir_ve_listelenir(client):
    r = client.post("/api/areas", json=UL).json()
    assert r["state"] == "hazır"
    st = client.get(f"/api/areas/{r['id']}").json()
    assert st["state"] == "hazır"
    assert [a["id"] for a in client.get("/api/areas").json()] == [r["id"]]
    assert client.get(f"/api/areas/{r['id']}/files/grid1.png").content == b"png"


def test_ayni_alan_ikinci_kez_indirilmez(client):
    a = client.post("/api/areas", json=UL).json()["id"]
    b = client.post("/api/areas", json=UL).json()["id"]
    assert a == b and len(client.calls) == 1


def test_cok_buyuk_ve_ters_kutu_reddedilir(client):
    assert client.post("/api/areas", json={**UL, "east": 31.0}).status_code == 400     # ~170 km
    assert client.post("/api/areas", json={**UL, "west": 29.5}).status_code == 400     # batı > doğu


def test_yalnizca_izinli_dosyalar_verilir(client):
    a = client.post("/api/areas", json=UL).json()["id"]
    assert client.get(f"/api/areas/{a}/files/secret.txt").status_code == 404
    assert client.get(f"/api/areas/{a}/files/..%2F..%2Fconfig%2Fmobility.json").status_code == 404
    assert client.get("/api/areas/yok/files/meta.json").status_code == 404


def test_eski_surum_alan_yeniden_hazirlanir(client):
    a = client.post("/api/areas", json=UL).json()["id"]
    (service.AREAS / a / "meta.json").write_text(json.dumps({"version": 1}), encoding="utf-8")   # eski düzen
    assert client.get("/api/areas").json() == []                 # listede görünmez
    client.post("/api/areas", json=UL)                           # tekrar istenince
    assert len(client.calls) == 2                                # yeniden hazırlanır
    assert service.is_ready(a)


def test_surum_numaralari_ayni():
    from terrain.export import FORMAT_VERSION
    assert service.FORMAT_VERSION == FORMAT_VERSION      # servis ve dışa aktarım aynı dosya düzenini konuşmalı


def test_bilinmeyen_alan_404(client):
    assert client.get("/api/areas/abc123").status_code == 404


def test_gorev_profilleri_verilir(client):
    r = client.get("/api/missions")
    assert r.status_code == 200
    m = r.json()
    assert m["default"] in m["profiles"]
    assert m["profiles"]["taktik_yol_yuruyusu"]["tempo_kmh"]["deger"] == 24


def test_tarayici_eski_dosya_kullanmaz(client):
    # Safari'de eski engine.js yeni viewer.html'le birlikte kullanılınca sayfa açılmadı: her cevap yeniden doğrulanmalı
    for url in ("/viewer.html", "/engine.js", "/api/missions"):
        assert client.get(url).headers.get("cache-control") == "no-cache"


def test_tehdit_esikleri_verilir(client):
    t = client.get("/api/threats").json()
    assert t["pusu"]["yakin_m"]["deger"] < t["pusu"]["uzak_m"]["deger"]


PLAN = {"name": "Plan A", "fv": 10, "state": {"start": [1, 2], "end": [3, 4]}, "m": {"head": 600.0, "near": None}}


def test_plan_kaydedilir_ve_geri_okunur(client):
    a = client.post("/api/areas", json=UL).json()["id"]
    assert client.get(f"/api/areas/{a}/plans").json()["plans"] == []          # hiç kayıt yok: boş liste, hata değil
    r = client.put(f"/api/areas/{a}/plans", json={"plans": [PLAN]})
    assert r.status_code == 200 and r.json()["count"] == 1
    d = client.get(f"/api/areas/{a}/plans").json()                           # "sayfa yenilendi": yeniden oku
    assert d["plans"] == [PLAN] and d["saved"] and d["current_version"] == service.FORMAT_VERSION
    client.put(f"/api/areas/{a}/plans", json={"plans": []})                   # hepsini sil
    assert client.get(f"/api/areas/{a}/plans").json()["plans"] == []


def test_plan_alan_yeniden_hazirlaninca_kaybolmaz(client):
    a = client.post("/api/areas", json=UL).json()["id"]
    client.put(f"/api/areas/{a}/plans", json={"plans": [PLAN]})
    (service.AREAS / a / "meta.json").write_text(json.dumps({"version": 1}), encoding="utf-8")   # eski düzen
    client.post("/api/areas", json=UL)                                        # alan klasörü baştan yazılır
    assert len(client.calls) == 2
    assert client.get(f"/api/areas/{a}/plans").json()["plans"] == [PLAN]


def test_plan_sinirlari(client):
    a = client.post("/api/areas", json=UL).json()["id"]
    assert client.put(f"/api/areas/{a}/plans", json={"plans": [PLAN] * 5}).status_code == 400   # en çok 4
    big = {**PLAN, "x": "a" * 300_000}
    assert client.put(f"/api/areas/{a}/plans", json={"plans": [big]}).status_code == 413
    assert client.put("/api/areas/yok/plans", json={"plans": []}).status_code == 404            # hazır alan değil
    assert client.get("/api/areas/..%2Fx/plans").status_code == 404
    assert client.get(f"/api/areas/{a}/plans").json()["plans"] == []        # reddedilenler diske yazılmadı


def test_bozuk_plan_dosyasi_bos_liste_gibi_gorunmez(client):
    a = client.post("/api/areas", json=UL).json()["id"]
    (service.PLANS).mkdir(parents=True, exist_ok=True)
    (service.PLANS / f"{a}.json").write_text("{yarım", encoding="utf-8")
    assert client.get(f"/api/areas/{a}/plans").status_code == 500


def test_sure_belirsizligi_verilir(client):
    u = client.get("/api/uncertainty").json()
    for mode in ("arac", "yaya"):
        b = u["modes"][mode]["band"]
        assert b is None or 0 < b["low"] <= b["median"] <= b["high"], mode


def test_surum_bilgisi_verilir(client):
    v = client.get("/api/version").json()
    assert v["format_version"] == service.FORMAT_VERSION
    for k in ("code", "viewer", "mobility", "mobility_file", "missions", "threats", "uncertainty"):
        assert v[k] and len(v[k]) == 12, k
    assert v["mobility"] == v["mobility_file"]          # servis açıldıktan sonra mobility.json değişmedi


def test_karar_notlari_planlarla_birlikte_saklanir(client):
    a = client.post("/api/areas", json=UL).json()["id"]
    dec = {"goal": "Örnek çalışma A: hangi eksen?", "crit": {"head": {"prio": "onemli", "limit": 30}},
           "choice": "p1", "why": "baş araç sınırı içinde", "accept": "pusu verisi yok", "notes": {"p2": "çok uzun"}}
    client.put(f"/api/areas/{a}/plans", json={"plans": [PLAN], "decision": dec})
    d = client.get(f"/api/areas/{a}/plans").json()
    assert d["decision"] == dec and d["plans"] == [PLAN]
    client.put(f"/api/areas/{a}/plans", json={"plans": [PLAN]})        # karar gönderilmezse: yok (None)
    assert client.get(f"/api/areas/{a}/plans").json()["decision"] is None


def test_ana_adres_acilisi_verir_harita_yerinde_kalir(client):
    # "/" açılış sahnesini vermeli; harita kendi adresinde (index.html) durmalı ve açılıştaki düğme oraya gitmeli.
    ana = client.get("/")
    assert ana.status_code == 200
    assert 'id="acilis"' in ana.text and 'href="index.html"' in ana.text
    harita = client.get("/index.html")
    assert harita.status_code == 200 and "alan seç" in harita.text


def _eksik_binali_alan(client, tmp_path, monkeypatch):
    """Hazır bir alan, binaları Overture süre sınırını aştığı için yalnız OSM'den gelmiş (meta.buildings.warning)."""
    monkeypatch.setattr(service, "DATA", tmp_path / "data")
    a = client.post("/api/areas", json=UL).json()["id"]
    m = json.loads((service.AREAS / a / "meta.json").read_text(encoding="utf-8"))
    m.update(bbox={k: UL[k] for k in ("west", "south", "east", "north")},
             buildings={"provider": "overpass", "warning": "Overture kullanılamadı (180 sn içinde cevap gelmedi)"})
    (service.AREAS / a / "meta.json").write_text(json.dumps(m), encoding="utf-8")
    return a


def test_overture_sonradan_inince_yeni_veri_hazir_der(client, tmp_path, monkeypatch):
    a = _eksik_binali_alan(client, tmp_path, monkeypatch)
    assert client.get(f"/api/areas/{a}").json()["update"] == {}           # henüz inmedi: sorma
    cache = service.DATA / "raw" / "overture" / f"buildings_{a}.geojson"
    cache.parent.mkdir(parents=True)
    cache.write_text("{}")                                                # arka plandaki indirme bitti
    assert client.get(f"/api/areas/{a}").json()["update"] == {"buildings": True}


def test_tam_binali_alanda_yeni_veri_sorulmaz(client, tmp_path, monkeypatch):
    a = _eksik_binali_alan(client, tmp_path, monkeypatch)
    m = json.loads((service.AREAS / a / "meta.json").read_text(encoding="utf-8"))
    m["buildings"] = {"provider": "overture"}
    (service.AREAS / a / "meta.json").write_text(json.dumps(m), encoding="utf-8")
    cache = service.DATA / "raw" / "overture" / f"buildings_{a}.geojson"
    cache.parent.mkdir(parents=True)
    cache.write_text("{}")
    assert client.get(f"/api/areas/{a}").json()["update"] == {}


def test_yeniden_hazirla_kutuyu_meta_dan_alir_planlar_korunur(client, tmp_path, monkeypatch):
    a = _eksik_binali_alan(client, tmp_path, monkeypatch)
    client.put(f"/api/areas/{a}/plans", json={"plans": [{"name": "A"}]})
    r = client.post(f"/api/areas/{a}/rebuild")
    assert r.status_code == 200 and r.json()["state"] == "hazır"
    assert len(client.calls) == 2                                         # ikinci kez hazırlandı
    assert client.calls[1].west == UL["west"] and client.calls[1].north == UL["north"]
    assert [p["name"] for p in client.get(f"/api/areas/{a}/plans").json()["plans"]] == ["A"]


def test_olmayan_alan_yeniden_hazirlanamaz(client):
    assert client.post("/api/areas/abc123/rebuild").status_code == 404
