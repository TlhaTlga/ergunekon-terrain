"""
Ergunekon arazi hattı (pipeline): ham veriden analiz katmanlarına.

    python run_pipeline.py --config config/uludag.json

Adımlar:
  1. İndir      : bölgeyi kaplayan Copernicus DEM karolarını indir (önbellekte varsa atla)
  2. Izgara     : karoları birleştir, UTM'ye çevir, 30 m kare hücreli ızgara üret
  3. Eğim/Bakı  : her hücrenin eğimi ve baktığı yön
  4. Görüş      : gözlemci noktasından görünen alan
  5. Önizleme   : PNG resimleri
  6. Arazi örtüsü: ESA WorldCover (orman, tarla, şehir, su…), internetten kısmi okumayla
  7. Yollar/su  : OpenStreetMap'ten yollar ve akarsular, ızgaraya "boyanır";
                  yolların eğimi yolun kendi çizgisi boyunca ölçülür (road_slope.tif)
  8. Geçilebilirlik: yaya ve arazi aracı için hız haritaları ve 5 sınıf
  9. Rotalar    : A* ile en kısa süreli rotalar (yaya, gizli yaya, araç); config/routes.json
 10. Doğrulama  : modeli gerçek veriyle karşılaştır (OSM GPS izleri, OSRM yol süreleri)
                  + kalibrasyon önerisi (iz bazlı 5 katlı çapraz doğrulama)
 11. Özet       : summary.json

  --skip-mobility ile 6-9. adımlar atlanır (internet yoksa ya da sadece görüş analizi lazımsa).
  --skip-validation ile 10. adım atlanır (internet gerektirir).
  --dijkstra ile her rota bir de sezgiselsiz (saf Dijkstra) hesaplanır: A*'ın kazancını ölçmek için.

Her adımın süresi ölçülür ve yazdırılır. "Ne kadar hızlı?" sorusuna tahminle değil ölçümle cevap veririz.
"""
from __future__ import annotations

import argparse
import json
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from terrain.analysis import calibrate as calib
from terrain.analysis import roadgrade
from terrain.analysis import route as rt
from terrain.analysis import validate as val
from terrain.analysis.mobility import (CLASS_COLORS, CLASS_TR, classify, foot_speed, foot_surface_factor,
                                       vehicle_speed)
from terrain.analysis.slope import aspect_degrees, hillshade, slope_degrees
from terrain.analysis.viewshed import viewshed
from terrain.config import load_config
from terrain.download import download_tiles
from terrain.grid import build_grid, snap_to_highest
from terrain.io import save_categorical_png, save_png, save_routes_png, write_geotiff, write_routes_geojson
from terrain.sources import landcover as lcsrc
from terrain.sources import gpstraces, osm
from terrain.sources import osrm as osrm_src
from terrain.report import plot_calibration, plot_driving, plot_osrm, plot_walking

ROOT = Path(__file__).parent
timings: dict[str, float] = {}


@contextmanager
def step(name: str):
    """'with step("..."):' bloğunun ne kadar sürdüğünü ölçer ve kaydeder."""
    print(f"\n▶ {name}")
    t0 = time.perf_counter()
    yield
    timings[name] = round(time.perf_counter() - t0, 3)
    print(f"  ✓ {timings[name]:.2f} sn")


