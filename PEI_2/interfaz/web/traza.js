// traza.js - traza sobre el suelo (como el GroundTrackPlot de GMAT), en un canvas 2D.
// Mapa equirrectangular con la textura de GMAT, zona de noche con la posición del
// Sol que da GMAT, y la traza de cada nave hasta el instante actual.
import { buscar } from './datos.js';

const D2R = Math.PI / 180;

export class Traza {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.mapa = new Image();
    this.mapa.onload = () => { this._fondo = null; this.dibujar(this._t ?? 0); };
    this.mapa.src = '/textura/ModifiedBlueMarble.jpg';
    this.naves = [];
    new ResizeObserver(() => { this._fondo = null; this.dibujar(this._t ?? 0); }).observe(canvas.parentElement);
  }

  cargar(naves, cuerpos) {
    this.naves = naves;
    this.cuerpos = cuerpos;
    this._fondo = null;
  }

  /** Rectángulo del mapa (2:1) centrado en el canvas. */
  _marco() {
    const dpr = window.devicePixelRatio || 1;
    const W = this.canvas.parentElement.clientWidth, H = this.canvas.parentElement.clientHeight;
    if (this.canvas.width !== Math.round(W * dpr) || this.canvas.height !== Math.round(H * dpr)) {
      this.canvas.width = Math.round(W * dpr);
      this.canvas.height = Math.round(H * dpr);
      this._fondo = null;
    }
    const w = Math.min(W - 8, (H - 8) * 2), h = w / 2;
    return { dpr, x0: (W - w) / 2, y0: (H - h) / 2, w, h };
  }

  _xy(m, lon, lat) { return [m.x0 + (lon + 180) / 360 * m.w, m.y0 + (90 - lat) / 180 * m.h]; }

  /** Capa fija: mapa, rejilla y trazas completas (tenues). Se rehace al cambiar tamaño. */
  _capaFija(m) {
    const c = document.createElement('canvas');
    c.width = this.canvas.width; c.height = this.canvas.height;
    const g = c.getContext('2d');
    g.scale(m.dpr, m.dpr);
    g.fillStyle = '#0c0c0d';
    g.fillRect(m.x0, m.y0, m.w, m.h);
    if (this.mapa.complete && this.mapa.naturalWidth) {
      g.globalAlpha = 0.9;
      g.drawImage(this.mapa, m.x0, m.y0, m.w, m.h);
      g.globalAlpha = 1;
    }
    // rejilla cada 30°
    g.strokeStyle = 'rgba(255,255,255,0.14)';
    g.lineWidth = 1;
    g.beginPath();
    for (let lon = -150; lon <= 150; lon += 30) { const [x] = this._xy(m, lon, 0); g.moveTo(x, m.y0); g.lineTo(x, m.y0 + m.h); }
    for (let lat = -60; lat <= 60; lat += 30) { const [, y] = this._xy(m, 0, lat); g.moveTo(m.x0, y); g.lineTo(m.x0 + m.w, y); }
    g.stroke();
    g.fillStyle = 'rgba(255,255,255,0.55)';
    g.font = '10px Segoe UI, sans-serif';
    for (let lon = -120; lon <= 120; lon += 60) { const [x] = this._xy(m, lon, 0); g.fillText(`${lon}°`, x + 3, m.y0 + m.h - 4); }
    for (let lat = -60; lat <= 60; lat += 30) { if (lat) { const [, y] = this._xy(m, 0, lat); g.fillText(`${lat}°`, m.x0 + 3, y - 3); } }
    // trazas completas, tenues
    for (const nv of this.naves) this._linea(g, m, nv, nv.T.length - 1, nv.color, 0.35, 1);
    g.strokeStyle = 'rgba(255,255,255,0.25)';
    g.strokeRect(m.x0 + 0.5, m.y0 + 0.5, m.w - 1, m.h - 1);
    return c;
  }

  _linea(g, m, nv, hasta, color, alfa, ancho) {
    g.strokeStyle = color;
    g.globalAlpha = alfa;
    g.lineWidth = ancho;
    g.lineJoin = 'round';
    g.beginPath();
    let prev = null;
    for (let j = 0; j <= hasta; j++) {
      const lon = nv.lon[j], lat = nv.lat[j];
      const [x, y] = this._xy(m, lon, lat);
      if (prev === null || Math.abs(lon - prev) > 180) g.moveTo(x, y); else g.lineTo(x, y);
      prev = lon;
    }
    g.stroke();
    g.globalAlpha = 1;
  }

  /** Zona de noche: el terminador para la declinación y longitud subsolar actuales. */
  _noche(g, m, t) {
    const sol = this.cuerpos?.sol(t);
    if (!sol) return;
    const th = this.cuerpos.theta(t);
    let dec = Math.atan2(sol[2], Math.hypot(sol[0], sol[1]));
    if (Math.abs(dec) < 0.002) dec = 0.002 * Math.sign(dec || 1);
    const lonSol = Math.atan2(sol[1], sol[0]) - th;
    g.beginPath();
    for (let k = 0; k <= 180; k++) {
      const lon = -180 + 2 * k;
      const lat = Math.atan(-Math.cos(lon * D2R - lonSol) / Math.tan(dec)) / D2R;
      const [x, y] = this._xy(m, lon, lat);
      k ? g.lineTo(x, y) : g.moveTo(x, y);
    }
    const polo = dec > 0 ? -90 : 90;            // el polo que está de noche
    const [xa, ya] = this._xy(m, 180, polo), [xb, yb] = this._xy(m, -180, polo);
    g.lineTo(xa, ya); g.lineTo(xb, yb); g.closePath();
    g.fillStyle = 'rgba(0, 4, 22, 0.5)';
    g.fill();
    // punto subsolar
    let ls = ((lonSol / D2R + 180) % 360 + 360) % 360 - 180;
    const [xs, ys] = this._xy(m, ls, dec / D2R);
    g.fillStyle = '#ffd34d';
    g.beginPath(); g.arc(xs, ys, 4, 0, 2 * Math.PI); g.fill();
  }

  dibujar(t) {
    this._t = t;
    const m = this._marco();
    const g = this.ctx;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, this.canvas.width, this.canvas.height);
    if (!this._fondo) this._fondo = this._capaFija(m);
    g.drawImage(this._fondo, 0, 0);
    g.setTransform(m.dpr, 0, 0, m.dpr, 0, 0);
    if (!this.naves.length) return;
    g.save();
    g.beginPath(); g.rect(m.x0, m.y0, m.w, m.h); g.clip();
    this._noche(g, m, t);
    for (const nv of this.naves) {
      if (t < nv.T[0]) continue;
      const j = buscar(nv.T, t);
      this._linea(g, m, nv, j, nv.color, 1, 2);
      const [x, y] = this._xy(m, nv.lon[j], nv.lat[j]);
      g.fillStyle = nv.color;
      g.strokeStyle = '#ffffff';
      g.lineWidth = 2;
      g.beginPath(); g.arc(x, y, 5, 0, 2 * Math.PI); g.fill(); g.stroke();
    }
    g.restore();
  }
}
