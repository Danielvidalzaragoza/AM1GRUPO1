// datos.js - convierte lo que devuelve GMAT en lo que dibujan las vistas.
//
// GMAT escribe una fila por paso del integrador. GBSPropio da pasos largos (unos
// 18 por órbita en LEO), así que para DIBUJAR la curva entre dos pasos se usa un
// arco kepleriano: hacia delante desde el paso i y hacia atrás desde el i+1,
// mezclados para que la curva pase exactamente por los dos puntos de GMAT. Si los
// dos arcos no casan (fuerzas grandes, maniobra), se usa un polinomio de Hermite.
// Los puntos de GMAT no se tocan: son los que se ven con "Pasos del integrador".

export const MU = 398600.4415;          // km^3/s^2 (GMAT)
export const RT = 6378.1363;            // km, radio ecuatorial (GMAT)
export const OMEGA_T = 7.292115146706979e-5;   // rad/s, rotación de la Tierra
export const COLORES = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'];
const D2R = Math.PI / 180;

/** Época de GMAT (UTCModJulian, MJD con origen JD 2430000.0) -> milisegundos Unix. */
export const mjdAUnix = (mjd) => (mjd + 2430000.0 - 2440587.5) * 86400000;

const norma = (a) => Math.hypot(a[0], a[1], a[2]);
const punto = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

function stumpff(z) {
  if (z > 1e-6) { const s = Math.sqrt(z); return [(1 - Math.cos(s)) / z, (s - Math.sin(s)) / (s * s * s)]; }
  if (z < -1e-6) { const s = Math.sqrt(-z); return [(Math.cosh(s) - 1) / -z, (Math.sinh(s) - s) / (s * s * s)]; }
  return [0.5 - z / 24 + z * z / 720, 1 / 6 - z / 120 + z * z / 5040];
}

/** Problema de dos cuerpos con variable universal: posición tras dt segundos. */
export function kepler(r0, v0, dt, mu = MU) {
  const R0 = norma(r0), V0 = norma(v0), smu = Math.sqrt(mu);
  const vr0 = punto(r0, v0) / R0, alfa = 2 / R0 - V0 * V0 / mu;
  let chi = Math.abs(alfa) > 1e-10 ? smu * Math.abs(alfa) * dt : smu * dt / R0;
  for (let i = 0; i < 50; i++) {
    const z = alfa * chi * chi, [C, S] = stumpff(z);
    const F = R0 * vr0 / smu * chi * chi * C + (1 - alfa * R0) * chi * chi * chi * S + R0 * chi - smu * dt;
    const dF = R0 * vr0 / smu * chi * (1 - z * S) + (1 - alfa * R0) * chi * chi * C + R0;
    const d = F / dF;
    chi -= d;
    if (!Number.isFinite(chi)) return null;
    if (Math.abs(d) < 1e-10 * (1 + Math.abs(chi))) break;
  }
  const z = alfa * chi * chi, [C, S] = stumpff(z);
  const f = 1 - chi * chi / R0 * C, g = dt - chi * chi * chi / smu * S;
  const r = [f * r0[0] + g * v0[0], f * r0[1] + g * v0[1], f * r0[2] + g * v0[2]];
  return Number.isFinite(r[0] + r[1] + r[2]) ? r : null;
}

function hermite(p0, v0, p1, v1, h, s) {
  const s2 = s * s, s3 = s2 * s;
  const a = 2 * s3 - 3 * s2 + 1, b = s3 - 2 * s2 + s, c = -2 * s3 + 3 * s2, d = s3 - s2;
  return [0, 1, 2].map((k) => a * p0[k] + b * h * v0[k] + c * p1[k] + d * h * v1[k]);
}

/** Índice i tal que T[i] <= t < T[i+1] (búsqueda binaria; T creciente). */
export function buscar(T, t) {
  let lo = 0, hi = T.length - 1;
  if (t <= T[0]) return 0;
  if (t >= T[hi]) return hi;
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1;
    if (T[m] <= t) lo = m; else hi = m;
  }
  return lo;
}

