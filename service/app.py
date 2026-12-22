"""
Ergunekon arazi servisi.                                              (paket: service, modül: app)

NE YAPAR?
  Bilgisayarında küçük bir web sunucusu çalıştırır. Tarayıcıda harita açılır; bir alan seçersin, servis o alanın
  verisini indirip hazırlar, sonra 3D görünümde rota ve görüş hesabını tıklayarak yaparsın.

ÇALIŞTIRMA (proje klasöründe, .venv açıkken)
  pip install -r requirements.txt       (bir kez: fastapi ve uvicorn eklendi)
  python service/app.py                 → tarayıcıda http://127.0.0.1:8000 açılır

TARAYICIYLA NASIL KONUŞUR? (adreslerin listesi)
  POST /api/areas                 {"west","south","east","north","title"} → alanı sıraya koy, kimliğini döndür
  GET  /api/areas                 hazırlanmış alanların listesi
  GET  /api/areas/{id}            bir alanın durumu: sırada / hazırlanıyor (hangi adımda) / hazır / hata
  GET  /api/areas/{id}/files/{ad} hazır alanın görüntüleyici dosyaları (meta.json, grid1.png …)
  GET  /api/missions              görev profilleri (config/missions.json, denetlenmiş): tempo, aralık, mola, kaynaklar
  GET  /api/areas/{id}/plans      o alanın kayıtlı planları (data/plans/<id>.json; yoksa boş liste)
  PUT  /api/areas/{id}/plans      {"plans": [...], "decision": {...}} → planları ve karar notlarını diske yaz
  GET  /api/version              şu anki kodun ve ayarların parmak izleri (künyeyle karşılaştırmak için)
  GET  /api/threats               tehdit eşikleri (config/threats.json, denetlenmiş): pusu menzil bantları, örtü sınıfları
  GET  /                          harita sayfası (service/static/index.html)

NEDEN ARKA PLANDA?
  Bir alanı hazırlamak bir dakika sürebilir (en uzunu yolların indirilmesi). Tarayıcı bir isteği bu kadar
  bekletmek istemez. Bu yüzden servis işi bir "iş parçacığına" (thread) verir ve hemen "sıraya koydum" der;
  tarayıcı saniyede bir "ne durumda?" diye sorar ve adımları ekranda gösterir.
  Aynı anda tek alan hazırlanır: veri kaynakları (özellikle Overpass) ücretsiz ve paylaşımlı, yormamak lazım.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]           # proje klasörü (ergunekon-terrain)
if str(ROOT) not in sys.path:                        # "python service/app.py" ile çalışınca terrain paketini bulsun
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, HTTPException            # noqa: E402  (yol ayarından sonra içe aktarılmalı)
from fastapi.responses import FileResponse            # noqa: E402
from fastapi.staticfiles import StaticFiles           # noqa: E402
from pydantic import BaseModel                        # noqa: E402

from terrain.area import STEPS, area_key, check_bbox  # noqa: E402
from terrain.config import BBox                       # noqa: E402
from terrain.mission import load_missions             # noqa: E402
from terrain.analysis.uncertainty import load_uncertainty  # noqa: E402
from terrain.analysis.ambush import load_threats      # noqa: E402
from terrain.provenance import VIEWER_GLOBS, code_digest, config_digest   # noqa: E402

DATA = ROOT / "data"
AREAS = DATA / "areas"                                # her alan kendi klasöründe: data/areas/<kimlik>/
# Kayıtlı planlar alan klasörünün DIŞINDA durur: data/plans/<kimlik>.json. Neden? Alan yeniden hazırlanınca
# (dosya düzeni sürümü değişince) data/areas/<kimlik>/ klasörü baştan yazılır; planlar onun içinde olsaydı silinirdi.
PLANS = DATA / "plans"
PLAN_MAX = 4                                          # tarayıcıdaki tablo da en çok 4 plan gösteriyor
PLAN_MAX_BYTES = 200_000                              # bir plan dosyası ~2 KB; bu sınır bozuk/şişkin isteği durdurur
STATIC = Path(__file__).resolve().parent / "static"
AREAS.mkdir(parents=True, exist_ok=True)
MCFG = json.loads((ROOT / "config" / "mobility.json").read_text(encoding="utf-8"))
FILES = {"meta.json", "layers.json", "grid1.png", "grid2.png", "heights.png", "shade.jpg", "relief.jpg",
         "slope.jpg", "landcover.jpg", "mob_yaya.jpg", "mob_arac.jpg",
         "uydu.jpg", "roads.json", "buildings.json", "roadnet.json"}   # dışarı verilebilecek dosyalar (başka hiçbiri)
FORMAT_VERSION = 11  # terrain/export.py'deki ile aynı olmalı; eski sürümle hazırlanmış alanlar yeniden hazırlanır


def is_ready(area_id: str) -> bool:
    """Alan hazır mı? meta.json var VE güncel dosya düzeniyle yazılmış olmalı."""
    path = AREAS / area_id / "meta.json"
    if not path.exists():
        return False
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("version") == FORMAT_VERSION
    except ValueError:
        return False


def update_ready(area_id: str) -> dict:
    """
    Hazır bir alan için SONRADAN gelmiş daha iyi veri var mı? Şimdilik tek durum: binalar.

    Bina indirmesinde Overture süre sınırını aşarsa (terrain/sources/buildings.py → fetch_buildings) alan eksik
    binalarla hazırlanır, ama Overture arka planda inmeye devam eder ve bitince önbelleğe yazar. O dosya artık
    varsa ve alan Overture'la hazırlanmamışsa, alanı yeniden hazırlamak eksik binaları tamamlar.
    Dönüş: {"buildings": True} ya da {} (yeni veri yok).
    """
    try:
        b = json.loads((AREAS / area_id / "meta.json").read_text(encoding="utf-8")).get("buildings")
    except (OSError, ValueError):
        return {}
    if not b or b.get("provider") == "overture":         # bina bilgisi yok (eski alan) ya da zaten tam veri
        return {}
    cache = DATA / "raw" / "overture" / f"buildings_{area_id}.geojson"   # area.py'deki önbellek adıyla aynı
    return {"buildings": True} if cache.exists() else {}


def _running(area_id: str) -> Job | None:
    """Bu alan için şu an sırada ya da hazırlanmakta olan iş (yoksa None). Kilidin içinde çağrılmalı."""
    job = jobs.get(area_id)
    return job if job and job.state in ("sırada", "hazırlanıyor") else None


class AreaRequest(BaseModel):
    """Tarayıcıdan gelen istek. pydantic, gelen JSON'un bu alanlara ve türlere uyduğunu kendisi kontrol eder."""
    west: float
    south: float
    east: float
    north: float
    title: str = ""


