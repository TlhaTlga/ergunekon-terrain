// Ergunekon arazi motoru, tarayıcı sürümü.
// Python hattındaki terrain/analysis/viewshed.py ve route.py'nin birebir JavaScript karşılığı.
// Python referanstır; bu dosya aynı algoritmaları etkileşimli kullanım için tarayıcıda çalıştırır.

export const NB = [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 1], [1, -1], [1, 0], [1, 1]];
const KMH = 1 / 3.6;
const CURV = (1 - 0.13) / (2 * 6371000);

// numpy.rint ile aynı: tam yarımlarda çift sayıya yuvarla
function rint(x) {
  const f = Math.floor(x), d = x - f;
  if (d > 0.5) return f + 1;
  if (d < 0.5) return f;
  return f % 2 === 0 ? f : f + 1;
}

// R2 görüş analizi: ızgara kenarındaki her hücreye bir ışın; ışın boyunca "ufuk" (en büyük yükselme oranı) tutulur
export function viewshed(g, r0, c0, eyeH = 1.7, maxDist = 20000, targetH = 0) {
  const { rows: h, cols: w, cell, dem } = g;
  const vis = new Uint8Array(h * w);
  const zEye = dem[r0 * w + c0] + eyeH;
  vis[r0 * w + c0] = 1;
  const ray = (pr, pc) => {
    const dr = pr - r0, dc = pc - c0, steps = Math.max(Math.abs(dr), Math.abs(dc));
    if (steps === 0) return;
    let horizon = -Infinity;
    for (let k = 1; k <= steps; k++) {
      const t = k / steps;
      const rr = rint(r0 + dr * t), cc = rint(c0 + dc * t);
      const dist = Math.hypot(rr - r0, cc - c0) * cell;
      if (dist <= 0) continue;
      const z = dem[rr * w + cc] - CURV * dist * dist;     // dünyanın eğriliği
      if (dist <= maxDist && (z + targetH - zEye) / dist >= horizon) vis[rr * w + cc] = 1;
      horizon = Math.max(horizon, (z - zEye) / dist);
    }
  };
  for (let c = 0; c < w; c++) { ray(0, c); ray(h - 1, c); }
  for (let r = 1; r < h - 1; r++) { ray(r, 0); ray(r, w - 1); }
  return vis;
}

// BİNALAR: bina boylarını ızgaraya yaz. Python'daki terrain/analysis/viewshed.py → building_heights'ın birebir
// karşılığı (oradaki 6. bölüm ve fonksiyon açıklaması). list = buildings.json: [{h, p: [[sütun, satır], ...]}].
// Her hücreye, MERKEZİ binanın içinde kalan en yüksek binanın boyu yazılır; bina yoksa 0.
// "İçinde mi?": çift-tek kuralı. Hücre merkezinden sağa bir ışın çek; çokgenin kenarlarını tek sayıda kesiyorsa içeride.
export function buildingHeights(list, rows, cols) {
  const hgt = new Float64Array(rows * cols);
  for (const b of list) {
    const p = b.p, n = p.length;
    if (n < 3) continue;
    let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
    for (const [x, y] of p) { xmin = Math.min(xmin, x); xmax = Math.max(xmax, x); ymin = Math.min(ymin, y); ymax = Math.max(ymax, y); }
    const c0 = Math.max(Math.ceil(xmin), 0), c1 = Math.min(Math.floor(xmax), cols - 1);   // binanın çevresindeki kutu
    const r0 = Math.max(Math.ceil(ymin), 0), r1 = Math.min(Math.floor(ymax), rows - 1);
    for (let r = r0; r <= r1; r++) {
      for (let c = c0; c <= c1; c++) {
        let inside = false;
        for (let k = 0; k < n; k++) {
          const [x1, y1] = p[k], [x2, y2] = p[(k + 1) % n];      // son nokta ilkine bağlanır
          if ((y1 > r) !== (y2 > r)) {                           // kenarın bir ucu üstte, öbürü altta
            const dy = y2 !== y1 ? y2 - y1 : 1;
            if (c < x1 + (r - y1) * (x2 - x1) / dy) inside = !inside;   // kesişme noktası sağda: say
          }
        }
        if (inside && b.h > hgt[r * cols + c]) hgt[r * cols + c] = b.h;   // üst üste binende yüksek olan kazanır
      }
    }
  }
  return hgt;
}

// Binalı görüşün üç sınıfı (Python: visibility_classes): 2 = görünür, 1 = bina arkasında, 0 = görünmez.
// İki görüş hesaplanır: yalnız arazi ve arazi + binalar. Binalar yalnız saklayabildiği için ikincisi birincinin
// içindedir; aradaki fark "bina arkasında" sınıfı: sonucu bina boylarına bağlı (boyların çoğu tahmin).
// Gözlemci çatıdaysa iki hesapta da göz çatının üstünde: ikisi aynı gözden bakmalı ki fark anlamlı olsun.
export function visibilityClasses(g, heights, r0, c0, eyeH = 1.7, maxDist = 20000, targetH = 0) {
  const n = g.rows * g.cols, surf = new Float64Array(n);
  for (let i = 0; i < n; i++) surf[i] = g.dem[i] + heights[i];
  const roof = heights[r0 * g.cols + c0];
  const terrainOnly = viewshed(g, r0, c0, eyeH + roof, maxDist, targetH);
  const withBld = viewshed({ ...g, dem: surf }, r0, c0, eyeH, maxDist, targetH);
  const out = new Uint8Array(n);
  for (let i = 0; i < n; i++) out[i] = withBld[i] ? 2 : terrainOnly[i] ? 1 : 0;
  return out;
}

// HAKİM NOKTA ADAYI: (r0, c0) hücresinin radiusM metre çevresindeki EN YÜKSEK hücre.
// Python'daki terrain/grid.py → snap_to_highest fonksiyonunun birebir karşılığı.
//
// Neden gerekli? Görüş, gözlemcinin dibindeki araziye çok duyarlı: %15'lik bir yamaçta duran birinin 20 m
// arkasındaki zemin gözünden 3 m yüksek olabilir ve o yöndeki her şeyi saklar (viewshed.py, 2. bölümdeki oran
// kuralı). Tepeye birkaç on metre çıkmak görüşü kat kat artırabilir. Ama bu bir KARAR: hakim nokta düşmanın da
// gördüğü yerdir. O yüzden bu fonksiyon sadece ADAY bulur; taşıyıp taşımamayı kullanıcı seçer (viewer.html).
//
// Nasıl arıyoruz? Merkezin etrafındaki kare pencerede (2k+1 × 2k+1 hücre) dolaşıp sadece DAİRE içindekilere
// bakıyoruz: Δsatır² + Δsütun² ≤ k² (Pisagor; karekök almaya gerek yok, kareler aynı sırada büyür).
// Eşitlikte ilk bulunan kalır (satır satır, soldan sağa tarama); Python'daki np.argmax da ilkini seçer.
// Tek fark: penceredeki HER hücrenin verisi yoksa (NaN) burada nokta yerinde kalır; Python'da pencerenin köşesine
// kayar (grid.py'deki nota bak). Copernicus'ta boşluk olmadığı için pratikte iki sürüm aynı sonucu verir.
export function snapHighest(g, r0, c0, radiusM) {
  const { rows: h, cols: w, cell, dem } = g;
  const k = Math.floor(radiusM / cell);                    // yarıçap kaç hücre? ör. 100 m / 10 m = 10
  if (k <= 0) return [r0, c0];
  let best = -Infinity, br = r0, bc = c0;
  for (let r = Math.max(0, r0 - k); r <= Math.min(h - 1, r0 + k); r++)
    for (let c = Math.max(0, c0 - k); c <= Math.min(w - 1, c0 + k); c++) {
      if ((r - r0) ** 2 + (c - c0) ** 2 > k * k) continue;   // dairenin dışı
      const z = dem[r * w + c];
      if (z > best) { best = z; br = r; bc = c; }           // NaN ile karşılaştırma hep false: veri yoksa atlanır
    }
  return [br, bc];
}

