# Nuzlocke Tracker

Juega **Pokémon Emerald** en mGBA y deja que el tracker registre tu equipo, el PC, tus capturas y tus medallas. También guarda los traslados observados entre el equipo y el PC. Puedes cerrar el juego, volver más tarde y retomar el seguimiento de la misma partida.

**Disponible hoy**. Seguimiento local desde la terminal y una vista web para crear y consultar salas. Dos equipos en la misma red privada compartieron sus partidas por HTTPS y recuperaron eventos guardados durante un corte del servicio.

## Empieza a jugar

Necesitas Python 3.11 o superior, mGBA 0.10.5 y tu propia copia de **Pokémon Emerald en inglés, revisión 0**.

### 1. Inicia el tracker

Abre una terminal en la carpeta del repositorio y ejecuta:

```sh
python3 apps/tracker/main.py --start mi-partida
```

Esto crea la partida y prepara automáticamente el script `.local/connect-mgba.lua`. Deja la terminal abierta hasta que indique que está esperando a mGBA.

### 2. Conecta mGBA

Abre Pokémon Emerald en mGBA. Ve a **Tools → Scripting** y carga `.local/connect-mgba.lua` (la terminal muestra su ruta completa). La conexión se anunciará cuando el script empiece a enviar datos. Si usas `--database`, el script se crea junto a esa base.

Si `.local` está oculta en el selector de archivos de macOS, pulsa `⌘ + ⇧ + .` para verla. No necesitas crear ni editar el script generado. Si ya tienes un script personalizado, puedes seguir usándolo.

### 3. Mira lo que registró

Desde otra terminal en la carpeta del repositorio, consulta el último equipo, PC y progreso guardados. Para cada Pokémon del PC verás su caja, su ranura y su nivel cuando se pueda calcular. Si lo mueves a otra caja, el inventario muestra la nueva ubicación cuando lo colocas.

