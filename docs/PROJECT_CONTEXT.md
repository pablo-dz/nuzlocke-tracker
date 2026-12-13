# Nuzlocke Tracker — contexto técnico y visión

Traspaso del chat de desarrollo a Codex/VS Code, 9 de diciembre de 2026. Es una referencia de intención y decisiones, no una auditoría del checkout actual.

## Objetivo

Completar un tracker automático que permita jugar Nuzlockes con amigos (inicialmente el propietario, su hermano y su primo), compartir progreso en salas en tiempo real y revisar posibles infracciones a reglas configurables. El tracker observa la partida original y conserva la evidencia. El motor de reglas interpreta esa evidencia y distingue los casos indeterminados, incluidos los cortes de observación.

Emerald es la primera implementación de referencia. Pokémon X se evaluará después de completar el producto de Emerald. El control automatizado del juego es únicamente una ayuda de pruebas, no una funcionalidad ni una prioridad de portabilidad.

El PvP se evaluará después de validar el tracker completo. La intención futura es restringir Pokémon Showdown a los Pokémon autorizados por el tracker. Para mantener esa posibilidad, el modelo conserva identidades, procedencia del inventario y decisiones de reglas con sus referencias de evidencia. La autorización de los combates, los datos adicionales y sus formatos se definirán cuando se retome el PvP. El stack web, el backend definitivo y el proveedor de hosting siguen abiertos.

## Arquitectura

```mermaid
flowchart TD
    A[ROM oficial en mGBA] --> B[Lectores Lua por juego]
    B --> C[Bridge TCP local]
    C --> D[Tracker Python: validación y eventos]
    D --> E[(SQLite: estado y hechos selectivos)]
    D --> F[Motor de reglas Nuzlocke]
    F --> G[Backend de salas futuro]
    G --> H[Frontend futuro]
    G -.-> I[Extensión de PvP tras completar el tracker]
    J[Catálogos estáticos] --> D
    J --> F
```

El lector específico del juego, el transporte, la validación, la persistencia, el motor de reglas y la interfaz tienen responsabilidades separadas. El tracker es la fuente de verdad del inventario y de los hechos observados. La sincronización multijugador y las extensiones futuras consumen esos datos mediante contratos explícitos.

### Lanzador de escritorio experimental

`python3 -m apps.tracker.launcher` abre una ventana Tkinter con creación por perfil, lista de partidas obtenida de `TrackerStorage.list_runs`, reanudación, enlace de sala, CA privada, credencial oculta y estado del receptor. No añade un modelo de dominio ni modifica SQLite. Usa el mismo intérprete para iniciar `apps.tracker.launcher_worker` como proceso hijo sin shell; `main()` sigue siendo la entrada de configuración y ejecución del tracker. El token introducido se pasa únicamente en el entorno del hijo; si no se introduce, se elimina una posible variable heredada y se reutiliza el almacén nativo para esa partida y sala. La casilla de recordar requiere un token nuevo. Se conserva la misma política de almacenamiento y validación de la CLI, con el proveedor explícito de entrada del lanzador en lugar de una terminal. El token no se pasa en argumentos ni se registra en el log. El campo se vacía después de iniciar; la memoria y el entorno del proceso siguen siendo datos sensibles del usuario local.

El proceso hijo espera el cierre del extremo de escritura de stdin. Al detenerlo o cerrar la ventana, un control optativo interrumpe el socket activo y termina la espera del receptor en un máximo de 250 ms si está inactivo (sin contar configuración inicial, cierre de sesión y sincronización). Se ejecutan las rutas normales de cierre de sesión y del worker de red; no se fuerza la terminación del proceso. El receptor de CLI mantiene su espera bloqueante habitual. El registro mostrado y la cola de salida se limitan a 500 líneas recientes cada uno. No se conserva un log nuevo en disco. La ventana no abre ni modifica la ROM, no cambia los lectores y no controla el gameplay. El usuario abre el save correcto y carga el Lua generado manualmente. No detecta por sí sola si un socket conectado corresponde a una observación válida. En esta entrega no se empaqueta un instalador ni se inicia el servicio de salas desde la ventana. Tk requiere soporte gráfico del intérprete; el flujo CLI no depende de Tk. La prueba gráfica automatizada se realizó con Xvfb en Linux. El propietario confirmó posteriormente en macOS la creación, detención y reanudación de partidas, la recepción de datos de mGBA, la conexión a una sala local y la recuperación de credenciales desde el llavero. En Homebrew fue necesario instalar el soporte Tk correspondiente a Python 3.14. Windows nativo y HTTPS desde el lanzador siguen pendientes de validación.

La preparación desde código fuente de 6.1.1 añade dos entradas (`Play.command` y `Play.cmd`) y un asistente stdlib (`scripts/launch_tracker.py`). El asistente verifica Python >= 3.11 y el import de Tk, crea `.venv` solo si no existe y utiliza su intérprete para el lanzador sin activar scripts de shell. Si el entorno ya existe no lo elimina ni lo reconstruye. `--check` prepara/comprueba sin abrir la ventana; `--install-keyring` solicita explícitamente una instalación local optativa en macOS/Windows. No se descargan dependencias por defecto ni se cambia la ubicación de SQLite, Lua o ROM. El propietario confirmó el funcionamiento del nuevo arranque en macOS con su entorno existente; no se dispone de un log ni del método de apertura exacto. La distribución autónoma, la instalación de requisitos del sistema, Windows nativo y la preparación desde una descarga limpia en ambos sistemas siguen sin validar.