@dataclass
class Job:
    """Hazırlanmakta olan bir alanın durumu."""
    id: str
    title: str
    state: str = "sırada"                             # sırada → hazırlanıyor → hazır | hata
    step: int = -1                                    # STEPS listesinde hangi adımda
    message: str = ""
    started: float = field(default_factory=time.time)
    error: str = ""


jobs: dict[str, Job] = {}
lock = threading.Lock()                               # jobs sözlüğüne iki iş parçacığı aynı anda yazmasın
worker = ThreadPoolExecutor(max_workers=1)            # aynı anda tek alan


def run_job(job: Job, bbox: BBox) -> None:
    """Arka planda çalışır: alanı hazırla, dosyaları yaz, durumu güncelle."""
    from terrain.area import build_area                # ağır içe aktarmalar (rasterio vb.) sadece gerektiğinde
    from terrain.export import export_area

    def progress(i: int, msg: str) -> None:
        with lock:
            job.state, job.step, job.message = "hazırlanıyor", i, msg

    try:
        area = build_area(bbox, DATA, MCFG, progress=progress)
        progress(len(STEPS), "Görüntüleyici dosyaları yazılıyor")
        tmp = AREAS / f"{job.id}.tmp"                   # önce geçici klasöre yaz, bitince adını değiştir:
        shutil.rmtree(tmp, ignore_errors=True)          # (önceki yarım kalmış deneme varsa sil)
        export_area(area, tmp, MCFG, job.title)         # yarım kalmış bir alan asla "hazır" görünmesin
        shutil.rmtree(AREAS / job.id, ignore_errors=True)   # eski sürümle hazırlanmış kopya varsa yerine geçsin
        tmp.rename(AREAS / job.id)
        with lock:
            job.state, job.message = "hazır", f"{time.time() - job.started:.0f} sn sürdü"
    except Exception as ex:                             # noqa: BLE001  her hatayı kullanıcıya göster, servisi düşürme
        traceback.print_exc()
        with lock:
            job.state, job.error = "hata", str(ex)