// Bir adımın gerçek süresi (sn); geçilemezse Infinity
function stepTime(g, mode, u, v, dist) {
  if (mode === 'yaya') {
    const fu = g.foot[u], fv = g.foot[v];
    if (fu <= 0 || fv <= 0) return Infinity;
    const grade = (g.dem[v] - g.dem[u]) / dist;
    return dist / (0.5 * (fu + fv) * 6 * Math.exp(-3.5 * Math.abs(grade + 0.05)) * KMH);   // Tobler, yönlü
  }
  const su = g.car[u], sv = g.car[v];
  if (su <= 0 || sv <= 0) return Infinity;
  return dist * 0.5 * (1 / (su * KMH) + 1 / (sv * KMH));
}

export function maxSpeedMs(g, mode) {
  let m = 0;
  const a = mode === 'yaya' ? g.foot : g.car;
  for (let i = 0; i < a.length; i++) if (a[i] > m) m = a[i];
  return (mode === 'yaya' ? m * 6 : m) * KMH;
}

// Tıklanan nokta su/uçurum gibi geçilmez bir hücreye düştüyse en yakın geçilebilir hücre
export function nearestPassable(g, mode, r0, c0, radius = 30) {
  const a = mode === 'yaya' ? g.foot : g.car, { rows: h, cols: w } = g;
  const ok = (r, c) => {
    if (a[r * w + c] <= 0) return false;
    for (const [dr, dc] of NB) {
      const rr = r + dr, cc = c + dc;
      if (rr >= 0 && rr < h && cc >= 0 && cc < w && a[rr * w + cc] > 0) return true;
    }
    return false;
  };
  if (ok(r0, c0)) return [r0, c0];
  let best = null, bd = Infinity;
  for (let r = Math.max(0, r0 - radius); r <= Math.min(h - 1, r0 + radius); r++)
    for (let c = Math.max(0, c0 - radius); c <= Math.min(w - 1, c0 + radius); c++) {
      const d = (r - r0) ** 2 + (c - c0) ** 2;
      if (d < bd && ok(r, c)) { bd = d; best = [r, c]; }
    }
  return best;
}

// İkili yığın (öncelikli kuyruk): en küçük f önce çıkar
class Heap {
  constructor(n = 1 << 16) { this.k = new Float64Array(n); this.g = new Float64Array(n); this.v = new Int32Array(n); this.n = 0; }
  push(key, gv, node) {
    if (this.n === this.k.length) {
      const grow = (A, B) => { const x = new B(A.length * 2); x.set(A); return x; };
      this.k = grow(this.k, Float64Array); this.g = grow(this.g, Float64Array); this.v = grow(this.v, Int32Array);
    }
    let i = this.n++;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (this.k[p] <= key) break;
      this.k[i] = this.k[p]; this.g[i] = this.g[p]; this.v[i] = this.v[p]; i = p;
    }
    this.k[i] = key; this.g[i] = gv; this.v[i] = node;
  }
  pop() {   // [g, düğüm]
    const g0 = this.g[0], v0 = this.v[0];
    const k = this.k[--this.n], gv = this.g[this.n], node = this.v[this.n];
    let i = 0;
    for (;;) {
      let c = 2 * i + 1;
      if (c >= this.n) break;
      if (c + 1 < this.n && this.k[c + 1] < this.k[c]) c++;
      if (this.k[c] >= k) break;
      this.k[i] = this.k[c]; this.g[i] = this.g[c]; this.v[i] = this.v[c]; i = c;
    }
    this.k[i] = k; this.g[i] = gv; this.v[i] = node;
    return [g0, v0];
  }
}

// A*: f = g + h, h = kuş uçuşu / en yüksek hız (iyimser → en iyi yol garantili)
export function astar(g, mode, start, goal, { vis = null, penalty = 0, heuristic = true } = {}) {
  const t0 = performance.now();
  const { rows: h, cols: w, cell } = g, n = h * w;
  const s = start[0] * w + start[1], e = goal[0] * w + goal[1], [gr, gc] = goal;
  const kh = heuristic ? cell / maxSpeedMs(g, mode) : 0;
  const G = new Float64Array(n).fill(Infinity), parent = new Int32Array(n).fill(-1), closed = new Uint8Array(n);
  const DIST = NB.map(([dr, dc]) => cell * Math.hypot(dr, dc));
  const heap = new Heap();
  G[s] = 0; heap.push(kh * Math.hypot(start[0] - gr, start[1] - gc), 0, s);
  let expanded = 0;
  while (heap.n) {
    const [gu, u] = heap.pop();
    if (closed[u]) continue;
    closed[u] = 1; expanded++;
    if (u === e) break;
    const ur = (u / w) | 0, uc = u - ur * w;
    for (let k = 0; k < 8; k++) {
      const vr = ur + NB[k][0], vc = uc + NB[k][1];
      if (vr < 0 || vr >= h || vc < 0 || vc >= w) continue;
      const v = vr * w + vc;
      if (closed[v]) continue;
      let t = stepTime(g, mode, u, v, DIST[k]);
      if (t === Infinity) continue;
      if (vis && penalty > 0) t *= 1 + penalty * vis[v];          // görünür hücreye adım: cezalı
      const ng = gu + t;
      if (ng < G[v]) { G[v] = ng; parent[v] = u; heap.push(ng + kh * Math.hypot(vr - gr, vc - gc), ng, v); }
    }
  }
  if (!closed[e]) return null;
  const nodes = [e];
  while (nodes[nodes.length - 1] !== s) nodes.push(parent[nodes[nodes.length - 1]]);
  nodes.reverse();
  // gerçek süre, uzunluk, tırmanış, görünürlük (ceza hariç)
  let seconds = 0, length = 0, climb = 0, visSec = 0;
  const steps = [];
  for (let i = 1; i < nodes.length; i++) {
    const u = nodes[i - 1], v = nodes[i];
    const d = cell * Math.hypot(((v / w) | 0) - ((u / w) | 0), (v % w) - (u % w));
    const t = stepTime(g, mode, u, v, d);
    steps.push(t);
    seconds += t; length += d; climb += Math.max(0, g.dem[v] - g.dem[u]);
    if (vis && vis[v]) visSec += t;
  }
  return { nodes, steps, seconds, length, climb, visSec, cost: G[e], expanded, ms: performance.now() - t0 };
}

// ---- DARBOĞAZ ANALİZİ ----
// Python'daki terrain/analysis/bottleneck.py'nin birebir karşılığı; neden ve nasıl orada uzun uzun anlatılıyor.
// Kısaca: rotanın üzerinde her ~50 m'de bir küçük bir daireyi "kesiyoruz" (araç hızı 0), A*'ı yeniden çalıştırıyoruz.
// Yeni süre − eski süre = o noktanın kesilmesinin maliyeti. Yol bulunamazsa maliyet Infinity (gerçek darboğaz).
export const CUT_RADIUS = 1.5;      // hücre; 3 × 3 blok. Daha küçüğü çapraz yolda köşeden "sıyrılmaya" izin verir.