def validation_step(cfg, grid, raw_dir, out, lc, roads, surface, speeds, mcfg, transfer=None) -> dict:
    """
    10. adım. İki bağımsız karşılaştırma; biri başarısız olursa (ağ, veri yok) diğeri yine çalışır.
      A) Yaya: OSM'deki açık GPS izleri → gerçek hız ↔ model hızı
      B) Araç: rastgele yol noktaları → bizim süremiz ↔ OSRM süresi
    transfer: (bölge adı, o bölgenin validation.json → calibration) ya da None. Verilirse o bölgede ayarlanmış
      katsayılar bu bölgenin izlerinde, hiç yeniden ayarlanmadan sınanır (calibrate.py, "başka bölge" bölümü).
    """
    from rasterio.warp import transform as warp_transform

    result = {}
    t = grid.transform

    # --- A) GPS izleri ---------------------------------------------------------------
    try:
        traces = gpstraces.fetch_traces(cfg.bbox, raw_dir / f"gps_{cfg.name}_v2.json")
        tracks = []
        for tr in traces:
            p = np.asarray(tr["points"], dtype=np.float64)
            xs, ys = warp_transform("EPSG:4326", grid.crs, p[:, 1].tolist(), p[:, 0].tolist())
            xs, ys = np.asarray(xs), np.asarray(ys)
            col = np.floor((xs - t.c) / t.a).astype(int)          # afin dönüşümün tersi: metre → hücre
            row = np.floor((ys - t.f) / t.e).astype(int)
            inside = (row >= 0) & (row < grid.dem.shape[0]) & (col >= 0) & (col < grid.dem.shape[1])
            if inside.sum() >= 2:
                tracks.append({"x": xs[inside], "y": ys[inside], "t": p[inside, 2], "row": row[inside], "col": col[inside]})
        seg = val.gps_segments(tracks, grid.dem, surface, speeds["arac"], roads, lc)
        kinds = val.classify_tracks(seg)
        counts = {k: sum(1 for v in kinds.values() if v == k) for k in ("yaya", "arac", "belirsiz")}
        walk, ok, _ = val.walking_report(seg, kinds)
        walk["track_kinds"] = counts
        walk["grade_curve"] = val.grade_curve(seg, ok)
        result["gps_walking"] = walk
        drive = val.driving_report(seg, kinds)
        result["gps_driving"] = drive
        print(f"  GPS: {len(tracks)} iz parçası · yaya {counts['yaya']}, araç {counts['arac']}, belirsiz {counts['belirsiz']}")
        if walk["segments"] >= 50:
            r = walk["median_ratio"]
            fmt = lambda v: "—" if v is None else f"{v:.2f}"
            print(f"  Yaya: {walk['segments']} parça, {walk['km']} km · gerçek hız / model hızı (ortanca) {r:.2f}"
                  f" · yolda {fmt(walk['median_ratio_road'])} · arazide {fmt(walk['median_ratio_offroad'])}")
            if walk["track_time_error_median_abs"] is not None:
                b = walk["track_time_bias_median"]
                print(f"        iz süresi hatası (ortanca, {walk['tracks_for_time_error']} iz): "
                      f"%{walk['track_time_error_median_abs'] * 100:.0f} · model süreyi "
                      f"%{abs(b) * 100:.0f} {'KISA (iyimser)' if b < 0 else 'UZUN (temkinli)'} tahmin ediyor")
            print(f"        model 'geçilmez' dediği halde yüründü: {walk['blocked_segments']} parça")
            for code, d in walk["by_landcover_offroad"].items():
                print(f"        arazi örtüsü {lcsrc.CLASSES[code][0]:<16s} n={d['n']:<5d} oran {d['median_ratio']:.2f}")
            plot_walking(out / "9_dogrulama_yaya.png", seg, ok, walk["grade_curve"], walk,
                         f"Yaya modeli ve gerçek GPS izleri · {cfg.title}")
        else:
            print(f"  Yaya: yeterli veri yok ({walk['segments']} parça); bu bölge için yaya doğrulaması yapılamadı")
        if drive.get("segments", 0) >= 50:
            print(f"  Araç (GPS): {drive['segments']} parça, {drive['km']} km · gerçek hız / model hızı (ortanca) {drive['median_ratio']:.2f}")
            for d in drive["by_road_class"].values():
                print(f"        {d['name']:<14s} n={d['n']:<5d} gerçek {d['real_kmh']:5.1f} km/sa · model {d['model_kmh']:5.1f} km/sa · oran {d['median_ratio']:.2f}")
        else:
            print(f"  Araç (GPS): yeterli veri yok ({drive.get('segments', 0)} parça)")

        # --- Kalibrasyon önerisi (calibrate.py). Config'i DEĞİŞTİRMEZ; öneriyi ve görülmemiş izlerdeki etkisini raporlar.
        cv = calib.calibrate_vehicle(seg, kinds, mcfg["profiles"]["arac"]["road_speed_kmh"])
        cw = calib.calibrate_walking(seg, kinds)
        # Aynı ayar, hakem HAREKET süresi (duruşlar çıkarılmış; askeri model ışıkta beklemez, docs/05 §5.4)
        cvm = calib.calibrate_vehicle(seg, kinds, mcfg["profiles"]["arac"]["road_speed_kmh"], target="hareket")
        vm, _ = calib.vehicle_masks(seg, kinds)
        vm = calib.target_mask(seg, vm, "hareket")
        if vm.any():                                   # araç parçalarında duruşa giden süre payı
            cvm["stop_share"] = round(1 - float(seg["moving"][vm].sum() / seg["duration"][vm].sum()), 3)
        result["calibration"] = {"vehicle": cv, "walking": cw, "vehicle_moving": cvm}
        pct = lambda v: "—" if v is None else f"%{v * 100:.0f}"
        sgn = lambda v: "—" if v is None else f"%{v * 100:+.0f}"
        print("  Kalibrasyon önerisi (5 katlı iz bazlı çapraz doğrulama; hata = izin toplam süresi, görülmemiş izlerde)")
        for name, r in (("Araç (toplam süre)", cv), ("Araç (hareket süresi)", cvm), ("Yaya", cw)):
            if "before" not in r:
                print(f"    {name}: {r.get('note', 'yeterli veri yok')}")
                continue
            b, a = r["before"], r["after_cv"]
            print(f"    {name}: {b['tracks']} iz · hata {pct(b['median_abs_error'])} → {pct(a['median_abs_error'])}"
                  f" · yön {sgn(b['median_bias'])} → {sgn(a['median_bias'])}  (+ = model süreyi uzun buluyor)")
        for name, r in (("toplam", cv), ("hareket", cvm)):
            if "suggested_road_speeds" in r:
                print(f"          önerilen yol hızları ({name}): " + " · ".join(
                    f"{k} {v['now_kmh']:.0f} → {v['suggested_kmh']:.0f}" for k, v in r["suggested_road_speeds"].items()))
        if "stop_share" in cvm:
            print(f"          araç parçalarında duruşa giden süre: %{cvm['stop_share'] * 100:.0f}")
        if "tobler_suggested" in cw:
            n, t = cw["tobler_now"], cw["tobler_suggested"]
            print(f"          önerilen Tobler: a {n['a']} → {t['a']}, b {n['b']} → {t['b']}, c {n['c']} → {t['c']}"
                  f" (düz yolda {cw['flat_speed_kmh']['now']} → {cw['flat_speed_kmh']['suggested']} km/sa, molalar dahil)")
        if transfer is not None:
            src_name, src = transfer
            tv = calib.evaluate_vehicle_transfer(seg, kinds, src.get("vehicle", {}))
            tw = calib.evaluate_walking_transfer(seg, kinds, src.get("walking", {}))
            tvm = calib.evaluate_vehicle_transfer(seg, kinds, src.get("vehicle_moving", {}), target="hareket")
            result["calibration_transfer"] = {"from": src_name, "vehicle": tv, "walking": tw, "vehicle_moving": tvm}
            print(f"  Başka bölgenin katsayılarıyla ({src_name}'da ayarlandı, burada hiç görmeden):")
            for name, r in (("Araç (toplam süre)", tv), ("Araç (hareket süresi)", tvm), ("Yaya", tw)):
                if "before" not in r:
                    print(f"    {name}: {r.get('note', 'yeterli veri yok')}")
                    continue
                b, a = r["before"], r["after_transfer"]
                print(f"    {name}: {b['tracks']} iz · hata {pct(b['median_abs_error'])} → {pct(a['median_abs_error'])}"
                      f" · yön {sgn(b['median_bias'])} → {sgn(a['median_bias'])}")
        if "before" in cv or "before" in cw:
            plot_calibration(out / "9_kalibrasyon.png", cv, cw, f"Kalibrasyonun etkisi · {cfg.title}")
    except Exception as ex:   # ağ yok, API kapalı vb.: hattı durdurma, raporla
        print(f"  ! GPS doğrulaması atlandı: {ex}")
        result["gps_walking"] = {"error": str(ex)}

    # --- B) OSRM ile araç süreleri -------------------------------------------------------
    try:
        rng = np.random.default_rng(42)
        cand = np.argwhere((roads >= 1) & (roads <= osm.LOCAL))
        rng.shuffle(cand)
        pts = []
        for r, c in cand:                                        # birbirinden en az 2 km uzak 10 nokta
            if all(np.hypot(r - a, c - b) * grid.cell >= 2000 for a, b in pts):
                pts.append((int(r), int(c)))
            if len(pts) == 10:
                break
        lonlats = [grid.lonlat_of(r, c) for r, c in pts]
        data = osrm_src.fetch_table(lonlats, raw_dir / f"osrm_{cfg.name}.json")
        osrm_s = np.array([[np.nan if v is None else v for v in row] for row in data["durations"]], dtype=float)
        road_speed = np.where((roads >= 1) & (roads <= osm.TRACK), speeds["arac"], 0.0)   # sadece yollar: OSRM ile aynı koşul
        T = rt.edge_times(grid.cell, road_speed)
        model_s = np.full_like(osrm_s, np.nan)
        for i, s in enumerate(pts):
            g, _ = rt.costs_from(T, s)
            for j, e in enumerate(pts):
                if i != j and np.isfinite(g[e]):
                    model_s[i, j] = g[e]
        np.fill_diagonal(osrm_s, np.nan)
        orep = val.osrm_report(model_s, osrm_s)
        result["osrm_vehicle"] = orep
        print(f"  Araç (yollar): {orep['pairs']} çift · bizim/OSRM süre oranı (ortanca) {orep['median_ratio']}"
              f" · ±%25 içinde %{(orep['within_25pct'] or 0) * 100:.0f}")
        plot_osrm(out / "9_dogrulama_osrm.png", model_s / 60, osrm_s / 60, orep,
                  f"Araç modeli ve OSRM · {cfg.title}")
    except Exception as ex:
        print(f"  ! OSRM doğrulaması atlandı: {ex}")
        result["osrm_vehicle"] = {"error": str(ex)}

    drive = result.get("gps_driving", {})
    if drive.get("by_road_class"):
        plot_driving(out / "9_dogrulama_arac.png", drive, result.get("osrm_vehicle"),
                     f"Araç modeli ve gerçek sürüş · {cfg.title}")
    (out / "validation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    # summary.json'a özet: grafik eğrisi ve iz başına hata listeleri validation.json'da kalır
    def slim(d: dict) -> dict:
        return {k: (slim(v) if isinstance(v, dict) else v) for k, v in d.items()
                if k != "grade_curve" and not str(k).startswith("errors_")}
    return slim(result)


def main() -> None:
    ap = argparse.ArgumentParser(description="Ergunekon arazi analiz hattı")
    ap.add_argument("--config", default="config/uludag.json")
    ap.add_argument("--mobility", default="config/mobility.json")
    ap.add_argument("--routes", default="config/routes.json")
    ap.add_argument("--skip-mobility", action="store_true", help="arazi örtüsü/yol/geçilebilirlik/rota adımlarını atla")
    ap.add_argument("--skip-validation", action="store_true", help="gerçek veriyle doğrulama adımını atla")
    ap.add_argument("--transfer", help="başka bölgenin validation.json'u: oradaki kalibrasyonu bu bölgede sına")
    ap.add_argument("--dijkstra", action="store_true", help="karşılaştırma için rotaları bir de saf Dijkstra ile hesapla")
    args = ap.parse_args()

    cfg = load_config(ROOT / args.config)
    raw_dir = ROOT / "data" / "raw"
    out = ROOT / "data" / "output" / cfg.name
    print(f"Bölge: {cfg.title}  |  bbox: {cfg.bbox}  |  çözünürlük: {cfg.resolution_m:g} m")

    with step("1. Veri indirme"):
        tiles = download_tiles(cfg.bbox, raw_dir)

    with step("2. Izgara (birleştir + UTM'ye çevir)"):
        grid = build_grid(tiles, cfg.bbox, cfg.resolution_m)
        h, w = grid.shape
        nan_ratio = float(np.isnan(grid.dem).mean())
        print(f"  {w} x {h} hücre (~{w * grid.cell / 1000:.1f} km x {h * grid.cell / 1000:.1f} km), "
              f"koordinat sistemi {grid.crs.to_string()}, boş hücre oranı %{nan_ratio * 100:.2f}")
        write_geotiff(out / "dem.tif", grid.dem, grid, nodata=np.nan)

    with step("3. Eğim, bakı, gölgelendirme"):
        slope = slope_degrees(grid.dem, grid.cell)
        aspect = aspect_degrees(grid.dem, grid.cell)
        shade = hillshade(grid.dem, grid.cell)
        write_geotiff(out / "slope.tif", slope, grid, nodata=np.nan)
        write_geotiff(out / "aspect.tif", aspect, grid, nodata=np.nan)

    with step("4. Görüş analizi"):
        o = cfg.observer
        rc_given = grid.rowcol_of(o.lon, o.lat)
        rc = snap_to_highest(grid, rc_given, o.snap_to_highest_within_m)
        obs_lon, obs_lat = grid.lonlat_of(*rc)
        print(f"  gözlemci: verilen hücre {rc_given} -> en yüksek komşu {rc} "
              f"({obs_lat:.5f}, {obs_lon:.5f}), yükseklik {grid.dem[rc]:.0f} m")
        t0 = time.perf_counter()
        vis = viewshed(grid.dem, grid.cell, rc, observer_height=o.height_m,
                       target_height=cfg.viewshed.target_height_m, max_distance=cfg.viewshed.max_distance_m)
        viewshed_only = time.perf_counter() - t0
        write_geotiff(out / "viewshed.tif", vis.astype(np.uint8), grid, nodata=255)

    with step("5. Önizlemeler"):
        valid = ~np.isnan(grid.dem)
        save_png(out / "1_kabartma.png", shade, f"{cfg.title} · kabartma (hillshade)")
        save_png(out / "2_yukseklik.png", grid.dem, "Yükseklik (m)", cmap="terrain", colorbar_label="metre")
        save_png(out / "3_egim.png", slope, "Eğim (derece)", cmap="magma", vmin=0, vmax=45, colorbar_label="derece")
        save_png(out / "4_gorus.png", shade, f"Görüş alanı · gözlemci {grid.dem[rc]:.0f} m",
                 overlay=vis & valid, marker=rc)
    mobility_summary = None
    routes_summary = None
    validation_summary = None
    if not args.skip_mobility:
        mcfg = json.loads((ROOT / args.mobility).read_text(encoding="utf-8"))

        with step("6. Arazi örtüsü (ESA WorldCover)"):
            crop = lcsrc.fetch_crop(cfg.bbox, raw_dir)
            lc = lcsrc.landcover_on_grid(crop, grid)
            write_geotiff(out / "landcover.tif", lc, grid, nodata=0)
            save_categorical_png(out / "5_arazi_ortusu.png", lc, lcsrc.CLASSES, "Arazi örtüsü (ESA WorldCover 2021)", shade)

        with step("7. Yollar ve akarsular (OpenStreetMap)"):
            data = osm.fetch_osm(cfg.bbox, raw_dir / f"osm_{cfg.name}.json")
            roads = osm.roads_on_grid(data, grid)
            water = osm.waterways_on_grid(data, grid)
            write_geotiff(out / "roads.tif", roads, grid, nodata=0)
            write_geotiff(out / "waterways.tif", water, grid, nodata=0)
            road_pal = {k: (v[0], c) for (k, v), c in zip(osm.ROAD_CLASSES.items(), ["#a50f15", "#d7261e", "#e8590c", "#f08a24", "#f4c430", "#8b5a2b", "#6b6b6b"])}
            save_categorical_png(out / "6_yollar.png", roads, road_pal, "Yollar (OpenStreetMap)", shade, alpha=0.95)
            print(f"  yol hücresi: %{(roads > 0).mean() * 100:.1f}, akarsu hücresi: %{(water > 0).mean() * 100:.1f}")
            # Yol eğimi: yamacın en dik eğimi değil, yolun KENDİ boyunca ölçülen eğim (roadgrade.py başındaki açıklama)
            road_slope = roadgrade.road_grade_raster(osm.road_lines_utm(data, grid), grid.dem,
                                                     grid.transform.c, grid.transform.f, grid.cell)
            road_slope = roadgrade.fill_road_gaps(road_slope, roads)
            write_geotiff(out / "road_slope.tif", road_slope, grid)
            for name, m in (("bütün yollar", roads > 0), ("toprak yol", roads == osm.TRACK)):
                if m.any():                               # bölgede o yol türü yoksa atla
                    print(f"  {name} eğimi (ortanca): arazi {np.nanmedian(slope[m]):.1f}° → yol boyunca {np.nanmedian(road_slope[m]):.1f}°")

        with step("8. Geçilebilirlik"):
            mobility_summary = {}
            speeds = {}                                   # rota adımı için sakla
            palette = {i: (CLASS_TR[i], CLASS_COLORS[i]) for i in range(5)}
            for key, fn in (("yaya", foot_speed), ("arac", vehicle_speed)):
                p = mcfg["profiles"][key]
                if key == "arac":                         # araç: yol hücrelerinde yolun kendi eğimi
                    speed = fn(slope, lc, roads, water, p, road_slope=road_slope)
                else:
                    speed = fn(slope, lc, roads, water, p)
                speeds[key] = speed
                cls = classify(speed, mcfg["classes"], p.get("class_scale", 1.0))
                write_geotiff(out / f"speed_{key}.tif", speed, grid)
                write_geotiff(out / f"mobility_{key}.tif", cls, grid, nodata=255)
                save_categorical_png(out / f"7_gecilebilirlik_{key}.png", cls, palette,
                                     f"Geçilebilirlik · {p['title']}", shade)
                mobility_summary[key] = {
                    "mean_speed_kmh": round(float(speed[valid].mean()), 2),
                    "class_share": {CLASS_TR[i]: round(float((cls[valid] == i).mean()), 4) for i in range(5)},
                }
                print(f"  {p['title']:12s} ort. hız {mobility_summary[key]['mean_speed_kmh']:5.2f} km/sa · " +
                      " · ".join(f"{n} %{v * 100:.0f}" for n, v in mobility_summary[key]["class_share"].items()))

        with step("9. Rota planlama (A*)"):
            rcfg = json.loads((ROOT / args.routes).read_text(encoding="utf-8"))
            surface = foot_surface_factor(slope, lc, roads, water, mcfg["profiles"]["yaya"])
            tables: dict = {}

            def table(profile: str, penalty: float):
                """Kenar süre tablosu; aynı (profil, ceza) için bir kez hesaplanır."""
                if (profile, penalty) not in tables:
                    vis_arg = vis if penalty > 0 else None
                    if profile == "yaya":   # yönlü model: Tobler(dz/d) × zemin çarpanı
                        tables[(profile, penalty)] = rt.edge_times(grid.cell, dem=grid.dem, surface=surface,
                                                                   visible=vis_arg, visibility_penalty=penalty)
                    else:                   # yönsüz: hız haritasından
                        tables[(profile, penalty)] = rt.edge_times(grid.cell, speeds[profile],
                                                                   visible=vis_arg, visibility_penalty=penalty)
                return tables[(profile, penalty)]

            routes_summary, features = {}, []
            snap = int(rcfg.get("snap_radius_m", 900) // grid.cell)
            # routes.json'daki başlangıç/hedef noktaları belli bir bölgeye ait (ör. Uludağ). Başka bir bölgede bu noktalar
            # kutunun dışında kalır; o yüzden "region" bu bölge değilse rotaları atlıyoruz (hattın geri kalanı çalışır).
            region = rcfg.get("region")
            if region and region != cfg.name:
                print(f"  {args.routes} '{region}' bölgesine ait; bu bölge ({cfg.name}) için rota atlandı")
            for R in (rcfg["routes"] if not region or region == cfg.name else []):
                print(f"  {R['title']}")
                drawn, routes_summary[R["key"]] = [], {}
                for V in rcfg["variants"]:
                    pen = float(V.get("visibility_penalty", 0))
                    T = table(V["profile"], pen)
                    real = table(V["profile"], 0.0) if pen > 0 else None
                    vmax = rt.max_speed_ms(surface=surface) if V["profile"] == "yaya" else rt.max_speed_ms(speeds[V["profile"]])
                    s = rt.nearest_passable(grid.rowcol_of(R["start"]["lon"], R["start"]["lat"]), T, snap)
                    e = rt.nearest_passable(grid.rowcol_of(R["end"]["lon"], R["end"]["lat"]), T, snap)
                    res = rt.astar(T, s, e, grid.cell, vmax, real_times=real)
                    ex = rt.exposure(res, vis)
                    info = {"length_km": round(res.length_m(grid.cell) / 1000, 2),
                            "minutes": round(res.total_seconds / 60, 1),
                            "climb_m": round(float(np.clip(np.diff(grid.dem[res.path[:, 0], res.path[:, 1]]), 0, None).sum())),
                            **ex, "expanded_nodes": res.expanded, "search_seconds": round(res.seconds, 2)}
                    line = (f"    {V['title']:26s} {info['length_km']:5.1f} km  {info['minutes']:6.0f} dk  "
                            f"tırmanış {info['climb_m']:4d} m  görünür {ex['visible_minutes']:5.1f} dk  "
                            f"| A* {res.expanded:,} düğüm, {res.seconds:.2f} sn")
                    if args.dijkstra:
                        dj = rt.astar(T, s, e, grid.cell, vmax, real_times=real, heuristic=False)
                        info["dijkstra"] = {"expanded_nodes": dj.expanded, "search_seconds": round(dj.seconds, 2),
                                            "same_cost": bool(abs(dj.cost - res.cost) < 1e-6 * max(1.0, res.cost))}
                        line += f" | Dijkstra {dj.expanded:,} düğüm, {dj.seconds:.2f} sn"
                    print(line)
                    routes_summary[R["key"]][V["key"]] = info
                    drawn.append({"path": res.path, "color": V["color"],
                                  "label": f"{V['title']}: {info['minutes']:.0f} dk, görünür {ex['visible_minutes']:.0f} dk"})
                    features.append({"path": res.path, "properties": {"route": R["key"], "variant": V["key"],
                                                                      "title": f"{R['title']} · {V['title']}", **info}})
                save_routes_png(out / f"8_rota_{R['key']}.png", shade, vis, drawn, R["title"])
            write_routes_geojson(out / "routes.geojson", features, grid)

        if not args.skip_validation:
            with step("10. Doğrulama (gerçek veriyle karşılaştırma)"):
                transfer = None
                if args.transfer:                              # ör. data/output/uludag/validation.json → ("uludag", ...)
                    tp = ROOT / args.transfer
                    transfer = (tp.parent.name, json.loads(tp.read_text(encoding="utf-8"))["calibration"])
                validation_summary = validation_step(cfg, grid, raw_dir, out, lc, roads, surface, speeds, mcfg, transfer)

    with step("11. Özet"):
        summary = {
            "region": cfg.name,
            "grid": {"width": w, "height": h, "cell_m": grid.cell, "crs": grid.crs.to_string(),
                     "nodata_ratio": round(nan_ratio, 5)},
            "elevation_m": {"min": round(float(np.nanmin(grid.dem)), 1), "max": round(float(np.nanmax(grid.dem)), 1),
                            "mean": round(float(np.nanmean(grid.dem)), 1)},
            "slope_deg": {"mean": round(float(np.nanmean(slope)), 2),
                          "p90": round(float(np.nanpercentile(slope, 90)), 2),
                          "share_over_30": round(float(np.nanmean(slope > 30)), 4)},
            "observer": {"row": rc[0], "col": rc[1], "lat": round(obs_lat, 6), "lon": round(obs_lon, 6),
                         "ground_m": round(float(grid.dem[rc]), 1), "eye_height_m": o.height_m},
            "viewshed": {"visible_share": round(float(vis[valid].mean()), 4),
                         "visible_km2": round(float(vis[valid].sum() * grid.cell ** 2 / 1e6), 2),
                         "max_distance_m": cfg.viewshed.max_distance_m,
                         "compute_seconds": round(viewshed_only, 3)},
            "mobility": mobility_summary,
            "routes": routes_summary,
            "validation": validation_summary,
            "timings_s": timings,
        }
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n────────── ÖZET ──────────")
    print(f"Yükseklik: {summary['elevation_m']['min']:.0f} – {summary['elevation_m']['max']:.0f} m")
    print(f"Ortalama eğim: {summary['slope_deg']['mean']:.1f}°, 30°'den dik alan: %{summary['slope_deg']['share_over_30'] * 100:.1f}")
    print(f"Görünen alan: {summary['viewshed']['visible_km2']} km² (%{summary['viewshed']['visible_share'] * 100:.1f}), "
          f"hesaplama {summary['viewshed']['compute_seconds']:.2f} sn")
    print(f"Çıktılar: {out}")


if __name__ == "__main__":
    main()