app = FastAPI(title="Ergunekon arazi servisi")


@app.middleware("http")
async def no_stale_files(request, call_next):
    """
    Her cevaba "Cache-Control: no-cache" ekle: tarayıcı dosyayı saklayabilir ama KULLANMADAN ÖNCE sunucuya
    "hâlâ aynı mı?" diye sormak zorundadır (ETag ile; değişmediyse sunucu kısa bir "304 değişmedi" döner, ucuz).
    Neden? Bu başlık yokken Safari engine.js'in ESKİ sürümünü önbellekten kullandı, viewer.html ise yeniydi:
    yeni sayfa eski dosyada olmayan bir fonksiyonu (twoWay) içe aktarmaya çalışınca bütün sayfa en başta düştü
    ("Arazi yükleniyor…" da kaldı). Alan dosyaları da (roadnet.json vb.) yeniden hazırlanınca AYNI adreste değişiyor.
    """
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.post("/api/areas")
def create_area(req: AreaRequest) -> dict:
    bbox = BBox(west=req.west, south=req.south, east=req.east, north=req.north)
    if not (bbox.west < bbox.east and bbox.south < bbox.north):
        raise HTTPException(400, "Kutu ters: batı < doğu ve güney < kuzey olmalı.")
    try:
        check_bbox(bbox)                                # çok büyük / çok küçük alan
    except ValueError as ex:
        raise HTTPException(400, str(ex)) from ex
    key = area_key(bbox)
    if is_ready(key):                                   # daha önce hazırlanmış: hemen hazır
        return {"id": key, "state": "hazır"}
    with lock:
        job = jobs.get(key)
        # yeni iş; ya da hatalı olanı yeniden dene; ya da bellekte "hazır" görünen ama dosyası eskimiş/silinmiş
        # olanı baştan hazırla (buraya gelindiyse is_ready() zaten False dedi)
        is_new = job is None or job.state in ("hata", "hazır")
        if is_new:
            job = Job(id=key, title=req.title or f"{req.south:.3f}, {req.west:.3f}")
            jobs[key] = job
    if is_new:                                          # işi kilidin DIŞINDA gönder: iş, durumunu yazarken aynı
        worker.submit(run_job, job, bbox)               # kilidi ister; içeride gönderirsek ikisi birbirini bekler
    with lock:
        return {"id": key, "state": job.state}


@app.get("/api/areas")
def list_areas() -> list[dict]:
    out = []
    for meta_path in sorted(AREAS.glob("*/meta.json"), key=lambda p: -p.stat().st_mtime):
        if not is_ready(meta_path.parent.name):         # eski sürüm: listede gösterme, açılınca yeniden hazırlanır
            continue
        m = json.loads(meta_path.read_text(encoding="utf-8"))
        out.append({"id": meta_path.parent.name, "title": m.get("title", ""), "bbox": m.get("bbox"),
                    "size_km": m.get("size_km"), "mode": m.get("mode", "arazi")})
    return out


@app.get("/api/areas/{area_id}")
def area_status(area_id: str) -> dict:
    if not area_id.isalnum():                           # kimlik yalnızca harf/rakam: klasör dışına çıkılamasın
        raise HTTPException(404, "Böyle bir alan yok.")
    with lock:
        running = _running(area_id)
    # Yeniden hazırlanan bir alan, iş bitene kadar eski dosyalarıyla "hazır" görünür (yeni dosyalar geçici
    # klasöre yazılıyor). O sırada tarayıcı işin ilerlemesini görmeli; o yüzden önce çalışan işe bakıyoruz.
    if is_ready(area_id) and running is None:
        return {"id": area_id, "state": "hazır", "steps": STEPS + ["Görüntüleyici dosyaları"], "step": len(STEPS) + 1,
                "update": update_ready(area_id)}
    with lock:
        job = jobs.get(area_id)
        if job is None:
            raise HTTPException(404, "Böyle bir alan yok.")
        return {"id": job.id, "state": job.state, "step": job.step, "message": job.message, "error": job.error,
                "steps": STEPS + ["Görüntüleyici dosyaları"], "seconds": round(time.time() - job.started)}