// Araç hız haritasının KOPYASINDA kesinti dairelerini 0 yap. g'nin kendisine dokunmaz (yaya ızgarası aynen kalır).
export function applyCuts(g, centers, radius = CUT_RADIUS) {
  const car = Float64Array.from(g.car), { rows: h, cols: w } = g, k = Math.floor(radius), r2 = radius * radius;
  for (const [r0, c0] of centers)
    for (let r = Math.max(0, r0 - k); r <= Math.min(h - 1, r0 + k); r++)
      for (let c = Math.max(0, c0 - k); c <= Math.min(w - 1, c0 + k); c++)
        if ((r - r0) ** 2 + (c - c0) ** 2 <= r2) car[r * w + c] = 0;    // Pisagor: daire içi
  return { ...g, car };
}

// Rota boyunca kesinti denenecek noktalar: { idx: rotadaki sıra, along: başlangıçtan metre }.
// Kümülatif mesafe: cum[0] = 0, cum[i] = cum[i-1] + adım uzunluğu. Her `step` metrede bir, o mesafeye ilk ulaşan nokta.
// pts: [[satır, sütun], ...] (ızgarada tam sayı hücreler, grafta kesirli düğüm koordinatları).
export function cutPositionsRC(pts, cell, spacing = 50, maxCuts = 60) {
  const cum = [0];
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i][0] - pts[i - 1][0], b = pts[i][1] - pts[i - 1][1];
    cum.push(cum[i - 1] + Math.sqrt(a * a + b * b) * cell);   // hypot değil: karekök tam yuvarlanır, Python'la aynı
  }
  const total = cum[cum.length - 1], step = Math.max(spacing, total / maxCuts), out = [];
  let i = 0;
  for (let k = 1; k * step < total; k++) {
    while (cum[i] < k * step) i++;                  // numpy searchsorted ile aynı: ≥ hedef olan ilk konum
    if (!out.length || out[out.length - 1].idx !== i) out.push({ idx: i, along: cum[i] });
  }
  return out;
}
// Izgara rotası için: hücre numaralarını (satır, sütun)'a çevirip çekirdeği çağır.
export function cutPositions(nodes, w, cell, spacing = 50, maxCuts = 60) {
  return cutPositionsRC(nodes.map((n) => [(n / w) | 0, n % w]), cell, spacing, maxCuts);
}

// Tek bir kesintinin maliyeti (sn). start/goal: [satır, sütun]; base: kesintisiz süre.
// Kesinti dairesi başlangıcı ya da hedefi içine alıyorsa null (aracın durduğu yeri kesmek anlamsız).
// via: ara noktalar [[satır, sütun], ...] (plan karşılaştırma). Verilirse yol başlangıç → ara noktalar → hedef diye
// parça parça aranır; kesinti dairesi bir ara noktayı kapsıyorsa da null (o noktayı kesmek planı değiştirmek olur).
export function cutCost(g, start, goal, base, rc, radius = CUT_RADIUS, via = []) {
  const r2 = radius * radius, P = [start, ...via, goal];
  for (const p of P) if ((p[0] - rc[0]) ** 2 + (p[1] - rc[1]) ** 2 <= r2) return null;
  const cg = applyCuts(g, [rc], radius);
  let sec = 0;
  for (let i = 0; i + 1 < P.length; i++) {
    const r = astar(cg, 'arac', P[i], P[i + 1]);
    if (!r) return Infinity;
    sec += r.seconds;
  }
  return sec - base;
}

// Rotanın bütün kesinti noktaları (rota sırasıyla). route: astar'ın sonucu (araç).
export function bottlenecks(g, route, { spacing = 50, maxCuts = 60, radius = CUT_RADIUS } = {}) {
  const w = g.cols, rc = (n) => [(n / w) | 0, n % w];
  const start = rc(route.nodes[0]), goal = rc(route.nodes[route.nodes.length - 1]), out = [];
  for (const p of cutPositions(route.nodes, w, g.cell, spacing, maxCuts)) {
    const at = rc(route.nodes[p.idx]), extra = cutCost(g, start, goal, route.seconds, at, radius);
    if (extra !== null) out.push({ idx: p.idx, rc: at, along: p.along, extra });
  }
  return out;
}

// Art arda gelen, maliyeti ≤ sameS saniye farklı kesintileri tek "yol parçası" yap (iki kavşak arası cadde:
// nereden kesilirse kesilsin dolanma yolu aynı). En pahalıdan ucuza sıralı.
export function groupCuts(cuts, sameS = 2) {
  const groups = [];
  for (const c of cuts) {
    const g = groups[groups.length - 1], p = g && g[g.length - 1];
    if (p && ((p.extra === Infinity && c.extra === Infinity) || Math.abs(p.extra - c.extra) <= sameS)) g.push(c);
    else groups.push([c]);
  }
  return groups.map((g) => {
    const worst = g.reduce((a, b) => (b.extra > a.extra ? b : a));
    return { from: g[0].along, to: g[g.length - 1].along, extra: worst.extra, rc: worst.rc, cuts: g.length };
  }).sort((a, b) => (a.extra === b.extra ? 0 : b.extra > a.extra ? 1 : -1));   // b − a olmaz: Infinity − Infinity = NaN
}

// ---- KOL (KONVOY) ----
// Python'daki terrain/analysis/convoy.py'nin birebir karşılığı; formüller ve varsayımlar orada anlatılıyor.
// Özet: kol uzunluğu = n·boy + (n−1)·aralık; araçlar arası zaman farkı τ = (boy + aralık) / ortalama hız;
// kuyruk (n−1)·τ sonra varır; kol bir noktayı uzunluk / ortalama hız kadar işgal eder.
export const columnLength = (n, veh, gap) => n * veh + Math.max(0, n - 1) * gap;

// Baş aracın görünür olduğu zaman aralıkları [[a, b], ...]. i. adım [t_i, t_i + süre] aralığını kaplar;
// vardığı hücre görünürse aralık görünür (astar'daki visSec ile aynı kural). Art arda olanlar birleşir.
export function visibleIntervals(g, mode, nodes, vis) {
  const out = [], w = g.cols;
  let t = 0;
  for (let i = 1; i < nodes.length; i++) {
    const u = nodes[i - 1], v = nodes[i];
    const d = g.cell * Math.hypot(((v / w) | 0) - ((u / w) | 0), (v % w) - (u % w));
    const a = t; t += stepTime(g, mode, u, v, d);
    if (!vis || !vis[v]) continue;
    const last = out[out.length - 1];
    if (last && last[1] === a) last[1] = t; else out.push([a, t]);
  }
  return out;
}

// Kolun en az bir aracının görünür olduğu süre: k. aracın aralıkları k·τ kaymış; hepsinin BİRLEŞİMİNİN uzunluğu.
// Sırala, soldan sağa yürü: çakışan aralığı uzat, boşluk görünce kapatıp topla.
export function columnVisibleSeconds(intervals, n, tau) {
  if (!intervals.length || n <= 0) return 0;
  const all = [];
  for (let k = 0; k < n; k++) for (const [a, b] of intervals) all.push([a + k * tau, b + k * tau]);
  all.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  let total = 0, [ca, cb] = all[0];
  for (let i = 1; i < all.length; i++) {
    const [a, b] = all[i];
    if (a <= cb) cb = Math.max(cb, b);
    else { total += cb - ca; ca = a; cb = b; }
  }
  return total + (cb - ca);
}

