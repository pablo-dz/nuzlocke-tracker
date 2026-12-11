# Nuzlocke Tracker — contexto técnico y visión

Traspaso del chat de desarrollo a Codex/VS Code, 9 de diciembre de 2026. Es una referencia de intención y decisiones, no una auditoría del checkout actual.

## Objetivo

Completar un tracker automático que permita jugar Nuzlockes con amigos (inicialmente el propietario, su hermano y su primo), compartir progreso en salas en tiempo real y revisar posibles infracciones a reglas configurables. El tracker observa la partida original y conserva la evidencia. El motor de reglas interpreta esa evidencia y distingue los casos indeterminados, incluidos los cortes de observación.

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

## Entorno y repositorio

- macOS, Apple Silicon/Homebrew, zsh, VS Code, mGBA con Lua; Python 3.14 observado en terminal y Lua 5.5.1 instalado. Tests Python con unittest (no asumir pytest).
- Repo local `~/Documents/nuzlocke-tracker`; remoto `https://github.com/pablo-dz/nuzlocke-tracker`.
- ROM local `roms/emerald.gba` (BPEE revisión 0, SHA-1 verificado contra la referencia). No incluir ROMs o saves en Git. Decompilación `~/Documents/pokeemerald`, clon existente. Revisión de fuente del catálogo: `6794a61d4d2d1efdc5a8002bd0fd05ac2a06f516`.
- Revisar el estado real antes de editar. La fase de reglas se desarrolló en `feature/nuzlocke-rules` sobre el merge de Game Context `efc20ab`. El merge de inventario #6 se observó en `265774c`, incluyendo `54bc0c6` y `c44a2cf`.

## Implementación existente

Rutas relevantes (confirmar en checkout):

- `integrations/mgba/games/emerald/pokemon.lua`: descifrado de Pokémon Gen III, checksum, datos comunes de party y PC.
- `party.lua`, `storage.lua`, `inventory.lua`: lectores de equipo y 14 cajas de 30 espacios, identidad y validación conjunta.
- `integrations/mgba/inventory_bridge.lua`: TCP por loopback en el puerto 8766 con JSON delimitado por newline. Emite snapshots v2 deduplicados y, para el perfil BPEE rev. 0 confirmado, mensajes `game_context` v3 con su propia secuencia desde 1. Se lee el equipo por frame y el PC cada 30 frames o ante cambios de equipo, errores o interrupciones. La recuperación fuerza un snapshot para establecer una línea base. También se admite el puente de equipo v1 en el puerto 8765.
- `integrations/mgba/context_bridge.lua` coordina encuentro, captura e inventario. Publica cambios de estado, resultados de encuentro y marcas de continuidad. `game_context.py` valida el mensaje y contrasta capturas confirmadas con la identidad y especie del último inventario aceptado. En el receptor un corte descarta el estado actual y una sesión nueva tiene otra secuencia. Si un script carga un savestate, puede llamar a `nuzlocke_inventory_interrupt()` para invalidar la continuidad incluso cuando el contador apenas cambia.
- El frontend Qt de mGBA 0.10.5 conservó el mismo frame y evidencia para una captura al equipo a velocidad normal y con fast-forward. Una carga nativa que hizo retroceder el contador quedó registrada como `frame_rewind` en SQLite, y el puente reanudó con una observación parcial y un inventario inicial nuevo. La prueba de cargas nativas que coincidan con el frame esperado sigue pendiente.
- `apps/tracker/main.py`: receptor Python, modo inventario diagnóstico sin `--run`, persistente con `--run`; `inventory_events.py` y `events.py`: detector de cambios; `storage.py`: persistencia selectiva y migración.
- `apps/tracker/catalog.py` y `data/games/emerald/catalog.json`: catálogo estático de especies, moves, habilidades, objetos, ubicaciones.
- `location.lua`, `location_probe.lua`, `map_catalog.py`, `maps.json`, `scripts/build_emerald_map_catalog.py` forman la primera parte de Game Context. Catálogo validado de 518 mapas, 213 secciones y 61.421 bytes. La transición Oldale → Centro Pokémon valida el filtro temporal en headless para el fixture de referencia.
- `integrations/mgba/game_state_probe.lua` observa cambios crudos. El runner experimental reproduce mapas y once casos de combate en mGBA 0.10.5 con inputs y savestates privados. El flag `--check-bridge` valida seis escenarios con el puente real, un puerto efímero y SQLite temporal. La evidencia y la cobertura están en `docs/ROADMAP.md`.

## Lectura de memoria y semántica

