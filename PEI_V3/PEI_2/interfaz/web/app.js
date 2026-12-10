// app.js - lógica de la interfaz: pedir el script (Claude o formulario), ejecutarlo
// en GMAT y enlazar la vista 3D, la traza, la gráfica y la línea de tiempo.
import { COLORES, VARIABLES, prepararNave, posicionEn, thetaEn, cuerpoEn, interpolar, buscar, serieNave, separacion, mjdAUnix, RT } from './datos.js';
import { Vista3D } from './vista3d.js';
import { Traza } from './traza.js';
import { Grafica, formatear } from './grafica.js';

const $ = (id) => document.getElementById(id);
const el = (tag, clase, texto) => { const e = document.createElement(tag); if (clase) e.className = clase; if (texto != null) e.textContent = texto; return e; };

const estado = {
  claude: false,
  historial: [],          // [{peticion, respuesta}]
  resultado: null,        // última respuesta de /api/ejecutar
  naves: [],              // naves preparadas para dibujar
  mjd0: 0, tMin: 0, tMax: 0, t: 0,
  jugando: false, velocidad: 600,
  ocupado: false,
};

const vista = new Vista3D($('vista3d'));
const traza = new Traza($('traza'));
const grafica = new Grafica($('grafica'), $('tooltip'));
grafica.alClic = (t) => irA(t);

// ------------------------------------------------------------------ API
async function api(ruta, datos) {
  const op = datos === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(datos) };
  const r = await fetch(ruta, op);
  const j = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}

function ocupado(texto) {
  estado.ocupado = !!texto;
  $('ocupado').classList.toggle('visible', !!texto);
  $('ocupado-texto').textContent = texto || '';
  for (const id of ['btn-generar', 'btn-gen-ejec', 'btn-ejecutar', 'btn-form', 'btn-form-ejec'])
    $(id).disabled = !!texto || ((id === 'btn-generar' || id === 'btn-gen-ejec') && !estado.claude) ||
      (id === 'btn-form' && $('f-integ').value === 'todos');
}

// ------------------------------------------------------------------ estado del sistema
async function cargarEstado() {
  try {
    const e = await api('/api/estado');
    estado.claude = e.claude;
    const chips = $('estado');
    chips.replaceChildren();
    for (const [ok, txt, tip] of [[e.consola, 'GMAT', e.gmat_root], [e.plugin, 'GBSPropio', 'libGBSPropio.dll'], [e.claude, 'Claude Code', 'claude -p']]) {
      const c = el('span', `chip ${ok ? 'si' : 'no'}`);
      c.title = tip;
      c.append(el('span', 'ico', ok ? '✔' : '✖'), document.createTextNode(` ${txt}${ok ? '' : ' no disponible'}`));
      chips.append(c);
    }
    if (!e.claude) notaChat('No encuentro Claude Code: puedes usar el formulario o escribir el script a mano.', 'mal');
    ocupado(null);
  } catch (err) {
    notaChat(`No hay conexión con el servidor: ${err.message}`, 'mal');
  }
}

// ------------------------------------------------------------------ pestañas
for (const b of document.querySelectorAll('.pestanas button')) {
  b.addEventListener('click', () => {
    document.querySelectorAll('.pestanas button').forEach((x) => x.classList.toggle('activa', x === b));
    document.querySelectorAll('.tab').forEach((t) => t.classList.toggle('activa', t.id === `tab-${b.dataset.tab}`));
    if (b.dataset.tab === 'abrir') cargarLista();
  });
}

// ------------------------------------------------------------------ chat
function chatVacio() {
  const chat = $('chat');
  if (chat.children.length) return;
  const v = el('div', 'chat-vacio');
  v.append(el('p', null, 'Pídeme una misión y la escribo como script de GMAT con vuestro GBSPropio. Después se ejecuta en GMAT y la ves aquí. Por ejemplo:'));
  for (const ej of [
    'Una órbita heliosíncrona a 700 km con J2 y resistencia atmosférica durante 2 días',
    'Compara GBSPropio con PrinceDormand78 en una órbita Molniya con armónicos 8×8, Sol y Luna',
    'Transferencia de Hohmann de 7000 km a órbita geoestacionaria con dos maniobras impulsivas',
  ]) {
    const b = el('button', 'sec peq', ej);
    b.addEventListener('click', () => { $('peticion').value = ej; $('peticion').focus(); });
    v.append(b);
  }
  chat.append(v);
}
function mensaje(clase, texto, meta) {
  const chat = $('chat');
  chat.querySelector('.chat-vacio')?.remove();
  const m = el('div', `msg ${clase}`, texto);
  if (meta) m.append(el('span', 'meta', meta));
  chat.append(m);
  chat.scrollTop = chat.scrollHeight;
  return m;
}
const notaChat = (texto, tipo = 'info') => mensaje(`nota ${tipo}`, texto);