// ---- GÖREV PROFİLİ ----
// Python'daki terrain/mission.py'nin karşılığı. Tempo: kolun düzenlenmiş hızı; her hücrede min(hız, tempo).
// Geçilmez hücre (0) 0 kalır. tempo null ise ızgara aynen döner.
export function applyTempo(g, tempo) {
  if (tempo === null || tempo === undefined) return g;
  const car = Float64Array.from(g.car, (v) => Math.min(v, tempo));
  return { ...g, car };
}
// Ek pay (dk): her 25 araç için `per25`; artan 13 ve üstü araç için de bir kez (FM 71-123).
export function extalMinutes(n, per25) {
  const groups = Math.floor(Math.max(0, n) / 25), rest = Math.max(0, n) % 25;
  return per25 * (groups + (rest >= 13 ? 1 : 0));
}
// Varıştan önceki kısa molaların toplamı (sn): ceil(süre / aralık) − 1 mola, en az 0.
export function haltSeconds(movingS, everyMin, haltMin) {
  if (!everyMin || movingS <= 0) return 0;
  return Math.max(0, Math.ceil(movingS / (everyMin * 60)) - 1) * haltMin * 60;
}

export function convoy(routeSeconds, routeLength, n, veh, gap, intervals = [], { halt = null, extalPer25 = 0 } = {}) {
  const vbar = routeSeconds > 0 ? routeLength / routeSeconds : 0, L = columnLength(n, veh, gap);
  const tau = vbar > 0 ? (veh + gap) / vbar : 0;
  const halts = halt ? haltSeconds(routeSeconds, halt.her_dk, halt.sure_dk) : 0;
  const extal = n > 1 ? extalMinutes(n, extalPer25) * 60 : 0, head = routeSeconds + halts;
  return {
    length: L, tau, move: routeSeconds, halts, extal, head, tail: head + Math.max(0, n - 1) * tau + extal,
    occupy: (vbar > 0 ? L / vbar : 0) + extal,
    visHead: intervals.reduce((s, [a, b]) => s + (b - a), 0),
    visColumn: columnVisibleSeconds(intervals, n, tau),
  };
}

// YÜRÜYÜŞ ÇİZELGESİ (march table): SP → CP1, CP2 … → RP; her noktada baş ve kuyruğun varışı, geçiş süresi.
// Python: convoy.march_table (formüller ve CP varsayımı orada). pts: [[satır, sütun], ...], steps: adım süreleri (sn).
export function marchTable(pts, steps, cell, n, veh, gap, { cpEvery = 1000, halt = null, extalPer25 = 0 } = {}) {
  const N = pts.length, cumM = [0], cumS = [0], seg = [];
  for (let i = 1; i < N; i++) {
    const a = pts[i][0] - pts[i - 1][0], b = pts[i][1] - pts[i - 1][1];
    seg.push(Math.sqrt(a * a + b * b) * cell);
    cumM.push(cumM[i - 1] + seg[i - 1]); cumS.push(cumS[i - 1] + steps[i - 1]);
  }
  const totalM = cumM[N - 1], totalS = cumS[N - 1];
  const tau = totalM > 0 && totalS > 0 ? (veh + gap) / (totalM / totalS) : 0;
  const extal = n > 1 ? extalMinutes(n, extalPer25) * 60 : 0, pass = Math.max(0, n - 1) * tau + extal;
  const row = (name, along, i, f) => {
    const t = i < steps.length ? cumS[i] + f * steps[i] : cumS[i];
    const head = t + (halt ? haltSeconds(t, halt.her_dk, halt.sure_dk) : 0);
    return { name, along, move: t, head, tail: head + pass, pass, i, f };
  };
  const rows = [row('SP', 0, 0, 0)];
  for (let k = 1, i = 0; cpEvery > 0 && k * cpEvery < totalM; k++) {
    const D = k * cpEvery;
    while (cumM[i + 1] <= D) i++;                       // D'nin düştüğü adım: cumM[i] ≤ D < cumM[i+1]
    rows.push(row(`CP${k}`, D, i, (D - cumM[i]) / seg[i]));
  }
  rows.push(row('RP', totalM, N - 1, 0));
  return rows;
}

// KOL ANİMASYONU: SP'den bu yana geçen saat süresi (sn) → aracın HAREKET süresi.
// Mola kuralı: her E sn yürüyüşten sonra H sn durulur. Saat ile hareket arasındaki ilişki dönemlidir (dönem = E + H):
//   k = ⌊saat / (E + H)⌋ tam dönem geçmiş;  kalan < E ise araç yürüyor: hareket = k·E + kalan
//                                           kalan ≥ E ise molada:       hareket = (k + 1)·E (yerinde bekler)
// Bu, marchTable'daki "baş = hareket + haltSeconds(hareket)" ilişkisinin tersidir.
export function wallToMove(wall, halt) {
  if (!halt || !halt.her_dk) return wall;
  const E = halt.her_dk * 60, H = halt.sure_dk * 60, k = Math.floor(wall / (E + H)), rem = wall - k * (E + H);
  return k * E + Math.min(rem, E);
}

// Kolun anlık görüntüsü. Araç j, baş araçtan j·τ sn sonra aynı yolu aynı şekilde izler (kol formüllerindeki varsayım:
// akordeon etkisi yok). Her aracın hareket süresinden, rota üzerindeki yeri adım süreleriyle ara değerle bulunur.
// Dönüş: her araç için [satır, sütun] ya da null (henüz SP'den çıkmamış ya da RP'ye varmış).
export function convoyPositions(pts, steps, n, tau, wall, halt = null) {
  const cum = [0];
  for (let i = 0; i < steps.length; i++) cum.push(cum[i] + steps[i]);
  const M = cum[cum.length - 1], out = [];
  for (let j = 0; j < n; j++) {
    const w = wall - j * tau;
    if (w < 0) { out.push(null); continue; }
    const m = wallToMove(w, halt);
    if (m >= M) { out.push(null); continue; }
    let lo = 0, hi = steps.length - 1;                  // ikili arama: cum[i] ≤ m < cum[i+1]
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (cum[mid] <= m) lo = mid; else hi = mid - 1; }
    const f = steps[lo] > 0 ? (m - cum[lo]) / steps[lo] : 0, a = pts[lo], b = pts[lo + 1];
    out.push([a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])]);
  }
  return out;
}