## Salas y participantes

`apps/rooms/storage.py` es la base del backend de salas. Usa SQLite propio y versionado, separado del archivo del tracker. Cada sala tiene un UUID y un propietario que también es participante. La clave `(room_id, player_id)` reserva un espacio de partida para cada participante. Los nombres son de presentación y una misma persona puede tener registros independientes en varias salas.

El llamador suministra los UUID y repite los mismos valores si necesita reintentar. Crear la sala y registrar al propietario es atómico. Un ingreso repetido conserva su fecha de alta. Reutilizar una identidad con datos incompatibles devuelve un error. El servicio HTTP obtiene la identidad a partir de la credencial y comprueba la pertenencia a la sala antes de consultar o escribir.

### Contrato de sincronización v1

`apps/tracker/room_sync.py` inscribe una partida local de forma optativa y asigna un UUID persistente que funciona aunque otra base use el mismo nombre. `RoomStore.bind_run` vincula ese UUID a un participante existente. Una fuente puede vincularse a un solo jugador dentro de una sala. La vinculación de un participante se conserva entre reconexiones y cambios de sesión de mGBA.

El esquema local v9 agrega un diario de referencias a los hechos existentes en `events` y `context_events`. Al inscribir una partida se indexa su historial en orden de sesión, fecha y referencias de origen. El orden anterior a la inscripción es determinista, con desempate por canal y secuencia, y carece de precisión adicional cuando dos hechos comparten hora. Desde la inscripción, el diario registra el orden de escritura dentro de la transacción original. El diario evita almacenar otra copia del contenido.

Cada lote lleva la versión, el UUID de origen, el juego, el cursor anterior y hasta 64 hechos ordenados. Cada hecho conserva su posición, sesión, secuencia y contenido. Los hechos de inventario conservan además el ID del evento y su índice. Las posiciones pueden tener saltos cuando varias partidas comparten una base. El esquema de salas v2 guarda cada hecho y confirma el nuevo cursor en una sola transacción. El remitente continúa desde ese cursor tras reconectar. Un lote ya aplicado se puede repetir con el mismo contenido. Una restauración de una copia antigua de la base requiere reconciliar o volver a establecer su vínculo antes de continuar la sincronización.

Los lotes contienen hechos durables y viajan por HTTP local, incluidos los cortes de observación del emulador. Una vista separada resume el inventario, el progreso y los hallazgos de reglas que corresponde mostrar en la sala.

### Servicio HTTP local

`python3 -m apps.rooms.server serve` arranca la API en `127.0.0.1:8770`. `GET /` identifica el servicio y `GET /health` muestra su estado sin credenciales. La base predeterminada es `.local/rooms.sqlite3`. Se puede usar una base temporal con `--database` antes del subcomando. El operador emite o rota una credencial con `python3 -m apps.rooms.server issue-token UUID_DEL_JUGADOR`. El comando imprime el token y SQLite guarda su huella SHA-256. Las peticiones de sala usan `Authorization: Bearer <token>`.

![Respuesta JSON de la ruta de estado de la API con el valor ok.](images/api-estado.png)

| Operación | Petición | Permiso |
| --- | --- | --- |
| Crear sala | `POST /v1/rooms` con `room_id`, `name` y `display_name` | Jugador con credencial válida |
| Consultar sala, miembros e identidad autenticada (`viewer_id`) | `GET /v1/rooms/{room_id}` | Miembro |
| Agregar participante | `POST /v1/rooms/{room_id}/members` con `player_id` y `display_name` | Propietario. El jugador agregado requiere credencial |
| Vincular una partida | `PUT /v1/rooms/{room_id}/run` con `source_id` y `game_code` | Miembro, en su propio espacio |
| Consultar el cursor | `GET /v1/rooms/{room_id}/run` | Miembro, en su propio espacio |
| Enviar un lote | `POST /v1/rooms/{room_id}/facts` con el lote v1 | Miembro, en su propio espacio |
| Consultar eventos | `GET /v1/rooms/{room_id}/facts` con `player_id`, `after` y `limit` opcionales | Miembro de la sala. El jugador consultado es el propio por defecto |
| Publicar última observación | `PUT /v1/rooms/{room_id}/view` con la vista v1 | Miembro, en su propio espacio |
| Consultar última observación | `GET /v1/rooms/{room_id}/view` con `player_id` opcional | Miembro de la sala. El jugador consultado es el propio por defecto |

