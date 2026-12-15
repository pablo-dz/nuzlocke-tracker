# Nuzlocke Tracker

Juega **Pokémon Emerald** en mGBA y deja que el tracker registre tu equipo, el PC, tus capturas y tus medallas. También guarda los traslados observados entre el equipo y el PC. Puedes cerrar el juego, volver más tarde y retomar el seguimiento de la misma partida.

**Disponible hoy**. Lanzador gráfico experimental, seguimiento local desde la terminal y una vista web para crear y consultar salas. Dos equipos en la misma red privada compartieron sus partidas por HTTPS y recuperaron eventos guardados durante un corte del servicio.

## Empieza a jugar

Necesitas Python 3.11 o superior, mGBA 0.10.5 y tu propia copia de **Pokémon Emerald en inglés, revisión 0**.

### Opción gráfica (experimental)

Descarga el código en una carpeta propia y descomprímelo si recibiste un ZIP. No necesitas Git para utilizarlo. Con Python 3.11 o superior y soporte Tcl/Tk ya instalados, abre:

- **macOS:** `Play.command` con doble clic en Finder. Si no tiene permiso de ejecución, desde la carpeta del proyecto ejecuta `chmod +x Play.command` una sola vez y vuelve a abrirlo.
- **Windows:** `Play.cmd` con doble clic en el Explorador de archivos.

El primer arranque prepara `.venv` dentro de la carpeta del proyecto; los siguientes reutilizan ese entorno. No instala paquetes globales. En Windows, si faltan `keyring` o `certifi`, el lanzador ofrece instalarlos en `.venv` con confirmación explícita; puedes omitirlos para jugar localmente. Si falta Tk, sigue las indicaciones de abajo. En Windows instala Python con Tcl/Tk y el lanzador `py` (o añade Python al PATH). En macOS, asegúrate de que `python3` apunta a tu instalación compatible. Si el entorno existente está dañado, renómbralo antes de reintentar; el asistente no lo borra ni lo reemplaza.

Para preparar o comprobar el entorno sin abrir la ventana, usa `python3 scripts/launch_tracker.py --check` en macOS o `py -3 scripts/launch_tracker.py --check` en Windows. Para habilitar el llavero opcional, añade `--install-keyring` al mismo comando; en Windows instala también `certifi` para HTTPS. Esta operación explícita requiere acceso al índice de paquetes. Si ya guardaste credenciales con el entorno existente, no necesitas reinstalar nada. Conserva la carpeta del proyecto y `.local/` para retomar tus partidas; el entorno virtual no se debe copiar entre equipos.

Los lanzadores son scripts de arranque desde el código fuente, no instaladores autónomos. Python, Tk, mGBA y la ROM compatible siguen siendo requisitos; el arranque en macOS con el entorno existente fue confirmado por el propietario. El propietario confirmó también el arranque de `Play.cmd` desde un clon en Windows con Python 3.13.

**Alternativa manual:**

Comprueba que el mismo Python con el que ejecutarás el tracker tiene soporte Tk:

```sh
python3 -m tkinter
```

Cierra la ventana de demostración y abre el lanzador desde la raíz del repositorio:

```sh
python3 -m apps.tracker.launcher
```

Si usas `.venv` para `keyring`, ejecuta ambos comandos con el Python de ese entorno (`.venv/bin/python` en macOS; `.\.venv\Scripts\python.exe` en Windows). Tkinter es parte de la biblioteca estándar, pero su soporte gráfico puede faltar en una distribución de Python. En Homebrew instala, si es necesario, la fórmula `python-tk` correspondiente a tu versión de Python (por ejemplo, `python-tk@3.14` para Python 3.14). En Windows usa una instalación de Python con Tcl/Tk incluido. No instales `tkinter` mediante pip.

En la ventana puedes crear una partida con `classic`, `hardcore` o `none`, o seleccionar una partida guardada y retomarla. Para multijugador, usa **Crear sala / invitar amigos** si eres el anfitrión o **Unirse con invitación** si eres invitado. La aplicación recuerda el acceso de cada partida en el llavero nativo; no necesitas conocer ni copiar tokens. Este flujo requiere `keyring` en macOS o Windows (instalación descrita arriba). El modo individual y la conexión avanzada anterior siguen disponibles sin esa dependencia. Para una sala HTTPS con CA privada, selecciona el PEM en la configuración avanzada antes de iniciar. El botón **Ver sala en navegador** abre el panel de la última partida multijugador mediante un acceso temporal de un solo uso.

El lanzador inicia y detiene un único tracker hijo. Cuando indique que espera a mGBA, abre tu ROM y carga manualmente `connect-mgba.lua` como en el paso 2; el botón Copiar ruta facilita localizarlo. Abre el save correspondiente a la partida seleccionada. Detén el tracker antes de cambiar de partida y comprueba que el estado indica que se detuvo. Los datos del juego siguen guardándose en mGBA según su flujo normal. Para probar el lanzador sin tocar tu base habitual, añade `--database .local/launcher-smoke.sqlite3`.

Esta primera ventana se validó en Linux con una conexión de emulador simulada. El propietario confirmó su funcionamiento en macOS con mGBA real, una sala local y el llavero nativo. El arranque en Windows y el acceso HTTPS al endpoint de salud están confirmados; falta validar el canje de invitaciones y la reconexión con el cliente corregido. No incluye instalador autónomo ni alojamiento en la nube. Para crear salas e invitar amigos, utiliza el flujo gráfico descrito abajo. Si prefieres no usar la interfaz, sigue el flujo por terminal de abajo.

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