// ------------------------------------------------------------------ editor
const editor = $('script');
function ponerScript(texto, nombre) {
  editor.value = texto;
  if (nombre) $('nombre').value = nombre;
  localStorage.setItem('pei2.script', texto);
  localStorage.setItem('pei2.nombre', $('nombre').value);
}
editor.addEventListener('input', () => localStorage.setItem('pei2.script', editor.value));
editor.addEventListener('keydown', (e) => {
  if (e.key === 'Tab') {                      // tabulador dentro del editor
    e.preventDefault();
    const s = editor.selectionStart;
    editor.setRangeText('   ', s, editor.selectionEnd, 'end');
  }
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); ejecutar(); }
});
$('nombre').addEventListener('change', () => localStorage.setItem('pei2.nombre', $('nombre').value));

// ------------------------------------------------------------------ Claude
function resumenParaClaude() {
  const r = estado.resultado;
  if (!r) return '';
  const l = [`ok=${r.ok}, ${r.segundos ?? '?'} s`];
  if (r.gbs) l.push(`GBSPropio: ${r.gbs.aceptados} pasos aceptados, ${r.gbs.rechazados} rechazados, ${r.gbs.n_feval} evaluaciones de F`);
  for (const nv of estado.naves) {
    const d = nv.d, n = nv.n - 1;
    const alt = d.alt.filter((v) => v != null);
    l.push(`${nv.nombre}: ${nv.n} pasos en ${(nv.ts[n] / 3600).toFixed(2)} h; altitud min ${Math.min(...alt).toFixed(1)} km, max ${Math.max(...alt).toFixed(1)} km; ` +
      `SMA ${d.sma[0]?.toFixed(4)} -> ${d.sma[n]?.toFixed(4)} km; ECC ${d.ecc[0]?.toFixed(6)} -> ${d.ecc[n]?.toFixed(6)}; INC ${d.inc[0]?.toFixed(4)} -> ${d.inc[n]?.toFixed(4)} grados`);
  }
  if (estado.naves.length > 1) {
    const s = separacion(estado.naves[0], estado.naves[1]);
    if (s.y.length) l.push(`Separacion ${estado.naves[0].nombre}-${estado.naves[1].nombre}: max ${Math.max(...s.y).toFixed(4)} m, final ${s.y.at(-1).toFixed(4)} m`);
  }
  for (const inf of r.informes || []) l.push(`Informe ${inf.nombre}: ${inf.filas} filas, columnas ${Object.keys(inf.columnas).join(', ')}`);
  return l.join('\n');
}

async function pedirAClaude({ peticion = '', errores = null } = {}) {
  const modificar = $('modificar').checked || !!errores;
  ocupado(errores ? 'Claude está corrigiendo el script…' : 'Claude está escribiendo el script…');
  try {
    const r = await api('/api/claude', {
      peticion, errores, modelo: $('modelo').value,
      script: modificar ? editor.value : '',
      resultados: modificar && !errores ? resumenParaClaude() : '',
      historial: estado.historial,
    });
    if (!r.ok) { notaChat(r.error || 'Claude no ha podido responder.', 'mal'); return null; }
    const meta = `${r.modelo || ''} · ${r.segundos} s${r.coste_usd != null ? ` · ${r.coste_usd.toFixed(3)} $` : ''}`;
    const texto = r.explicacion || (r.script ? 'Script listo.' : '(sin respuesta)');
    mensaje('claude', texto, meta);
    estado.historial.push({ peticion: peticion || '(corregir errores de GMAT)', respuesta: texto });
    if (r.script) {
      ponerScript(r.script, peticion ? nombreDesde(peticion) : null);
      return r.script;
    }
    return '';
  } catch (err) {
    notaChat(`Error al hablar con Claude: ${err.message}`, 'mal');
    return null;
  } finally {
    ocupado(null);
  }
}

function nombreDesde(texto) {
  const n = texto.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9 ]/g, ' ').split(/\s+/).filter((w) => w.length > 2).slice(0, 4).join('_');
  return n || 'mision';
}

async function generar(yEjecutar) {
  const peticion = $('peticion').value.trim();
  if (!peticion) { $('peticion').focus(); return; }
  mensaje('usuario', peticion);
  $('peticion').value = '';
  const script = await pedirAClaude({ peticion });
  if (yEjecutar && script) await ejecutar({ reparar: 2 });
}
$('btn-generar').addEventListener('click', () => generar(false));
$('btn-gen-ejec').addEventListener('click', () => generar(true));
$('peticion').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); generar(true); }
});

