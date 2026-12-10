// esfuerzo.js - pestaña «Esfuerzo»: coste computacional de la última ejecución y
// campañas en paralelo (el mismo script con otras tolerancias / integradores).
const es = (n, d = 0) => (n == null ? '—' : Number(n).toLocaleString('es-ES', { maximumFractionDigits: d }));
const cient = (x) => (x == null ? '—' : x === 0 ? '0' : Number(x).toExponential(2).replace('.', ',').replace('e+', 'e'));

let ctx = null;          // { api, $, el, obtenerScript, notaChat }
let campana = null;      // { id, timer }

export function iniciarEsfuerzo(c) {
  ctx = c;
  const { $ } = ctx;
  $('btn-par').addEventListener('click', lanzar);
  $('btn-par-cancelar').addEventListener('click', cancelar);
  ctx.api('/api/estado').then((e) => {
    const n = e.nucleos || 4;
    const sel = $('par-sim');
    sel.replaceChildren();
    for (let i = 1; i <= Math.min(n, 16); i++) {
      const o = ctx.el('option', null, `${i}`);
      o.value = i;
      sel.append(o);
    }
    sel.value = String(Math.min(2, n));
    $('par-nucleos').textContent = `Este equipo tiene ${n} núcleos lógicos.`;
  }).catch(() => {});
}

// ------------------------------------------------------------------ última ejecución
function cifra(valor, texto, titulo) {
  const c = ctx.el('div', 'cifra');
  c.append(ctx.el('b', null, valor), ctx.el('span', null, texto));
  if (titulo) c.title = titulo;
  return c;
}

export function mostrarEsfuerzo(r) {
  if (!ctx) return;
  const cont = ctx.$('esf-ultima');
  cont.replaceChildren();
  const e = r.esfuerzo;
  if (!e) {
    cont.append(ctx.el('p', 'esf-nota', r.ok
      ? `Esta ejecución no usó GBSPropio, así que no hay contador de evaluaciones de F. GMAT tardó ${r.segundos} s.`
      : 'La ejecución dio errores: no hay datos de esfuerzo.'));
    return;
  }
  const g = ctx.el('div', 'cifras');
  g.append(
    cifra(es(e.evaluaciones), 'evaluaciones de F', 'Cada una es una llamada al modelo de fuerzas de GMAT'),
    cifra(es(e.intentos), 'intentos de paso', `${es(e.pasos)} aceptados + ${es(e.rechazados)} rechazados`),
    cifra(es(e.F_por_intento, 1), 'F por intento', '1 + (k+1)(k+2) evaluaciones con k filas de la tabla'),
    cifra(e.tasa_rechazo == null ? '—' : `${es(100 * e.tasa_rechazo, 1)} %`, 'pasos rechazados'));
  if (e.detallado) {
    g.append(
      cifra(`${es(e.tiempo_F_s, 2)} s`, 'dentro de F (GMAT)', `${es(e.us_por_F, 1)} µs por evaluación, incluido el paso C++ ↔ Python`),
      cifra(`${es(e.tiempo_gbs_s, 2)} s`, 'en el GBS (Python)', 'Tabla de extrapolación, control de paso y puente'),
      cifra(es(e.k_medio, 2), 'filas medias usadas', 'Orden efectivo del método: 2·filas'),
      cifra(`${es(e.speedup_filas_inf, 1)}×`, 'cota por filas', `Si cada fila fuese a otro procesador: ∞ procesadores ${es(e.speedup_filas_inf, 2)}×, 4 procesadores ${es(e.speedup_filas_4, 2)}×`));
  }
  cont.append(g);
  if (e.detallado) {
    const total = e.tiempo_F_s + e.tiempo_gbs_s + (e.tiempo_otros_s || 0);
    const barra = ctx.el('div', 'barra-apilada');
    for (const [clase, v, txt] of [['f', e.tiempo_F_s, 'F de GMAT'], ['gbs', e.tiempo_gbs_s, 'GBS Python'], ['otros', e.tiempo_otros_s || 0, 'resto de GMAT']]) {
      const s = ctx.el('span', clase);
      s.style.flex = String(Math.max(v / total, 0.001));
      s.title = `${txt}: ${es(v, 2)} s (${es(100 * v / total, 0)} %)`;
      barra.append(s);
    }
    cont.append(barra);
    const lg = ctx.el('div', 'barra-leyenda');
    lg.append(ctx.el('span', 'f', 'F de GMAT'), ctx.el('span', 'gbs', 'GBS Python'), ctx.el('span', 'otros', 'resto de GMAT (arranque, informes…)'));
    cont.append(lg);
    const cols = Object.entries(e.columnas || {});
    if (cols.length) {
      const max = Math.max(...cols.map(([, c]) => c));
      const h = ctx.el('div', 'histo');
      h.append(ctx.el('div', 'histo-tit', 'Pasos aceptados según las filas de la tabla que necesitaron'));
      for (const [k, c] of cols) {
        const f = ctx.el('div', 'histo-fila');
        const b = ctx.el('div', 'histo-barra');
        b.style.width = `${Math.max(2, 100 * c / max)}%`;
        f.append(ctx.el('span', 'histo-k', `${k} filas`), b, ctx.el('span', 'histo-n', es(c)));
        h.append(f);
      }
      cont.append(h);
    }
  }
}