@app.post("/api/areas/{area_id}/rebuild")
def rebuild_area(area_id: str) -> dict:
    """
    Hazır bir alanı baştan hazırla (ör. eksik binalar sonradan indiyse; update_ready). Kullanıcı 3B sayfada
    "Yeni veriler hazır. Harita yeniden oluşturulsun mu?" sorusuna "Evet" deyince çağrılır.
    - Kutu ve başlık alanın kendi meta.json'ından okunur: tarayıcının göndereceği bir şey yok.
    - İndirilen her şey önbellekte olduğu için yeniden hazırlık kısa sürer (yalnız hesaplar yeniden yapılır).
    - Eski dosyalar yeni dosyalar tamamen yazılana kadar yerinde kalır (run_job: önce geçici klasör).
    - Kayıtlı planlar ayrı klasörde (data/plans) durduğu için etkilenmez.
    """
    if not area_id.isalnum() or not is_ready(area_id):
        raise HTTPException(404, "Böyle bir alan yok.")
    m = json.loads((AREAS / area_id / "meta.json").read_text(encoding="utf-8"))
    bbox = BBox(**m["bbox"])
    with lock:
        job = _running(area_id)
        if job is None:                                 # zaten hazırlanıyorsa ikinci bir iş başlatma
            job = Job(id=area_id, title=m.get("title") or area_id)
            jobs[area_id] = job
            new = True
        else:
            new = False
    if new:
        worker.submit(run_job, job, bbox)
    with lock:
        return {"id": area_id, "state": job.state}


@app.get("/api/areas/{area_id}/files/{name}")
def area_file(area_id: str, name: str):
    if name not in FILES or not area_id.isalnum():      # sadece bilinen dosyalar: "../" gibi kaçışlara kapalı
        raise HTTPException(404)
    path = AREAS / area_id / name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


class PlansIn(BaseModel):
    """
    PUT gövdesi: planların TAMAMI (tek tek ekleme yok; tarayıcı listenin son halini gönderir).
    decision: kullanıcının karar çerçevesi ve gerekçesi (amaç, ölçüt öncelikleri ve sınırları, seçilen plan,
    gerekçe, kabul edilen eksik bilgi, plan notları). Servis içeriğine karışmaz, olduğu gibi saklar: bunlar
    kullanıcının kendi değerlendirmesi, uygulamanın hesabı değil.
    """
    plans: list[dict]
    decision: dict | None = None


def _plans_path(area_id: str) -> Path:
    if not area_id.isalnum():                           # kimlik yalnızca harf/rakam: klasör dışına çıkılamasın
        raise HTTPException(404, "Böyle bir alan yok.")
    return PLANS / f"{area_id}.json"


@app.get("/api/areas/{area_id}/plans")
def get_plans(area_id: str) -> dict:
    """
    Kayıtlı planları döndür. Dosya yoksa hata DEĞİL, boş liste: "hiç plan kaydedilmemiş" ile "okunamadı" ayrı
    şeylerdir. Dosya bozuksa 500 döner; tarayıcı bunu "okunamadı" diye gösterir, boş tablo gibi göstermez.
    current_version: alanın ŞU ANKİ dosya düzeni. Planın kendi sürümü (her planda "fv") bundan farklıysa, o planın
    puanları eski bir ızgarayla hesaplanmıştır; tarayıcı bunu planın başlığında söyler.
    """
    path = _plans_path(area_id)
    if not path.exists():
        return {"plans": [], "decision": None, "saved": None, "current_version": FORMAT_VERSION}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as ex:
        raise HTTPException(500, f"data/plans/{area_id}.json bozuk: {ex}") from ex
    return {"plans": doc.get("plans", []), "decision": doc.get("decision"), "saved": doc.get("saved"),
            "current_version": FORMAT_VERSION}


@app.put("/api/areas/{area_id}/plans")
def put_plans(area_id: str, body: PlansIn) -> dict:
    """
    Planların son halini diske yaz. Önce geçici dosyaya yazıp sonra adını değiştiriyoruz (os.replace): yazma yarıda
    kesilirse (elektrik, çökme) eski dosya sağlam kalır; yarım bir JSON asla "kayıt" olarak okunmaz.
    Aynı alan iki sekmede açıksa SON yazan kazanır (kilit yok); bu tek kullanıcılı bir masaüstü servisi.
    """
    path = _plans_path(area_id)
    if not is_ready(area_id):
        raise HTTPException(404, "Böyle bir alan yok ya da henüz hazır değil.")
    if len(body.plans) > PLAN_MAX:
        raise HTTPException(400, f"En çok {PLAN_MAX} plan kaydedilir.")
    saved = datetime.now().astimezone().isoformat(timespec="seconds")   # yerel saat + saat dilimi
    text = json.dumps({"saved": saved, "plans": body.plans, "decision": body.decision}, ensure_ascii=False, indent=1)
    if len(text.encode("utf-8")) > PLAN_MAX_BYTES:
        raise HTTPException(413, "Plan dosyası beklenenden çok büyük; kaydedilmedi.")
    PLANS.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return {"saved": saved, "count": len(body.plans)}