// ------------------------------------------------------------------ ejecutar
async function ejecutar({ reparar = 0 } = {}) {
  if (estado.ocupado) return;
  const script = editor.value;
  if (!script.trim()) { notaChat('El editor está vacío.', 'mal'); return; }
  mostrarComparacion(null);
  ocupado('Ejecutando GMAT…');
  let r;
  try {
    r = await api('/api/ejecutar', { script, nombre: $('nombre').value });
  } catch (err) {
    ocupado(null);
    notaChat(`Error al ejecutar: ${err.message}`, 'mal');
    return;
  }
  ocupado(null);
  estado.resultado = r;
  mostrarResultado(r);
  if (r.ok) {
    const pasos = r.gbs ? ` · GBSPropio: ${r.gbs.aceptados} pasos, ${r.gbs.n_feval} evaluaciones de F` : '';
    notaChat(`GMAT terminó en ${r.segundos} s${pasos}.`, 'bien');
    cargarDatos(r);
  } else {
    notaChat(`GMAT ha dado ${r.errores?.length || 0} error(es).`, 'mal');
    if (Object.keys(r.datos || {}).length) cargarDatos(r);
    if (reparar > 0 && estado.claude && r.errores?.length) {
      notaChat('Le paso los errores a Claude para que corrija el script.', 'info');
      const nuevo = await pedirAClaude({ errores: r.errores });
      if (nuevo) await ejecutar({ reparar: reparar - 1 });
    }
  }
}
$('btn-ejecutar').addEventListener('click', () => ejecutar());

function cifra(valor, texto) {
  const c = el('div', 'cifra');
  c.append(el('b', null, valor), el('span', null, texto));
  return c;
}

function mostrarResultado(r) {
  const cont = $('resultado');
  cont.replaceChildren();
  const cab = el('div', `estado-run ${r.ok ? 'bien' : 'mal'}`);
  cab.append(el('span', 'ico', r.ok ? '✔' : '✖'), el('span', null, r.ok ? 'Misión ejecutada en GMAT' : 'GMAT ha dado errores'));
  if (r.segundos != null) cab.append(el('small', null, `${r.segundos} s`));
  cont.append(cab);
  const cifras = el('div', 'cifras');
  if (r.gbs) {
    cifras.append(cifra(r.gbs.aceptados.toLocaleString('es-ES'), 'pasos aceptados'),
      cifra(r.gbs.rechazados.toLocaleString('es-ES'), 'rechazados'),
      cifra(r.gbs.n_feval.toLocaleString('es-ES'), 'evaluaciones de F'),
      cifra(r.gbs.feval_por_intento ?? '—', 'F por paso'));
  }
  for (const [n, d] of Object.entries(r.datos || {})) cifras.append(cifra(d.t.length.toLocaleString('es-ES'), `filas de ${n}`));
  if (cifras.children.length) cont.append(cifras);
  if (r.errores?.length) {
    const ul = el('ul', 'lista-errores');
    for (const e of r.errores) ul.append(el('li', null, e));
    cont.append(ul);
    if (estado.claude) {
      const b = el('button', 'prim peq', 'Pedir a Claude que lo corrija');
      b.addEventListener('click', async () => {
        notaChat('Le paso los errores a Claude para que corrija el script.', 'info');
        const nuevo = await pedirAClaude({ errores: r.errores });
        if (nuevo) await ejecutar({ reparar: 1 });
      });
      cont.append(b);
    }
  }
  const avisos = [...(r.avisos || [])];
  for (const [n, d] of Object.entries(r.datos || {})) {
    if (d.iteraciones_descartadas) avisos.push(`${n}: se han descartado ${d.iteraciones_descartadas} filas de iteraciones del Target/Optimize; se dibuja la trayectoria final.`);
    if (d.diezmado) avisos.push(`${n}: hay muchos pasos; se dibuja 1 de cada ${d.diezmado}.`);
  }
  if (avisos.length) {
    const ul = el('ul', 'lista-avisos');
    for (const a of avisos) ul.append(el('li', null, a));
    cont.append(ul);
  }
  if (r.salida) {
    const det = el('details', 'salida');
    det.append(el('summary', null, 'Salida de GmatConsole'), el('pre', null, r.salida));
    cont.append(det);
  }
}