// AKORDEON ETKİSİ: IDM ile kol simülasyonu. Python: convoy.accordion (model, formüller ve kaynaklar orada; bit bit aynı).
// Parametreler Python'daki ACC ile AYNI tutulmalı (eşitlik betiği bunu da sınar).
export const ACC = { a: 0.7, b: 1.5, delta: 4, s0: 2.0, k: 1.2, b_max: 8.0 };
export function accordion(pts, steps, cell, n, veh, gap, { halt = null, dt = 0.5, recS = 1.0, params = ACC } = {}) {
  const { a, b, s0, k: kf, b_max: bmax } = params, N = pts.length, nseg = N - 1;
  const cum = new Float64Array(N), seg = new Float64Array(nseg), vseg = new Float64Array(nseg);
  let totalS = 0;
  for (let i = 0; i < nseg; i++) {
    const p = pts[i + 1][0] - pts[i][0], q = pts[i + 1][1] - pts[i][1];
    seg[i] = Math.sqrt(p * p + q * q) * cell; cum[i + 1] = cum[i] + seg[i]; totalS += steps[i];
    vseg[i] = seg[i] > 0 ? seg[i] / (steps[i] > 0 ? steps[i] : 1) : Infinity;
  }
  // Adım süreleri SIRAYLA toplanır (Python'da np.cumsum; np.sum ikili topladığı için son basamakta farklı çıkabilir).
  const total = cum[N - 1], vbar = total / totalS, tau = (veh + gap) / vbar;
  const k4 = kf * kf * kf * kf, T = Math.max(0.1, (gap * Math.sqrt(1 - 1 / k4) - s0) / vbar), sqab = Math.sqrt(a * b);
  const E = halt && halt.her_dk ? halt.her_dk * 60 : Infinity, H = halt && halt.her_dk ? halt.sure_dk * 60 : 0;
  let x = new Float64Array(n), v = new Float64Array(n);
  const state = new Uint8Array(n), arrive = new Float64Array(n).fill(NaN), acc = new Float64Array(n);
  let t = 0, mv = 0, haltUntil = -1, nextHalt = E, minGap = Infinity, maxLen = 0, kk = 0;
  const every = Math.max(1, Math.round(recS / dt)), frames = [new Float64Array(n).fill(-1)];
  const limit = E < Infinity ? 10 * (totalS + n * tau) + (totalS / E + 2) * H * 2 : 10 * (totalS + n * tau);
  const segOf = (xx) => {                                 // cum[i] ≤ xx olan en büyük i (np.searchsorted right − 1)
    let lo = 0, hi = N - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (cum[mid] <= xx) lo = mid; else hi = mid - 1; }
    return Math.min(nseg - 1, Math.max(0, lo));
  };
  const allDone = () => { for (let j = 0; j < n; j++) if (state[j] < 2) return false; return true; };
  while (!allDone() && t < limit) {
    if (!(t < haltUntil)) {
      let j = 0; while (j < n && state[j] !== 0) j++;
      if (j < n && t >= j * tau - 1e-9 && (j === 0 || state[j - 1] === 2 || x[j - 1] - veh >= gap)) {
        state[j] = 1; const v0s = vseg[0];
        v[j] = j === 0 || state[j - 1] !== 1 ? v0s : Math.min(v0s, v[j - 1]);
      }
      for (let i = 0; i < n; i++) {
        const v0 = vseg[segOf(x[i])] * (i === 0 ? 1 : kf), r = v[i] / v0, r2 = r * r;
        acc[i] = a * (1 - r2 * r2);
      }
      for (let i = 1; i < n; i++) {
        if (!(state[i - 1] === 1 && state[i] === 1)) continue;
        const g = x[i - 1] - x[i] - veh, dv = v[i] - v[i - 1];
        const ss = s0 + Math.max(0, v[i] * T + v[i] * dv / (2 * sqab)), q = ss / Math.max(g, 0.1);
        acc[i] = acc[i] - a * q * q;
        if (g < minGap) minGap = g;
      }
      let head0Done = false;
      for (let i = 0; i < n; i++) {
        const ai = Math.max(acc[i], -bmax);
        if (state[i] !== 1) continue;
        const vn = Math.max(0, v[i] + ai * dt);
        x[i] = x[i] + (v[i] + vn) / 2 * dt; v[i] = vn;
        if (x[i] >= total) { arrive[i] = t + dt; state[i] = 2; x[i] = total; if (i === 0) head0Done = true; }
      }
      let first = -1, last = -1;
      for (let i = 0; i < n; i++) if (state[i] === 1) { if (first < 0) first = i; last = i; }
      if (first >= 0 && last > first) maxLen = Math.max(maxLen, x[first] - x[last] + veh);
      if (state[0] === 1 || head0Done) {
        mv += dt;
        if (mv >= nextHalt && state[0] === 1) { haltUntil = t + dt + H; nextHalt += E; v = new Float64Array(n); }
      }
    }
    t += dt; kk++;
    if (kk % every === 0) frames.push(Float64Array.from(x, (xx, i) => (state[i] === 1 ? xx : state[i] === 0 ? -1 : total + 1)));
  }
  return { frames, recS: every * dt, arrive, head: arrive[0], tail: arrive[n - 1], tau, T, minGap, maxLen, total, end: t };
}

// ---- YOL AĞI GRAFI (şehir modu araç rotası) ----
// Python'daki terrain/analysis/roadnet.py'nin birebir karşılığı; neden graf (refüj, ters şerit, köprü) orada anlatılıyor.
// Izgarada komşular "8 komşu hücre"ydi; grafta "bu düğümden çıkan YÖNLÜ kenarlar". Tek yönlü yolda geri kenar yok,
// bulvarın iki şeridi arasında kenar yok, köprüyle alttaki yol arasında ortak düğüm yok.
const H_SAFETY = 0.999;   // sezgisel %0,1 küçültülür: yuvarlanmış uzunluk kuş uçuşundan milimetre kısa çıkabilir

// Kenar listesinden CSR komşuluğu kur: start[u] … start[u+1] arası u'dan çıkan kenarlar.
// Sayarak (kararlı) sıralıyoruz: aynı u'nun kenarları gelen sırayı korur (Python: np.argsort(kind="stable")).
function buildCSR(base, n, S, D, L, V, O) {
  const E = S.length, start = new Int32Array(n + 1);
  for (let k = 0; k < E; k++) start[S[k] + 1]++;
  for (let u = 0; u < n; u++) start[u + 1] += start[u];
  const fill = start.slice(0, n), src = new Int32Array(E), dst = new Int32Array(E);
  const length = new Float64Array(E), speed = new Float64Array(E), ow = new Uint8Array(E);
  for (let k = 0; k < E; k++) {
    const j = fill[S[k]]++;
    src[j] = S[k]; dst[j] = D[k]; length[j] = L[k]; speed[j] = V[k]; ow[j] = O[k];
  }
  return { ...base, n, start, src, dst, length, speed, ow };
}
const mainFrom = (n, off) => { const m = new Uint8Array(n).fill(1); for (const u of off || []) m[u] = 0; return m; };

// roadnet.json → bellekte graf. main: ana parça (her yerden her yere gidilebilen); main2: tek yön kuralı kapalıyken.
export function loadRoadnet(d) {
  const n = d.z.length, E = d.e.length / 4, O = new Uint8Array(E);
  for (const k of d.ow || []) O[k] = 1;
  const pick = (j) => Array.from({ length: E }, (_, k) => d.e[4 * k + j]);
  return buildCSR({ cell: d.cell, rc: Float64Array.from(d.rc), z: Float64Array.from(d.z), main: mainFrom(n, d.off),
    main2: mainFrom(n, d.off2) }, n, pick(0), pick(1), pick(2), pick(3), O);
}

