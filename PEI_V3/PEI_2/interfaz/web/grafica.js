// grafica.js - gráfica de líneas en canvas: un solo eje Y, cruceta con tooltip que
// lista todas las series en el X más cercano, marca del instante de la animación y
// clic para saltar a ese instante.
import { buscar } from './datos.js';

const TXT = '#efefef', TXT2 = '#9c9c9c', REJILLA = 'rgba(255,255,255,0.07)', EJE = 'rgba(255,255,255,0.22)';

function pasoBonito(rango, n) {
  const bruto = rango / Math.max(n, 1);
  const p = Math.pow(10, Math.floor(Math.log10(bruto)));
  const f = bruto / p;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
}

function marcas(min, max, n) {
  if (!(max > min)) return [min];
  const paso = pasoBonito(max - min, n);
  const res = [];
  for (let v = Math.ceil(min / paso) * paso; v <= max + paso * 1e-9; v += paso) res.push(Math.abs(v) < paso * 1e-9 ? 0 : v);
  return res;
}

export function formatear(v, paso) {
  if (v == null || !Number.isFinite(v)) return '—';
  const a = Math.abs(v);
  if (a !== 0 && (a >= 1e7 || a < 1e-4)) return v.toExponential(paso ? 2 : 4).replace('e', 'e');
  if (paso) {
    const dec = Math.max(0, Math.min(10, -Math.floor(Math.log10(paso)) + (paso / Math.pow(10, Math.floor(Math.log10(paso))) % 1 ? 1 : 0)));
    return v.toLocaleString('es-ES', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }
  const dec = a >= 1000 ? 3 : a >= 1 ? 6 : 8;
  return v.toLocaleString('es-ES', { maximumFractionDigits: dec });
}

export class Grafica {
  constructor(canvas, tooltip) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.tooltip = tooltip;
    this.series = [];
    this.cursor = null;
    this.tAnim = null;
    this.alClic = null;
    new ResizeObserver(() => this.dibujar()).observe(canvas.parentElement);
    canvas.addEventListener('pointermove', (e) => this._mover(e));
    canvas.addEventListener('pointerleave', () => { this.cursor = null; this.tooltip.style.display = 'none'; this.dibujar(); });
    canvas.addEventListener('click', (e) => {
      if (!this.alClic || !this._marco) return;
      const x = this._xInv(e.offsetX);
      if (this.esTiempo) this.alClic(x);
    });
  }

  /** series: [{nombre, color, x:[], y:[]}]; ejeX: {nombre, factor, unidad}; esTiempo: x en segundos */
  cargar(series, { titulo = '', unidad = '', ejeX = { nombre: 'Tiempo', factor: 1 / 3600, unidad: 'h' }, esTiempo = true, vacio = '' } = {}) {
    this.series = series.filter((s) => s.x.length);
    this.unidad = unidad;
    this.titulo = titulo;
    this.ejeX = ejeX;
    this.esTiempo = esTiempo;
    this.vacio = vacio;
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (const s of this.series) {
      for (let i = 0; i < s.x.length; i++) {
        const x = s.x[i], y = s.y[i];
        if (x < x0) x0 = x; if (x > x1) x1 = x;
        if (y < y0) y0 = y; if (y > y1) y1 = y;
      }
    }
    if (!(x1 > x0)) { x1 = x0 + 1; }
    if (!(y1 > y0)) {                       // serie constante: rango pequeño a su alrededor
      const c = Number.isFinite(y0) ? y0 : 0, d = Math.max(Math.abs(c) * 1e-6, 1e-12);
      y0 = c - d; y1 = c + d;
    } else {
      const pad = (y1 - y0) * 0.06; y0 -= pad; y1 += pad;
    }
    this.rx = [x0, x1]; this.ry = [y0, y1];
    this.dibujar();
  }

  setTiempo(t) { this.tAnim = t; this.dibujar(); }

  _xInv(px) { const m = this._marco; return this.rx[0] + (px - m.l) / (m.w) * (this.rx[1] - this.rx[0]); }

  _mover(e) {
    if (!this.series.length || !this._marco) return;
    this.cursor = this._xInv(e.offsetX);
    this.dibujar();
  }

  dibujar() {
    const dpr = window.devicePixelRatio || 1;
    const W = this.canvas.parentElement.clientWidth, H = this.canvas.parentElement.clientHeight;
    if (!W || !H) return;
    if (this.canvas.width !== Math.round(W * dpr) || this.canvas.height !== Math.round(H * dpr)) {
      this.canvas.width = Math.round(W * dpr); this.canvas.height = Math.round(H * dpr);
    }
    const g = this.ctx;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    g.font = '11px Segoe UI, sans-serif';
    if (!this.series.length) {
      g.fillStyle = TXT2; g.textAlign = 'center';
      g.fillText(this.vacio || 'Sin datos', W / 2, H / 2);
      this._marco = null;
      return;
    }
    const [x0, x1] = this.rx, [y0, y1] = this.ry;
    const mY = marcas(y0, y1, Math.max(3, Math.floor(H / 45)));
    const pasoY = mY.length > 1 ? mY[1] - mY[0] : 0;
    const etY = mY.map((v) => formatear(v, pasoY));
    const l = Math.ceil(Math.max(...etY.map((s) => g.measureText(s).width))) + 14;
    const m = { l, r: 14, t: 12, b: 30 };
    m.w = W - m.l - m.r; m.h = H - m.t - m.b;
    this._marco = m;
    const X = (x) => m.l + (x - x0) / (x1 - x0) * m.w;
    const Y = (y) => m.t + (1 - (y - y0) / (y1 - y0)) * m.h;

    // rejilla y ejes (recesivos)
    g.strokeStyle = REJILLA; g.lineWidth = 1; g.fillStyle = TXT2;
    g.textAlign = 'right'; g.textBaseline = 'middle';
    mY.forEach((v, k) => {
      const y = Math.round(Y(v)) + 0.5;
      g.beginPath(); g.moveTo(m.l, y); g.lineTo(m.l + m.w, y); g.stroke();
      g.fillText(etY[k], m.l - 6, y);
    });
    const f = this.ejeX.factor;
    const mX = marcas(x0 * f, x1 * f, Math.max(3, Math.floor(m.w / 90)));
    const pasoX = mX.length > 1 ? mX[1] - mX[0] : 0;
    g.textAlign = 'center'; g.textBaseline = 'top';
    for (const v of mX) {
      const x = Math.round(X(v / f)) + 0.5;
      g.strokeStyle = REJILLA; g.beginPath(); g.moveTo(x, m.t); g.lineTo(x, m.t + m.h); g.stroke();
      g.fillText(formatear(v, pasoX), x, m.t + m.h + 5);
    }
    g.strokeStyle = EJE;
    g.beginPath(); g.moveTo(m.l + 0.5, m.t); g.lineTo(m.l + 0.5, m.t + m.h + 0.5); g.lineTo(m.l + m.w, m.t + m.h + 0.5); g.stroke();
    g.textAlign = 'right'; g.textBaseline = 'bottom'; g.fillStyle = TXT2;
    g.fillText(`${this.ejeX.nombre}${this.ejeX.unidad ? ` (${this.ejeX.unidad})` : ''}`, m.l + m.w, H - 1);
    if (this.unidad) { g.textAlign = 'left'; g.textBaseline = 'top'; g.fillText(this.unidad, 4, 0); }

    // series (2 px)
    g.save();
    g.beginPath(); g.rect(m.l, m.t - 2, m.w, m.h + 4); g.clip();
    g.lineWidth = 2; g.lineJoin = 'round'; g.lineCap = 'round';
    for (const s of this.series) {
      g.strokeStyle = s.color;
      g.beginPath();
      const paso = Math.max(1, Math.floor(s.x.length / (m.w * 2)));   // no más de 2 puntos por píxel
      for (let i = 0; i < s.x.length; i += paso) {
        const px = X(s.x[i]), py = Y(s.y[i]);
        i ? g.lineTo(px, py) : g.moveTo(px, py);
      }
      g.stroke();
      if (s.x.length < 60) {             // pocos puntos: se marcan
        g.fillStyle = s.color;
        for (let i = 0; i < s.x.length; i++) { g.beginPath(); g.arc(X(s.x[i]), Y(s.y[i]), 3, 0, 2 * Math.PI); g.fill(); }
      }
    }
    g.restore();

    // instante de la animación
    if (this.esTiempo && this.tAnim != null && this.tAnim >= x0 && this.tAnim <= x1) {
      const x = Math.round(X(this.tAnim)) + 0.5;
      g.strokeStyle = 'rgba(255,255,255,0.45)'; g.setLineDash([4, 4]);
      g.beginPath(); g.moveTo(x, m.t); g.lineTo(x, m.t + m.h); g.stroke();
      g.setLineDash([]);
    }

    // cruceta + tooltip
    if (this.cursor != null && this.cursor >= x0 && this.cursor <= x1) {
      const filas = [];
      let xr = null;
      for (const s of this.series) {
        let i = buscar(s.x, this.cursor);
        if (i + 1 < s.x.length && Math.abs(s.x[i + 1] - this.cursor) < Math.abs(s.x[i] - this.cursor)) i++;
        if (xr === null) xr = s.x[i];
        filas.push({ s, v: s.y[i], x: s.x[i] });
        g.fillStyle = s.color; g.strokeStyle = '#191919'; g.lineWidth = 2;
        g.beginPath(); g.arc(X(s.x[i]), Y(s.y[i]), 4.5, 0, 2 * Math.PI); g.fill(); g.stroke();
      }
      const x = Math.round(X(xr)) + 0.5;
      g.strokeStyle = 'rgba(255,255,255,0.6)'; g.lineWidth = 1;
      g.beginPath(); g.moveTo(x, m.t); g.lineTo(x, m.t + m.h); g.stroke();
      this._tooltip(filas, xr, X(xr), m);
    } else {
      this.tooltip.style.display = 'none';
    }
  }

  _tooltip(filas, x, px, m) {
    const tt = this.tooltip;
    tt.replaceChildren();
    const cab = document.createElement('div');
    cab.className = 'tt-x';
    cab.textContent = `${this.ejeX.nombre}: ${formatear(x * this.ejeX.factor)}${this.ejeX.unidad ? ' ' + this.ejeX.unidad : ''}`;
    tt.append(cab);
    for (const { s, v } of filas) {
      const f = document.createElement('div');
      f.className = 'tt-fila';
      const i = document.createElement('i'); i.style.background = s.color;
      const b = document.createElement('b'); b.textContent = `${formatear(v)}${this.unidad ? ' ' + this.unidad : ''}`;
      const n = document.createElement('span'); n.textContent = s.nombre;
      f.append(i, b, n);
      tt.append(f);
    }
    tt.style.display = 'block';
    const W = this.canvas.parentElement.clientWidth;
    const w = tt.offsetWidth;
    tt.style.left = `${px + 14 + w > W ? px - w - 14 : px + 14}px`;
    tt.style.top = `${m.t + 4}px`;
  }
}