// ------------------------------------------------------------------ datos -> vistas
function cargarDatos(r) {
  const entradas = Object.entries(r.datos || {});
  if (!entradas.length) {
    $('vacio3d').textContent = 'GMAT no ha devuelto trayectorias (¿el script no propaga ninguna nave?)';
    $('vacio3d').style.display = 'grid';
    return;
  }
  estado.mjd0 = Math.min(...entradas.map(([, d]) => d.t[0]));
  estado.naves = entradas.map(([nombre, d], k) => prepararNave(nombre, d, estado.mjd0, COLORES[k % COLORES.length]));
  estado.tMin = Math.min(...estado.naves.map((n) => n.ts[0]));
  estado.tMax = Math.max(...estado.naves.map((n) => n.ts[n.n - 1]));
  const cuerpos = {
    theta: (t) => thetaEn(estado.naves, t),
    sol: (t) => cuerpoEn(estado.naves, 'sol_', t),
    luna: (t) => cuerpoEn(estado.naves, 'luna_', t),
  };
  vista.cargar(estado.naves, cuerpos);
  traza.cargar(estado.naves, cuerpos);
  $('vacio3d').style.display = 'none';

  const kep = estado.naves.reduce((a, n) => a + n.keplerianos, 0), her = estado.naves.reduce((a, n) => a + n.hermites, 0);
  $('nota3d').textContent = `Puntos = pasos de GMAT. Entre pasos, la curva se rellena solo para dibujar ` +
    `(${kep} tramos con arco kepleriano${her ? `, ${her} con Hermite` : ''}).`;
  $('traza-info').textContent = estado.naves.map((n) => `${n.nombre}: ${n.n} pasos`).join(' · ');

  // seguir nave
  const sel = $('seguir');
  sel.replaceChildren(new Option('Centro: Tierra', ''));
  for (const nv of estado.naves) sel.append(new Option(`Seguir: ${nv.nombre}`, nv.nombre));

  construirLeyenda();
  construirVariables(r);
  elegirVelocidad();
  irA(estado.tMin);
  estado.jugando = true;
  $('btn-play').textContent = '❚❚';
}

// ------------------------------------------------------------------ leyenda 3D
function construirLeyenda() {
  const ley = $('leyenda');
  ley.replaceChildren();
  for (const nv of estado.naves) {
    const f = el('div', 'nave');
    const k = el('span', 'clave'); k.style.background = nv.color;
    const datos = el('span', 'dato');
    f.append(k, el('span', 'nombre', nv.nombre), datos);
    nv._dato = datos;
    ley.append(f);
  }
}
function actualizarLeyenda(t) {
  for (const nv of estado.naves) {
    if (!nv._dato) continue;
    const v = (c) => interpolar(nv.ts, nv.d[c], t);
    const p = posicionEn(nv, t);
    const r = Math.hypot(...p);
    const vel = Math.hypot(v('vx'), v('vy'), v('vz'));
    const j = buscar(nv.T, t);
    const partes = [['alt', `${formatear(v('alt') ?? r - RT, 1)} km`], ['v', `${formatear(vel, 0.001)} km/s`],
      ['lat', `${formatear(nv.lat[j], 0.01)}°`], ['lon', `${formatear(nv.lon[j], 0.01)}°`]];
    nv._dato.replaceChildren();
    for (const [n, val] of partes) { nv._dato.append(document.createTextNode(` ${n} `), el('b', null, val)); }
  }
}

// ------------------------------------------------------------------ gráfica
function construirVariables(r) {
  const sel = $('variable');
  const previa = sel.value;
  sel.replaceChildren();
  const grupoOrb = document.createElement('optgroup'); grupoOrb.label = 'Órbita (todas las naves)';
  const grupoInt = document.createElement('optgroup'); grupoInt.label = 'Integrador';
  for (const v of VARIABLES) {
    const o = new Option(`${v.nombre}${v.unidad ? ` (${v.unidad})` : ''}`, `v:${v.id}`);
    (v.grupo === 'Integrador' ? grupoInt : grupoOrb).append(o);
  }
  sel.append(grupoOrb, grupoInt);
  if (estado.naves.length > 1) {
    const g = document.createElement('optgroup'); g.label = 'Comparación';
    g.append(new Option(`Separación respecto a ${estado.naves[0].nombre} (m)`, 'sep'));
    sel.append(g);
  }
  (r.informes || []).forEach((inf, k) => {
    const cols = Object.keys(inf.columnas);
    if (cols.length < 2) return;
    const g = document.createElement('optgroup'); g.label = `Informe ${inf.nombre}`;
    for (const c of cols.slice(1)) g.append(new Option(c, `i:${k}:${c}`));
    sel.append(g);
  });
  const opciones = [...sel.querySelectorAll('option')].map((o) => o.value);
  sel.value = opciones.includes(previa) ? previa : (opciones.includes('sep') ? 'sep' : 'v:alt');
  dibujarGrafica();
}

function ejeTiempo() {
  const span = estado.tMax - estado.tMin;
  return span > 3 * 86400 ? { nombre: 'Tiempo', factor: 1 / 86400, unidad: 'días' }
    : span > 3 * 3600 ? { nombre: 'Tiempo', factor: 1 / 3600, unidad: 'h' }
      : { nombre: 'Tiempo', factor: 1 / 60, unidad: 'min' };
}