// TEK YÖN KURALI KAPALI (Python: roadnet.two_way): tek yönlü yoldan gelen her u → v kenarına v → u da eklenir.
// Var olan kenarların yalnız TERSİ eklenir; bulvarın iki şeridi arasında yeni bağlantı kurulmaz → refüj yine aşılmaz.
export function twoWay(net) {
  const S = Array.from(net.src), D = Array.from(net.dst), L = Array.from(net.length), V = Array.from(net.speed);
  const O = new Array(S.length).fill(0), E = net.src.length;
  for (let k = 0; k < E; k++) if (net.ow[k]) { S.push(net.dst[k]); D.push(net.src[k]); L.push(net.length[k]); V.push(net.speed[k]); O.push(0); }
  for (let k = 0; k < E; k++) O[k] = 0;
  return buildCSR({ cell: net.cell, rc: net.rc, z: net.z, main: net.main2, main2: net.main2 }, net.n, S, D, L, V, O);
}

// Tıklanan noktaya en yakın düğüm. usable verilirse yalnız onlar (ör. ana parçada ve kesilmemiş). Eşitlikte küçük numara.
export function nearestNode(net, r, c, usable = null) {
  let best = -1, bd = Infinity;
  for (let u = 0; u < net.n; u++) {
    if (usable && !usable[u]) continue;
    const d = (net.rc[2 * u] - r) ** 2 + (net.rc[2 * u + 1] - c) ** 2;
    if (d < bd) { bd = d; best = u; }
  }
  return best;
}

// Kesinti: merkezlere uzaklığı ≤ yarıçap olan düğümler 1 (bu düğümlere girilmez).
export function nearMask(net, centers, radius = CUT_RADIUS, into = null) {
  const m = into || new Uint8Array(net.n), r2 = radius * radius;
  for (const [r0, c0] of centers)
    for (let u = 0; u < net.n; u++)
      if ((net.rc[2 * u] - r0) ** 2 + (net.rc[2 * u + 1] - c0) ** 2 <= r2) m[u] = 1;
  return m;
}

// Düğümün düştüğü hücre numarası (görünürlük bu hücreden okunur). Python: GraphRoute.cells (np.rint + kırpma).
const nodeCell = (net, u, rows, cols) =>
  Math.min(rows - 1, Math.max(0, rint(net.rc[2 * u]))) * cols + Math.min(cols - 1, Math.max(0, rint(net.rc[2 * u + 1])));

// Graf üzerinde A*. süre(kenar) = uzunluk / min(hız, tempo); h = kuş uçuşu / en yüksek hız (iyimser).
// Dönüş ızgara astar'ıyla aynı alanları taşır (seconds, length, climb, visSec, expanded, ms) ve ek olarak:
//   gnodes: düğüm numaraları · pts: [[satır, sütun], ...] · zs: yükseklikler · steps: kenar süreleri ·
//   visSteps: adımın vardığı hücre görünür mü · nodes: geçilen HÜCRELER (art arda tekrarsız; çizim/karşılaştırma için)
// Ulaşılamazsa null.
export function graphAstar(net, start, goal, { tempo = null, removed = null, vis = null, rows = 0, cols = 0,
  penalty = 0 } = {}) {
  const t0 = performance.now(), n = net.n, E = net.src.length;
  if (start < 0 || goal < 0 || (removed && (removed[start] || removed[goal]))) return null;
  const tE = new Float64Array(E);
  let vmax = 0;
  for (let k = 0; k < E; k++) {
    const sp = tempo === null ? net.speed[k] : Math.min(net.speed[k], tempo);
    tE[k] = net.length[k] / (sp * KMH);
    if (sp > vmax) vmax = sp;
  }
  // Pusu cezası (Python graph_astar'daki açıklama): vardığı hücre işaretli kenar (1 + penalty) kat uzun sayılır.
  // Ceza hesabı yalnız ARAMAYA girer; dönen seconds / steps gerçek süredir, cost cezalı toplamdır.
  let cE = tE;
  if (vis && rows && penalty > 0) {
    cE = new Float64Array(E);
    for (let k = 0; k < E; k++) cE[k] = tE[k] * (1 + penalty * (vis[nodeCell(net, net.dst[k], rows, cols)] ? 1 : 0));
  }
  const kh = net.cell / (vmax * KMH) * H_SAFETY, gr = net.rc[2 * goal], gc = net.rc[2 * goal + 1];
  const hf = (u) => kh * Math.hypot(net.rc[2 * u] - gr, net.rc[2 * u + 1] - gc);
  const G = new Float64Array(n).fill(Infinity), pe = new Int32Array(n).fill(-1), closed = new Uint8Array(n);
  const heap = new Heap(1 << 12);
  G[start] = 0; heap.push(hf(start), 0, start);
  let expanded = 0;
  while (heap.n) {
    const [gu, u] = heap.pop();
    if (closed[u]) continue;
    closed[u] = 1; expanded++;
    if (u === goal) break;
    for (let k = net.start[u]; k < net.start[u + 1]; k++) {
      const v = net.dst[k];
      if (closed[v] || (removed && removed[v])) continue;
      const ng = gu + cE[k];
      if (ng < G[v]) { G[v] = ng; pe[v] = k; heap.push(ng + hf(v), ng, v); }
    }
  }
  if (!closed[goal]) return null;
  const es = [];
  for (let v = goal; v !== start; v = net.src[pe[v]]) es.push(pe[v]);
  es.reverse();
  const gnodes = [start, ...es.map((k) => net.dst[k])];
  const pts = gnodes.map((u) => [net.rc[2 * u], net.rc[2 * u + 1]]), zs = gnodes.map((u) => net.z[u]);
  const steps = es.map((k) => tE[k]), visSteps = [], nodes = [];
  let seconds = 0, length = 0, climb = 0, visSec = 0;
  for (let i = 0; i < es.length; i++) {
    const k = es[i];
    seconds += tE[k]; length += net.length[k]; climb += Math.max(0, net.z[net.dst[k]] - net.z[net.src[k]]);
    const seen = !!(vis && rows && vis[nodeCell(net, net.dst[k], rows, cols)]);
    visSteps.push(seen); if (seen) visSec += tE[k];
  }
  if (rows) for (const u of gnodes) { const c = nodeCell(net, u, rows, cols); if (nodes[nodes.length - 1] !== c) nodes.push(c); }
  return { graph: true, gnodes, pts, zs, steps, visSteps, nodes, seconds, length, climb, visSec,
    cost: G[goal], expanded, ms: performance.now() - t0 };
}

// Graf rotasında tek bir kesintinin maliyeti (sn). Python: bottleneck.graph_bottlenecks'in döngü içi.
// base: elle konmuş kesintiler (Uint8Array ya da null). Daire başlangıcı/hedefi kapsıyorsa null.
// route.wp varsa (ara noktalı rota, joinRoutes) yol o düğümlerden parça parça geçirilir.
export function graphCutCost(net, route, rc, { tempo = null, base = null, radius = CUT_RADIUS } = {}) {
  const r2 = radius * radius;
  const W = route.wp || [route.gnodes[0], route.gnodes[route.gnodes.length - 1]];
  for (const u of W) if ((net.rc[2 * u] - rc[0]) ** 2 + (net.rc[2 * u + 1] - rc[1]) ** 2 <= r2) return null;
  const removed = base ? Uint8Array.from(base) : new Uint8Array(net.n);
  nearMask(net, [rc], radius, removed);
  let sec = 0;
  for (let i = 0; i + 1 < W.length; i++) {
    const r = graphAstar(net, W[i], W[i + 1], { tempo, removed });
    if (!r) return Infinity;
    sec += r.seconds;
  }
  return sec - route.seconds;
}