// ------------------------------------------------------------------ campaña en paralelo
function opciones() {
  const { $ } = ctx;
  const marcados = (cls) => [...document.querySelectorAll(`.${cls}:checked`)].map((x) => x.value);
  return {
    tolerancias: marcados('par-tol'), nativos: marcados('par-nat'),
    base: $('par-base').checked, referencia: $('par-ref').checked,
    repeticiones: Number($('par-reps').value) || 1, simultaneos: Number($('par-sim').value) || 1,
    escalado: $('par-escalado').checked,
  };
}

async function lanzar() {
  const { $, api, notaChat } = ctx;
  const script = ctx.obtenerScript();
  if (!script.trim()) { notaChat('El editor está vacío.', 'mal'); return; }
  $('btn-par').disabled = true;
  $('par-res').replaceChildren();
  try {
    const r = await api('/api/paralelo', { script, opciones: opciones() });
    campana = { id: r.id, timer: setInterval(consultar, 1000) };
    $('par-prog').classList.remove('oculto');
    $('btn-par-cancelar').classList.remove('oculto');
    notaChat(`Campaña en paralelo: ${r.variantes} ejecuciones de GMAT con hasta ${r.opciones.simultaneos} a la vez.`, 'info');
  } catch (err) {
    $('btn-par').disabled = false;
    notaChat(`No se pudo iniciar la campaña: ${err.message}`, 'mal');
  }
}

async function cancelar() {
  if (campana) await ctx.api('/api/paralelo/cancelar', { id: campana.id }).catch(() => {});
  ctx.$('par-fase').textContent = 'Cancelando: terminan las ejecuciones ya lanzadas…';
}

async function consultar() {
  const { $ } = ctx;
  let j;
  try { j = await ctx.api(`/api/paralelo?id=${campana.id}`); } catch { return; }
  const pct = j.total ? Math.round(100 * j.hechos / j.total) : 0;
  $('par-barra').style.width = `${pct}%`;
  $('par-fase').textContent = j.estado === 'corriendo'
    ? `${j.fase || ''} · ${j.hechos}/${j.total} ejecuciones · ${j.transcurrido_s} s` : '';
  if (j.estado === 'corriendo') return;
  clearInterval(campana.timer);
  campana = null;
  $('btn-par').disabled = false;
  $('par-prog').classList.add('oculto');
  $('btn-par-cancelar').classList.add('oculto');
  if (j.estado === 'error') { ctx.notaChat(`Campaña fallida: ${j.error}`, 'mal'); return; }
  pintarCampana(j);
  ctx.notaChat(j.estado === 'cancelado' ? 'Campaña cancelada.' : 'Campaña terminada.', j.estado === 'cancelado' ? 'info' : 'bien');
}