- Emerald de referencia: party count `0x020244E9`, party `0x020244EC`, registros de 100 bytes. PC: `gPokemonStoragePtr` `0x03005D94`, apunta a EWRAM dinámica; offset 4, 420 registros de 80 bytes. El puntero puede relocalizarse al guardar o durante transiciones. Validar rango, alineación, integridad y puntero antes/después de leer.
- La identidad provisional es `OT_ID:PID` hex de 8 dígitos cada uno, no globalmente única ante clones. Duplicados simultáneos rechazados; no confundir especie con identidad.
- Un Pokémon en cursor del PC o guardería puede faltar en el inventario observado. Estado `unknown` con última ubicación conocida; no inferir liberación por timeout. No inventar transiciones de HP durante ausencias ni gaps.
- Ubicación: `gSaveBlock1Ptr` `0x03005D8C`, offsets +4 grupo y +5 número. `map_id = (group << 8) | number`. ID 0 válido, 0xFFFF indefinido. Los mapas y las secciones geográficas son diferentes. Mapas de interiores pueden compartir sección. `met_location` describe el encuentro registrado del Pokémon, no el mapa actual. Las zonas de captura son una política configurable, no una equivalencia automática con el catálogo.
- El probe inicial real observó 27 cambios, con tres lecturas falsas de un frame (`0x0F00`, `0x000A`, `0x0000`) durante relocalizaciones. El lector actual exige mismo puntero y mapa tres frames seguidos, devuelve nil mientras está pendiente/inválido, no presenta ubicación antigua como actual. Esto es mitigación, no garantía universal. El catálogo confirma 0x0F00 = gimnasio Sootopolis 1F, 0x0000 = Petalburg, 0x0010 = Route 101, 0x000A = Oldale, 0x0202/0203 = Centro Pokémon de Oldale pisos 1/2.
- La huida salvaje en BPEE revisión 0 permitió contrastar `gMain.inBattle` (byte `0x030026F9`, máscara `0x02`), `gBattleTypeFlags` (`0x02022FEC` u32) y `gBattleOutcome` (`0x0202433A` u8). Se verificó `gEnemyParty` (`0x02024744`, seis registros de 100 bytes) en combates salvajes y de entrenador simples. Los flags se combinan por bits. La referencia define entrenador `0x08`, doble `0x01`, safari `0x80`, tutorial Wally `0x200` y errante `0x400`. El combate salvaje de prueba usó `0x04` (`BATTLE_TYPE_IS_MASTER`). Resultados base de la fuente `0` unset, `1` won, `2` lost, `3` draw, `4` player ran, `5` player teleported, `6` foe ran, `7` caught, `8` no Safari Balls, `9` forfeited y `10` foe teleported.
- En los recorridos salvajes validados, tanto `gBattleOutcome=4` (huida) como `gBattleOutcome=1` (victoria) aparecieron mientras `inBattle=1`, persistieron durante el regreso al mapa y siguieron presentes al empezar el siguiente combate. La inicialización del siguiente combate despejó el resultado. El intervalo entre outcome y caída del bit fue distinto en cada recorrido. El lector definitivo deberá asociar los resultados a un ciclo observado y admitir una observación inicial parcial. `inBattle=0` por sí solo deja indeterminado si la partida está activa y en exploración. Los eventos críticos conservan observación por frame.
- En BPEE revisión 0, el flag de entrenador apareció antes de `inBattle`. En la derrota salvaje se observó HP cero antes del outcome y curación física después del whiteout. En la captura normal el Pokémon apareció en el equipo un frame antes de `B_OUTCOME_CAUGHT`; con un fixture de equipo lleno el juego lo transfirió al PC. La aparición en inventario y el resultado se deben reconciliar dentro del mismo ciclo. La fuente usa también `B_OUTCOME_CAUGHT` para Wally, mediante un script propio.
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

Al crear una partida se guardan sus reglas iniciales en la misma transacción que el identificador. Al retomar se usa la política guardada y el último snapshot se presenta como histórico hasta recibir una observación nueva. El resumen se obtiene con los metadatos del checkpoint y conteos de las reglas. `--mode inventory --run emerald-test` conserva el comportamiento anterior de abrir o crear.

`--inspect` usa una transacción de lectura para que el checkpoint, el inventario y el progreso salgan de la misma vista de SQLite incluso durante una escritura del receptor. El informe presenta datos históricos y muestra por separado las fechas de recepción del inventario y del progreso. Las identidades ausentes conservan su última ubicación conocida. Las bases de la etapa de inventario v1 se pueden consultar sin migrar y el informe indica cuándo el PC quedó sin muestrear.

`--review` lee las decisiones de reglas persistidas y sus referencias a evidencia desde una sola vista de SQLite. El informe incluye las primeras oportunidades de captura indeterminadas, aunque todavía no exista una captura posterior. Las referencias de contexto combinan sesión y secuencia. Los hallazgos de nivel conservan la secuencia del inventario y citan el evento de subida cuando existe. La consulta carece de efectos sobre los hallazgos guardados.

El esquema usa `user_version=8`, WAL, claves foráneas y transacciones. Las migraciones añaden `context_events` en v3, `permadeath_runs` y `permadeath_deaths` en v4, `capture_zone_maps` y `capture_opportunities` en v5, `capture_zone_options` y `capture_decisions` en v6, `level_cap_stages` y `level_cap_findings` en v7, y `duplicate_clause_runs`, `capture_family_claims` y `capture_duplicate_evidence` en v8. Conservan inventario, sesiones, historial y checkpoints.