/** Interpolación lineal de una columna en el tiempo t (null si no hay dato). */
export function interpolar(T, Y, t) {
  if (!T.length) return null;
  const i = buscar(T, t);
  if (i >= T.length - 1 || T[i + 1] === T[i]) return Y[i];
  const a = Y[i], b = Y[i + 1];
  if (a == null || b == null) return a ?? b;
  const s = Math.min(1, Math.max(0, (t - T[i]) / (T[i + 1] - T[i])));
  return a + (b - a) * s;
}

/** Prepara una nave: tiempos relativos, curva densa para dibujar, latitud y longitud. */
export function prepararNave(nombre, d, mjd0, color) {
  const n = d.t.length;
  let ts = d.t.map((m) => (m - mjd0) * 86400);
  // La MJD llega con ~1 microsegundo de resolución (mm de posición en LEO). Si la
  // nave trae ElapsedSecs (desde su época inicial) y casa con la MJD, se usa ese
  // tiempo, mucho más fino; si no (falta, o no casa por lo que sea), la MJD.
  if (d.es && d.es.length === n && d.es.every((v) => v != null) &&
      ts.every((v, i) => Math.abs(v - ts[0] - (d.es[i] - d.es[0])) < 1e-3)) {
    ts = d.es.map((v) => ts[0] + (v - d.es[0]));
  }
  const pos = (i) => [d.x[i], d.y[i], d.z[i]];
  const vel = (i) => [d.vx[i], d.vy[i], d.vz[i]];

  // Ángulo de rotación de la Tierra en cada paso: ascensión recta menos longitud.
  const theta = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const lon = d.lon[i] != null ? d.lon[i] * D2R : 0;
    theta[i] = Math.atan2(d.y[i], d.x[i]) - lon;
  }

  // Densidad del dibujo: ~1 grado de arco, sin pasar de ~250.000 puntos.
  let total = 0;
  for (let i = 0; i < n - 1; i++) {
    const dt = ts[i + 1] - ts[i];
    if (dt > 0) total += norma(vel(i)) * dt / Math.max(norma(pos(i)), 1);
  }
  const paso = Math.max(D2R, total / 250000);

  const T = [], P = [], seg = [];
  const empuja = (t, p, i) => { T.push(t); P.push(p[0], p[1], p[2]); seg.push(i); };
  let keplerianos = 0, hermites = 0;
  for (let i = 0; i < n; i++) {
    empuja(ts[i], pos(i), i);
    if (i === n - 1) break;
    const h = ts[i + 1] - ts[i];
    if (!(h > 0)) continue;
    const r0 = pos(i), v0 = vel(i), r1 = pos(i + 1), v1 = vel(i + 1);
    const nsub = Math.min(400, Math.floor(norma(v0) * h / Math.max(norma(r0), 1) / paso));
    if (nsub < 1) continue;
    const fin = kepler(r0, v0, h);
    const usarKepler = fin && dist(fin, r1) < 0.05 * dist(r0, r1) + 1;
    usarKepler ? keplerianos++ : hermites++;
    for (let k = 1; k <= nsub; k++) {
      const s = k / (nsub + 1);
      let p = null;
      if (usarKepler) {
        const pf = kepler(r0, v0, s * h), pb = kepler(r1, v1, -(1 - s) * h);
        if (pf && pb) {
          const w = s * s * (3 - 2 * s);
          p = [0, 1, 2].map((c) => (1 - w) * pf[c] + w * pb[c]);
        }
      }
      empuja(ts[i] + s * h, p || hermite(r0, v0, r1, v1, h, s), i);
    }
  }

  // Latitud y longitud de la curva densa (para la traza), con la Tierra girando.
  const m = T.length;
  const lat = new Float32Array(m), lon = new Float32Array(m);
  for (let j = 0; j < m; j++) {
    const i = seg[j], x = P[3 * j], y = P[3 * j + 1], z = P[3 * j + 2];
    const th = theta[i] + OMEGA_T * (T[j] - ts[i]);
    let l = (Math.atan2(y, x) - th) / D2R;
    l = ((l + 180) % 360 + 360) % 360 - 180;
    lon[j] = l;
    lat[j] = Math.atan2(z, Math.hypot(x, y)) / D2R;
  }

  return {
    nombre, color, d, n, ts, theta,
    T: Float64Array.from(T), P: Float32Array.from(P), lat, lon,
    keplerianos, hermites,
  };
}