Si un Pokémon deja de aparecer en el equipo o el PC, el tracker conserva su última ubicación conocida. Si activas las liberaciones experimentales, las que confirme Emerald se guardan y puedes consultarlas con `--inspect` o en la pestaña **Liberaciones** de tu sala. [Cómo activar las liberaciones](docs/PROJECT_CONTEXT.md#lectura-de-memoria-y-semántica)

```sh
python3 apps/tracker/main.py --inspect mi-partida
```

![Salida de ejemplo del tracker con Torchic y Poochyena en el equipo, dos Pokémon en el PC y una medalla registrada.](docs/images/tracker-inventario.png)

| Si quieres… | Ejecuta |
| --- | --- |
| Ver tus partidas | `python3 apps/tracker/main.py --list-runs` |
| Seguir jugando otro día | `python3 apps/tracker/main.py --resume mi-partida` y vuelve a cargar el script en mGBA |
| Revisar decisiones de reglas | `python3 apps/tracker/main.py --review mi-partida` |

**Reglas opcionales.** Para empezar con reglas Nuzlocke sin preparar archivos JSON:

```sh
python3 apps/tracker/main.py --start mi-nuzlocke --rules classic
```

`classic` activa muerte permanente, primera oportunidad por zona, excepción shiny y duplicados por familia. `hardcore` añade límites de nivel para el orden habitual de medallas (58 para la Liga). Solo se evalúan los hechos que observa el tracker: no se controlan objetos en combate, modo Set, regalos ni formatos especiales. Las zonas predefinidas incluyen las rutas, ciudades y varias cuevas; no cubren todos los mapas. Sin `--rules` ni opciones individuales, las reglas siguen desactivadas. Al reanudar no repitas el perfil: la configuración queda guardada en la partida. Las opciones individuales siguen disponibles para personalizar una partida. [Detalles y alcance de las reglas](docs/PROJECT_CONTEXT.md#reglas-nuzlocke)

## Ver una sala en el navegador

Para jugar en local, los tres pasos anteriores son suficientes. Para ver una sala compartida, inicia el servicio en otra terminal.

```sh
python3 -m apps.rooms.server serve
```

Abre [el panel de salas](http://127.0.0.1:8770/dashboard). Con tu token puedes crear una sala o entrar a una que te compartieron. Si la creaste, puedes agregar jugadores y copiar el enlace. Dentro de la sala, elige a un jugador para ver su equipo, PC, medallas y decisiones recientes. [Cómo emitir un token y probar una sala](docs/PROJECT_CONTEXT.md#abrir-una-sala-de-prueba)

![Panel de la sala Ruta 101 con dos jugadores, tres medallas y el equipo de May en una partida de ejemplo.](docs/images/sala-dashboard.png)

### Conecta tu partida a la sala

Dentro de una sala de confianza, copia el enlace de **Compartir sala**. Inicia una partida con ese enlace completo entre comillas:

```sh
python3 apps/tracker/main.py --start mi-partida --room-link 'PEGA_AQUI_EL_ENLACE'
```

El tracker pedirá tu token de jugador en la terminal sin mostrarlo al escribir. No hace falta separar el UUID de la sala ni preparar una variable de entorno. Carga el script de mGBA como antes. Si la partida ya existe, usa `--resume mi-partida` en lugar de `--start mi-partida`. Para HTTPS con una CA privada, conserva `--room-ca RUTA_AL_CERTIFICADO`. Los tokens y el alta de participantes siguen bajo el control del operador de la sala.

### Recordar el token (opcional)

En macOS y Windows puedes guardar el token en el almacén seguro del sistema. Si quieres habilitar esta opción, instala la dependencia opcional en el mismo Python que ejecuta el tracker:

En macOS, desde la raíz del repositorio:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install keyring
```

El almacén nativo de este tracker solo se admite en macOS y Windows. En Windows (PowerShell), puedes preparar el entorno sin activar scripts:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install keyring
```

Usa el Python de ese entorno para ejecutar el tracker (en macOS, `python` tras activarlo o `.venv/bin/python`; en Windows, `.\.venv\Scripts\python.exe`). No instales paquetes globalmente ni fuerces la instalación de Homebrew con `--break-system-packages`. El entorno `.venv` está excluido de Git.

Añade `--remember-token` a tu comando `--start` o `--resume` con `--room-link`. Introduce el token cuando se solicite. En las siguientes conexiones interactivas a la misma sala y partida, omite `--remember-token` para reutilizarlo. Si la credencial se reemplazó, vuelve a usar `--remember-token`. Si habías definido `NUZLOCKE_ROOM_TOKEN`, elimínala antes de reutilizar la credencial guardada; esa variable tiene prioridad salvo al guardar o reemplazar explícitamente.

El token no se guarda en la base de datos ni en archivos del repositorio. Puedes eliminarlo desde el gestor de credenciales del sistema (entradas con prefijo `Nuzlocke Tracker:`). El navegador sigue solicitando su propio token; utiliza la misma credencial vigente. Sin la dependencia opcional, el flujo anterior funciona igual.

Si el panel no carga, comprueba [el estado de la API](http://127.0.0.1:8770/health). El servicio activo responde con `"status":"ok"`.

**Validado hasta ahora.** Dos equipos compartieron capturas y recuperaron los eventos guardados durante un corte de red. En una partida real, la primera medalla apareció en la sala y el tracker la volvió a leer al reabrir el juego. Queda validar más etapas y reglas durante una partida compartida. [Avance del proyecto](docs/ROADMAP.md)

El lector actualizado registró menos avisos de inventario interrumpido por combate en una prueba jugada en dos equipos. El tracker sigue avisando cuando pierde el seguimiento del inventario. [Resultados de las pruebas](docs/ROADMAP.md#comparación-del-lector-en-dos-equipos)

Una prueba automática jugó desde Oldale hasta conseguir la Medalla Piedra y reabrió esa partida. En la sala de prueba se conservaron el equipo, la captura de Ruta 102, la excepción por duplicados y la infracción de nivel original. La nueva sesión volvió a mostrar la medalla. [Resultados de la reanudación](docs/ROADMAP.md#reanudación-después-de-la-medalla-piedra)

El tracker ahora reutiliza la lectura del PC cuando su contenido sigue idéntico. En una prueba con las 420 ranuras ocupadas, eso redujo el tiempo de CPU de mGBA alrededor de un 57 % mientras el inventario estaba quieto. [Mediciones de rendimiento](docs/ROADMAP.md#reutilización-del-pc-validado)