function seriesActuales() {
  const val = $('variable').value;
  if (val === 'sep') {
    const a = estado.naves[0];
    return {
      series: estado.naves.slice(1).map((b) => ({ ...separacion(a, b), nombre: `${b.nombre} − ${a.nombre}`, color: b.color })),
      unidad: 'm', titulo: 'Separación', ejeX: ejeTiempo(), esTiempo: true,
    };
  }
  if (val.startsWith('i:')) {
    const [, k, col] = val.match(/^i:(\d+):(.*)$/s);
    const inf = estado.resultado.informes[+k];
    const cols = Object.keys(inf.columnas);
    const xs = inf.columnas[cols[0]], ys = inf.columnas[col];
    const x = [], y = [];
    for (let i = 0; i < xs.length; i++) if (xs[i] != null && ys[i] != null) { x.push(xs[i]); y.push(ys[i]); }
    const esTiempo = /ElapsedSecs$/i.test(cols[0]);
    return {
      series: [{ nombre: col, color: COLORES[0], x, y }],
      unidad: '', titulo: col,
      ejeX: esTiempo ? ejeTiempo() : { nombre: cols[0], factor: 1, unidad: '' },
      esTiempo,
    };
  }
  const id = val.slice(2);
  const def = VARIABLES.find((v) => v.id === id);
  return {
    series: estado.naves.map((nv) => ({ ...serieNave(nv, id), nombre: nv.nombre, color: nv.color })),
    unidad: def?.unidad || '', titulo: def?.nombre || id, ejeX: ejeTiempo(), esTiempo: true,
  };
}

function dibujarGrafica() {
  if (!estado.naves.length) { grafica.cargar([], { vacio: 'Ejecuta un script para ver las gráficas' }); return; }
  const s = seriesActuales();
  grafica.cargar(s.series, { ...s, vacio: 'Esta magnitud no tiene datos en la misión' });
  grafica.setTiempo(estado.t);
  const ley = $('leyenda-graf');
  ley.replaceChildren();
  if (s.series.length > 1) {
    for (const se of s.series) {
      const sp = el('span'); const i = el('i'); i.style.background = se.color;
      sp.append(i, document.createTextNode(se.nombre));
      ley.append(sp);
    }
  }
}
$('variable').addEventListener('change', dibujarGrafica);

// ------------------------------------------------------------------ tabla
let comparacionActual = null;

function mostrarComparacion(resultado) {
  comparacionActual = resultado;
  const panel = $('panel-esfuerzo');
  panel.hidden = !resultado;
  $('panel-grafica').classList.toggle('oculto', !!resultado);
  $('variable').classList.toggle('oculto', !!resultado);
  $('leyenda-graf').classList.toggle('oculto', !!resultado);
  panel.replaceChildren();
  if (!resultado) return;

  panel.append(el('h3', null, 'Esfuerzo computacional'), el('p', null, 'Tiempo de ejecución de GMAT por integrador'));
  const etiqueta = resultado.paralelo ? 'Total paralelo (tiempo transcurrido)' : 'Total secuencial (suma)';
  panel.append(el('p', null, `${etiqueta} · ${resultado.total_s} s`));
  const maximo = Math.max(0, ...resultado.filas.filter(f => f.ok).map(f => f.segundos ?? 0));
  for (const fila of resultado.filas) {
    const grupo = el('div', 'esfuerzo-fila');
    grupo.append(el('span', null, fila.integrador));
    const pista = el('div', 'esfuerzo-pista');
    if (fila.ok && maximo > 0) {
      const barra = el('div', 'esfuerzo-barra');
      barra.style.width = `${100 * fila.segundos / maximo}%`;
      pista.append(barra);
    }
    grupo.append(pista, el('span', null, fila.ok ? `${fila.segundos} s` : 'Error'));
    panel.append(grupo);
  }
}