STARTED = datetime.now().astimezone().isoformat(timespec="seconds")


@app.get("/api/version")
def version() -> dict:
    """
    ŞU ANKİ durumun parmak izleri. Tarayıcı bunları alanın künyesiyle (meta.json → provenance) ve kayıtlı planın
    künyesiyle karşılaştırır; farklıysa "bu sonuç başka bir kod/ayar ile üretildi" diye söyler.
    - mobility: servisin BELLEKTEKİ ayarı (açılışta okundu; yeni alanlar bununla hazırlanır). Dosya o arada
      değiştiyse servis yeniden başlatılana kadar eski ayar kullanılır; bunu da ayrıca bildiriyoruz.
    - missions / threats: her istekte dosyadan okunuyorlar, o yüzden dosyanın şu anki hali.
    Her istekte yeniden hesaplanır (~40 dosya, birkaç ms): kod değişince sayfa yenilemek yeter.
    """
    def cfg(name: str):
        try:
            return config_digest(json.loads((ROOT / "config" / name).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return None
    return {"format_version": FORMAT_VERSION, "code": code_digest(ROOT), "viewer": code_digest(ROOT, VIEWER_GLOBS),
            "mobility": config_digest(MCFG),
            "mobility_file": cfg("mobility.json"), "missions": cfg("missions.json"), "threats": cfg("threats.json"),
            "uncertainty": cfg("belirsizlik.json"),
            "started": STARTED}


@app.get("/api/missions")
def missions() -> dict:
    # Her istekte dosyadan okunur: missions.json'ı değiştirip sayfayı yenilemek yeter, servisi yeniden başlatmaya
    # gerek yok. load_missions her değerin kaynağını denetler; eksikse sayfaya bozuk veri gitmesin diye 500 döner.
    try:
        return load_missions(ROOT / "config" / "missions.json")
    except ValueError as e:
        raise HTTPException(500, f"config/missions.json hatalı: {e}") from e


@app.get("/api/threats")
def threats() -> dict:
    # Tehdit katmanlarının eşikleri (config/threats.json): pusu menzil bantları, örtü sınıfları. missions gibi her
    # istekte okunur ve her değerin kaynağı denetlenir.
    try:
        return load_threats(ROOT / "config" / "threats.json")
    except ValueError as e:
        raise HTTPException(500, f"config/threats.json hatalı: {e}") from e


@app.get("/api/uncertainty")
def uncertainty() -> dict:
    # Rota süresinin ölçülmüş belirsizliği (config/belirsizlik.json, terrain/analysis/uncertainty.py üretir):
    # mod başına gerçek/model oranının %10–%90 dilimleri. missions gibi her istekte okunur ve denetlenir.
    try:
        return load_uncertainty(ROOT / "config" / "belirsizlik.json")
    except (OSError, ValueError, KeyError) as e:
        raise HTTPException(500, f"config/belirsizlik.json okunamadı: {e}") from e


@app.get("/", include_in_schema=False)
def acilis() -> FileResponse:
    # Ana adres açılış sahnesini verir (bayrak → Atatürk → atış → ERGUNEKON). Oradaki "Uygulamaya gir" düğmesi
    # haritaya (index.html) götürür. Bu yol, aşağıdaki statik dosya bağlamasından ÖNCE tanımlanmalı: FastAPI yolları
    # sırayla dener; önce bağlama gelseydi "/" için index.html (harita) verilirdi.
    return FileResponse(STATIC / "acilis.html")


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")   # açılış, harita ve 3D sayfaları


if __name__ == "__main__":
    import webbrowser

    import uvicorn

    url = "http://127.0.0.1:8000"
    print(f"Ergunekon servisi: {url}   (durdurmak için Ctrl+C)")
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()   # sunucu açılınca tarayıcıyı aç
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
