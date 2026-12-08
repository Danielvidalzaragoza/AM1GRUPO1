# Interfaz gráfica: pedir una misión, ejecutarla en GMAT y verla

```
py interfaz_gmat.py
```
(desde la carpeta `PEI_2`). Se abre una ventana con tres partes:

- **Izquierda**: pides la misión y ves el script.
  - *Pedir a Claude*: la describes en español ("órbita heliosíncrona a 700 km con J2
    durante 2 días", "compara GBSPropio con PrinceDormand78 en una Molniya"...).
    Claude escribe el script de GMAT, la interfaz lo ejecuta y, si GMAT da errores,
    se los pasa a Claude para que lo corrija (hasta 2 veces). Con *Partir del script
    actual* Claude modifica lo que hay en el editor ("añade una maniobra a las 6 h").
    También puedes preguntarle por los resultados.
  - *Formulario*: órbita (tipos predefinidos o elementos a mano), fuerzas,
    integrador, precisión y duración, sin Claude. *Comparar con* añade una segunda
    nave idéntica con otro integrador, propagada en sincronía.
  - *Abrir script*: los `.script` de PEI_2 y los que guardes.
  - El editor se puede tocar a mano. *Ejecutar* (o Ctrl+Enter) lo lanza en GmatConsole,
    *Guardar* lo deja en `interfaz/scripts/` y *Abrir en GMAT* lo abre en la interfaz
    gráfica de GMAT.
- **Arriba a la derecha**: la órbita en 3D, en EarthMJ2000Eq, como el OrbitView de GMAT.
  La Tierra lleva la textura de GMAT, gira y tiene día y noche según el Sol que calcula
  GMAT, y la Luna se ve en su sitio. Los puntos son los pasos que ha dado el integrador.
  Se gira con el ratón y la rueda acerca o aleja.
- **Abajo**: la traza sobre el suelo (con la zona de noche) y una gráfica de lo que
  elijas: altitud, elementos orbitales, energía, el paso del integrador, la separación
  entre naves o las columnas de los ReportFile del script. Si pasas el ratón por la gráfica
  ves los valores, si haces clic la animación salta a ese instante, y *Tabla* muestra
  los números.

La barra del medio controla la animación: reproducir o pausar (también con la barra
espaciadora), la velocidad y el instante.

## De dónde salen los datos

Todo lo que se dibuja lo calcula GMAT. Antes de ejecutar, la interfaz añade al script
(en una copia, no en el tuyo) un `ReportFile` por nave con una fila por paso del
integrador. Cada fila lleva la posición y la velocidad, la latitud, la longitud, la
altitud, los elementos orbitales y la posición del Sol y de la Luna. Después lee esos
CSV. También lee los `ReportFile` que escriba el propio script.

- El GBS da pasos largos (unos 18 por órbita en LEO). Para que la curva 3D no salga
  poligonal, entre dos pasos se dibuja un arco kepleriano que pasa exactamente por los
  dos puntos de GMAT. Solo es para dibujar: los valores, las gráficas y la tabla son los
  pasos de GMAT tal cual.
- Si hay `Target` u `Optimize`, GMAT escribe también las iteraciones del solver; la
  interfaz se queda con la última pasada (la que converge) y avisa de cuántas filas ha
  descartado.
- En GmatConsole un `GroundTrackPlot` impide que se escriban los informes añadidos, así
  que en la copia que se ejecuta se comenta. La traza la dibuja la interfaz.

## Archivos

| Archivo | Qué es |
|---|---|
| `../interfaz_gmat.py` | Lanzador: arranca el servidor local y abre la ventana |
| `servidor.py` | Servidor HTTP local (solo `127.0.0.1`) con la API que usa la página |
| `motor.py` | Prepara el script, ejecuta GmatConsole con GBSPropio y lee los resultados |
| `claude_gmat.py` | Pide el script a Claude Code (`claude -p`, sin herramientas) |
| `plantilla.py` | Formulario → script |
| `web/` | La página: `app.js` (lógica), `vista3d.js` (Three.js), `traza.js`, `grafica.js`, `datos.js` (arcos keplerianos, magnitudes) |
| `web/vendor/` | Three.js r170 (MIT), para que funcione sin internet |
| `scripts/` | Scripts guardados desde la interfaz (hay un ejemplo de Hohmann a GEO escrito por Claude) |

## Requisitos

- Lo mismo que `lanzar_gmat.py`: GMAT con el plugin GBSPropio compilado, `GMAT_ROOT`
  definida y el Python contra el que se compiló el plugin
  (ver [../INSTALACION.md](../INSTALACION.md)). No hace falta instalar nada más: solo
  numpy, que ya usa el GBS.
- Para *Pedir a Claude*: Claude Code. Sirve el que trae la extensión de VS Code: la
  interfaz lo encuentra sola y usa tu sesión, sin clave de API. Si está en otro
  sitio, define `CLAUDE_CLI` con la ruta de `claude.exe`. Sin Claude Code funcionan
  el formulario y el editor.
- Los scripts que se ejecutan van a `GMAT_ROOT/interfaz_work/` (el original y la copia
  preparada `*__interfaz.script`, por si quieres ver qué se ha añadido).

Otras formas de arrancarla:

```
py interfaz_gmat.py mision.script    # abre ese script y lo ejecuta al empezar
py interfaz_gmat.py --no-abrir       # solo el servidor; abre la URL que imprime
```