function tablaComparacion() {
  const tabla = $('tabla');
  const cabecera = el('tr');
  for (const titulo of ['Integrador', 'Tiempo (s)', 'Muestras orbitales', 'Evaluaciones de F',
    'Separación media (m)', 'Separación máxima (m)', 'Estado']) {
    cabecera.append(el('th', null, titulo));
  }
  const thead = el('thead');
  thead.append(cabecera);
  const cuerpo = el('tbody');
  for (const fila of comparacionActual.filas) {
    const tr = el('tr');
    const valores = [fila.integrador, fila.ok ? fila.segundos : null, fila.muestras, fila.evaluaciones,
      fila.media_m == null ? null : formatear(fila.media_m),
      fila.maxima_m == null ? null : formatear(fila.maxima_m), fila.error ?? 'Correcto'];
    for (const valor of valores) tr.append(el('td', null, String(valor ?? '—')));
    cuerpo.append(tr);
  }
  tabla.replaceChildren(thead, cuerpo);
  $('tabla-titulo').textContent = 'Comparación de integradores';
  const n = comparacionActual.muestras_comunes;
  $('tabla-nota').textContent = n
    ? `Separación respecto a GBSPropio en ${n} instantes comunes con interpolación cúbica. La separación incluye el efecto de la interpolación. — indica un dato no medido.`
    : 'Separación sin medición. Se necesitan trayectorias válidas en tiempos comunes, incluida GBSPropio.';
  $('dlg-tabla').showModal();
}

$('btn-tabla').addEventListener('click', () => {
  if (comparacionActual) { tablaComparacion(); return; }
  if (!estado.naves.length) return;
  const s = seriesActuales();
  const tabla = $('tabla');
  tabla.replaceChildren();
  const tr = el('tr');
  tr.append(el('th', null, `${s.ejeX.nombre}${s.ejeX.unidad ? ` (${s.ejeX.unidad})` : ''}`));
  for (const se of s.series) tr.append(el('th', null, `${se.nombre}${s.unidad ? ` (${s.unidad})` : ''}`));
  const thead = el('thead'); thead.append(tr); tabla.append(thead);
  const base = s.series[0] || { x: [] };
  const n = base.x.length, paso = Math.max(1, Math.ceil(n / 3000));
  const tb = el('tbody');
  for (let i = 0; i < n; i += paso) {
    const f = el('tr');
    f.append(el('td', null, formatear(base.x[i] * s.ejeX.factor)));
    for (const se of s.series) {
      const j = buscar(se.x, base.x[i]);
      f.append(el('td', null, Math.abs(se.x[j] - base.x[i]) < 1e-6 ? formatear(se.y[j]) : '—'));
    }
    tb.append(f);
  }
  tabla.append(tb);
  $('tabla-titulo').textContent = s.titulo;
  $('tabla-nota').textContent = `${n.toLocaleString('es-ES')} filas (pasos de GMAT)${paso > 1 ? `; se muestra 1 de cada ${paso}` : ''}.`;
  $('dlg-tabla').showModal();
});
$('tabla-cerrar').addEventListener('click', () => $('dlg-tabla').close());

// ------------------------------------------------------------------ tiempo
const VELOCIDADES = [1, 10, 60, 300, 600, 1800, 3600, 7200, 21600, 86400, 259200];
function etiquetaVel(v) {
  if (v < 60) return `×${v} (${v} s/s)`;
  if (v < 3600) return `×${v} (${v / 60} min/s)`;
  if (v < 86400) return `×${v} (${v / 3600} h/s)`;
  return `×${v} (${v / 86400} d/s)`;
}
for (const v of VELOCIDADES) $('velocidad').append(new Option(etiquetaVel(v), v));
$('velocidad').addEventListener('change', () => { estado.velocidad = +$('velocidad').value; });
function elegirVelocidad() {
  const objetivo = (estado.tMax - estado.tMin) / 40;          // la misión entera en ~40 s
  const v = VELOCIDADES.reduce((a, b) => (Math.abs(Math.log(b / objetivo)) < Math.abs(Math.log(a / objetivo)) ? b : a));
  estado.velocidad = v;
  $('velocidad').value = v;
}

function irA(t) {
  estado.t = Math.min(estado.tMax, Math.max(estado.tMin, t));
  pintarTiempo(true);
}

let ultimoLento = 0;
function pintarTiempo(forzar = false) {
  if (!estado.naves.length) return;
  const t = estado.t;
  const posiciones = new Map();
  for (const nv of estado.naves) {
    posiciones.set(nv.nombre, {
      pos: posicionEn(nv, t), indice: buscar(nv.T, t),
      activa: t >= nv.ts[0] - 1e-6 && t <= nv.ts[nv.n - 1] + 1e-6,
    });
  }
  vista.setTiempo(t, posiciones);
  const span = estado.tMax - estado.tMin || 1;
  if (document.activeElement !== $('deslizador')) $('deslizador').value = Math.round((t - estado.tMin) / span * 10000);
  const ahora = performance.now();
  if (forzar || ahora - ultimoLento > 60) {             // lo que cuesta más, a ~15 Hz
    ultimoLento = ahora;
    traza.dibujar(t);
    grafica.setTiempo(t);
    actualizarLeyenda(t);
    const fecha = new Date(mjdAUnix(estado.mjd0) + t * 1000).toISOString().replace('T', ' ').slice(0, 19);
    const ep = $('epoca');
    ep.replaceChildren(document.createTextNode(`${fecha} UTC `), el('small', null, `T+${formatear(t / 3600, 0.01)} h`));
  }
}