// Ara noktalı rota: parça parça bulunan rotaları (başlangıç → 1. ara nokta → … → hedef) TEK bir rota gibi birleştir.
// Sonuç, astar / graphAstar'ın döndürdüğü alanların aynısını taşır; böylece kol, çizelge, pusu taraması ve çizim
// hiçbir değişiklik gerektirmeden çalışır. Ek alan: wp = parçaların uç noktaları (ızgarada hücre, grafta düğüm).
// Bir parçanın son noktası bir sonrakinin ilk noktasıdır; onu iki kez saymamak için sonraki parçanın ilk öğesi atılır.
export function joinRoutes(parts) {
  if (parts.length === 1) return parts[0];
  const a = parts[0], out = { seconds: 0, length: 0, climb: 0, visSec: 0, cost: 0, expanded: 0, ms: 0, steps: [] };
  const cat = (k, drop) => parts.flatMap((p, i) => (i && drop ? p[k].slice(1) : p[k]));
  for (const p of parts) for (const k of ['seconds', 'length', 'climb', 'visSec', 'cost', 'expanded', 'ms']) out[k] += p[k];
  out.steps = cat('steps', false);
  if (a.graph) {
    Object.assign(out, { graph: true, gnodes: cat('gnodes', true), pts: cat('pts', true), zs: cat('zs', true),
      visSteps: cat('visSteps', false), nodes: [] });
    for (const c of cat('nodes', false)) if (out.nodes[out.nodes.length - 1] !== c) out.nodes.push(c);
    out.wp = [a.gnodes[0], ...parts.map((p) => p.gnodes[p.gnodes.length - 1])];
  } else {
    out.nodes = cat('nodes', true);
    out.wp = [a.nodes[0], ...parts.map((p) => p.nodes[p.nodes.length - 1])];
  }
  return out;
}

// Adım süreleri + "adım görünür mü" → görünür zaman aralıkları. Python: convoy.visible_intervals (aynı kural).
export function stepIntervals(steps, visible) {
  const out = [];
  let t = 0;
  for (let i = 0; i < steps.length; i++) {
    const a = t; t += steps[i];
    if (!visible[i]) continue;
    const last = out[out.length - 1];
    if (last && last[1] === a) last[1] = t; else out.push([a, t]);
  }
  return out;
}

// ---- PUSUYA ELVERİŞLİLİK ----
// Python'daki terrain/analysis/ambush.py'nin birebir karşılığı; kural, kaynaklar ve sınırlar orada anlatılıyor.
// Kısaca: rotanın her ~50 m'sinde TERS görüş (göz aracın tepesinde, hedef nişancının gözünde): o noktayı görebilen
// hücrelerden ÖRTÜLÜ (bitki / yapı) olanları iki menzil bandında sayarız. Sonuç olasılık değil, gerekçeli düzey.
export const COVER_NONE = 0, COVER_VEG = 1, COVER_BLD = 2;

// Örtü katmanı. lc: grid2.png'nin B kanalı (WorldCover sınıfı; bina hücresi 255). city: şehir modu mu?
// Şehirde yapı = bina katmanı; arazide (bina katmanı yok) WorldCover'ın yapılaşmış alan sınıfı. Python: cover_raster.
// city: "bina katmanı var mı" (adı eski; artık arazi modunda da binalar gelebiliyor). Python: ambush.cover_raster.
export function coverGrid(lc, cfg, city) {
  const veg = new Set(cfg.ortu_bitki.deger), bld = new Set(cfg.ortu_yapi.deger), out = new Uint8Array(lc.length);
  for (let i = 0; i < lc.length; i++) {
    if (veg.has(lc[i])) out[i] = COVER_VEG;
    if (city ? lc[i] === 255 : bld.has(lc[i])) out[i] = COVER_BLD;
  }
  return out;
}

// Tek yol noktası: ters görüş + menzil bantlarında görünen örtülü hücreleri say. Python: ambush.scan_point.
export function scanPoint(g, cover, r0, c0, cfg) {
  const nearM = cfg.yakin_m.deger, farM = cfg.uzak_m.deger, { rows: h, cols: w, cell, dem } = g;
  const k = Math.floor(farM / cell), z0 = dem[r0 * w + c0];
  // PENCERELİ GÖRÜŞ (Python'daki açıklama): yalnız menzil kadar kare pencerenin kopyasında, ışınlar pencerenin kenarına.
  const ra = Math.max(0, r0 - k), rb = Math.min(h, r0 + k + 1), ca = Math.max(0, c0 - k), cb = Math.min(w, c0 + k + 1);
  const ww = cb - ca, sub = new Float32Array((rb - ra) * ww);
  for (let r = ra; r < rb; r++) sub.set(dem.subarray(r * w + ca, r * w + cb), (r - ra) * ww);
  const vis = viewshed({ rows: rb - ra, cols: ww, cell, dem: sub }, r0 - ra, c0 - ca, cfg.hedef_yukseklik_m.deger, farM,
    cfg.nisanci_yukseklik_m.deger);
  let near = 0, far = 0, veg = 0, bld = 0, nearestM = Infinity, bestRc = null, riseM = -Infinity;
  for (let r = ra; r < rb; r++)
    for (let c = ca; c < cb; c++) {
      const i = r * w + c, d = Math.hypot(r - r0, c - c0) * cell;
      if (!vis[(r - ra) * ww + (c - ca)] || !cover[i] || d <= 0 || d > farM) continue;
      if (d <= nearM) near++; else far++;
      if (cover[i] === COVER_VEG) veg++; else bld++;
      if (d < nearestM) { nearestM = d; bestRc = [r, c]; }      // satır satır ilk en küçük (Python argmin)
      riseM = Math.max(riseM, dem[i] - z0);
    }
  const level = near ? 'yakin' : far ? 'uzak' : 'yok', any = bestRc !== null;
  return { rc: [r0, c0], level, near, far, veg, bld, nearestM: any ? nearestM : null, bestRc, riseM: any ? riseM : null };
}

// Rota boyunca tarama. pts: [[satır, sütun], ...]. Örnekler darboğazla aynı (cutPositionsRC). Python: ambush_scan.
export function ambushPoints(pts, cell, cfg, maxPoints = 60) {
  return cutPositionsRC(pts, cell, cfg.ornek_araligi_m.deger, maxPoints);
}
// Bir örnek noktayı tara: kesirli (satır, sütun) en yakın hücreye rint ile (tam yarımda çifte; Python np.rint ile aynı).
export function scanAt(g, cover, pts, q, cfg) {
  const r = Math.min(g.rows - 1, Math.max(0, rint(pts[q.idx][0]))), c = Math.min(g.cols - 1, Math.max(0, rint(pts[q.idx][1])));
  return { index: q.idx, along: q.along, ...scanPoint(g, cover, r, c, cfg) };
}
export function ambushScan(g, cover, pts, cfg, maxPoints = 60) {
  return ambushPoints(pts, g.cell, cfg, maxPoints).map((q) => scanAt(g, cover, pts, q, cfg));
}

