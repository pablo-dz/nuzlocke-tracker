# Nuzlocke Tracker — roadmap y continuidad

Última auditoría local: 9 de diciembre de 2026. Las etiquetas describen el estado de trabajo.

## Estado por fases

| Fase | Alcance | Estado |
|---|---|---|
| 1 | mGBA Lua, bridge TCP, lectura party | Implementado |
| 2 | Catálogo, eventos, SQLite inicial | Implementado |
| 3.1 | Inventario party + PC, detector, SQLite selectivo, fast-forward | PR #6 fusionado en develop (`265774c`); pendientes de robustez anotados abajo |
| 3.2.1.A | Probe de ubicación y memoria | Validado con ROM real |
| 3.2.1.B | Location Reader con filtro temporal | Tests Lua y transición Oldale → Centro Pokémon validados. Pendientes relocalizaciones específicas y fast-forward del frontend |
| 3.2.1.C | Catálogo de mapas y regiones | Regenerado desde la fuente local con salida idéntica y 6 tests aprobados |
| 3.2.T | Infraestructura de pruebas experimentales reproducibles | Suite headless de combate con preparación automática de fixtures y regresión de mapas |
| 3.2.2.A | Game State Probe | Resultados y flags auditados en fuente. Nueve experimentos reproducibles en BPEE rev. 0. Pendientes los escenarios especializados de la matriz |
| 3.2.2.B | Game State Reader definitivo | Implementado para BPEE rev. 0 con seguimiento parcial, resultados asociados al ciclo y discontinuidades explícitas |
| 3.2.3 | Contexto de combate y Pokémon enemigos | Contexto de apertura validado en combates salvajes y de entrenador simples, incluidos dos rivales del mismo equipo. Pendientes los formatos especiales de la matriz |
| 3.2.4 | Detección de capturas y resultados de encuentro | Validada en headless para capturas salvajes simples al equipo y al PC en BPEE rev. 0 |
| 3.2.5 | Integración TCP/Python/SQLite de hechos de contexto | Validada en mGBA 0.10.5 headless y Qt con Emerald BPEE rev. 0, incluido fast-forward y una carga nativa con retroceso |
| 3.3 | Motor de reglas Nuzlocke y progreso | Pendiente |
| 3.4 | Preparación PvP y elegibilidad | Pendiente |
| 4 | Backend, salas, jugadores, sincronización y persistencia remota | Pendiente |
| 5 | Showdown personalizado y restringido | Pendiente |
| 6 | Interfaz gráfica y experiencia multijugador | Pendiente |

## Estado verificado del repositorio

- `feature/game-context` está en `45a57f6` con los siete archivos de ubicación y catálogo. Va un commit por delante de `develop` (`265774c`). `54bc0c6` es ancestro de HEAD. Cada rama coincide con su referencia local `origin/*`. `main` sigue en `b6c20bd`. El historial se comprobó localmente, sin consultar el remoto.
- Al inicio de la auditoría no había cambios en archivos rastreados ni entradas en el stash. `AGENTS.md`, los dos documentos de `docs/`, `game_state_probe.lua` y su test estaban sin rastrear. Los dos archivos del probe coinciden byte a byte con `nuzlocke_game_state_probe.zip`.
- `python3 -m unittest discover -s tests -v` aprobó 61 tests en 0,297 s con Python 3.14.3. `lua tests/lua/test_location.lua` y `lua tests/lua/test_game_state_probe.lua` aprobaron con Lua 5.5.1. Las pruebas de los lectores usan memoria simulada y el receptor de inventario se ejercita con sockets locales emparejados.
- El catálogo regenerado con `scripts/build_emerald_map_catalog.py` y un destino temporal coincide byte a byte con el archivo rastreado (518 mapas, 213 secciones, 61.421 bytes). La fuente local `pret/pokeemerald` está en `6794a61d4d2d1efdc5a8002bd0fd05ac2a06f516`.
- El lector de mapas requiere tres frames consecutivos con el mismo puntero y mapa. El probe de combate registra cambios de bit activo, flags y resultado, con `callback2` como dato diagnóstico cuando cambia uno de esos campos. La primera muestra puede contener un resultado residual. La integración del contexto se documenta en 3.2.5.

## Validación experimental con mGBA

### Capacidades del entorno