$('deslizador').addEventListener('input', () => {
  irA(estado.tMin + (+$('deslizador').value / 10000) * (estado.tMax - estado.tMin));
});
function alternarPlay() {
  if (!estado.naves.length) return;
  if (!estado.jugando && estado.t >= estado.tMax) estado.t = estado.tMin;
  estado.jugando = !estado.jugando;
  $('btn-play').textContent = estado.jugando ? '❚❚' : '▶';
}
$('btn-play').addEventListener('click', alternarPlay);
document.addEventListener('keydown', (e) => {
  if (e.code === 'Space' && !['TEXTAREA', 'INPUT', 'SELECT'].includes(document.activeElement.tagName)) { e.preventDefault(); alternarPlay(); }
});

let antes = performance.now();
function bucle(ahora) {
  const dt = Math.min(0.1, (ahora - antes) / 1000);
  antes = ahora;
  if (estado.jugando && estado.naves.length) {
    estado.t += dt * estado.velocidad;
    if (estado.t >= estado.tMax) { estado.t = estado.tMax; estado.jugando = false; $('btn-play').textContent = '▶'; }
    pintarTiempo();
  }
  requestAnimationFrame(bucle);
}
requestAnimationFrame(bucle);

// ------------------------------------------------------------------ controles 3D
$('ver-ejes').addEventListener('change', (e) => vista.ejesVisibles(e.target.checked));
$('ver-plano').addEventListener('change', (e) => vista.planoVisible(e.target.checked));
$('ver-puntos').addEventListener('change', (e) => vista.puntosVisibles(e.target.checked));
$('ver-luna').addEventListener('change', (e) => { vista.lunaVisible(e.target.checked); pintarTiempo(true); });
$('seguir').addEventListener('change', (e) => { pintarTiempo(true); vista.seguirNave(e.target.value); });
$('btn-encuadrar').addEventListener('click', () => vista.encuadrar());

// ------------------------------------------------------------------ formulario
const PRESETS = {
  leo: { sma: 6778, ecc: 0.0005, inc: 51.6, raan: 0, aop: 0, ta: 0, dur: 1, unidad: 'dias' },
  sso: { sma: 7078.14, ecc: 0.001, inc: 98.19, raan: 0, aop: 0, ta: 0, dur: 1, unidad: 'dias' },
  molniya: { sma: 26600, ecc: 0.74, inc: 63.4, raan: 0, aop: 270, ta: 0, dur: 2, unidad: 'dias' },
  gto: { sma: 24396, ecc: 0.7306, inc: 28.5, raan: 0, aop: 180, ta: 0, dur: 2, unidad: 'orbitas' },
  geo: { sma: 42164.17, ecc: 0.0001, inc: 0.05, raan: 0, aop: 0, ta: 0, dur: 2, unidad: 'dias' },
};
$('f-preset').addEventListener('change', (e) => {
  const p = PRESETS[e.target.value];
  if (!p) return;
  $('f-estado').value = 'kepler'; $('f-estado').dispatchEvent(new Event('change'));
  for (const k of ['sma', 'ecc', 'inc', 'raan', 'aop', 'ta']) $(`f-${k}`).value = p[k];
  $('f-dur').value = p.dur; $('f-unidad').value = p.unidad;
});
$('f-estado').addEventListener('change', (e) => {
  $('f-kepler').classList.toggle('oculto', e.target.value !== 'kepler');
  $('f-cart').classList.toggle('oculto', e.target.value === 'kepler');
});
const verMasa = () => $('f-masa').classList.toggle('oculto', $('f-drag').value === 'None' && !$('f-srp').checked);
$('f-drag').addEventListener('change', verMasa);
$('f-srp').addEventListener('change', verMasa);

function datosFormulario() {
  const n = (id) => parseFloat($(id).value);
  return {
    nombre: $('f-nombre').value, epoca: $('f-epoca').value, estado: $('f-estado').value,
    sma: n('f-sma'), ecc: n('f-ecc'), inc: n('f-inc'), raan: n('f-raan'), aop: n('f-aop'), ta: n('f-ta'),
    x: n('f-x'), y: n('f-y'), z: n('f-z'), vx: n('f-vx'), vy: n('f-vy'), vz: n('f-vz'),
    grav: +$('f-grav').value, drag: $('f-drag').value, sol: $('f-sol').checked, luna: $('f-luna').checked, srp: $('f-srp').checked,
    masa: n('f-m'), cd: n('f-cd'), area: n('f-area'),
    integrador: $('f-integ').value, comparar: $('f-comp').value,
    paralelo: $('f-paralelo').checked, precision: parseFloat($('f-acc').value),
    paso_max: n('f-hmax'), duracion: n('f-dur'), unidad: $('f-unidad').value,
  };
}
$('f-integ').addEventListener('change', () => {
  const todos = $('f-integ').value === 'todos';
  $('f-comp').disabled = todos;
  $('f-paralelo-opcion').classList.toggle('oculto', !todos);
  $('btn-form').disabled = estado.ocupado || todos;
  $('btn-form-ejec').textContent = todos ? 'Ejecutar comparación ▶' : 'Crear y ejecutar ▶';
});