function pintarCampana(j) {
  const cont = ctx.$('par-res');
  cont.replaceChildren();
  const filas = j.filas || [];
  const nEval = filas.map((f) => f.gbs?.evaluaciones).filter((x) => x != null);
  const maxEval = nEval.length ? Math.max(...nEval) : 0;
  const maxSeg = Math.max(...filas.filter((f) => f.ok).map((f) => f.segundos), 0.001);

  const t = ctx.el('table', 'tabla-esf');
  const cab = ctx.el('tr');
  for (const h of ['Variante', 'Tiempo (s)', 'Evaluaciones de F', 'Δ posición (km)']) cab.append(ctx.el('th', null, h));
  t.append(cab);
  for (const f of filas) {
    const tr = ctx.el('tr', f.ok ? '' : 'fallo');
    const n = ctx.el('td', null, f.nombre);
    if (f.de > 1) n.append(ctx.el('small', null, ` ×${f.corridas}`));
    n.title = f.tipo && f.tipo !== 'GBSPropio' && !f.ref ? `${f.nombre}, con la Accuracy del script` : f.nombre;
    tr.append(n);
    if (!f.ok) {
      const td = ctx.el('td', null, `Error: ${f.error || 'desconocido'}`);
      td.colSpan = 3;
      tr.append(td);
      t.append(tr);
      continue;
    }
    tr.append(celdaBarra(es(f.segundos, 2), f.segundos / maxSeg, 'seg',
      f.de > 1 ? `media de ${f.corridas} · mín ${es(f.segundos_min, 2)} · máx ${es(f.segundos_max, 2)}` : ''));
    const g = f.gbs;
    const det = g ? `${es(g.pasos)} pasos${g.rechazados ? ` + ${es(g.rechazados)} rechazados` : ''} · ${es(g.F_por_intento, 1)} F por intento` : '';
    tr.append(g ? celdaBarra(es(g.evaluaciones), maxEval ? g.evaluaciones / maxEval : 0, 'ev', det)
                : ctx.el('td', 'no-dato', '—'));
    const dp = ctx.el('td', 'num', f.ref ? 'referencia' : cient(f.dpos_km));
    if (!f.ref) dp.title = `Δ velocidad: ${cient(f.dvel_kms)} km/s`;
    tr.append(dp);
    t.append(tr);
  }
  const envo = ctx.el('div', 'tabla-esf-envoltorio');
  envo.append(t);
  cont.append(ctx.el('h4', null, `Resultados (estado final de ${j.nave || 'la nave'} frente a la referencia)`), envo);
  cont.append(ctx.el('p', 'esf-nota', 'Pasa el ratón sobre una fila para ver pasos, F por intento y Δ velocidad. Con varias ejecuciones a la vez, los tiempos de cada variante son algo mayores que en solitario. Las evaluaciones de F y los pasos suman toda la misión, incluidas las iteraciones del Target. Solo GBSPropio cuenta evaluaciones; en los integradores de GMAT se compara tiempo y error.'));

  if ((j.etapas || []).length > 1) {
    const e = ctx.el('table', 'tabla-esf');
    const c2 = ctx.el('tr');
    for (const h of ['Simultáneos', 'Tiempo total (s)', 'Aceleración', 'Eficiencia']) c2.append(ctx.el('th', null, h));
    e.append(c2);
    for (const x of j.etapas) {
      const tr = ctx.el('tr');
      tr.append(ctx.el('td', 'num', String(x.simultaneos)), ctx.el('td', 'num', es(x.segundos, 1)),
        ctx.el('td', 'num', `${es(x.speedup, 2)}×`), ctx.el('td', 'num', `${es(x.eficiencia)} %`));
      e.append(tr);
    }
    cont.append(ctx.el('h4', null, 'Escalado con el número de ejecuciones simultáneas'), e);
    cont.append(ctx.el('p', 'esf-nota', 'La primera ejecución de GMAT suele ser más lenta (arranque en frío) y los arranques se separan 0,7 s, así que con pocas ejecuciones la aceleración puede quedar limitada o salir por encima del ideal.'));
  } else if (j.etapas?.[0]) {
    cont.append(ctx.el('p', 'esf-nota', `Campaña completa: ${es(j.etapas[0].segundos, 1)} s con ${j.etapas[0].simultaneos} GmatConsole a la vez.`));
  }
}

function celdaBarra(texto, frac, clase, titulo) {
  const td = ctx.el('td', 'celda-barra');
  const b = ctx.el('div', `rel ${clase}`);
  b.style.width = `${Math.max(2, Math.min(100, 100 * frac))}%`;
  td.append(b, ctx.el('span', null, texto));
  if (titulo) td.title = titulo;
  return td;
}