// PUSU HARİTASI (Python: ambush.exposure_map). Yol hücrelerinin her biri için düzey: 2 yakın, 1 uzak, 0 yok,
// 255 hesaplanmadı. Bütün ağ birkaç saniye sürebildiği için parça parça çağrılır: cells[from..to) arası hesaplanır,
// sayfa aradaki boşluklarda ilerleme çubuğunu günceller ve donmaz.
export const EXPO_YOK = 0, EXPO_UZAK = 1, EXPO_YAKIN = 2, EXPO_BILINMIYOR = 255;
const EXPO_CODE = { yakin: EXPO_YAKIN, uzak: EXPO_UZAK, yok: EXPO_YOK };
export function exposureMap(g, cover, cells, cfg, { out = null, from = 0, to = cells.length } = {}) {
  out = out || new Uint8Array(g.rows * g.cols).fill(EXPO_BILINMIYOR);
  for (let i = from; i < Math.min(to, cells.length); i++) {
    const r = (cells[i] / g.cols) | 0, c = cells[i] % g.cols;
    out[cells[i]] = EXPO_CODE[scanPoint(g, cover, r, c, cfg).level];
  }
  return out;
}
// Graf düğümlerinin düştüğü hücreler (tekrarsız, küçükten büyüğe = satır satır). usable verilirse yalnız onlar.
export function netCells(net, rows, cols, usable = null) {
  const seen = new Uint8Array(rows * cols);
  for (let u = 0; u < net.n; u++) if (!usable || usable[u]) seen[nodeCell(net, u, rows, cols)] = 1;
  const out = [];
  for (let i = 0; i < seen.length; i++) if (seen[i]) out.push(i);
  return Int32Array.from(out);
}
// Cezalı hücreler (0/1). avoid: 'yakin' ya da 'yakin_uzak'. Python: ambush_mask.
export function ambushMask(expo, avoid) {
  const m = new Uint8Array(expo.length);
  for (let i = 0; i < expo.length; i++)
    m[i] = expo[i] === EXPO_YAKIN || (avoid === 'yakin_uzak' && expo[i] === EXPO_UZAK) ? 1 : 0;
  return m;
}

// Art arda aynı düzeydeki noktaları parça yap; sırala: düzey, yakın sayısı, uzak sayısı, rotadaki yer. Python: group_ambush.
const LEVEL_ORDER = { yakin: 0, uzak: 1, yok: 2 };
export function groupAmbush(points) {
  const segs = [];
  for (const p of points) {
    const s = segs[segs.length - 1];
    if (s && s[s.length - 1].level === p.level) s.push(p); else segs.push([p]);
  }
  return segs.map((g) => {
    const worst = g.reduce((a, b) => (b.near > a.near || (b.near === a.near && b.far > a.far) ? b : a));
    const pos = g.filter((p) => p.nearestM !== null);
    const best = pos.length ? pos.reduce((a, b) => (b.nearestM < a.nearestM ? b : a)) : null;
    return { level: g[0].level, from: g[0].along, to: g[g.length - 1].along, points: g.length,
      fromIdx: g[0].index, toIdx: g[g.length - 1].index,     // rotadaki sıra: parçada geçen süre için
      near: worst.near, far: worst.far, veg: worst.veg, bld: worst.bld,
      nearestM: best ? best.nearestM : null, bestRc: best ? best.bestRc : null,
      riseM: pos.length ? Math.max(...pos.map((p) => p.riseM)) : null, worst: worst.index };
  }).sort((a, b) => LEVEL_ORDER[a.level] - LEVEL_ORDER[b.level] || b.near - a.near || b.far - a.far || a.from - b.from);
}

// ---- Kilit arazi adayları: hâkim tepeler ----
// Python: terrain/analysis/keyterrain.py → hill_tops (birebir aynı kural).
// 1) Kenarı 2r+1 hücre olan karenin EN YÜKSEK hücresi, 2) aynı karenin en alçak hücresinden en az minRise m yüksek,
// 3) yüksekten alçağa; daha yüksek bir tepeye 2r'den yakın olan aday atılır. Dönüş: [[satır, sütun, z, yükseliş], ...]
function windowFilter(a, h, w, r, pick) {               // ayrılabilir kare pencere: önce satır, sonra sütun boyunca
  let src = a;
  for (const axis of [0, 1]) {
    const acc = Float64Array.from(src);
    for (let i = 0; i < h; i++) for (let j = 0; j < w; j++) {
      const k = i * w + j;
      for (let d = 1; d <= r; d++) {
        if (axis === 0) { if (i - d >= 0) acc[k] = pick(acc[k], src[k - d * w]); if (i + d < h) acc[k] = pick(acc[k], src[k + d * w]); }
        else { if (j - d >= 0) acc[k] = pick(acc[k], src[k - d]); if (j + d < w) acc[k] = pick(acc[k], src[k + d]); }
      }
    }
    src = acc;
  }
  return src;
}
export function hillTops(g, { radiusM = 300, minRise = 20, maxN = 40 } = {}) {
  const { rows: h, cols: w, cell, dem } = g, r = Math.max(1, Math.round(radiusM / cell));
  const z = Float64Array.from(dem, (v) => (Number.isFinite(v) ? v : -Infinity));
  const hi = windowFilter(z, h, w, r, Math.max);
  const lo = windowFilter(Float64Array.from(dem, (v) => (Number.isFinite(v) ? v : Infinity)), h, w, r, Math.min);
  const cand = [];
  for (let k = 0; k < h * w; k++) if (z[k] === hi[k] && Number.isFinite(z[k]) && z[k] - lo[k] >= minRise) cand.push(k);
  cand.sort((a, b) => z[b] - z[a]);                     // kararlı sıralama: eşitlerde satır-sütun sırası korunur
  const out = [];
  for (const k of cand) {
    const rr = (k / w) | 0, cc = k % w;
    if (out.some(([a, b]) => (rr - a) ** 2 + (cc - b) ** 2 <= 4 * r * r)) continue;
    out.push([rr, cc, z[k], z[k] - lo[k]]);
    if (out.length >= maxN) break;
  }
  return out;
}

// ---- Koridor açıklığı ----
// Python: terrain/analysis/clearance.py → clearance (birebir aynı kural). Her geçilebilir hücrenin en yakın
// geçilmez hücreye uzaklığı (m); iki geçişli chamfer (yan 1, çapraz √2 hücre). Alanın kenarı geçilmez sayılmaz.
// passable(k) → true/false. 2 × açıklık ≈ o noktadaki koridor genişliği.
export function clearance(rows, cols, cell, passable) {
  const h = rows, w = cols, d = new Float64Array(h * w), s2 = Math.SQRT2;
  for (let k = 0; k < h * w; k++) d[k] = passable(k) ? Infinity : 0;
  for (let i = 0; i < h; i++) for (let j = 0; j < w; j++) {
    const k = i * w + j; if (d[k] === 0) continue;
    let v = d[k];
    if (i > 0) { v = Math.min(v, d[k - w] + 1); if (j > 0) v = Math.min(v, d[k - w - 1] + s2); if (j < w - 1) v = Math.min(v, d[k - w + 1] + s2); }
    if (j > 0) v = Math.min(v, d[k - 1] + 1);
    d[k] = v;
  }
  for (let i = h - 1; i >= 0; i--) for (let j = w - 1; j >= 0; j--) {
    const k = i * w + j; if (d[k] === 0) continue;
    let v = d[k];
    if (i < h - 1) { v = Math.min(v, d[k + w] + 1); if (j > 0) v = Math.min(v, d[k + w - 1] + s2); if (j < w - 1) v = Math.min(v, d[k + w + 1] + s2); }
    if (j < w - 1) v = Math.min(v, d[k + 1] + 1);
    d[k] = v;
  }
  for (let k = 0; k < h * w; k++) d[k] *= cell;
  return d;
}