Los cuerpos JSON admiten hasta 2 MiB y los lotes mantienen el límite de 64 hechos. El servicio atiende peticiones en serie. `http.server` está destinado a este entorno de prueba y a una LAN privada de confianza. [Documentación de Python](https://docs.python.org/3/library/http.server.html)

### Abrir una sala de prueba

Con la API local en ejecución, prepara un jugador desde otra terminal en la raíz del repositorio. Guarda el UUID y el token en privado.

```sh
player_id=$(python3 -c 'import uuid; print(uuid.uuid4())')
printf 'ID de jugador: %s\n' "$player_id"
python3 -m apps.rooms.server issue-token "$player_id"
```

Abre [el panel](http://127.0.0.1:8770/dashboard), elige **Crear sala** e introduce el nombre, tu nombre de jugador y el token. Para invitar a otra persona, emite su propia credencial en el servidor y agrégala al panel mediante su ID de jugador. Abre **Compartir sala** para copiar el enlace. El invitado abre ese enlace y pega su propio token.

La página usa la API del mismo origen. El token permanece en memoria durante la sesión de la pestaña y se envía en el encabezado de autorización. La interfaz usa `viewer_id` para mostrar los controles del propietario. El servidor comprueba el permiso al agregar participantes. La vista consulta solo al jugador elegido, pausa las consultas al ocultar la pestaña y conserva la última publicación durante errores de conexión. Para que aparezcan datos, vincula la partida del jugador con `--room` y déjala enviar sus observaciones.

### HTTPS en una LAN privada

Elige la IPv4 privada del equipo que alojará la sala. Este ejemplo prepara un certificado de prueba válido para esa IP y arranca la API. Sustituye `192.168.1.10` por la IP real del equipo anfitrión. El directorio y la clave quedan en `.local/`.

```sh
room_host=192.168.1.10
mkdir -p .local/room-tls
openssl req -x509 -newkey rsa:2048 -nodes -days 14 \
  -subj "/CN=$room_host" -addext "subjectAltName=IP:$room_host" \
  -keyout .local/room-tls/server-key.pem -out .local/room-tls/server.pem
python3 -m apps.rooms.server serve --host "$room_host" \
  --tls-cert .local/room-tls/server.pem --tls-key .local/room-tls/server-key.pem
```

En el otro equipo, copia el certificado público `server.pem` por un canal de confianza. La clave privada permanece en el anfitrión. Con el token de tu jugador cargado en `NUZLOCKE_ROOM_TOKEN` y el jugador agregado a la sala, comprueba el estado e inicia el tracker. La IP de la URL debe estar entre los nombres alternativos del certificado.

```sh
curl --cacert /path/to/server.pem https://192.168.1.10:8770/health
python3 apps/tracker/main.py --resume mi-partida --room UUID_DE_LA_SALA \
  --room-url https://192.168.1.10:8770 --room-ca /path/to/server.pem
```

Con un certificado firmado por una CA de confianza del sistema, el cliente puede usar la URL HTTPS sin `--room-ca`. El despliegue público y su operación quedan pendientes.

### Cliente del tracker

Con la sala creada, el jugador agregado y su token en la variable `NUZLOCKE_ROOM_TOKEN`, usa `python3 apps/tracker/main.py --resume mi-partida --room UUID_DE_LA_SALA`. También funciona con `--start` para una partida nueva. El valor predeterminado es `http://127.0.0.1:8770`. `--room-url` acepta además un origen HTTPS y `--room-ca` permite confiar en un certificado privado.

La CLI también admite `--room-link` con el enlace completo de **Compartir sala** (`ORIGEN/dashboard?room=UUID`). Extrae el origen y el UUID sin cambiar el protocolo. No se combina con `--room` ni `--room-url`; `--room-ca` sigue disponible. En una terminal interactiva, si falta `NUZLOCKE_ROOM_TOKEN`, solicita el token con entrada oculta y muestra el origen de destino. En ejecución no interactiva sigue siendo necesaria la variable de entorno. El token no se guarda en el script ni en SQLite. Usa únicamente enlaces de servidores de confianza; HTTP continúa restringido a `127.0.0.1` y HTTPS mantiene la verificación del certificado. El flujo anterior con `--room` sigue intacto.

La opción optativa `--remember-token` solo se admite con `--room-link` en una terminal interactiva y con `keyring` instalado. `room_credentials.py` selecciona explícitamente el llavero nativo de macOS o Windows Credential Manager, sin backends alternativos ni almacenamiento en texto plano. La entrada se identifica por origen literal, UUID de sala y un hash de la ruta absoluta de la base y el nombre de la partida. Un cambio de origen, sala, base o partida no recupera el token de otra entrada. Al guardar se solicita una credencial nueva (incluso si existe `NUZLOCKE_ROOM_TOKEN`); se verifica el formato mediante `RoomClient` y se guarda después de preparar e inscribir la partida local, antes de la autenticación remota. Un token de formato válido pero revocado deberá reemplazarse con la misma opción. Sin esa opción, la variable de entorno tiene prioridad, luego el almacén nativo en una terminal interactiva y finalmente la entrada oculta. Los errores del almacén no exponen su contenido y permiten continuar con el flujo manual; la ausencia del almacén al pedir guardado explícito se informa antes de crear la partida. No se consulta el almacén en ejecución no interactiva. La sesión del navegador no cambia. La implementación no modifica los protocolos ni requiere `keyring` para el uso ordinario. El guardado y la recuperación con autenticación remota se validaron en el llavero real de macOS con Python 3.14.3 y keyring 25.7.0; el almacén de Windows sigue pendiente de validación real. Homebrew requiere instalar la dependencia en un entorno virtual en el entorno probado.

`apps/tracker/room_client.py` abre SQLite en modo de solo lectura desde un hilo separado. Usa el diario como cola durable y espera la confirmación de cada lote. Consulta SQLite cada 0,5 s cuando el diario se vacía. Sin cambios, esas consultas quedan en local. Tras una caída temporal, vuelve a vincular la misma fuente y continúa desde el cursor de la sala. Los intentos se espacian entre 0,5 y 15 s. Un error permanente de acceso, vínculo o cursor detiene la sincronización y el receptor local sigue activo. Al volver a abrir el tracker se puede retomar con `--resume --room`. El token se lee del entorno y la base del tracker conserva la identidad de origen y el diario.

### Última observación compartida

`apps/tracker/room_view.py` construye la vista desde una transacción de lectura. Incluye especies y ranuras del último inventario observado, niveles disponibles y datos de progreso. El nivel del PC se calcula en la consulta a partir de la experiencia guardada y la curva de la especie. Los huevos y los registros sin experiencia válida conservan el nivel desconocido. Los Pokémon con ubicación desconocida se indican mediante un conteo. El PC queda marcado como no observado cuando el snapshot viene del puente v1. El inventario y el progreso muestran cuándo se observaron. La fecha de recepción del servicio es independiente y ninguna fecha implica una lectura en vivo.

La vista incluye hasta 16 entradas de cada grupo de revisión y señala si hay más. Para buscar la evidencia, conserva las referencias de sesión, secuencia y, cuando existe, el ID del evento. La sala admite una vista v1 de hasta 256 KiB solo si su cursor coincide con los hechos confirmados. El esquema v4 guarda una vista por jugador y rechaza versiones anteriores según el cursor y la secuencia del snapshot. En la misma revisión admite completar niveles de PC faltantes sin cambiar la fecha de recepción ni las observaciones. Mientras la vista está al día, el cliente verifica cambios a intervalos de dos segundos y evita reenviarla dentro de la misma conexión.

## Entorno y repositorio

- macOS, Apple Silicon/Homebrew, zsh, VS Code, mGBA con Lua; Python 3.14 observado en terminal y Lua 5.5.1 instalado. Tests Python con unittest (no asumir pytest).
- Repo local `~/Documents/nuzlocke-tracker`; remoto `https://github.com/pablo-dz/nuzlocke-tracker`.
- ROM local `roms/emerald.gba` (BPEE revisión 0, SHA-1 verificado contra la referencia). No incluir ROMs o saves en Git. Decompilación `~/Documents/pokeemerald`, clon existente. Revisión de fuente del catálogo: `6794a61d4d2d1efdc5a8002bd0fd05ac2a06f516`.
- Revisar el estado real antes de editar. La fase de reglas se desarrolló en `feature/nuzlocke-rules` sobre el merge de Game Context `efc20ab`. El merge de inventario #6 se observó en `265774c`, incluyendo `54bc0c6` y `c44a2cf`.

## Implementación existente

Rutas relevantes (confirmar en checkout):

- `integrations/mgba/games/emerald/pokemon.lua`: descifrado de Pokémon Gen III, checksum, datos comunes de party y PC.
- `party.lua`, `storage.lua`, `inventory.lua`: lectores de equipo y 14 cajas de 30 espacios, identidad y validación conjunta.
- Emerald descifra y vuelve a cifrar los datos de Pokémon en memoria. Un callback de mGBA puede observar un slot en claro o a medio transformar. El puente para Emerald BPEE rev. 0 admite el slot en claro cuando sus 48 bytes coinciden con la última estructura cifrada validada del mismo Pokémon en ese slot. Los datos exclusivos del equipo se leen en el frame actual. Un corte detectado descarta la referencia. Si la lectura falla, el log de mGBA identifica el motivo y SQLite y la sala conservan el aviso de discontinuidad del inventario.
- `integrations/mgba/inventory_bridge.lua`: TCP por loopback en el puerto 8766 con JSON delimitado por newline. Emite snapshots v2 deduplicados y, para el perfil BPEE rev. 0 confirmado, mensajes `game_context` v3 con su propia secuencia desde 1. Se lee el equipo por frame y el PC cada 30 frames o ante cambios de equipo, errores o interrupciones. La recuperación fuerza un snapshot para establecer una línea base. También se admite el puente de equipo v1 en el puerto 8765.
- `integrations/mgba/context_bridge.lua` coordina encuentro, captura e inventario. Publica cambios de estado, resultados de encuentro y marcas de continuidad. `game_context.py` valida el mensaje y contrasta capturas confirmadas con la identidad y especie del último inventario aceptado. En el receptor un corte descarta el estado actual y una sesión nueva tiene otra secuencia. Si un script carga un savestate, puede llamar a `nuzlocke_inventory_interrupt()` para invalidar la continuidad incluso cuando el contador apenas cambia.
- El frontend Qt de mGBA 0.10.5 conservó el mismo frame y evidencia para una captura al equipo a velocidad normal y con fast-forward. Una carga nativa que hizo retroceder el contador quedó registrada como `frame_rewind` en SQLite, y el puente reanudó con una observación parcial y un inventario inicial nuevo. La prueba de cargas nativas que coincidan con el frame esperado sigue pendiente.
- `apps/tracker/main.py`: receptor Python, modo inventario diagnóstico sin `--run`, persistente con `--run`; `inventory_events.py` y `events.py`: detector de cambios; `storage.py`: persistencia selectiva y migración.
- `apps/tracker/catalog.py` y `data/games/emerald/catalog.json`: catálogo estático de especies, moves, habilidades, objetos, ubicaciones.
- `location.lua`, `location_probe.lua`, `map_catalog.py`, `maps.json`, `scripts/build_emerald_map_catalog.py` forman la primera parte de Game Context. Catálogo validado de 518 mapas, 213 secciones y 61.421 bytes. La transición Oldale → Centro Pokémon valida el filtro temporal en headless para el fixture de referencia.
- `integrations/mgba/game_state_probe.lua` observa cambios crudos. El runner experimental reproduce mapas y once casos de combate en mGBA 0.10.5 con inputs y savestates privados. El flag `--check-bridge` valida escenarios con el puente real, un puerto efímero y SQLite temporal. La evidencia y la cobertura están en `docs/ROADMAP.md`.
- `python3 scripts/run_mgba_experiment.py badge-progression --check-bridge` requiere la ROM inglesa de referencia y el fixture privado de Oldale. Ejecuta los tramos de entrega de medallas de Roxanne y Brawly dentro de la ROM, guarda un checkpoint temporal y reabre mGBA y la partida local. Un segundo miembro de una sala HTTP aislada consulta el historial y la última observación. La prueba usa una sola partida y se salta los combates de gimnasio.
- `python3 scripts/run_mgba_experiment.py natural-level-crossing --check-bridge` sube del nivel 8 al 9 con entradas automatizadas y experiencia ganada en combates. `rules-progression --check-bridge` reutiliza ese entrenamiento y añade dos entregas en la misma conexión. Verifica que otro miembro pueda consultar la infracción original y que su referencia siga apuntando a la etapa sin medallas.
- `python3 scripts/run_mgba_experiment.py roxanne-gym --check-bridge` prepara una copia del equipo y sitúa al jugador frente a Roxanne. Desde ahí usa el mando para ganar el combate y completar el diálogo de recompensa. La vista del invitado conserva la infracción anterior y muestra la revisión inicial asociada al nuevo límite de prueba.
- `oldale-roxanne --check-bridge` prolonga el recorrido de Oldale con el equipo original. El módulo de prueba `tests/mgba/rustboro-leg.lua` automatiza desplazamientos, curación, entrenamiento y combate con entradas del mando. El verificador compara el diario local y el remoto por páginas después del replay. Todo el control del emulador vive en el entorno de pruebas.
- `oldale-roxanne-resume --check-bridge` genera un savestate temporal con la recompensa entregada y lo carga en un segundo proceso de mGBA. El receptor vuelve a abrir la misma base en modo `resume` y el cliente retoma la sincronización con la misma sala. La medalla se observa como línea base de la sesión nueva y se preservan las referencias a los hechos anteriores.

## Lectura de memoria y semántica

- Emerald de referencia: party count `0x020244E9`, party `0x020244EC`, registros de 100 bytes. PC: `gPokemonStoragePtr` `0x03005D94`, apunta a EWRAM dinámica; offset 4, 420 registros de 80 bytes. El puntero puede relocalizarse al guardar o durante transiciones. Validar rango, alineación, integridad y puntero antes/después de leer.
- En la pantalla del PC de BPEE rev. 0, el juego actualiza las ranuras del equipo antes de recalcular el contador al salir. Durante esa pantalla el puente lee las marcas de ocupación de las seis ranuras y aplica los controles de checksum, nivel, PS e identidad a las ocupadas. Fuera de ella usa el contador habitual.
- El puente del perfil verificado conserva una copia acotada de los 33.600 bytes del PC y su lectura validada. En cada escaneo comprueba la caja actual, el puntero y el contenido observado. Si cambian el puntero o los bytes, decodifica y valida el inventario. Si también coincide el equipo, reutiliza la observación validada para evitar otra serialización. Los intervalos inválidos y las discontinuidades descartan la referencia.
- La identidad provisional es `OT_ID:PID` hex de 8 dígitos cada uno, no globalmente única ante clones. Duplicados simultáneos rechazados; no confundir especie con identidad.
- Un Pokémon en cursor del PC o guardería puede faltar en el inventario observado. Estado `unknown` con última ubicación conocida; no inferir liberación por timeout. No inventar transiciones de HP durante ausencias ni gaps.
- En BPEE rev. 0, una liberación confirmada desde una caja y una retirada temporal con el cursor emitieron la misma señal de ausencia en el puente. El ensayo desde el cursor observó que el PID y OT siguen en el búfer después de que la tarea nativa confirma la liberación y desactiva la marca de retención. En el rechazo por Surf, tanto la marca como la identidad permanecen activas hasta colocar de nuevo al Pokémon. La evidencia de una liberación debe vincular el estado de éxito con una identidad observada durante el mismo tramo continuo. El protocolo de inventario sigue representando una ausencia con la última ubicación conocida.
- Al liberar desde el equipo, Emerald borra la ranura durante la tarea de liberación y compacta el equipo después del diálogo. La ranura por sí sola puede referirse a otro Pokémon tras la compactación. Si un corte por frames cubre el borrado, el receptor reinicia la comparación con un inventario nuevo. En el ensayo local, tanto el corte anterior como el posterior quedaron en el historial compartido.
- El lector pasivo `release.lua` valida BPEE rev. 0 e identifica el intento por la tarea de almacenamiento y su secuencia de estados. Devuelve PID, OT, especie, origen y frames de diálogo y éxito. El origen `cursor` describe un Pokémon sostenido y no reconstruye su ranura anterior. El lector invalida su intento ante saltos, retrocesos o pérdida de la tarea. Cuando el puente pierde continuidad o recibe una señal explícita de reset o de carga de savestate, llama a `interrupt()` y descarta la evidencia pendiente.
- `pokemon_released` es una extensión optativa de `game_context` v3. Con el receptor actualizado, el script de arranque puede reemplazar `dofile(scripts .. "/inventory_bridge.lua")` por `assert(loadfile(scripts .. "/inventory_bridge.lua"))(nil, true)`. El primer argumento deja el puerto predeterminado y el segundo habilita el envío. El receptor acepta la evidencia aunque el Pokémon ya esté ausente del último inventario. La observación se publica en la terminal tras guardarla en una sesión persistente. El tracker conserva por separado su estado de inventario y sus decisiones de reglas.
- Ubicación: `gSaveBlock1Ptr` `0x03005D8C`, offsets +4 grupo y +5 número. `map_id = (group << 8) | number`. ID 0 válido, 0xFFFF indefinido. Los mapas y las secciones geográficas son diferentes. Mapas de interiores pueden compartir sección. `met_location` describe el encuentro registrado del Pokémon, no el mapa actual. Las zonas de captura son una política configurable, no una equivalencia automática con el catálogo.
- El probe inicial real observó 27 cambios, con tres lecturas falsas de un frame (`0x0F00`, `0x000A`, `0x0000`) durante relocalizaciones. El lector actual exige mismo puntero y mapa tres frames seguidos, devuelve nil mientras está pendiente/inválido, no presenta ubicación antigua como actual. Esto es mitigación, no garantía universal. El catálogo confirma 0x0F00 = gimnasio Sootopolis 1F, 0x0000 = Petalburg, 0x0010 = Route 101, 0x000A = Oldale, 0x0202/0203 = Centro Pokémon de Oldale pisos 1/2.
- La huida salvaje en BPEE revisión 0 permitió contrastar `gMain.inBattle` (byte `0x030026F9`, máscara `0x02`), `gBattleTypeFlags` (`0x02022FEC` u32) y `gBattleOutcome` (`0x0202433A` u8). Se verificó `gEnemyParty` (`0x02024744`, seis registros de 100 bytes) en combates salvajes y de entrenador simples. Los flags se combinan por bits. La referencia define entrenador `0x08`, doble `0x01`, safari `0x80`, tutorial Wally `0x200` y errante `0x400`. El combate salvaje de prueba usó `0x04` (`BATTLE_TYPE_IS_MASTER`). Resultados base de la fuente `0` unset, `1` won, `2` lost, `3` draw, `4` player ran, `5` player teleported, `6` foe ran, `7` caught, `8` no Safari Balls, `9` forfeited y `10` foe teleported.
- En los recorridos salvajes validados, tanto `gBattleOutcome=4` (huida) como `gBattleOutcome=1` (victoria) aparecieron mientras `inBattle=1`, persistieron durante el regreso al mapa y siguieron presentes al empezar el siguiente combate. La inicialización del siguiente combate despejó el resultado. El intervalo entre outcome y caída del bit fue distinto en cada recorrido. El lector definitivo deberá asociar los resultados a un ciclo observado y admitir una observación inicial parcial. `inBattle=0` por sí solo deja indeterminado si la partida está activa y en exploración. Los eventos críticos conservan observación por frame.
- En BPEE revisión 0, el flag de entrenador apareció antes de `inBattle`. En la derrota salvaje se observó HP cero antes del outcome y curación física después del whiteout. En la captura normal el Pokémon apareció en el equipo un frame antes de `B_OUTCOME_CAUGHT`; con un fixture de equipo lleno el juego lo transfirió al PC. La aparición en inventario y el resultado se deben reconciliar dentro del mismo ciclo. La fuente usa también `B_OUTCOME_CAUGHT` para Wally, mediante un script propio.
- En el replay nativo de Wally se observaron flags `0x204` y resultado `7`. Emerald sustituye temporalmente el primer puesto del equipo antes de que se active el flag del combate. En BPEE rev. 0, `wally.lua` detecta el estado de historia 2 de Petalburg y pausa el inventario. El puente publica una marca `inventory_invalid` con razón `wally_tutorial` y conserva el contexto de combate. La observación se reanuda con una línea base nueva tras tres frames consecutivos con el mismo puntero y estado de historia fuera del tutorial. La evidencia del encuentro de Wally queda fuera de las oportunidades de captura del jugador.
- Cargar un savestate puede producir una subida o caída cruda de `inBattle`. El reset de mGBA y el atajo de Emerald también terminaron la observación activa con outcome `0`; el callback de reset solo llegó en el primer caso. Tras el reinicio, los bytes de mapa llegaron a estabilizarse antes de que se restaurara la exploración. El seguimiento necesita límites explícitos alrededor de la carga, el reset y los gaps de observación.
- `integrations/mgba/games/emerald/battle.lua` comprueba el perfil BPEE revisión 0 por CRC32 y mantiene un solo ciclo observado. Distingue entrada observada, tramo parcial, salida e interrupción. Asocia a la salida el resultado crudo si vio un cero dentro del ciclo y el valor final permaneció hasta la salida. Conserva la evidencia y el motivo cuando la asociación es ambigua. Una observación parcial puede aportar resultado si se ve esa secuencia dentro del tramo.
- El dueño del lector llama `update()` por frame emulado y `interrupt(reason)` cuando conoce un reset, carga o pérdida de seguimiento. El lector detecta saltos y retrocesos del contador y el `callback2` nulo observado al reiniciar. Una carga cuya posición coincida con el próximo frame requiere una señal del integrador. La muestra cruda por sí sola no determina que se está explorando ni confirma hechos Nuzlocke.
- `encounter.lua` asocia al tramo continuo la primera muestra válida del equipo rival de apertura una vez inicializado el combate simple. Conserva ranura, PID, OT ID, especie, nivel y frame, y adjunta un mapa propio del tramo si el filtro temporal lo confirma. En la salida o discontinuidad se puede consultar esta evidencia sin tomarla como ubicación actual. La ranura identifica cada registro dentro del equipo observado, incluso con especies repetidas. El motor asigna el ID del jugador al entregar el Pokémon capturado. El valor numérico del OT ordinario ya suele coincidir y una transferencia con datos inválidos requiere reconciliación posterior.
- `capture.lua` consume observaciones del encuentro por frame y muestras de equipo y PC validadas cuando estén disponibles. Vincula el resultado `7` de un combate salvaje simple con una aparición acotada en el tiempo, precedida de una muestra sin el candidato, mediante PID, especie y OT del jugador. Una lectura inválida o una discontinuidad durante la reconciliación deja la captura indeterminada. El mapa queda como evidencia del encuentro y la asignación a zonas sigue siendo una política de reglas.

## Persistencia y optimización ya acordadas

La CLI usa `.local/tracker.sqlite3` por defecto. `--database FILE` permite seleccionar una base local distinta. Desde la raíz del repositorio se puede abrir el receptor en modo de inventario o listar partidas sin conectar mGBA.

```sh
python3 apps/tracker/main.py --start emerald-test --permadeath
python3 apps/tracker/main.py --list-runs
python3 apps/tracker/main.py --resume emerald-test
python3 apps/tracker/main.py --inspect emerald-test
python3 apps/tracker/main.py --review emerald-test
```

`--start` y `--resume` preparan `connect-mgba.lua` junto a la base local (por defecto, `.local/connect-mgba.lua`) y muestran su ruta completa. El script generado carga el puente de inventario existente con sus opciones predeterminadas. No se modifica el script personalizado anterior; las liberaciones experimentales siguen requiriendo un script separado. Las consultas de solo lectura no generan archivos Lua.

Al crear una partida se guardan sus reglas iniciales en la misma transacción que el identificador. Al retomar se usa la política guardada y el último snapshot se presenta como histórico hasta recibir una observación nueva. El resumen se obtiene con los metadatos del checkpoint y conteos de las reglas. `--mode inventory --run emerald-test` conserva el comportamiento anterior de abrir o crear.

`--inspect` usa una transacción de lectura para que el checkpoint, el inventario y el progreso salgan de la misma vista de SQLite incluso durante una escritura del receptor. El informe presenta datos históricos y muestra por separado las fechas de recepción del inventario y del progreso. Las identidades ausentes conservan su última ubicación conocida. Las bases de la etapa de inventario v1 se pueden consultar sin migrar y el informe indica cuándo el PC quedó sin muestrear.

`--review` lee las decisiones de reglas persistidas y sus referencias a evidencia desde una sola vista de SQLite. El informe incluye las primeras oportunidades de captura indeterminadas, aunque todavía no exista una captura posterior. Las referencias de contexto combinan sesión y secuencia. Los hallazgos de nivel conservan la secuencia del inventario y citan el evento de subida cuando existe. La consulta carece de efectos sobre los hallazgos guardados.

El esquema usa `user_version=11`, WAL, claves foráneas y transacciones. Las migraciones añaden `context_events` en v3, `permadeath_runs` y `permadeath_deaths` en v4, `capture_zone_maps` y `capture_opportunities` en v5, `capture_zone_options` y `capture_decisions` en v6, `level_cap_stages` y `level_cap_findings` en v7, y `duplicate_clause_runs`, `capture_family_claims` y `capture_duplicate_evidence` en v8. La versión 9 añade las tablas para inscribir partidas y sincronizar hechos. La v10 añade un índice parcial para las liberaciones locales. La v11 añade al final del historial las liberaciones aún pendientes en partidas vinculadas y mantiene estables las posiciones ya asignadas.

- `context_events` conserva resultados, cortes y la marca de inicio del canal por sesión. El estado actual se mantiene en memoria. El ID provisional de una captura se guarda en la columna `pokemon_id`, con el lugar de aparición y la evidencia de combate en el payload. Los huecos entre secuencias almacenadas pueden corresponder a mensajes de estado transitorios. Al recuperar una sesión que quedó abierta, el receptor añade una marca de interrupción tras el último evento durable.
- Las liberaciones se conservan en `context_events` con la identidad en `pokemon_id` y la evidencia en el payload. Rebobinar y repetir la acción puede producir dos observaciones con los mismos frames, diferenciadas por la secuencia de la sesión. Repetirla en otra conexión produce otra sesión. `--inspect` consulta las últimas 20 observaciones en orden de recepción. En salas, `GET /v1/rooms/<id>/view?player_id=<id>&include_releases=1` añade las últimas 20 por posición compartida y un indicador de si hay más. El servicio de salas v5 usa un índice parcial sobre la clasificación JSON del hecho y limita la lectura al cursor de la vista publicada.

- Una fila por identidad conocida en la partida, con especie, ubicación actual (`party`, `box`, `unknown`), última ubicación conocida y atributos proyectados; no duplicar PID/OT/especie/ubicación en JSON.
- Atributos comunes: moves, experience, friendship, nature, ability_slot, held_item, ivs, evs, met_location, met_level, is_egg. Party añade level, hp, max_hp, status. Evitar almacenar PP actuales, estadísticas derivables, nombres de catálogo y direcciones. El nivel del PC se calcula con el catálogo al mostrar el inventario.
- Checkpoint solo metadatos de protocolo/game/sequence, no segunda copia de inventario. `get_checkpoint` reconstruye estado compacto desde filas observadas, no payload exacto original. Actualizar filas solo si cambia proyección o ubicación. No se guardan snapshots históricos. Persistir eventos relevantes como desmayo, recuperación física, nivel, especie, movimientos, primera observación y traslados party↔box; no guardar cada cambio HP, reorder o movimiento caja↔caja. No confundir eventos físicos con hechos Nuzlocke.
- Ejemplo medido: 5 Pokémon (1 party, 4 PC), JSON 1572 B, base principal 56 KiB, WAL/SHM aparte. Checkpoint metadata-only. Esto no mide RAM ni CPU. No introducir compresión, bit packing ni dependencias por ahorros marginales sin evidencia.
- La prueba real de derrota por TCP verificó la persistencia del desmayo y la recuperación física tras reabrir SQLite. `pc-transfer --check-bridge` verificó el depósito y el retiro del mismo Pokémon con los menús de Emerald, y comprobó ambos eventos en SQLite y en una sala temporal. `python3 scripts/benchmark_mgba_inventory.py` mide CPU y pico de RAM de mGBA, JSON y tamaño de las bases con 4 y 420 Pokémon en el PC. Sigue pendiente medir carga concurrente en LAN.

## Reglas Nuzlocke

- `--start RUN --rules classic` usa `data/games/emerald/classic-zones.json` y activa muerte permanente, shiny y duplicados. `--rules hardcore` usa además `hardcore-caps.json`. Ambos reutilizan los validadores y la transacción de creación existentes; no se guarda un identificador de perfil, sino las reglas concretas en SQLite. `--resume` recupera esas reglas aunque los archivos cambien. No se pueden combinar perfiles con opciones individuales. Sin perfil ni opciones, la partida comienza sin reglas.
- La política de zonas propuesta contiene 77 zonas y 142 mapas del catálogo BPEE: rutas 101–134, mapas exteriores de pueblos y ciudades, cuevas y otras áreas seleccionadas, agrupando pisos de una misma área. Las rutas submarinas tienen cupos independientes de las rutas de superficie. No se incluyen Safari, mapas de eventos ni todos los mapas del catálogo; un mapa sin asignación no se evalúa como zona. Esto no extiende el soporte de formatos de encuentro del motor. Para ajustar esta política, copia el JSON de zonas, edítalo y usa `--capture-zones FILE --permadeath` al crear una partida (añade `--level-caps FILE` si corresponde).
- Los límites incluidos para las máscaras exactas 0, 1, 3, 7, 15, 31, 63, 127 y 255 antes de entrar al Salón de la Fama son 15, 19, 24, 29, 31, 33, 42, 46 y 58. Se eligió el máximo del campeón para toda la etapa de Liga, no límites por miembro del Alto Mando. Las máscaras fuera del orden habitual y el estado de Liga completada no tienen un límite predefinido. Se conservan las condiciones de evidencia del motor y no se añaden reglas sobre objetos o modo Set. Referencia de equipos: [Emerald gym leaders and Elite Four](https://www.poketools.com/emerald/gym-leaders).

- La muerte permanente es optativa por partida y se establece a partir de la activación de `--permadeath`. Se exige inventario v2 con canal de contexto v3 en la misma sesión para disponer de sus marcas de continuidad. Se conserva una exclusión por identidad provisional con referencia al primer evento físico `POKEMON_FAINTED`. La exclusión y el evento se guardan en la misma transacción. Curación, reconexión y movimientos de inventario preservan la exclusión.
- Las zonas de captura se configuran de forma prospectiva por partida con `--capture-zones`. Cada mapa del catálogo admite una asignación y varios mapas pueden compartir zona. La primera evidencia atribuible de un combate salvaje simple queda persistida con referencia al evento de contexto. Los cortes con mapa conservado y las capturas sin reconciliación dejan la oportunidad indeterminada. Una zona sin evidencia registrada se muestra como `unobserved`.
- Las infracciones por capturas posteriores requieren una oportunidad agotada y un combate distinto demostrado en el mismo tramo continuo. Las capturas posteriores a un corte quedan indeterminadas y la repetición de una identidad provisional se registra como reobservación. La decisión es durable y referencia los eventos de contexto.
- La cláusula optativa `shiny_bonus` exceptúa un rival shiny acreditado con el PID y OT iniciales en Emerald. Las capturas confirmadas bajo esa cláusula quedan registradas como excepción y el primer encuentro ordinario conserva su propio cupo.
- El progreso de Emerald se observa como máscara de medallas y flag del Salón de la Fama tras tres frames válidos en el mapa. Viaja como extensión opcional de `context_state` v3 y se guarda al cambiar en `context_events`. `get_progress()` distingue la última evidencia durable de una observación que sigue vigente dentro de una sesión continua. Al detectar un cambio pendiente de confirmar, el puente suspende la etapa. Cuando la establece, publica primero la evidencia de progreso y luego un snapshot de inventario para iniciar la comparación de niveles.
- Los límites de nivel son optativos y se configuran para una máscara exacta de medallas y el estado de liga. Solo se registra una infracción al cruzar el límite con dos lecturas consecutivas de un Pokémon en el equipo bajo la misma etapa. Observarlo ya por encima genera una revisión. Los hallazgos conservan la referencia a progreso e inventario, y una infracción conserva también el aumento de nivel que la justifica.
- La cláusula optativa `dupes_clause` agrupa especies con la tabla evolutiva de Emerald y se fija con la configuración de zonas. Solo una captura previa legal y confirmada acredita la familia, incluidos los shiny permitidos y los Pokémon fallecidos. Un encuentro duplicado preserva la oportunidad ordinaria. Una captura duplicada registra una infracción, y una identidad provisional ya registrada se trata como reobservación. La excepción shiny tiene prioridad si también está activa.
- Siguen pendientes otras cláusulas de sala y la evaluación de formatos especiales de encuentro. La futura elegibilidad de PvP podrá derivarse del inventario válido y las decisiones del motor de reglas.