/** Posición (km) de la nave en el tiempo t, sobre la curva densa. */
export function posicionEn(nave, t) {
  const { T, P } = nave;
  const j = buscar(T, t);
  if (j >= T.length - 1) return [P[3 * j], P[3 * j + 1], P[3 * j + 2]];
  const s = T[j + 1] > T[j] ? Math.min(1, Math.max(0, (t - T[j]) / (T[j + 1] - T[j]))) : 0;
  return [0, 1, 2].map((c) => P[3 * j + c] + s * (P[3 * (j + 1) + c] - P[3 * j + c]));
}

/** Ángulo de rotación de la Tierra en t (de la nave con datos en ese instante). */
export function thetaEn(naves, t) {
  for (const nv of naves) {
    if (t >= nv.ts[0] - 1 && t <= nv.ts[nv.n - 1] + 1) {
      const i = buscar(nv.ts, t);
      return nv.theta[i] + OMEGA_T * (t - nv.ts[i]);
    }
  }
  const nv = naves[0];
  const i = buscar(nv.ts, t);
  return nv.theta[i] + OMEGA_T * (t - nv.ts[i]);
}

/** Vector de un cuerpo (sol_ o luna_) en t, de los datos de cualquier nave. */
export function cuerpoEn(naves, prefijo, t) {
  for (const nv of naves) {
    const X = nv.d[prefijo + 'x'];
    if (X && X.some((v) => v != null)) {
      return [interpolar(nv.ts, X, t), interpolar(nv.ts, nv.d[prefijo + 'y'], t), interpolar(nv.ts, nv.d[prefijo + 'z'], t)];
    }
  }
  return null;
}

// ------------------------------------------------------------------ magnitudes para la gráfica
export const VARIABLES = [
  { id: 'alt', nombre: 'Altitud', unidad: 'km' },
  { id: 'r', nombre: 'Distancia al centro |r|', unidad: 'km' },
  { id: 'v', nombre: 'Velocidad |v|', unidad: 'km/s' },
  { id: 'sma', nombre: 'Semieje mayor', unidad: 'km' },
  { id: 'ecc', nombre: 'Excentricidad', unidad: '' },
  { id: 'inc', nombre: 'Inclinación', unidad: '°' },
  { id: 'raan', nombre: 'RAAN', unidad: '°' },
  { id: 'aop', nombre: 'Argumento del perigeo', unidad: '°' },
  { id: 'ta', nombre: 'Anomalía verdadera', unidad: '°' },
  { id: 'energia', nombre: 'Energía específica', unidad: 'km²/s²' },
  { id: 'dE', nombre: 'Deriva de energía E − E₀', unidad: 'km²/s²' },
  { id: 'lat', nombre: 'Latitud', unidad: '°' },
  { id: 'lon', nombre: 'Longitud', unidad: '°' },
  { id: 'masa', nombre: 'Masa total', unidad: 'kg' },
  { id: 'paso', nombre: 'Paso del integrador', unidad: 's', grupo: 'Integrador' },
];