- `context_events` conserva resultados, cortes y la marca de inicio del canal por sesión. El estado actual se mantiene en memoria. El ID provisional de una captura se guarda en la columna `pokemon_id`, con el lugar de aparición y la evidencia de combate en el payload. Los huecos entre secuencias almacenadas pueden corresponder a mensajes de estado transitorios. Al recuperar una sesión que quedó abierta, el receptor añade una marca de interrupción tras el último evento durable.

- Una fila por identidad conocida en la partida, con especie, ubicación actual (`party`, `box`, `unknown`), última ubicación conocida y atributos proyectados; no duplicar PID/OT/especie/ubicación en JSON.
- Atributos comunes: moves, experience, friendship, nature, ability_slot, held_item, ivs, evs, met_location, met_level, is_egg. Party añade level, hp, max_hp, status. Evitar almacenar PP actuales, estadísticas derivables, nombres de catálogo y direcciones. El nivel en PC sigue pendiente de cálculo por curva de crecimiento.
- Checkpoint solo metadatos de protocolo/game/sequence, no segunda copia de inventario. `get_checkpoint` reconstruye estado compacto desde filas observadas, no payload exacto original. Actualizar filas solo si cambia proyección o ubicación. No se guardan snapshots históricos. Persistir eventos relevantes como desmayo, recuperación física, nivel, especie, movimientos, primera observación y traslados party↔box; no guardar cada cambio HP, reorder o movimiento caja↔caja. No confundir eventos físicos con hechos Nuzlocke.
- Ejemplo medido: 5 Pokémon (1 party, 4 PC), JSON 1572 B, base principal 56 KiB, WAL/SHM aparte. Checkpoint metadata-only. Esto no mide RAM ni CPU. No introducir compresión, bit packing ni dependencias por ahorros marginales sin evidencia.
- La prueba real de derrota por TCP verificó la persistencia del desmayo y la recuperación física tras reabrir SQLite. Siguen pendientes la auditoría real de traslados de inventario y las medidas de CPU, RAM y tráfico con el PC lleno.

## Reglas Nuzlocke

- La muerte permanente es optativa por partida y se establece a partir de la activación de `--permadeath`. Se exige inventario v2 con canal de contexto v3 en la misma sesión para disponer de sus marcas de continuidad. Se conserva una exclusión por identidad provisional con referencia al primer evento físico `POKEMON_FAINTED`. La exclusión y el evento se guardan en la misma transacción. Curación, reconexión y movimientos de inventario preservan la exclusión.
- Las zonas de captura se configuran de forma prospectiva por partida con `--capture-zones`. Cada mapa del catálogo admite una asignación y varios mapas pueden compartir zona. La primera evidencia atribuible de un combate salvaje simple queda persistida con referencia al evento de contexto. Los cortes con mapa conservado y las capturas sin reconciliación dejan la oportunidad indeterminada. Una zona sin evidencia registrada se muestra como `unobserved`.
- Las infracciones por capturas posteriores requieren una oportunidad agotada y un combate distinto demostrado en el mismo tramo continuo. Las capturas posteriores a un corte quedan indeterminadas y la repetición de una identidad provisional se registra como reobservación. La decisión es durable y referencia los eventos de contexto.
- La cláusula optativa `shiny_bonus` exceptúa un rival shiny acreditado con el PID y OT iniciales en Emerald. Las capturas confirmadas bajo esa cláusula quedan registradas como excepción y el primer encuentro ordinario conserva su propio cupo.
- El progreso de Emerald se observa como máscara de medallas y flag del Salón de la Fama tras tres frames válidos en el mapa. Viaja como extensión opcional de `context_state` v3 y se guarda al cambiar en `context_events`. `get_progress()` distingue la última evidencia durable de una observación que sigue vigente dentro de una sesión continua. Al detectar un cambio pendiente de confirmar, el puente suspende la etapa. Cuando la establece, publica primero la evidencia de progreso y luego un snapshot de inventario para iniciar la comparación de niveles.
- Los límites de nivel son optativos y se configuran para una máscara exacta de medallas y el estado de liga. Solo se registra una infracción al cruzar el límite con dos lecturas consecutivas de un Pokémon en el equipo bajo la misma etapa. Observarlo ya por encima genera una revisión. Los hallazgos conservan la referencia a progreso e inventario, y una infracción conserva también el aumento de nivel que la justifica.
- La cláusula optativa `dupes_clause` agrupa especies con la tabla evolutiva de Emerald y se fija con la configuración de zonas. Solo una captura previa legal y confirmada acredita la familia, incluidos los shiny permitidos y los Pokémon fallecidos. Un encuentro duplicado preserva la oportunidad ordinaria. Una captura duplicada registra una infracción, y una identidad provisional ya registrada se trata como reobservación. La excepción shiny tiene prioridad si también está activa.
- Siguen pendientes otras cláusulas de sala y la evaluación de formatos especiales de encuentro. La futura elegibilidad de PvP podrá derivarse del inventario válido y las decisiones del motor de reglas.