- macOS arm64 tiene `/Applications/mGBA.app` 0.10.5 (`26b7884`). El ejecutable responde a `--version` y `--help`. La ayuda lista `--savestate FILE` para el arranque. El frontend Qt carga scripts desde **Tools → Scripting** y la CLI instalada carece de un argumento de carga de Lua. El binario incorpora Lua 5.4.7 según sus cadenas de versión. [API Lua de mGBA](https://mgba.io/docs/scripting.html) · [CLI de mGBA 0.10.5](https://github.com/mgba-emu/mgba/blob/0.10.5/src/feature/commandline.c)
- `frame` sirve para observar al final del frame y `keysRead` para aplicar el input antes de que el juego lo lea. El runner headless conecta ambos callbacks a Lua. Las pruebas reales ejercitan `setKeys`, `currentFrame`, `saveStateBuffer` y `loadStateFile`. [API del core en 0.10.5](https://github.com/mgba-emu/mgba/blob/0.10.5/src/core/scripting.c) · [Callbacks en 0.10.5](https://github.com/mgba-emu/mgba/blob/0.10.5/src/core/thread.c)
- `roms/emerald.gba` tiene código `BPEE`, byte de revisión 0 y SHA-1 igual al de `rom.sha1` en el clon de referencia. Hay un `.sav` local. Los savestates generados y las copias de trabajo quedan en `.local/`, que Git ignora.
- Se intentó arrancar con copias temporales de la ROM y el save y se comprobó la integridad de los originales mediante hashes. `QT_QPA_PLATFORM=offscreen` abortó porque el bundle solo ofrece `cocoa`. El arranque con `cocoa` abortó en esta sesión con errores de servicios gráficos. Un intento de abrir TCP en `127.0.0.1` devolvió `Operation not permitted`. Estas pruebas establecen límites de esta sesión. No se observaron frames de Emerald.
- La instalación original carecía de `libmgba` independiente, `mgba-perf` y CMake en el `PATH`. Con autorización se prepararon CMake 3.31.12 portátil, Lua 5.4.7 y el código de mGBA 0.10.5 en `.local/mgba-tools/`. El runner usa `libmgba` estático y ejecuta el Lua del emulador. [API nativa del core](https://github.com/mgba-emu/mgba/blob/0.10.5/include/mgba/core/core.h)

### Arranque y primer escenario

El runner en `tests/mgba/` conecta `frame` y `keysRead` al Lua de mGBA. `scripts/run_mgba_experiment.py` comprueba la ROM de referencia, usa copias por ejecución y aplica un timeout de 30 s. Los resultados son `PASS` (0), `FAIL` (1) e `INCONCLUSIVE` (2). El escenario usa el lector `games/emerald/location.lua` y la lógica del juego avanza por frames emulados.

Desde la raíz del repositorio, con las fuentes de mGBA extraídas desde el commit `26b7884bc25a5933960f3cdcd98bac1ae14d42e2`, CMake portátil 3.31.12 y Lua 5.4.7 preparados en las rutas indicadas:

```sh
mgba_test_tools="$PWD/.local/mgba-tools"
mgba_test_cmake="$mgba_test_tools/cmake-3.31.12-macos-universal/CMake.app/Contents/bin/cmake"
make -C "$mgba_test_tools/lua-5.4.7" macosx
env GIT_CEILING_DIRECTORIES="$mgba_test_tools" "$mgba_test_cmake" \
  -S tests/mgba -B .local/mgba-build \
  -DMGBA_SOURCE_DIR="$mgba_test_tools/mgba-0.10.5" \
  -DLUA_INCLUDE_DIR="$mgba_test_tools/lua-5.4.7/src" \
  -DLUA_LIBRARY="$mgba_test_tools/lua-5.4.7/src/liblua.a" \
  -DCMAKE_BUILD_TYPE=Release
env GIT_CEILING_DIRECTORIES="$mgba_test_tools" "$mgba_test_cmake" \
  --build .local/mgba-build --target mgba-experiment --parallel 8
```

| Comando | Resultado con ROM real |
|---|---|
| `python3 scripts/run_mgba_experiment.py boot` | 240 callbacks de frame, 188 lecturas de botones, pulsación y liberación verificadas |
| `python3 scripts/run_mgba_experiment.py prepare-oldale` | Creó `.local/test_states/oldale-before-center.ss0` mediante inputs desde el save de Ruta 101 |
| `python3 scripts/run_mgba_experiment.py oldale-center` | Dos ejecuciones idénticas de 180 frames. Oldale (`0x000A`) se confirmó en el frame 3 y el Centro (`0x0202`) en el 107 |
| `python3 scripts/run_mgba_experiment.py oldale-center --expect-map 0x0203` | `FAIL` esperado. La traza conservó el destino observado `0x0202` |

`prepare-oldale` está calibrado para el save privado de referencia y deja intacto cualquier fixture previo. El savestate generado incluye la copia de los datos del cartucho y se carga en memoria, por lo que la reproducción funciona aunque el save de juego avance. Antes de generarlo, `oldale-center` devolvió `INCONCLUSIVE`. Se comprobó el SHA-256 de la ROM y del save originales antes y después de ejecutar las pruebas.

La transición verifica en cada frame que el mapa se publica tras tres observaciones consecutivas con el mismo puntero y valor. Quedan por reproducir las falsas lecturas durante relocalizaciones y por comparar el frontend en velocidad normal y fast-forward.

Las ejecuciones de `oldale-center` tardaron entre 0,15 y 0,20 s de pared en este Mac, incluidas las copias y el orquestador. Es una medida del escenario local de 180 frames.

### Huida de combate salvaje y resultado residual

El escenario reutiliza el savestate de Oldale, camina hacia la hierba de Ruta 101, elige RUN y provoca otro encuentro tras volver al mapa. El probe existente lee las variables cada frame y emite una muestra inicial y los cambios. La prueba registra el regreso al callback del mapa y comprueba la secuencia de cambios observada para este fixture.

| Comando | Evidencia en mGBA 0.10.5 con BPEE rev. 0 |
|---|---|
| `python3 scripts/run_mgba_experiment.py wild-escape` | Dos trazas idénticas de 1.800 frames. La huida quedó registrada antes de la salida y el resultado residual se limpió durante el encuentro siguiente |
| `python3 scripts/run_mgba_experiment.py prepare-wild-escape` | Regeneró desde Oldale el estado del primer combate en el frame 940 y lo guardó en `.local/test_states/wild-escape-midbattle.ss0` |
| `python3 scripts/run_mgba_experiment.py wild-escape-midbattle` | Dos trazas idénticas de 400 frames. Muestra inicial activa en el frame 0, resultado 4 en el 68 y caída de `inBattle` en el 319 |
| `python3 scripts/run_mgba_experiment.py wild-escape --frames 1200` | `FAIL` esperado. Se leyó resultado 4 durante el combate y faltó observar la salida |
| `python3 scripts/run_mgba_experiment.py wild-escape --frames 1720` | `FAIL` esperado. Se observó el segundo inicio con resultado residual y faltó observar su limpieza |

| Frame del recorrido completo | `inBattle` | `gBattleTypeFlags` | `gBattleOutcome` | Observación |
|---:|---:|---:|---:|---|
| 366 | 1 | `0x00` | 0 | Primera activación |
| 368 | 1 | `0x04` | 0 | Aparece `BATTLE_TYPE_IS_MASTER` |
| 1008 | 1 | `0x04` | 4 | `B_OUTCOME_RAN` |
| 1259 | 0 | `0x04` | 4 | Cae el bit de combate |
| 1269 | 0 | `0x04` | 4 | Se restaura el callback del mapa |
| 1613 | 0 | `0x00` | 4 | Se reinician los flags al preparar el segundo encuentro |
| 1710 | 1 | `0x00` | 4 | Segundo inicio con resultado residual |
| 1712 | 1 | `0x04` | 4 | Se establece el flag del segundo combate |
| 1731 | 1 | `0x04` | 0 | Se limpia el resultado, 21 frames después del segundo inicio |

La fuente de referencia identifica `BattleStartClearSetData` como punto de reinicialización de `gBattleOutcome`. La prueba verifica el orden observado en este recorrido. Los 21 frames son una medición del fixture. Al iniciar el probe dentro del combate, la primera muestra se registra como `INITIAL` y el seguimiento queda parcial.

Se verificó que el SHA-256 de los originales y de los fixtures existentes se mantuvo, y que repetir la preparación deja intacto el fixture. El recorrido completo tardó 0,59–0,65 s de pared y la reproducción parcial 0,19 s, con orquestación y copias incluidas. Pasaron 61 pruebas Python, las suites Lua de ubicación y estado con Lua 5.4.7 y 5.5.1, y la regresión del escenario de Oldale.

### Victoria en el mismo encuentro salvaje

`python3 scripts/run_mgba_experiment.py wild-victory` parte del menú del mismo encuentro usado para la huida parcial. Reutiliza el estado generado por `prepare-wild-escape`, aplica inputs para elegir FIGHT y el primer movimiento, y vuelve a caminar por la hierba después de ganar. El probe de Game Context emite los cambios de las tres variables. Todos los frames de esta tabla se cuentan desde ese savestate.

| Frame | `inBattle` | `gBattleTypeFlags` | `gBattleOutcome` | Observación |
|---:|---:|---:|---:|---|
| 0 | 1 | `0x04` | 0 | Muestra inicial de un combate en curso |
| 940 | 1 | `0x04` | 1 | `B_OUTCOME_WON` |
| 987 | 0 | `0x04` | 1 | Cae el bit de combate |
| 997 | 0 | `0x04` | 1 | Se restaura el callback del mapa |
| 1496 | 0 | `0x00` | 1 | Se reinician los flags al preparar otro encuentro |
| 1593 | 1 | `0x00` | 1 | Segundo inicio con resultado residual |
| 1595 | 1 | `0x04` | 1 | Se establece el flag del segundo combate |
| 1614 | 1 | `0x04` | 0 | Se limpia el resultado, 21 frames después del segundo inicio |

En ambos recorridos, el resultado anterior permanece durante la entrada al segundo encuentro. El intervalo desde la escritura del resultado hasta la caída de `inBattle` fue de 47 frames en la victoria y de 251 en la huida. Son medidas del fixture. El cierre del ciclo debe basarse en las observaciones, pues esos intervalos varían.

Se obtuvieron dos trazas idénticas con el fixture habitual y una tercera idéntica tras regenerar el savestate en un directorio temporal. Los controles `wild-victory --frames 960` y `wild-victory --frames 1600` devolvieron `FAIL` por faltar la caída de `inBattle` y la limpieza del resultado, respectivamente. Con el fixture ausente se obtuvo `INCONCLUSIVE`. Se conservaron los hashes de la ROM, save y savestates originales.

Pasaron 61 pruebas Python, ambas suites Lua con Lua 5.4.7 y 5.5.1 y las regresiones headless `wild-escape`, `wild-escape-midbattle` y `oldale-center`. El escenario completo de 1.700 frames tardó entre 0,54 y 0,70 s de pared, incluidas las copias y la orquestación.

### Suite y matriz de cobertura del ciclo de combate

`python3 scripts/run_mgba_experiment.py battle-suite` ejecuta los escenarios headless y prepara los fixtures que falten. Parte del save de referencia de Ruta 101 cuando necesita reconstruirlos desde cero. Los fixtures existentes se reutilizan. Las copias y savestates permanecen en `.local/`.

| Escenario | Evidencia real en mGBA 0.10.5 y Emerald BPEE rev. 0 |
|---|---|
| `wild-escape`, `wild-escape-midbattle`, `wild-victory` | Huida y victoria salvaje, inicio parcial, resultado residual y limpieza en el siguiente encuentro |
| `trainer-victory` | Victoria contra Calvin en Ruta 102. Flag `0x08` en el frame 1218 con `inBattle=0`. Activación en el 1377 y flags `0x0C` en el 1380. Resultado `1` en el 3519, salida en el 4012 y regreso al mapa en el 4023 con el resultado aún presente |
| `wild-defeat` | El Pokémon del jugador llegó a 0 HP en el frame 10926. Resultado `2` en el 11105, salida en el 11466 y regreso al mapa en el 11593 con el mismo Pokémon curado físicamente |
| `wild-capture`, `wild-capture-retry` | Bolsa abierta con combate activo. Se observó una captura al primer intento y otra después de un lanzamiento fallido. La captura directa añadió el rival al equipo en el frame 1917 y escribió resultado `7` en el 1918. El caso con reintento consumió una Ball más y volvió a observar la incorporación un frame antes del resultado |
| `wild-capture-to-pc` | Captura con equipo lleno. El fixture se prepara en una copia mediante cinco registros sintéticos válidos, con claves de identidad distintas. La ROM ejecutó el lanzamiento, escribió resultado `7` en el frame 2152 y añadió el rival al PC con el equipo aún de seis |
| `battle-interruptions` | Cargar el mapa desde un combate produjo una caída del bit y recargar el combate produjo una subida. El reset de mGBA emitió callback de reset. El atajo del juego también produjo una caída sin otro callback de reset. Se confirmó un mapa estable `0x0000` en el frame 319 del arranque, antes de restaurar el callback de exploración al continuar en el 640 |

Los controles negativos de captura truncaron la observación con el Pokémon ya añadido al equipo o con la Ball consumida antes del resultado. Ambos devolvieron `FAIL`. El control negativo de interrupciones también falló al quedar antes del reinicio por botones. La regresión de Oldale conservó su caso positivo y su control de destino.

La suite aprobó 9 de 9 escenarios en 7,87 s de pared con los fixtures existentes y en 8,54 s al regenerarlos en un directorio temporal. Las trazas coincidieron y los hashes SHA-256 de la ROM, save y fixtures originales se mantuvieron. También pasaron 61 pruebas Python y ambas suites Lua con Lua 5.4.7 y 5.5.1.

La referencia `include/constants/battle.h` define los siguientes valores. En Lua con memoria simulada se probaron los 256 bytes de resultado y los 32 bits individuales de tipo. Esas pruebas verifican el transporte del valor crudo y su etiqueta diagnóstica. La columna de evidencia indica dónde se ejecutó el comportamiento del juego.

| Valor | Transición revisada en `pret/pokeemerald` | Evidencia |
|---|---|---|
| `0` | Inicialización del combate en `BattleStartClearSetData` y limpieza en varios modos | Real en encuentros consecutivos, carga de estados y resets |
| `1` | Victoria por agotar los Pokémon del rival | Real salvaje y contra entrenador |
| `2` | Derrota por agotar los Pokémon del jugador | Real salvaje con whiteout. También revisada la lógica de derrota en combate de entrenador y enlace |
| `3` | Empate cuando se combinan las condiciones de victoria y derrota, y resolución por enlace | Fuente y Lua sintético. Falta un fixture de empate |
| `4` | Huida del jugador o determinados objetos. Una huida fallida sigue dentro del combate | Real para huida salvaje. Fuente para fallo de huida y objetos |
| `5` | Teleport del jugador. La interrupción de una repetición también utiliza este valor | Fuente y Lua sintético. Faltan fixtures de Teleport y repetición |
| `6` | El rival huye mediante su acción de escape | Fuente y Lua sintético. Faltan encuentros que permitan observarlo |
| `7` | Captura con entrega al equipo o al PC. El tutorial de Wally escribe el mismo valor por su propio camino de script | Real para captura directa, tras un fallo y con envío al PC. Tutorial revisado en fuente |
| `8` | El último lanzamiento Safari falla y quedan cero Balls de Safari | Fuente y Lua sintético. Falta un fixture de Safari |
| `9` | En Frontier y Trainer Hill el camino de huida puede reasignar `4` a abandono | Fuente y Lua sintético. Faltan fixtures de esas instalaciones |
| `10` | Teleport del rival | Fuente y Lua sintético. Falta un encuentro con Teleport del rival |
| `0x80` | Modificador de huida por enlace. Se combina con victoria, derrota o empate y puede limpiarse antes de la salida | Fuente y Lua sintético. Falta una sesión enlazada reproducible |
| Otros bytes | El probe conserva el valor y etiqueta como desconocida la base sin nombre | Lua sintético exhaustivo |

El inventario de tipos se revisó por familias. Se observaron en ROM salvaje simple y entrenador simple, incluidas sus combinaciones con `IS_MASTER`. La fuente también cubre dobles, dos oponentes y compañeros, enlace y multijugador, grabaciones, primer combate y tutorial de Wally, Safari y errantes, instalaciones de Frontier y Trainer Hill, encuentros legendarios y Regis, e-Reader y bases secretas. Para reproducir esos modos quedan por preparar estados de progreso, accesorios o dos instancias enlazadas, según el caso. Se conserva cobertura de sus bits en memoria simulada. Quedan también por comparar los modos normal y fast-forward del frontend y la pérdida de observación en el transporte.

Una carga o reset puede producir los mismos flancos del bit que el probe usa para etiquetar cambios. La captura requiere reconciliar el resultado con el inventario en cualquiera de los dos órdenes. El caso de Wally muestra que un `7` también requiere identificar a quién se atribuye la captura.

### Lector de estado de combate

`integrations/mgba/games/emerald/battle.lua` es un lector pasivo. `new(emu)` comprueba el encabezado y el CRC32 de Emerald inglés BPEE revisión 0. El probe reutiliza la lectura cruda de sus tres variables y conserva su salida diagnóstica.

| Punto de entrada | Contrato |
|---|---|
| `update()` | Se llama una vez por frame emulado. Devuelve `battle_started` si ve una activación continua, `battle_observed` si la primera muestra de un tramo ya está en combate y `battle_exited` si observa la caída en un tramo continuo. Una discontinuidad automática puede devolver dos eventos, con `observation_interrupted` antes de una nueva observación parcial |
| `current()` | Devuelve una copia de la muestra vigente con el frame, bit de combate, flags y resultado crudo. Devuelve `nil` si la observación está interrumpida o todavía no se obtuvo una muestra válida |
| `interrupt(reason)` | Invalida el tramo actual de observación de inmediato. El integrador debe llamarlo ante resets, cargas conocidas o pérdidas de seguimiento, incluso si el contador de frames coincide |

El lector detecta saltos y retrocesos del contador y la ausencia de `callback2` durante el arranque o el soft reset observado. Un flanco posterior a una interrupción inicia un tramo nuevo. Una carga sin señal del integrador que coincida con el avance esperado del contador puede ser indistinguible de la ejecución continua. Confirmar cómo exponer ese aviso en el frontend es parte de la integración.

El código de resultado se asocia a la salida solo si se observó un cero dentro del ciclo, seguido de un valor distinto de cero que se mantuvo hasta la salida. Se conservan el resultado crudo, el último valor activo y el candidato con su frame. Un resultado residual, ausente o que cambie al salir queda sin atribuir y con el motivo explícito. Una muestra inicial a mitad de combate admite resultado si después se observa en ese tramo la secuencia completa de cero a un valor final. El lector conserva el código crudo y su asociación temporal. La clasificación especial, las capturas confirmadas, TCP, SQLite y las reglas corresponden a las fases siguientes.

`lua tests/lua/test_battle.lua` cubre los resultados residuales y cambiantes, el inicio parcial, la pérdida de continuidad, el CRC32 y las cuatro lecturas de memoria por frame válido. `battle-suite` comprueba el lector junto con el probe. Dos ejecuciones aprobaron 9 de 9 con trazas idénticas en 8,02 s y 8,00 s de pared. Los cortes antes del resultado de captura, antes de salir de la victoria y antes del soft reset conservaron los fallos esperados. También aprobaron 61 tests Python, las tres suites Lua con Lua 5.4.7 y 5.5.1, y la regresión de Oldale.

### Contexto de apertura y equipo rival

`integrations/mgba/games/emerald/encounter.lua` compone los lectores de combate y ubicación, y reutiliza el descifrado y checksum de `pokemon.lua`. El perfil BPEE revisión 0 usa `gEnemyParty` en `0x02024744`, seis registros de 100 bytes. El lector espera el bucle principal de combate, resultado limpio y flags de combate simple. Adquiere una sola muestra válida del equipo rival, con ranura, PID, OT ID, especie y nivel. Los flags `0x04` y `0x0C` distinguen los dos formatos simples verificados. La etiqueta describe los flags del motor y deja abierta la procedencia del encuentro.

`encounter.new(emu)` conserva los métodos del lector de combate. `current().encounter` devuelve una copia de la evidencia de apertura cuando hay un ciclo activo. El contexto indica `pending`, `observed`, `invalid_opponents` o `unsupported`. Un mapa válido se añade cuando el filtro confirma tres observaciones consecutivas dentro del mismo tramo y conserva su propio frame. El mapa es una observación temporal y puede faltar aunque ya se conozca el rival. Los eventos de salida o interrupción reciben el contexto que se alcanzó a observar y el lector reinicia la adquisición para el siguiente tramo.

| Evidencia en Emerald inglés BPEE rev. 0 | Resultado |
|---|---|
| Huida, victoria, derrota y captura salvaje | Un rival de Ruta 101. Se conservó su identidad inicial aunque el juego pasara por menús o por el resultado de combate |
| `trainer-team` | Tras vencer a Calvin, el segundo combate empezó con el resultado residual anterior. Al limpiar ese resultado, el lector observó en Ruta 102 los dos Wurmple de nivel 4 de Rick en ranuras separadas |
| Captura normal al equipo y al PC | PID, especie y valor numérico de OT coincidieron antes y después del traslado. La fuente crea los salvajes ordinarios con el ID del jugador y vuelve a asignarlo al entregar el Pokémon |
| `wild-capture-alternate-ot` | Se preparó un OT distinto solo en la copia de memoria del ensayo. Emerald reasignó el encabezado al ID del jugador y el inventario rechazó el registro al quedar cifrado con la clave anterior. El contexto conservó el PID y OT iniciales. Es un control de integridad con preparación sintética |
| Recarga y reinicios | El tramo anterior dejó de ser actual. Su evidencia quedó asociada a la interrupción y la nueva observación volvió a adquirir contexto parcial |

Los miembros observados corresponden al equipo rival de apertura. La ranura conserva su posición incluso si hay especies repetidas. El control de formatos especiales queda explícito como `unsupported`. Siguen pendientes dobles, enlaces, tutoriales, combates especiales y cambios de combatiente activo. La comprobación de captura con fast-forward se documenta en 3.2.5.

`lua tests/lua/test_encounter.lua` verifica que el lector espera la inicialización, rechaza un checksum inválido, conserva el OT inicial, respeta huecos del equipo y deja de leer el rival tras adquirir la muestra. Pasaron los 61 tests Python y las cuatro suites Lua con Lua 5.4.7 y 5.5.1. Dos ejecuciones de `battle-suite` aprobaron 11 de 11, con trazas idénticas, en 10,02 s y 10,67 s de pared. Los cortes antes de inicializar el equipo de Rick y antes del resultado de captura devolvieron los fallos esperados. La regresión de Oldale también pasó y los hashes de la ROM, save y savestates de referencia se conservaron.

### 3.2.4 Reconciliación de capturas con el inventario

`integrations/mgba/games/emerald/capture.lua` recibe la observación de encuentro y, cuando está disponible, una muestra de inventario validada por el coordinador de equipo y PC. Para confirmar una captura salvaje simple requiere resultado `7` atribuido al ciclo, una muestra previa sin el candidato durante el mismo tramo con resultado limpio, y una aparición compatible con el PID y la especie del rival y el OT del jugador. El hecho conserva la evidencia de combate y el frame y contenedor de la primera aparición observada. Se usa una ventana de 120 frames emulados antes del resultado y hasta 120 después de la salida. Una lectura inválida, evidencia insuficiente, un corte de continuidad o el vencimiento de la espera conservan la captura como indeterminada. Los resultados de combate conocidos distintos de `7` se devuelven sin atribuir una captura.

| Verificación | Resultado |
|---|---|
| `python3 -m unittest discover -s tests -v` | 61 aprobadas |
| Cinco suites en `tests/lua/` con Lua 5.4.7 y 5.5.1 | Aprobadas. Las muestras sintéticas ejercitan ambos órdenes, identidad, línea base, vencimiento, lecturas inválidas y discontinuidades |
| `python3 scripts/run_mgba_experiment.py battle-suite` | 11 de 11 en mGBA 0.10.5 con la ROM de referencia. Confirmó captura y reintento al equipo con aparición anterior al resultado, y captura al PC con la lectura de inventario deliberadamente diferida hasta cinco frames después de la salida |
| `wild-capture-alternate-ot` | Preparación sintética ejecutada en la ROM de referencia. El reconciliador conservó el resultado `7` y devolvió `invalid_inventory` |
| `wild-capture --frames 1917` y `oldale-center` | El corte falló como se esperaba tras la aparición en el equipo y antes del resultado. La regresión de ubicación aprobó |

El reconciliador conserva un solo candidato y recorre únicamente las muestras que recibe, sin duplicar el inventario ni programar lecturas de memoria. Dos ejecuciones completas produjeron trazas idénticas en 10,55 s y 10,13 s de pared con el runner y sus copias. Falta medir el costo de la cadencia de inventario en la integración en vivo. En el caso PC, el ensayo controla el momento en que se toma la muestra. Los formatos especiales y la atribución a zonas quedan pendientes.

### 3.2.5 Integración local de Game Context

El puente transmite los snapshots de inventario v2 y los mensajes `game_context` v3 por el mismo TCP local, con secuencias independientes por conexión. El lector de combate avanza cada frame. Se transmite el estado de combate cuando cambia, con mapa y rivales cuando son observables. La aparición necesaria para reconciliar una captura se toma de la lectura adaptativa de inventario. Cuando el equipo cambia se reutiliza su lectura al validar el PC; el PC conserva su cadencia normal de 30 frames. Los mensajes v3 se habilitan para la ROM BPEE rev. 0 verificada por CRC32.

Python valida el contexto, exige evidencia compatible para una captura y acepta hasta 4 KiB por mensaje v3. SQLite migra a `user_version=3` y guarda resultados y marcas de continuidad en `context_events`, identificados por sesión y secuencia. El inventario mantiene su checkpoint previo y el estado de combate en curso permanece en memoria. Un inventario inválido o una interrupción reinicia la comparación de snapshots con una nueva línea base. Un salto en la secuencia de contexto cierra la sesión. Se registran desconexiones y, al abrir una nueva sesión, los cierres pendientes de un receptor anterior.

| Verificación | Resultado |
|---|---|
| `python3 -m unittest discover -s tests -v` | 68 aprobadas, incluidas migración de v2, secuencias, fallos de escritura y recuperación de sesión |
| Cinco suites Lua con 5.4.7 y 5.5.1 | Todas aprobadas |
| `battle-suite` y `oldale-center` | 11 de 11 y regresión de mapa aprobada |
| `python3 scripts/run_mgba_experiment.py <escenario> --check-bridge` | 6 de 6 por TCP real en loopback con SQLite temporal. Equipo, reintento, PC, inventario inválido, victoria de entrenador e interrupciones |

La captura al equipo usó 4 mensajes v3, 1.543 bytes JSON y tres filas de contexto en SQLite, incluidas las marcas de inicio y cierre. El envío al PC usó 4 mensajes y 1.553 bytes. El escenario de interrupciones usó 16 mensajes y 4.495 bytes. Se midió tráfico de aplicación en los escenarios de referencia. Quedan pendientes las mediciones de CPU y RAM con fast-forward.

El puente cierra la conexión si falla el envío y el receptor registra el corte. La recuperación comienza en una sesión nueva, sin reproducción de eventos perdidos. mGBA 0.10.5 permite detectar el reset mediante callback y los saltos del contador por lectura. Una carga cuyo contador coincide con la continuidad esperada requiere que el código que carga el estado invoque `nuzlocke_inventory_interrupt()`. El ensayo nativo usa una carga con retroceso medible. La detección de cargas nativas que coincidan con el frame esperado y los modos de combate especiales siguen pendientes.

#### Verificación en el frontend Qt

`python3 scripts/run_mgba_frontend_check.py` abre mGBA con ROM, save, configuración y SQLite aislados en `.local/` y escucha en un puerto efímero de loopback. Usa el mismo guion de inputs de captura que `battle-suite`. En la ventana aislada, cargar `tests/mgba/frontend-check.lua` desde **Tools → Scripting**. Tras `normal done`, activar **Emulation → Fast forward** y cargar el mismo script de nuevo. Tras `fast done`, abrir **File → Load state file…** y seleccionar la copia del savestate que indica el launcher. Con `--native-only`, cargar el script una vez y usar el menú o la ranura 1 (F1) cuando aparezca `native load ready`.

El programa comprueba que ambos recorridos terminan en el mismo frame emulado y que fast-forward reduce al menos un 20 % el tiempo de pared observado. SQLite debe conservar dos capturas compatibles con la misma identidad y los límites `savestate_loaded` al repetir el script, `frame_rewind` en la carga desde el menú y `transport_closed` al terminar. Una tercera observación parcial del combate queda sin resultado.

El arranque Qt funcionó al autorizar acceso a los servicios gráficos fuera del sandbox. SQLite registró dos capturas confirmadas con la misma identidad en el frame relativo 1.958, a velocidad normal y con fast-forward. En ambas, el Pokémon apareció en el equipo en el frame absoluto 4.216 y el resultado se observó en el 4.217. La recarga desde Lua quedó como `savestate_loaded`. El launcher original terminó por tiempo de espera antes de la carga nativa, y los tiempos exactos de pared no se guardaron. Ahora el launcher conserva las marcas de tiempo a medida que avanza cada repetición.

La prueba Qt `--native-only` aprobó por separado. SQLite registró `frame_rewind` del frame 7.194 al 2.300, validó un snapshot inicial al retomar el combate parcial y conservó cero resultados de encuentro en esa sesión. El ensayo del guion en modo headless reprodujo dos capturas, el regreso al combate y los tres límites esperados en SQLite. Pasaron también 68 pruebas Python, las cinco suites Lua en 5.4.7 y 5.5.1, `battle-suite` (11 de 11) y `oldale-center`. Esta sesión requirió interacción manual con los menús de Qt.

El siguiente paso es revisar y consolidar Game Context para entregar el alcance validado antes del primer incremento del motor de reglas en 3.3.

## Game Context: criterios de finalización

- Confirmar temporalmente ubicación real y validez de mapa; no atribuir capturas a una ubicación pendiente.
- Probar inicio/fin y clasificación de combate, cuándo se reinicia outcome, si permanece residual y si menús, reset, title screen o carga de savestate interrumpen el seguimiento. Si se empieza a observar a mitad de combate, marcar parcial en vez de fabricar inicio. Diferenciar `not in battle` de partida activa.
- Conservar evidencia de encuentro y resultado incluso si no se obtiene Pokémon. Confirmar capturas con resultado explícito y aparición coherente en inventario, incluyendo party lleno y envío a PC; tratar casos especiales o desconocidos sin inventar hechos. Diferenciar regalos/intercambios/primera observación.
- Integrar solo después de validar lectores: protocolo versionado, contexto actual mínimo y eventos significativos; no escribir historial de desplazamientos ni guardar cada turno. No acoplar lecturas críticas a una actualización periódica de inventario si eso puede perder eventos. Considerar colas acotadas y señal de pérdida de seguimiento.
- Pruebas automatizadas y experimentales documentadas; no marcar completo si solo se probó memoria simulada. Pull request hacia develop y verificar que realmente se fusionó antes de crear otra rama.

## Deuda técnica y riesgos que conservar

1. Los intervalos de memoria inválida y los cortes TCP pueden ocultar hechos críticos. El receptor registra los límites observados, incluido el retroceso del contador por una carga nativa de Qt. Quedan pendientes las cargas nativas cuyo contador coincida con el esperado y la recuperación de eventos perdidos.
2. Cursor PC/guardería/liberación: ausencia no demuestra liberación. Mantener última ubicación, no confirmar sin evidencia.
3. Auditoría persistente real de fase 3.1 solo confirmó snapshot inicial; validar desmayo, cambios de ubicación, cierre/reinicio e historial en SQLite.
4. Validación de mapa filtrado en mGBA, partida activa y compatibilidad de ROM/revisión aún pendientes. Fuentes técnicas no sustituyen observación real.
5. Nivel de PC desde experiencia y curva de crecimiento; revisar datos necesarios para PvP (género, PP Ups, condiciones de restauración, formas/casos especiales) sin almacenar redundancia.
6. Medidas reales de CPU/RAM/latencia, tráfico con PC lleno y escalabilidad multijugador pendientes. No optimizar agresivamente sin medir. No prometer anti-cheat invulnerable: un cliente controlado por jugador puede manipular datos.

## Registro de avances (mantener actualizado)

- 2026-12-09: PR #6 observado como merge `265774c`; recuperadas 61 pruebas y 7 archivos de Game Context; Lua 5.5.1 y tests de ubicación OK. Catálogo: 518 mapas, 213 regiones, 61.421 B. Último probe de combate entregado; no hay log real aún. La automatización experimental se propuso como siguiente prioridad y está pendiente de decisión técnica tras inspección local.
- 2026-12-09: auditoría local completada. `45a57f6` incluye el trabajo de mapas y conserva la ascendencia de inventario. Pasaron 61 tests Python y ambas suites Lua. Se verificaron catálogo, ROM, versión de mGBA y los límites de arranque y red de esta sesión. El primer escenario experimental sigue pendiente de ejecución.
- 2026-12-09: runner mGBA 0.10.5 headless validado con Emerald BPEE revisión 0. Savestate privado de Oldale generado automáticamente. Dos trazas iguales y control negativo correcto. Sin evidencia real nueva de combate.
- 2026-12-09: huida salvaje y arranque parcial reproducidos en headless. Se observó el resultado residual durante la entrada al segundo combate y su limpieza posterior. Los controles negativos detectaron trazas incompletas.
- 2026-12-09: victoria salvaje reproducida desde el mismo menú de combate que la huida parcial. Se confirmó `B_OUTCOME_WON` y su persistencia hasta la inicialización del siguiente encuentro. Los controles negativos detectaron la ausencia de salida y de limpieza del resultado.
- 2026-12-09: suite de combate ampliada y dominio de resultados y flags auditado. Se validaron en ROM victoria de entrenador, derrota, captura con y sin reintento, envío al PC con fixture preparado y discontinuidades de savestate y reset.
- 2026-12-09: lector de combate para BPEE rev. 0 implementado. El seguimiento parcial, la atribución conservadora de resultados y la invalidación por discontinuidades se probaron con memoria simulada y con los escenarios headless.
- 2026-12-09: contexto de apertura validado con salvajes y entrenadores simples en headless. Se observó el equipo de dos Pokémon de Rick tras limpiar el resultado anterior, y se contrastó la identidad previa a la transferencia en capturas normales y en el control con OT alterado.
- 2026-12-09: reconciliación de capturas validada en headless para equipo, reintento y PC, con controles de inventario inválido y aparición sin resultado observado. La integración con el puente queda en 3.2.5.
- 2026-12-09: integración v3 de contexto y migración SQLite verificadas. Pasaron seis escenarios de mGBA por TCP de loopback y escritura en una base temporal, además de las regresiones sintéticas y headless.
- 2026-12-09: frontend Qt verificado en dos repeticiones de captura y una carga nativa con retroceso. Se confirmó la misma evidencia de captura a ambas velocidades y el regreso a una observación parcial con un inventario inicial nuevo.