/** Serie {x: tiempos (s), y: valores} de una magnitud para una nave. */
export function serieNave(nv, id) {
  const d = nv.d, n = nv.n, x = [], y = [];
  for (let i = 0; i < n; i++) {
    let v;
    switch (id) {
      case 'r': v = Math.hypot(d.x[i], d.y[i], d.z[i]); break;
      case 'v': v = Math.hypot(d.vx[i], d.vy[i], d.vz[i]); break;
      case 'dE': v = d.energia[i] != null && d.energia[0] != null ? d.energia[i] - d.energia[0] : null; break;
      case 'paso':
        if (i === n - 1) continue;
        v = nv.ts[i + 1] - nv.ts[i];
        if (!(v > 0)) continue;
        break;
      default: v = d[id] ? d[id][i] : null;
    }
    if (v == null || !Number.isFinite(v)) continue;
    x.push(nv.ts[i]); y.push(v);
  }
  return { x, y };
}

/** Posición (km) de la nave en t a partir de los dos pasos de GMAT que lo rodean,
 *  en doble precisión: arco kepleriano hacia delante desde el paso i y hacia atrás
 *  desde el i+1, mezclados (igual que la curva de dibujo); Hermite si no casan.
 *  posicionEn() no vale para medir separaciones: usa la curva de dibujo (Float32
 *  y tramos rectos de ~1 grado), con errores de cientos de metros. */
function posicionEntrePasos(nave, t) {
  const { d, ts, n } = nave;
  const i = buscar(ts, t);
  const r0 = [d.x[i], d.y[i], d.z[i]];
  const v0 = [d.vx[i], d.vy[i], d.vz[i]];
  // Fuera de los pasos (p. ej. una nave acaba en 86400 s y la otra en 86399,9999997 s):
  // arco kepleriano desde el paso más cercano; a 7,5 km/s, 0,3 microsegundos ya son mm.
  if (t < ts[0] || i >= n - 1 || !(ts[i + 1] > ts[i])) {
    const dt = t - ts[i];
    return dt !== 0 ? (kepler(r0, v0, dt) || r0) : r0;
  }
  const h = ts[i + 1] - ts[i], s = Math.min(1, Math.max(0, (t - ts[i]) / h));
  const r1 = [d.x[i + 1], d.y[i + 1], d.z[i + 1]], v1 = [d.vx[i + 1], d.vy[i + 1], d.vz[i + 1]];
  const fin = kepler(r0, v0, h);
  if (fin && dist(fin, r1) < 0.05 * dist(r0, r1) + 1) {
    const pf = kepler(r0, v0, s * h), pb = kepler(r1, v1, -(1 - s) * h);
    if (pf && pb) {
      const w = s * s * (3 - 2 * s);
      return [0, 1, 2].map((c) => (1 - w) * pf[c] + w * pb[c]);
    }
  }
  return hermite(r0, v0, r1, v1, h, s);
}

/** Separación (m) entre la nave A y la B en los pasos de A. Si los instantes
 *  coinciden (Propagate Synchronized) usa los puntos de GMAT tal cual; si no,
 *  interpola B entre sus pasos con posicionEntrePasos(). */
export function separacion(a, b) {
  const x = [], y = [];
  let exactos = 0;
  for (let i = 0; i < a.n; i++) {
    const t = a.ts[i];
    if (t < b.ts[0] - 1e-6 || t > b.ts[b.n - 1] + 1e-6) continue;
    const j = buscar(b.ts, t);
    let pb;
    // Mismo instante solo si coinciden al nanosegundo (1e-6 s ya son mm en LEO);
    // si no, se interpola o se extrapola B con posicionEntrePasos().
    const k = Math.abs(b.ts[j] - t) < 1e-9 ? j : (j + 1 < b.n && Math.abs(b.ts[j + 1] - t) < 1e-9 ? j + 1 : -1);
    if (k >= 0) { pb = [b.d.x[k], b.d.y[k], b.d.z[k]]; exactos++; } else { pb = posicionEntrePasos(b, t); }
    x.push(t);
    y.push(dist([a.d.x[i], a.d.y[i], a.d.z[i]], pb) * 1000);
  }
  return { x, y, exactos };
}