Para jugar en local, los tres pasos anteriores son suficientes. El lanzador puede iniciar el servicio de salas del anfitrión. Si usas la CLI, también puedes iniciarlo manualmente en otra terminal.

```sh
python3 -m apps.rooms.server serve
```

### Crear una sala e invitar amigos

Los jugadores abren el lanzador normal. Al pulsar **Crear sala / invitar amigos**, se inicia automáticamente el servidor local del anfitrión si no está activo. Para retomar una sala que alojaste anteriormente, pulsa **Iniciar servidor de anfitrión** antes de retomar tu partida. Detener el tracker no detiene el servidor; mantén abierta la ventana del anfitrión mientras los demás jueguen. Cerrar la ventana pide confirmación y detiene solo el servicio que inició ese lanzador. Si el puerto ya está ocupado, no se reutiliza ni se detiene el proceso existente. La conexión gráfica simplificada requiere el llavero nativo con `keyring` en cada equipo. Para una prueba local no cambies la configuración del servidor: el origen predeterminado es `http://127.0.0.1:8770` y la base del servidor es `.local/rooms.sqlite3`.

**Anfitrión:**

1. Pulsa **Crear sala / invitar amigos**, escribe el nombre de la sala y tu nombre, y pulsa **Crear sala**. Tu acceso queda preparado automáticamente, sin elegir un participante ni copiar secretos.
2. Escribe el nombre de un amigo y pulsa **Crear invitación**, luego **Copiar invitación privada**. Envíale la invitación por privado. Repite para cada amigo; cada invitación identifica una sola persona, dura 24 horas y solo se puede aceptar una vez. No la pegues en un navegador ni la publiques.
3. Pulsa **Volver al juego**, crea tu partida o retoma una guardada. El lanzador guarda tu conexión en el llavero y conecta el tracker.

**Invitado:** pulsa **Unirse con invitación**, pega la invitación completa y acepta. En el siguiente diálogo elige una partida nueva (nombre y reglas) o una guardada y pulsa **Unirse e iniciar**. Cancelar no consume la invitación. El servidor confirma tu identidad y la aplicación guarda automáticamente la conexión. En las próximas sesiones basta con seleccionar tu partida y pulsar **Retomar**. Si quieres jugar localmente, usa **Jugar sin sala**; no borra el acceso guardado.

Para recuperar el acceso perdido, el anfitrión puede seleccionar a un invitado existente y pulsar **Renovar invitación**. Se reemplaza su invitación pendiente, no su identidad ni partida; al aceptar la nueva se invalida su credencial anterior. El anfitrión dispone de **Recuperar acceso del anfitrión**, con confirmación. Si una petición quedó sin confirmar o el guardado no pudo completarse, conserva la aplicación abierta y vuelve a intentar; si la invitación se consumió sin que puedas recuperar el acceso, solicita otra para el mismo participante.

**Ver la sala:** una vez iniciada la partida multijugador, pulsa **Ver sala en navegador**. La aplicación solicita un permiso de apertura de un solo uso que caduca en 60 segundos; no tienes que introducir el token. Si caduca o cierras/recargas la página, vuelve a pulsar el botón desde el lanzador. La autenticación manual antigua permanece como opción avanzada.

Si iniciaste el servicio por separado o usas otra base u origen, abre **Configuración avanzada → Administración manual** en el lanzador y selecciona esos parámetros en la administración. La base debe corresponder al servidor de confianza, y nunca se comparte con otros jugadores. Las conexiones remotas requieren HTTPS y una dirección alcanzable; loopback no permite invitar a otro computador. Los clientes y el navegador deben confiar en el certificado del servidor. En Windows, el tracker usa las raíces públicas de `certifi` si está instalado; una CA privada explícita tiene prioridad. Si falta `certifi`, se conserva la validación estándar de Python. Nunca se omite la verificación TLS ni del nombre del servidor. El arranque gráfico escucha únicamente en loopback y fue validado en macOS. Para jugar desde distintas redes, configura un proxy HTTPS privado de confianza (por ejemplo, Tailscale Serve hacia `http://127.0.0.1:8770`) y comprueba que su ruta `/health` responde correctamente. En **Crear sala / invitar amigos → Configurar acceso remoto**, introduce solo su dirección HTTPS, sin ruta. Se guarda localmente junto a la base de salas y se utiliza para las nuevas invitaciones y renovaciones; tu propio acceso sigue siendo local. Los invitados necesitan acceso a esa red privada. Si dejas la dirección vacía, las nuevas invitaciones vuelven a ser locales. Las invitaciones anteriores y conexiones guardadas no se reescriben. No expongas el servidor experimental públicamente. La respuesta HTTPS desde otro equipo Windows está confirmada; quedan pendientes el flujo completo del invitado corregido y la prueba real entre redes independientes (si no se confirma que se usaron redes distintas). El flujo de invitaciones, reconexión y panel web fue validado por el propietario en macOS. El último ajuste de interfaz se probó en Linux con llavero simulado y su funcionamiento fue confirmado en macOS por el propietario; queda pendiente el flujo nativo en Windows.

### Panel web

Abre el panel desde **Ver sala en navegador** en el lanzador. La [entrada manual](http://127.0.0.1:8770/dashboard) sigue disponible para la CLI y las pruebas avanzadas. Dentro de la sala, elige a un jugador para ver su equipo, PC, medallas y decisiones recientes. [Cómo emitir un token y probar una sala](docs/PROJECT_CONTEXT.md#abrir-una-sala-de-prueba)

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
