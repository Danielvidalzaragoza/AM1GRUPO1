// vista3d.js - vista de la órbita en 3D (como el OrbitView de GMAT), con Three.js.
// Marco EarthMJ2000Eq, Z hacia el norte. 1 unidad de la escena = 1000 km.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';
import { RT } from './datos.js';

const E = 1 / 1000;                    // km -> unidades de escena
const R = RT * E;
const RLUNA = 1737.4 * E;

function etiqueta(texto, color = '#efefef', tam = 30) {
  const c = document.createElement('canvas');
  const ctx = c.getContext('2d');
  ctx.font = `600 ${tam}px Segoe UI, sans-serif`;
  const w = Math.ceil(ctx.measureText(texto).width) + 16;
  c.width = w; c.height = tam + 14;
  ctx.font = `600 ${tam}px Segoe UI, sans-serif`;
  ctx.fillStyle = 'rgba(0,0,0,0.55)';
  ctx.fillText(texto, 9, tam + 1);
  ctx.fillStyle = color;
  ctx.fillText(texto, 8, tam);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true, sizeAttenuation: false }));
  s.scale.set(0.045 * w / c.height * 0.55, 0.045 * 0.55, 1);
  s.center.set(-0.32, 0.5);
  s.renderOrder = 10;
  return s;
}

export class Vista3D {
  constructor(contenedor) {
    this.cont = contenedor;
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    contenedor.prepend(this.renderer.domElement);

    this.escena = new THREE.Scene();
    this.camara = new THREE.PerspectiveCamera(40, 1, 0.01, 50000);
    this.camara.up.set(0, 0, 1);
    this.camara.position.set(30, 22, 16);
    this.controles = new OrbitControls(this.camara, this.renderer.domElement);
    this.controles.enableDamping = true;
    this.controles.dampingFactor = 0.08;
    this.controles.minDistance = R * 1.05;
    this.controles.maxDistance = 20000;

    this.escena.add(new THREE.AmbientLight(0xffffff, 0.25));
    this.luzSol = new THREE.DirectionalLight(0xffffff, 2.2);
    this.escena.add(this.luzSol, this.luzSol.target);

    this._estrellas();
    this._tierra();
    this._ejes(R * 2.4);
    this._luna();

    this.plano = new THREE.Group();
    this.plano.visible = false;
    this.escena.add(this.plano);

    this.objNaves = [];
    this.seguir = null;
    this._ultimoObjetivo = new THREE.Vector3();

    new ResizeObserver(() => this._redimensionar()).observe(contenedor);
    this._redimensionar();
    this.renderer.setAnimationLoop(() => this._pintar());
  }

  // ---------------------------------------------------------------- fondo
  _estrellas() {
    const n = 4000, p = new Float32Array(n * 3), c = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      const u = Math.random() * 2 - 1, f = Math.random() * Math.PI * 2, s = Math.sqrt(1 - u * u);
      p.set([s * Math.cos(f) * 30000, s * Math.sin(f) * 30000, u * 30000], i * 3);
      const b = 0.35 + Math.random() * 0.65;
      c.set([b, b, b * (0.9 + Math.random() * 0.2)], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(p, 3));
    g.setAttribute('color', new THREE.BufferAttribute(c, 3));
    this.escena.add(new THREE.Points(g, new THREE.PointsMaterial({ size: 1.4, sizeAttenuation: false, vertexColors: true })));
  }

  _tierra() {
    const carga = new THREE.TextureLoader();
    const dia = carga.load('/textura/ModifiedBlueMarble.jpg');
    const noche = carga.load('/textura/ModifiedBlueMarble_night.jpg');
    for (const t of [dia, noche]) t.anisotropy = 8;
    this.uniformes = { dia: { value: dia }, noche: { value: noche }, solDir: { value: new THREE.Vector3(1, 0, 0) } };
    const mat = new THREE.ShaderMaterial({
      uniforms: this.uniformes,
      vertexShader: `
        varying vec2 vUv; varying vec3 vN;
        void main() {
          vUv = uv;
          vN = normalize(mat3(modelMatrix) * normal);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }`,
      fragmentShader: `
        uniform sampler2D dia; uniform sampler2D noche; uniform vec3 solDir;
        varying vec2 vUv; varying vec3 vN;
        void main() {
          float c = dot(normalize(vN), normalize(solDir));
          float m = smoothstep(-0.10, 0.12, c);
          vec3 d = texture2D(dia, vUv).rgb;
          vec3 luzDia = d * (0.30 + 0.85 * max(c, 0.0));
          vec3 luzNoche = texture2D(noche, vUv).rgb * 0.9 + d * 0.07;
          gl_FragColor = vec4(mix(luzNoche, luzDia, m), 1.0);
        }`,
    });
    // La esfera de Three.js tiene el polo en +Y y la longitud 0 en +X: se gira para
    // que el polo quede en +Z. El grupo gira alrededor de Z con el ángulo de la Tierra.
    const malla = new THREE.Mesh(new THREE.SphereGeometry(R, 128, 64), mat);
    malla.rotation.x = Math.PI / 2;
    this.giroTierra = new THREE.Group();
    this.giroTierra.add(malla);
    this.escena.add(this.giroTierra);

    // halo de atmósfera
    const halo = new THREE.Mesh(new THREE.SphereGeometry(R * 1.035, 64, 32), new THREE.ShaderMaterial({
      vertexShader: `varying vec3 vN; varying vec3 vV;
        void main(){ vec4 mv = modelViewMatrix * vec4(position,1.0); vN = normalize(normalMatrix*normal); vV = normalize(-mv.xyz); gl_Position = projectionMatrix*mv; }`,
      fragmentShader: `varying vec3 vN; varying vec3 vV;
        void main(){ float f = pow(1.0 - abs(dot(vN, vV)), 3.0); gl_FragColor = vec4(0.35, 0.62, 1.0, 1.0) * f * 0.9; }`,
      blending: THREE.AdditiveBlending, side: THREE.BackSide, transparent: true, depthWrite: false,
    }));
    this.escena.add(halo);
  }