async function crearDesdeFormulario(yEjecutar) {
  if (estado.ocupado) return;
  const parametros = datosFormulario();
  if (parametros.integrador === 'todos') {
    if (!yEjecutar) return;
    ocupado('Comparando integradores en secuencia…');
    try {
      mostrarComparacion(await api('/api/comparar', parametros));
    } catch (err) {
      notaChat(`Error al comparar: ${err.message}`, 'mal');
    } finally {
      ocupado(null);
    }
    return;
  }
  try {
    const r = await api('/api/plantilla', parametros);
    const preset = $('f-preset').value;
    ponerScript(r.script, `formulario_${preset || 'mision'}`);
    notaChat('Script creado con el formulario.', 'info');
    if (yEjecutar) await ejecutar();
  } catch (err) { notaChat(`Error en el formulario: ${err.message}`, 'mal'); }
}
$('btn-form').addEventListener('click', () => crearDesdeFormulario(false));
$('btn-form-ejec').addEventListener('click', () => crearDesdeFormulario(true));

// ------------------------------------------------------------------ abrir / guardar / GMAT
async function cargarLista() {
  const cont = $('lista-scripts');
  cont.replaceChildren(el('div', 'chat-vacio', 'Cargando…'));
  try {
    const lista = await api('/api/scripts');
    cont.replaceChildren();
    const grupos = {};
    for (const s of lista) (grupos[s.grupo] ||= []).push(s);
    for (const [g, items] of Object.entries(grupos)) {
      const sec = el('div', 'grupo-scripts');
      sec.append(el('h4', null, g));
      for (const s of items) {
        const b = el('button', 'item-script', s.nombre);
        b.append(el('small', null, s.ruta));
        b.addEventListener('click', async () => {
          const { texto } = await api(`/api/script?ruta=${encodeURIComponent(s.ruta)}`);
          ponerScript(texto, s.nombre);
          notaChat(`Abierto ${s.ruta}.`, 'info');
        });
        sec.append(b);
      }
      cont.append(sec);
    }
    if (!lista.length) cont.append(el('div', 'chat-vacio', 'No hay scripts.'));
  } catch (err) { cont.replaceChildren(el('div', 'chat-vacio', err.message)); }
}

$('btn-guardar').addEventListener('click', async () => {
  try {
    const r = await api('/api/guardar', { script: editor.value, nombre: $('nombre').value });
    notaChat(`Guardado en PEI_2/${r.ruta}.`, 'bien');
  } catch (err) { notaChat(`No se pudo guardar: ${err.message}`, 'mal'); }
});
$('btn-gmat').addEventListener('click', async () => {
  try {
    const r = await api('/api/abrir_gmat', { script: editor.value, nombre: $('nombre').value });
    notaChat(r.ok ? 'Abriendo GMAT con este script (ventana aparte).' : `No se pudo abrir GMAT: ${r.error}`, r.ok ? 'info' : 'mal');
  } catch (err) { notaChat(`No se pudo abrir GMAT: ${err.message}`, 'mal'); }
});

// ------------------------------------------------------------------ inicio
chatVacio();
grafica.cargar([], { vacio: 'Ejecuta un script para ver las gráficas' });
traza.dibujar(0);
const pedido = new URLSearchParams(location.search).get('script');   // interfaz_gmat.py <script>
const guardado = localStorage.getItem('pei2.script');
(async () => {
  await cargarEstado();
  if (pedido) {
    try {
      const { texto } = await api(`/api/script?ruta=${encodeURIComponent(pedido)}`);
      ponerScript(texto, pedido.split('/').pop().replace(/\.script$/, ''));
      notaChat(`Abierto ${pedido}.`, 'info');
      await ejecutar();
      return;
    } catch (err) { notaChat(`No se pudo abrir ${pedido}: ${err.message}`, 'mal'); }
  }
  if (guardado) ponerScript(guardado, localStorage.getItem('pei2.nombre') || 'mision');
  else api('/api/script?ruta=mision.script').then(({ texto }) => ponerScript(texto, 'mision')).catch(() => {});
})();