  _ejes(L) {
    this.ejes = new THREE.Group();
    const defs = [['X', [1, 0, 0], '#e05a5a'], ['Y', [0, 1, 0], '#4fbf5f'], ['Z', [0, 0, 1], '#5a8ee0']];
    for (const [nombre, dir, color] of defs) {
      const g = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(...dir).multiplyScalar(L)]);
      this.ejes.add(new THREE.Line(g, new THREE.LineBasicMaterial({ color })));
      const e = etiqueta(nombre, color, 28);
      e.position.set(...dir.map((v) => v * L * 1.04));
      this.ejes.add(e);
    }
    this.escena.add(this.ejes);
  }

  _luna() {
    const tex = new THREE.TextureLoader().load('/textura/Moon_HermesCelestiaMotherlode.jpg');
    tex.colorSpace = THREE.SRGBColorSpace;
    const m = new THREE.Mesh(new THREE.SphereGeometry(RLUNA, 64, 32), new THREE.MeshLambertMaterial({ map: tex }));
    m.rotation.x = Math.PI / 2;
    this.luna = new THREE.Group();
    this.luna.add(m);
    const e = etiqueta('Luna', '#bdbdbd', 26);
    e.position.set(RLUNA * 1.3, 0, 0);
    this.luna.add(e);
    this.luna.visible = false;
    this.escena.add(this.luna);
    this.verLuna = true;
  }

  _planoEcuatorial(radio) {
    this.plano.clear();
    const r = Math.max(radio, R * 2);
    const anillos = new THREE.PolarGridHelper(r, 12, 8, 96, 0x2c3e55, 0x2c3e55);
    anillos.rotation.x = Math.PI / 2;
    anillos.material.transparent = true;
    anillos.material.opacity = 0.55;
    this.plano.add(anillos);
  }

  // ---------------------------------------------------------------- datos
  /** naves: salida de datos.prepararNave; cuerpos: {sol(t), luna(t), theta(t)} */
  cargar(naves, cuerpos) {
    for (const o of this.objNaves) { this.escena.remove(o.grupo); o.grupo.traverse((x) => x.geometry?.dispose?.()); }
    this.objNaves = [];
    this.cuerpos = cuerpos;
    let rmax = 0;
    for (const nv of naves) {
      const grupo = new THREE.Group();
      const pos = new Float32Array(nv.P.length);
      for (let k = 0; k < nv.P.length; k++) pos[k] = nv.P[k] * E;
      for (let k = 0; k < nv.P.length; k += 3) rmax = Math.max(rmax, Math.hypot(pos[k], pos[k + 1], pos[k + 2]));
      const attr = new THREE.BufferAttribute(pos, 3);
      const gTodo = new THREE.BufferGeometry(); gTodo.setAttribute('position', attr);
      const gHecho = new THREE.BufferGeometry(); gHecho.setAttribute('position', attr);
      const color = new THREE.Color(nv.color);
      const todo = new THREE.Line(gTodo, new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.28 }));
      const hecho = new THREE.Line(gHecho, new THREE.LineBasicMaterial({ color }));
      // pasos reales del integrador
      const pp = new Float32Array(nv.n * 3);
      for (let i = 0; i < nv.n; i++) pp.set([nv.d.x[i] * E, nv.d.y[i] * E, nv.d.z[i] * E], i * 3);
      const gp = new THREE.BufferGeometry(); gp.setAttribute('position', new THREE.BufferAttribute(pp, 3));
      const puntos = new THREE.Points(gp, new THREE.PointsMaterial({ color: color.clone().lerp(new THREE.Color('#ffffff'), 0.35), size: nv.n > 800 ? 2 : 3, sizeAttenuation: false, transparent: true, opacity: nv.n > 800 ? 0.6 : 0.85 }));
      // la nave
      const nave = new THREE.Mesh(new THREE.SphereGeometry(1, 16, 12), new THREE.MeshBasicMaterial({ color }));
      const anillo = new THREE.Mesh(new THREE.RingGeometry(1.6, 2.1, 32), new THREE.MeshBasicMaterial({ color: '#ffffff', transparent: true, opacity: 0.85, side: THREE.DoubleSide, depthTest: false }));
      anillo.renderOrder = 9;
      const rotulo = etiqueta(nv.nombre, '#efefef', 28);
      rotulo.center.y = 0.5 + 1.15 * this.objNaves.length;   // si coinciden, uno debajo de otro
      grupo.add(todo, hecho, puntos, nave, anillo, rotulo);
      this.escena.add(grupo);
      this.objNaves.push({ nv, grupo, hecho, puntos, nave, anillo, rotulo });
    }
    this.rmax = Math.max(rmax, R * 1.5);
    this._planoEcuatorial(this.rmax * 1.1);
    this.puntosVisibles(this._verPuntos ?? true);
    this.encuadrar();
  }

  encuadrar() {
    const d = Math.max(this.rmax || R * 3, R * 1.6) * 2.9;
    const dir = new THREE.Vector3(1, 0.75, 0.55).normalize();
    const obj = this.seguir ? this._ultimoObjetivo.clone() : new THREE.Vector3();
    this.controles.target.copy(obj);
    this.camara.position.copy(obj).addScaledVector(dir, this.seguir ? R * 3 : d);
    this.controles.update();
  }

  ejesVisibles(v) { this.ejes.visible = v; }
  planoVisible(v) { this.plano.visible = v; }
  lunaVisible(v) { this.verLuna = v; }
  puntosVisibles(v) { this._verPuntos = v; for (const o of this.objNaves) o.puntos.visible = v; }
  seguirNave(nombre) {
    this.seguir = this.objNaves.find((o) => o.nv.nombre === nombre) || null;
    if (this.seguir) this._ultimoObjetivo.copy(this.seguir.nave.position);
    this.encuadrar();
  }

  /** Coloca todo en el instante t (segundos desde el inicio). */
  setTiempo(t, posiciones) {
    if (!this.cuerpos) return;
    const th = this.cuerpos.theta(t);
    this.giroTierra.rotation.z = th;
    const sol = this.cuerpos.sol(t);
    if (sol) {
      const s = new THREE.Vector3(...sol).normalize();
      this.uniformes.solDir.value.copy(s);
      this.luzSol.position.copy(s).multiplyScalar(100);
    }
    const luna = this.cuerpos.luna(t);
    this.luna.visible = !!luna && this.verLuna;
    if (luna) {
      this.luna.position.set(luna[0] * E, luna[1] * E, luna[2] * E);
      this.luna.rotation.z = Math.atan2(luna[1], luna[0]) + Math.PI;   // cara visible hacia la Tierra
    }
    for (const o of this.objNaves) {
      const p = posiciones.get(o.nv.nombre);
      if (!p) continue;
      o.nave.position.set(p.pos[0] * E, p.pos[1] * E, p.pos[2] * E);
      o.anillo.position.copy(o.nave.position);
      o.rotulo.position.copy(o.nave.position);
      o.hecho.geometry.setDrawRange(0, p.indice + 1);
      const activa = p.activa;
      o.nave.visible = o.anillo.visible = o.rotulo.visible = activa;
    }
  }

  // ---------------------------------------------------------------- bucle
  _redimensionar() {
    const w = this.cont.clientWidth, h = this.cont.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.camara.aspect = w / h;
    this.camara.updateProjectionMatrix();
  }

  _pintar() {
    if (this.seguir) {                  // la cámara acompaña a la nave
      const p = this.seguir.nave.position;
      const delta = p.clone().sub(this._ultimoObjetivo);
      this.camara.position.add(delta);
      this.controles.target.add(delta);
      this._ultimoObjetivo.copy(p);
    }
    this.controles.update();
    // tamaño constante en pantalla para la nave y su anillo
    for (const o of this.objNaves) {
      const d = this.camara.position.distanceTo(o.nave.position);
      const s = d * 0.0042;
      o.nave.scale.setScalar(s);
      o.anillo.scale.setScalar(s);
      o.anillo.quaternion.copy(this.camara.quaternion);
    }
    this.renderer.render(this.escena, this.camara);
  }
}
