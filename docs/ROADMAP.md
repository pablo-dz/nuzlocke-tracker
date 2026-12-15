# Nuzlocke Tracker — roadmap y continuidad

Último estado verificado en la terminal del propietario (12 de diciembre de 2026): `develop` y `origin/develop` en `41f903b`, PR #19 fusionada con el commit `c4bba37` y PR #18 (`9490b87`) en su historial; árbol local limpio. El ZIP `nuzlocke-tracker-phase6.zip` tiene como comentario el hash completo `41f903b6117ae972fda2d5d96677beca32ea52d0`. Se trabaja sobre su contenido exportado, sin historial Git real ni archivos privados. La auditoría anterior de la PR #12 queda como evidencia histórica.

## Prioridades del producto

| Etapa | Objetivo | Estado |
|---|---|---|
| Núcleo Emerald | Seguimiento automático, reglas y persistencia | Implementado en los escenarios validados |
| Experiencia de uso | Inicio, configuración y salas fáciles de utilizar | Fase 5 integrada; arranque en macOS confirmado, Windows pendiente |
| Uso real | Jugar partidas y corregir los problemas observados | Prioridad actual (fase 6) |
| Pokémon X | Evaluar soporte para otro juego después de Emerald | Futuro |
| PvP | Integración con Showdown tras completar el tracker | Futuro |

La automatización del gameplay solo sirve para reducir trabajo manual en pruebas. No es un objetivo del producto ni se ampliará por rutina. Se conservan los escenarios existentes y los casos de cobertura pendientes, pero los cambios nuevos deben responder a una necesidad concreta del tracker. La validación prolongada por LAN queda aplazada hasta disponer de otro equipo.

## Próximo paso

**6.1.3 — Conectividad segura desde distintas redes.** La subfase 6.1.2 quedó validada funcionalmente en macOS según el propietario, incluido el diálogo guiado final; PR #21 fusionada (`7027995`). Arranque gráfico local validado en macOS; proxy HTTPS privado configurado por el propietario. Dirección remota para invitaciones implementada. El propietario confirmó HTTPS en macOS y Windows, arranque de Play.cmd y diagnóstico TLS con certifi; pendiente validar el canje y reconexión en Windows con la corrección. Después siguen 6.2 (partida compartida real) y 6.3 (correcciones y cierre del MVP).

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
| 3.3 | Motor de reglas Nuzlocke y progreso | Validado y fusionado en `develop` mediante la PR #8 |
| 3.3.1 | Muerte permanente a partir de desmayos observados | Validada con Emerald BPEE rev. 0 por TCP y SQLite |
| 3.3.2 | Zonas configurables y oportunidad de captura | Validada por TCP y SQLite con capturas, huidas e interrupciones en BPEE rev. 0 |
| 3.3.3 | Detección de capturas posteriores y excepción shiny | Validada en BPEE rev. 0 por TCP y SQLite |
| 3.3.4.A | Observación durable de progreso | Medalla Piedra, rebobinado y reapertura de SQLite validados en BPEE rev. 0 |
| 3.3.4.B | Límites de nivel configurables | Infracción y revisión validadas con una subida real de nivel en Emerald |
| 3.3.5 | Cláusula de duplicados | Validada con familias de Emerald, capturas confirmadas y reobservación por TCP y SQLite |
| 3.4 | Cierre del tracker local, revisión de infracciones y recuperación de sesiones | Validado con los fixtures de referencia y fusionado en `develop` mediante la PR #9 |
| 3.4.1 | Iniciar, listar y retomar partidas locales | Validado con pruebas de CLI y dos sesiones de mGBA headless por TCP y SQLite |
| 3.4.2 | Consultar inventario y progreso guardados | Validado con inventario de PC y progreso de Emerald por TCP, SQLite y CLI |
| 3.4.3 | Revisar infracciones y casos indeterminados con su evidencia | Validado con hallazgos reales de Emerald por TCP, SQLite y CLI |
| 4 | Backend, salas, jugadores, sincronización y persistencia remota | Flujo inicial validado en red privada. Despliegue público pendiente |
| 4.1 | Identidad de salas y participantes | Validado con SQLite temporal, reapertura y reintentos concurrentes |
| 4.2 | Vincular partidas locales y definir el contrato de sincronización | Validado entre dos SQLite con eventos de dos sesiones reales de mGBA |
| 4.3 | Transporte y acceso a salas | API HTTP validada en loopback con credenciales y hechos de mGBA |
| 4.4 | Cliente de sincronización y reconexión del tracker | Validado con una captura real durante una caída de la API y recuperación posterior |
| 4.5 | Inventario, progreso y decisiones compartidas | Vista por jugador validada por HTTP con datos de Emerald, incluida la ranura final de un movimiento entre cajas |
| 4.6 | Acceso seguro entre equipos y validación de salas | Validado por HTTPS con dos equipos físicos y dos partidas de Emerald |
| 5 | Interfaz del tracker y experiencia multijugador | Integrada en develop (PR #19); Windows pendiente |
| 5.1 | Vista web de una sala existente | Validada en Chrome de escritorio y a ancho móvil con la API local |
| 5.2 | Crear salas y gestionar participantes desde la interfaz | Creación, alta y acceso por enlace validados en Chrome |
| 5.3 | Inicio simplificado del tracker | Validado con inicio y reanudación en mGBA real, 176 tests Python y 10 suites Lua (memoria simulada). PR #15 fusionada (`b185f76`) |
| 5.4 | Conexión a salas mediante enlace de invitación | Flujo principal validado en macOS y sala local según el propietario; 182 tests Python aprobados. PR #16 fusionada (`92e92fd`) |
| 5.5 | Recordar credenciales de sala | Validado con llavero real en macOS y autenticación en sala local; 189 tests Python. PR #17 fusionada (`a21d696`); Windows pendiente |
| 5.6 | Configuración simplificada de reglas | 193 tests Python y arranque/reanudación del receptor local en Linux y macOS; PR #18 fusionada (`9490b87`) |
| 5.7 | Primera interfaz gráfica del jugador | 199 tests Python en Linux y macOS; flujo de ventana validado con socket simulado en Linux y con mGBA, sala local y llavero real en macOS según el propietario; PR #19 fusionada (`41f903b`) |
| 6 | Validación de extremo a extremo del tracker | Oldale → Medalla Piedra y reanudación validados con reglas activas en mGBA headless y una sala local. Recorrido largo por LAN aplazado |
| 6.1.1 | Arranque reproducible desde código fuente | 206 tests Python en Linux y macOS, arranque bajo Xvfb y confirmación manual de arranque en macOS; PR #20 fusionada (`860944c`); Windows/instalación limpia pendientes |
| 6.1.2 | Invitaciones privadas y acceso gráfico automático | Flujo inicial validado en macOS (220 tests, anfitrión, invitado, navegador y reconexión); ajuste guiado con 221 tests y Tk/HTTP en Linux, funcionamiento confirmado en macOS; PR #21 fusionada (`7027995`); Windows nativo pendiente |
| 6.1.3 | Conectividad segura desde distintas redes | En curso: HTTPS y arranque Windows confirmados; corrección TLS con 235 tests Linux; canje y reconexión Windows pendientes |
| 6.2 | Partida compartida real | Pendiente |
| 6.3 | Correcciones y cierre del MVP | Pendiente |

## Estado verificado del repositorio

- Auditoría local anterior (2026-12-12): PR #12 fusionada en `develop` como `74df28e`, con `2ac92df` (niveles del PC), `09b30b5` (traslados entre equipo y PC) y `3d36aeb` (rendimiento) en su ascendencia. [PR #12](https://github.com/pablo-dz/nuzlocke-tracker/pull/12)

- La PR #9 quedó fusionada en `develop` en `8b58324`, con `7dabd18` en su ascendencia. La fase 3.4 se inició sobre el merge `9fea94a` de la PR #8. La auditoría inicial había encontrado `feature/game-context` en `45a57f6`, sobre `develop` en `265774c`.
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
| `7` | Captura con entrega al equipo o al PC. El tutorial de Wally escribe el mismo valor por su propio camino de script | Observado en captura directa, tras un fallo, con envío al PC y durante el tutorial nativo de Wally |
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

Game Context se fusionó en `develop` mediante la PR #7 y el merge `efc20ab`. Se comprobó que `60162e9` es ancestro de `develop`.

## 3.3 Motor de reglas Nuzlocke

### 3.3.1 Muerte permanente

`python3 apps/tracker/main.py --mode inventory --run <run-id> --permadeath` activa la política para esa partida persistente. Es optativa y prospectiva. Una vez activada, sigue vigente en las siguientes sesiones aunque se omita el flag. El receptor usa el evento `POKEMON_FAINTED` de inventario v2, emitido al observar PS positivos y luego cero para la misma identidad en el equipo. Exige un canal de contexto v3 en la misma sesión para contar con señales de discontinuidad. Una muestra inicial con cero PS, un regreso desde el PC o un salto de secuencia se tratan como observaciones insuficientes.

La migración SQLite de v3 a v4 añade `permadeath_runs` y `permadeath_deaths`. Se registra una sola exclusión por identidad provisional y partida, referenciada al primer desmayo a través de `events.id`. La exclusión, el evento físico y el checkpoint se escriben en la misma transacción. La curación, la reaparición y las nuevas sesiones preservan el primer desmayo. El modo de inventario imprime `[RULE] PERMADEATH` al registrar una exclusión nueva y `TrackerStorage.get_permadeath(pokemon_id)` devuelve su evidencia. La ausencia de exclusión solo significa que el motor carece de una muerte registrada para esa identidad.

Pasaron 77 pruebas Python. Las nueve nuevas verifican activación, persistencia tras curación y reintentos, aislamiento por partida, continuidad, compatibilidad con el puente anterior, migración y rollback. Pasaron las cinco suites Lua en 5.4.7 y 5.5.1 y los 11 escenarios headless de combate. En mGBA 0.10.5, `python3 scripts/run_mgba_experiment.py wild-defeat --check-bridge` observó un desmayo en el snapshot 31 y la recuperación física en el 33. Al reabrir la base temporal se conservó la exclusión referida al primer evento, con los PS ya restaurados. El recorrido tardó 3,96 s incluyendo mGBA, TCP y SQLite. La regla añade una fila por identidad excluida y mantiene el formato de los mensajes del puente.

### 3.3.2 Zonas configurables y oportunidad de captura

`python3 apps/tracker/main.py --mode inventory --run <run-id> --capture-zones .local/capture-zones.json` establece un mapa de zonas por partida. Los IDs de mapa se escriben como números decimales del catálogo y un mapa pertenece a una única zona. La primera configuración se aplica a los eventos nuevos y se conserva al reiniciar. Volver a pasar la misma configuración es idempotente. Para usar otra distribución se configura una partida distinta.

```json
{
  "schema_version": 1,
  "game_code": "BPEE",
  "zones": [
    {"id": "route-101", "maps": [16]}
  ]
}
```

El motor proyecta el primer encuentro salvaje simple con rival observado y mapa asignado a la zona. Puede usar un combate observado desde la mitad si consigue la evidencia requerida para el resultado. SQLite conserva el estado de la oportunidad y una referencia al evento de contexto en la misma transacción. Una zona puede abarcar varios mapas y sigue teniendo una sola fila de oportunidad. La consola anuncia la primera clasificación y `TrackerStorage.get_capture_opportunities()` expone el estado y su evidencia.

| Estado | Evidencia |
|---|---|
| `captured` | Resultado de captura `7` reconciliado con el inventario |
| `failed` | Victoria `1`, derrota `2` o huida del jugador `4` en un encuentro salvaje simple |
| `indeterminate` | Resultado no admitido, captura pendiente de confirmar o interrupción que conservó el mapa del combate |
| `unobserved` | Zona configurada que aún carece de evidencia atribuible |

Un resultado posterior se conserva como hecho físico y la proyección de la zona mantiene su primera evidencia. Los mapas sin asignar, combates de entrenador y formatos especiales quedan fuera de la proyección. Un corte sin mapa observado puede ocultar un encuentro, de modo que `unobserved` expresa ausencia de evidencia atribuible. Las decisiones sobre capturas posteriores se añaden en 3.3.3.

Pasaron 90 pruebas Python, incluidas 13 nuevas para validación de mapas, agrupación, continuidad, persistencia y rollback. Pasaron las cinco suites Lua con 5.4.7 y 5.5.1 y 11 escenarios de combate headless. Seis ejecuciones de `--check-bridge` verificaron en SQLite la captura al equipo y al PC, la huida completa y parcial, el inventario inválido y la interrupción. Tardaron entre 0,24 s y 1,38 s de pared por escenario, con las copias, el emulador, TCP y SQLite. El cambio conserva los mensajes del puente y añade una consulta indexada por mapa en los hechos atribuibles.

### 3.3.3 Infracciones por capturas posteriores y excepción shiny

Una captura reconciliada en una zona agotada se registra como infracción si el nuevo combate comenzó después del cierre del primero y se observó su inicio en la misma sesión, con continuidad de combate entre ambos. Un resultado inicial indeterminado, un reinicio, un corte o una captura en otra sesión dejan la decisión indeterminada. Si ya se registró la misma identidad provisional en la zona, se conserva como reobservación. Esta identidad puede coincidir en clones, de modo que la categoría describe la evidencia disponible.

El archivo de zonas admite la opción booleana `"shiny_bonus": true`, desactivada por defecto y fija junto a los mapas de la partida. Para Emerald se aplica el XOR de las mitades de 16 bits del PID y el OT iniciales del rival con umbral inferior a 8. Los encuentros shiny con evidencia de apertura quedan fuera del cupo ordinario. Si se confirma una captura shiny, se guarda como excepción incluso cuando aún no existe una oportunidad ordinaria registrada. Las partidas configuradas con el esquema anterior conservan la política estricta.

SQLite v6 añade `capture_zone_options` y `capture_decisions`. Cada decisión se guarda junto con su evento de contexto en la misma transacción. `get_capture_decisions()` devuelve la evidencia de la captura y, cuando corresponde, la primera oportunidad. Los protocolos del puente conservan el mismo formato. La búsqueda de cortes se apoya en un índice parcial sobre eventos de interrupción.

El caso de huida y captura consecutivas reveló una lectura de equipo inválida al entrar en combate. El reconciliador permite establecer una línea base válida después de esa lectura inicial. Una invalidación posterior a la línea base sigue dejando la captura indeterminada. La continuidad del combate se evalúa a partir de sus propias marcas y la reconciliación de inventario conserva sus controles.

| Ensayo por TCP hasta SQLite | Resultado |
|---|---|
| `wild-escape-then-capture --check-bridge` | Una infracción después de huir y capturar en el siguiente combate continuo de la misma zona |
| `wild-capture-rewind --check-bridge` | Dos capturas físicas y una reobservación de la misma identidad tras rebobinar |
| `wild-capture-shiny-bonus --check-bridge` | Excepción aplicada y oportunidad ordinaria `unobserved`. Preparación sintética del PID en una instancia de prueba de la ROM real |
| `wild-capture-alternate-ot --check-bridge` y `wild-defeat --check-bridge` | El tramo con inventario inválido quedó indeterminado. La muerte permanente conservó su evidencia tras curación |

Pasaron 100 pruebas Python, cinco suites Lua en ambas versiones, `battle-suite` (11 de 11) y la regresión de Oldale. Los tres ensayos específicos de infracción, rebobinado y shiny tardaron 3,36 s, 1,44 s y 0,82 s de pared respectivamente, con las copias, el emulador, TCP y SQLite.

### 3.3.4.A Progreso de partida

El lector pasivo `progress.lua` se activa en Game Context para el perfil BPEE rev. 0. Observa `gSaveBlock1Ptr` en `0x03005D8C`, con los flags de sistema en el offset `0x137C`. El bit de obtención del starter permite comenzar a leer esa etapa de la partida. Los flags de medalla van de `0x867` a `0x86E`, y el registro del Salón de la Fama corresponde a `0x864`. La observación usa una máscara de ocho bits y un booleano. La máscara conserva qué medallas estuvieron presentes, incluso si se obtienen en otro orden.

El lector espera tres frames consecutivos en `CB2_Overworld` con el mismo puntero y los mismos bits de progreso. Cada intento válido lee el callback, el puntero antes y después y una palabra de flags. El puente añade el campo opcional `progress` a `context_state` v3 cuando hay una línea base, un cambio estable o una invalidación. El receptor guarda esas observaciones en `context_events` y `get_progress()` devuelve la última evidencia y si sigue vigente dentro de una sesión continua. Un rebobinado o un reset exige una nueva línea base. Una pérdida de flags dentro del mismo tramo se registra como regresión observada.

`python3 scripts/run_mgba_experiment.py badge-progress --check-bridge` ejecutó el script original de otorgamiento de la Medalla Piedra en una copia privada del estado de Oldale, preparando su punto de entrada en memoria de ensayo. El juego cambió el flag de la medalla y la variable de historia de Rustboro. El puente guardó las máscaras `0 → 1 → 0`, con la última como línea base tras restaurar el savestate. El ensayo tardó 0,17 s de pared e incluyó mGBA, TCP y reapertura de SQLite. La ruta completa de gimnasio y el Salón de la Fama siguen pendientes de validación experimental. El decodificado de las ocho medallas y del flag de liga se comprobó con memoria simulada.

Pasaron 104 pruebas Python, seis suites Lua con 5.4.7 y 5.5.1, 11 escenarios de combate headless y `oldale-center`. También aprobaron las siete pruebas por TCP de progreso, captura posterior, rebobinado, shiny, captura al PC, derrota e interrupciones.

### 3.3.4.B Límites de nivel configurables

La regla se activa por partida con `python3 apps/tracker/main.py --mode inventory --run <run-id> --level-caps .local/level-caps.json`. La tabla es prospectiva y permanece fija en esa partida. Cada etapa identifica la máscara exacta de medallas y el indicador del Salón de la Fama. El límite se aplica a partir del inicio de la etapa observada. Si la configuración omite la etapa o falta progreso vigente, se suspende la evaluación.

```json
{
  "schema_version": 1,
  "game_code": "BPEE",
  "stages": [
    {"badge_mask": 0, "league_cleared": false, "cap": 15},
    {"badge_mask": 1, "league_cleared": false, "cap": 18}
  ]
}
```

Una infracción requiere ver al mismo Pokémon en el equipo en dos lecturas consecutivas bajo la misma etapa, primero en el límite o por debajo y luego por encima. Encontrar a un Pokémon ya por encima, por ejemplo al entrar en la partida o salir del PC, genera una observación para revisión. El PC conserva sus datos de experiencia y la regla usa los niveles observados del equipo. Se conserva una sola revisión mientras la misma identidad sigue por encima dentro de la etapa y se interrumpe la comparación de niveles ante cortes de inventario. Un corte de contexto suspende también la etapa.

El puente invalida la etapa previa en cuanto detecta un posible cambio de flags y publica la etapa estable antes del siguiente inventario. Fuerza un snapshot v2 completo al establecer la línea base, incluso si el inventario permanece igual. Ese snapshot extra tuvo 2.158 bytes de JSON en el caso de referencia con un Pokémon en el equipo y cuatro en el PC. Los mensajes conservan los protocolos existentes. SQLite v7 añade `level_cap_stages` y `level_cap_findings`, y guarda la decisión dentro de la transacción del inventario. Las infracciones apuntan al evento de aumento de nivel y al progreso que fija el límite.

| Ensayo por TCP hasta SQLite | Resultado |
|---|---|
| `level-cap-crossing --check-bridge` | Infracción al pasar de nivel 8 a 9 con límite 8 |
| `level-cap-review --check-bridge` | Una revisión al observar el nivel 8 con límite 7. La subida posterior a nivel 9 conservó la misma revisión |
| `badge-progress`, `wild-escape-then-capture`, `wild-capture-to-pc` y `wild-defeat` con `--check-bridge` | Regresiones aprobadas de progreso, capturas y muerte permanente |

El experimento preparó el EXP inicial de un Torchic en una copia de prueba. Emerald otorgó el EXP restante y realizó la subida durante la batalla. Pasaron 114 pruebas Python, las seis suites Lua en ambas versiones, 11 escenarios de combate headless y la regresión de Oldale.

### 3.3.5 Cláusula de duplicados

La opción booleana `"dupes_clause": true` en el archivo de `--capture-zones` habilita la cláusula para la partida. Está desactivada por defecto. Al igual que las zonas y la excepción shiny, se fija al configurar la partida y se aplica a eventos nuevos. Las partidas configuradas bajo el esquema anterior conservan su política.

El catálogo reúne las 386 especies jugables de Emerald en 202 familias mediante los vínculos de su tabla evolutiva original. Los vínculos se recorren en ambos sentidos y las ramas comparten familia. El índice usa el identificador interno mínimo de cada grupo como clave estable. Se regeneró a partir de la revisión de `pret/pokeemerald` ya fijada por el catálogo y añadió 5.980 bytes al JSON. Los campos anteriores del catálogo permanecen iguales.

Cuenta la primera captura confirmada y válida de cada familia dentro de una zona configurada. Las capturas shiny permitidas también cuentan. Una muerte permanente, un traslado o una desconexión conservan la evidencia de familia. La presencia en inventario, los regalos, los starters, las capturas indeterminadas y las infracciones quedan fuera de ese registro.

El encuentro con una familia acreditada deja disponible la oportunidad de la zona. Si se confirma la captura, el tracker registra una infracción con referencia a la captura válida previa. Si reaparece la misma identidad provisional, se guarda como reobservación. La regla de duplicados consulta el historial de la partida aunque los dos encuentros pertenezcan a sesiones distintas. Con ambas cláusulas activas, la excepción shiny tiene prioridad.

SQLite v8 añade `duplicate_clause_runs`, `capture_family_claims` y `capture_duplicate_evidence`. La familia, la decisión y su evidencia se guardan en la transacción del evento. Se conserva una referencia a la primera captura válida por familia y partida. El puente sigue usando los mismos mensajes.

Pasaron 123 pruebas Python, seis suites Lua en ambas versiones, 11 escenarios de combate headless y la regresión de Oldale. Los casos sintéticos verificaron ramas evolutivas, huidas, una segunda zona con oportunidad libre, Pokémon fallecidos, prioridad shiny, migración y rollback. Por TCP hasta SQLite, `wild-duplicate-capture --check-bridge` confirmó la infracción con un segundo ejemplar de PID preparado en una copia de prueba. `wild-duplicate-rewind --check-bridge` confirmó una reobservación tras repetir el mismo ejemplar. También pasaron por TCP las regresiones de shiny, límite de nivel, captura posterior y muerte permanente.

La configuración inicial de una partida aplica juntas las zonas y cláusulas, la muerte permanente y los límites de nivel. Si una opción entra en conflicto con la política guardada, SQLite revierte el conjunto de cambios. La prueba de CLI verifica esta recuperación.

La revisión de entrega comprobó 124 pruebas Python, las seis suites Lua en 5.4.7 y 5.5.1, los 11 escenarios headless de combate, la regresión de Oldale y los 17 escenarios por TCP y SQLite. El catálogo se regeneró con resultado idéntico.

## 3.4 Tracker local

### 3.4.1 Inicio y reanudación de partidas

`--start` crea una partida de inventario con sus reglas iniciales en una transacción. `--list-runs` lee los metadatos de partidas y checkpoints en modo de solo lectura. `--resume` abre una partida existente y recupera la política de SQLite. Al arrancar se muestra el último snapshot guardado y se espera una lectura nueva de mGBA. El identificador local selecciona el historial y la política. El jugador debe abrir el save que corresponde a ese identificador.

El listado y el resumen consultan metadatos y conteos sin reconstruir el inventario. El seguimiento mantiene los mismos mensajes TCP, la misma frecuencia de lectura y el esquema SQLite v8. Si el receptor no puede abrir el puerto después de crear la partida, esta queda registrada y se puede retomar con `--resume`.

Pasaron 130 pruebas Python, seis suites Lua en 5.4.7 y 5.5.1, los 11 escenarios headless de combate y la regresión de Oldale. `wild-capture-resume --check-bridge` ejecutó la misma captura en dos procesos headless de mGBA 0.10.5 con Emerald BPEE rev. 0. El receptor cerró y reabrió SQLite entre conexiones. La segunda captura quedó como reobservación por la cláusula de duplicados, referenció la primera sesión y conservó la oportunidad y su evidencia originales. El checkpoint pasó a la segunda sesión. También pasaron por TCP las regresiones de rebobinado, duplicados, derrota y medalla. La prueba cubre la reapertura entre desconexiones limpias. Los hechos ocurridos sin conexión quedan fuera de la observación.

### 3.4.2 Consulta local de inventario y progreso

`python3 apps/tracker/main.py --inspect emerald-test` consulta una sola vista de SQLite en modo de solo lectura. Muestra el equipo y el PC por ranura según el último snapshot, y separa las identidades ausentes con su última ubicación y fecha observadas. El progreso guardado incluye su propia fecha, la máscara y el número de medallas y el estado de la liga. Un snapshot v1 indica que el PC quedó sin observar. La consulta admite bases anteriores sin ejecutar migraciones. El nivel de los Pokémon del PC sigue pendiente de cálculo por curva de crecimiento.

Pasaron 134 pruebas Python y las seis suites Lua en 5.4.7 y 5.5.1. Los casos sintéticos verifican datos legados, partidas vacías y consultas que coinciden con escrituras del receptor. En mGBA 0.10.5 con Emerald BPEE rev. 0, `wild-capture-to-pc --check-bridge` verificó la identidad y la ranura de una captura usando la CLI sobre la base temporal. `badge-progress --check-bridge` verificó una medalla, el retroceso y la lectura posterior del estado guardado por la CLI. `wild-capture-resume --check-bridge` pasó como regresión.

`oldale-center` pasó y `battle-suite` aprobó 10 de 11. En `wild-escape` el combate apareció después de los inputs programados para huir. La misma traza falló al repetir el escenario con el runner de `HEAD`, fuera de la ruta del receptor y de `--inspect`. Queda pendiente estabilizar el guion de huida frente a variaciones en el frame de inicio del combate.

Con un equipo y un PC sintéticos de 426 Pokémon observados, la consulta y el formato a un búfer en memoria tardaron una mediana de 3,07 ms en 20 ejecuciones. `tracemalloc` registró 1269 KiB de pico de asignaciones Python en una ejecución aparte. Se usaron la conexión abierta y el catálogo precargado. La medición excluye el arranque del proceso, la salida en terminal y la memoria nativa de SQLite.

### 3.4.3 Revisión de infracciones y casos indeterminados

`python3 apps/tracker/main.py --review emerald-test` consulta en modo de solo lectura las exclusiones por muerte permanente, las decisiones de captura, las primeras oportunidades indeterminadas y los hallazgos por límite de nivel. Muestra la identidad o zona y las referencias durables a eventos, sesiones y secuencias. Las decisiones de captura pueden citar la primera oportunidad o la captura que acreditó a la familia. Los límites muestran la etapa y el evento de subida cuando la evidencia respalda una infracción. Se leen los hallazgos de la partida en una transacción, sin reconstruir el inventario ni volver a evaluar las reglas. Las partidas guardadas en esquemas anteriores conservan los hallazgos disponibles en su versión.

Pasaron 136 pruebas Python y las seis suites Lua en 5.4.7 y 5.5.1. Siete escenarios de Emerald BPEE rev. 0 verificaron la consulta por TCP, SQLite y CLI. La subida real de 8 a 9 con límite 8 produjo una infracción y la observación inicial de nivel 8 con límite 7 produjo un caso para revisión. También se verificaron una interrupción, una captura sin transferencia atribuible, un desmayo seguido de curación, una captura duplicada y una reobservación tras reanudar. El guion de niveles espera el inicio real del combate antes de introducir los ataques.

`oldale-center` pasó y en esa primera revisión la suite de combate dio 10 de 11 debido a `wild-escape`.

### Validación de entrega local

Los guiones de `wild-escape` y `wild-escape-then-capture` programan los comandos de combate desde el frame de entrada observado. La caminata para buscar un segundo encuentro empieza después de detectar el regreso al mapa. El escenario completo conserva las aserciones del resultado residual y su limpieza al entrar al segundo combate. El código de producción del tracker queda fuera del ajuste del guion.

Pasaron 136 pruebas Python, seis suites en cada versión de Lua (5.4.7 y 5.5.1), `battle-suite` con 11 de 11, `oldale-center` y los 18 escenarios por TCP y SQLite. En cuatro ensayos adicionales con retrasos controlados en la caminata, la huida y el siguiente ciclo pasaron con primeras entradas entre los frames 426 y 1727. El control negativo `wild-escape --frames 2300` devolvió `FAIL` tras la huida, antes de observar el segundo encuentro.

La validación usa los savestates privados ya preparados. `prepare-wild-escape` quedó inconcluso en una salida aislada porque el límite fijo de 940 frames se alcanzó antes del combate. La regeneración del fixture de referencia en un entorno nuevo queda pendiente. La PR #9 integró la fase 3.4 en `develop`.

## 4 Backend de salas

### 4.1 Identidad de salas y participantes

`apps/rooms/storage.py` permite crear una sala, registrar a su propietario, agregar participantes y recuperar la lista al reabrir la base. Cada pareja sala–jugador tiene un único espacio reservado para una partida. Los UUID identifican salas y jugadores, y los nombres sirven para mostrarlos. La misma identidad puede participar en varias salas sin que se mezclen sus registros.

El almacén usa un SQLite propio. Una transacción registra la sala y su propietario, y una clave compuesta evita participantes duplicados. Los reintentos con los mismos UUID y datos devuelven el registro original. Los intentos de reutilizar un UUID con otros datos producen un error. Cada sala ocupa una fila y cada participante otra. Las consultas de miembros se limitan a la sala solicitada.

Pasaron 142 pruebas Python y seis suites Lua en cada una de las dos versiones habituales. Seis pruebas Python nuevas verificaron reapertura, aislamiento entre salas, conflictos, rollback, cuatro reintentos concurrentes y rechazo de una base del tracker local. La prueba de concurrencia pasó en 30 repeticiones adicionales. Las pruebas de salas usan datos sintéticos con SQLite real.

### 4.2 Vinculación y sincronización

Una partida inscrita obtiene un UUID independiente de su nombre local. Se vincula al espacio de un jugador en la sala. El receptor acepta lotes v1 de hasta 64 hechos durables de inventario y contexto a partir del último cursor confirmado. Un reintento idéntico devuelve el cursor confirmado. Si cambia un hecho ya aceptado o el lote parte de una posición desconocida, se rechaza sin avanzar. El cursor de sala y la continuidad del emulador tienen registros independientes.

Pasaron 147 pruebas Python, incluidas cinco nuevas de migración, aislamiento, reanudación, saltos de cursor y rollback, y las seis suites Lua en cada versión habitual. `wild-capture-resume --check-bridge` envió hechos de dos sesiones reales de Emerald a una base temporal de sala y verificó un reintento después de reabrirla. La sala conservó las dos sesiones de captura y sus respectivos cortes de transporte local. También pasaron las regresiones de captura al PC, progreso y derrota por TCP.

En una prueba sintética de 16 lotes de 64 cortes, leer el diario, serializar el lote y guardarlo en la base de sala llevó una mediana de 1,49 ms por lote. El JSON compacto midió una mediana de 16.809 bytes por lote, sin tráfico de red. En el tracker, el diario contiene referencias y solo agrega filas para partidas inscritas.

### 4.3 Transporte y acceso a salas

El módulo `apps.rooms.server` expone una API HTTP en `127.0.0.1`. Cada jugador se identifica con una credencial emitida localmente. Solo los miembros pueden consultar una sala y sus eventos, y solo el propietario puede agregar jugadores. Los vínculos y los lotes se escriben en el espacio del jugador que presenta la credencial. El esquema de salas v3 guarda las huellas de los tokens y permite rotarlos sin cambiar la identidad o las partidas asociadas.

Pasaron 151 pruebas Python y seis suites Lua en ambas versiones habituales. Cuatro pruebas nuevas cruzaron el protocolo HTTP y comprobaron permisos, escrituras por jugador, reintentos, rotación, límite de tamaño y migración. En `wild-capture-resume --check-bridge`, el servicio local rechazó el lote de un jugador ajeno y aceptó el reintento autorizado tras reiniciar. Los eventos de dos sesiones reales de Emerald llegaron a la base de sala mediante HTTP. También pasaron captura al PC, progreso y derrota por TCP.

### 4.4 Cliente de sincronización y reconexión

`--start` y `--resume` aceptan `--room UUID` para activar el cliente del tracker. El cliente abre SQLite en modo de solo lectura desde un hilo separado. Envía los lotes del diario y, al reconectar, vuelve a consultar el cursor confirmado por la sala. En reposo consulta el diario cada 0,5 s sin enviar peticiones HTTP. Si la API falla, los reintentos se espacian hasta un máximo de 15 s. La captura de mGBA sigue guardando en la base local durante todo el corte.

Pasaron 155 pruebas Python y las seis suites Lua en ambas versiones habituales. Las pruebas nuevas verificaron ambas opciones de la CLI, una credencial ausente, una respuesta truncada y un acuse perdido después de confirmar una transacción. `wild-capture-resume --check-bridge` registró una segunda captura con el servicio detenido, observó el fallo HTTP real y verificó la recuperación de todos los eventos tras reiniciarlo. También pasaron las regresiones por TCP de captura al PC, progreso y derrota.

### 4.5 Inventario, progreso y decisiones compartidas

Cada miembro puede consultar por HTTP la última observación que publicó otro jugador de su sala. Incluye las especies y ranuras del equipo y el PC, el conteo de Pokémon con ubicación desconocida, las medallas, el estado de la Liga y hasta 16 hallazgos recientes por categoría. Los hallazgos conservan sus referencias al diario. Se indica si hay más resultados y el historial completo se conserva en el tracker local. El inventario y el progreso llevan la fecha de observación y la sala registra aparte cuándo recibió la vista.

El cliente publica una vista compacta cuando el cursor de evidencia está confirmado y detecta un cambio en el diario o el último snapshot. Las comprobaciones de publicación se espacian dos segundos. El esquema de salas v4 conserva una sola vista por jugador, acepta reintentos idénticos y rechaza revisiones anteriores.

Pasaron 159 pruebas Python y seis suites en cada versión de Lua. Con Emerald real, `wild-capture-resume --check-bridge` verificó el equipo, el PC, el progreso y una decisión de reobservación enlazada a la captura anterior tras una caída del servicio. También pasaron captura al PC, progreso, cruce del límite de nivel y derrota por TCP. Con 426 Pokémon sintéticos y ningún hallazgo, el JSON compacto ocupó 48.200 bytes. Leerlo y serializarlo tomó una mediana de 2,33 ms en 20 ejecuciones locales.

### 4.6 Acceso seguro entre equipos

La API publica `GET /` y `GET /health` para verificar que responde. La información de las salas conserva el acceso por credencial. El servidor acepta HTTPS en una interfaz privada específica con un certificado y su clave. El cliente comprueba la confianza en el certificado y el nombre o la IP del servicio. HTTP sigue disponible en loopback para desarrollo local.

Pasaron 161 pruebas Python y seis suites en cada versión de Lua. `scripts/check_rooms_tls.py` validó dos trackers con bases y credenciales independientes mediante HTTPS en la misma máquina. Cada jugador consultó el progreso publicado por el otro. También se verificó el rechazo de un certificado sin confianza y el rechazo de una IP ausente del certificado. `wild-capture-resume --check-bridge` pasó como regresión de Emerald y la vista de sala. La guía explica cómo repetirlo en una LAN privada. La prueba en dos equipos físicos se completó después, durante la validación del flujo de salas.

## 5 Interfaz de salas

### 5.1 Vista web de una sala existente

El servidor publica `/dashboard`. La página abre una sala con el UUID y el token de un miembro. Permite elegir un jugador y consultar su equipo, PC, medallas y decisiones recientes con sus referencias. Distingue la fecha observada de la fecha de publicación y muestra la última observación si se pierde la conexión. Se conserva el token solo en la memoria de la pestaña. La vista del jugador seleccionado se consulta cada cuatro segundos con la pestaña visible. El listado de participantes se carga al entrar.

Pasaron 162 pruebas Python. Chrome verificó el ingreso, las pestañas de equipo, PC y reglas, el cambio a un jugador sin publicaciones, el ancho móvil y el borrado del token al salir. La prueba del navegador usó una sala temporal con datos sintéticos. Por separado, `wild-capture-resume --check-bridge` verificó que los hechos de Emerald siguieran llegando a la misma API que consulta el panel.

### 5.2 Gestión de salas desde la interfaz

El panel permite crear una sala con el token del jugador, agregar participantes desde la cuenta propietaria y compartir un enlace que contiene el UUID de la sala. El invitado entra con su propio token. La emisión de credenciales se hace desde la CLI local. El panel actualiza la lista después de agregar a alguien y permite recargarla manualmente.

Pasaron 162 pruebas Python y la validación de sintaxis del JavaScript. Chrome creó una sala, agregó un jugador y entró desde el enlace como invitado. La prueba simuló perder la confirmación de creación después de guardarla y verificó que el reintento dejó exactamente una sala. El invitado vio la sala con su identidad y sin el control de alta de participantes.

### Validación con dos equipos físicos

El 11 de diciembre de 2026, el anfitrión publicó una captura de Emerald en una sala HTTPS. Desde el segundo ordenador, el invitado leyó ese inventario, vinculó su propia partida y publicó eventos y vistas de mGBA. El anfitrión consultó con su propia credencial el inventario y progreso del invitado y recibió HTTP 200. En la comprobación se registraron dos orígenes independientes y 15 hechos guardados, con inventario de equipo y PC separado por jugador.

La primera conexión falló tras un cambio de IP del anfitrión. Actualizar el certificado, la dirección del servidor y el paquete del invitado recuperó el acceso sin cambiar la sala ni sus credenciales. La fase 6 queda para comprobar sesiones prolongadas, cortes y reanudación en dos equipos durante una partida real.

### Prueba de recuperación en dos equipos

El 11 de diciembre de 2026, se apagó durante 45 segundos el servicio HTTPS de la sala de prueba. El anfitrión guardó una captura durante el corte y publicó cinco eventos al restablecer la API. Su cursor pasó de 11 a 16 y el reenvío del mismo lote conservó el cursor. El invitado, cuyo primer registro precedió al corte por casi ocho minutos, se reconectó por HTTPS y publicó un evento de cierre del puente de mGBA que se había guardado durante el corte. Su cursor pasó de 50 a 51. La base conservó las dos fuentes por separado y sin duplicados entre los eventos recuperados.

Al reconectar en la primera prueba, el invitado volvió a publicar primero su última vista anterior al corte. Con el servicio ya activo, recargó el script de mGBA y la sala recibió una inicialización nueva, una observación de progreso y un snapshot de inventario en el cursor 54. El ensayo local `wild-capture-resume --check-bridge` también aprobó.

En la segunda prueba, ambos equipos mantuvieron el seguimiento durante un corte de 90 segundos. El anfitrión guardó una captura de prueba y publicó cinco eventos al volver la API, con avance del cursor de 21 a 26. El invitado guardó una captura real, un desmayo y una subida de nivel, entre otros hechos, y publicó los 15 eventos del corte, con avance de 54 a 69. Ambas capturas quedaron en el inventario compartido de sus jugadores. Se verificó el reintento idéntico del anfitrión y la ausencia de duplicados entre los eventos recuperados. Los intervalos de inventario inválido del invitado también se conservaron como eventos. Sigue pendiente un recorrido prolongado que abarque varias etapas de una partida.

### Validación automatizada de progreso y reapertura

El 11 de diciembre de 2026, `badge-progression --check-bridge` ejecutó los tramos de entrega de medallas de Roxanne y Brawly en Emerald BPEE rev. 0. La primera conexión registró en SQLite las máscaras `0 → 1 → 3`. Después de guardar un checkpoint temporal, reabrir el emulador y reanudar la partida local, la segunda conexión registró `3` una vez como nueva observación. Otro miembro de la sala aislada comprobó que la API entregaba el mismo historial que el tracker y que la última vista apuntaba al evento correcto en cada sesión. El cursor de la sala avanzó de 8 a 12.

La prueba procesó 7.200 frames en unos 4,4 segundos de tiempo real. Los tramos de 600 frames con inventario estable no enviaron snapshots adicionales tras la estabilización. Esta medición corresponde a un inventario pequeño y una conexión local. El control sin entrega de la segunda medalla falló como se esperaba. También pasaron las regresiones `badge-progress` y `wild-capture-resume` con el puente, las 162 pruebas Python y seis suites en cada versión de Lua.

La prueba usa una partida en una máquina, scripts de entrega de la ROM y una sala HTTP de loopback. Queda pendiente jugar una sesión prolongada entre los dos equipos físicos y comprobar capturas, reglas y progreso durante el recorrido normal y tras reabrir la misma partida.

### Punto de partida del recorrido entre equipos

Se retomó la misma sala piloto por HTTPS. Antes de comenzar el recorrido, el anfitrión tenía cursor 26 y el invitado cursor 72. Las dos vistas coincidían con sus respectivos cursores y mostraban cero medallas. Se guardó una referencia local del historial de ambos jugadores para comparar los eventos nuevos tras jugar y reabrir. El receptor del anfitrión quedó conectado a la sala a la espera de mGBA. La partida piloto del anfitrión tiene las reglas configurables desactivadas, así que los hallazgos de esas reglas requieren evidencia de una partida que las tenga activadas.

Durante el juego en los dos equipos, los cursores avanzaron de 26 a 81 y de 72 a 158. Se verificaron dos capturas nuevas del anfitrión y una del invitado. Las tres quedaron confirmadas y visibles en sus respectivos inventarios. El historial previo permaneció intacto y las vistas alcanzaron sus cursores. Ambos trackers también registraron intervalos de inventario inválido durante la sesión. Las vistas todavía mostraban cero medallas. Siguen pendientes un cambio de etapa durante el juego normal y una reapertura controlada posterior.

El invitado consiguió la Medalla Piedra durante el juego normal. La sala guardó el cambio a máscara `1` en la posición 342. Después registró el cierre de la conexión con mGBA en la posición 343 y la vista conservó la última medalla observada. El anfitrión seguía conectado y su vista conservó cero medallas en el cursor 266. Se guardó una referencia del historial y las identidades del inventario de cada jugador antes de reabrir.

Al reabrir la partida del invitado, la sala recibió tres eventos nuevos y avanzó de 343 a 346. El último evento volvió a observar la Medalla Piedra en una sesión nueva y la vista apuntó a ese evento. Se verificaron la identidad persistente de la partida, los cinco Pokémon del inventario y el historial previo completo. La vista del anfitrión se mantuvo en el cursor 266 con cero medallas. Entre la verificación de capturas y la primera medalla, se registraron 80 intervalos de inventario inválido en el anfitrión y 77 en el invitado. Queda por determinar su causa y comprobar si coinciden con pérdidas de observación relevantes.

### Diagnóstico de lecturas transitorias del equipo

En el tramo de la sala piloto, los 157 avisos de inventario inválido estuvieron seguidos por una inicialización nueva. Los 32 resultados de encuentro del tramo abarcaron al menos uno de esos avisos. Treinta se clasificaron como `not_capture` y dos quedaron indeterminados por falta de evidencia del encuentro. Los mensajes históricos guardan el frame del aviso y carecen del detalle del lector, así que la causa de cada intervalo y la relación con esos dos resultados siguen abiertas.

En mGBA headless, una traza pasiva sobre copias privadas reprodujo cinco lecturas con checksum inválido, repartidas entre huida, victoria de entrenador y cruce de límite de nivel. Cada una se recuperó en el siguiente frame. Tres muestras contenían las 12 palabras del frame anterior en claro. Otra mezclaba seis palabras cifradas con seis en claro. La quinta coincidía con 11 palabras previas en claro y el checksum de sus datos en claro era válido. Esto coincide con el descifrado y recifrado en memoria de Emerald. El bridge ahora escribe el motivo concreto en el log de mGBA. El protocolo y la escritura en SQLite siguen iguales.

Pasaron 162 pruebas Python, seis suites por versión de Lua y siete escenarios de ROM con TCP y SQLite. El control `wild-capture-alternate-ot` conservó el resultado indeterminado cuando la lectura falló en el tramo de captura. El test sintético de inventario inválido confirma que un Pokémon observado con 0 PS después de un corte queda en el inventario, sin atribuir un desmayo al intervalo perdido. El siguiente paso es evaluar una lectura coherente en los frames transitorios que mantenga el rechazo de las estructuras parciales y los cortes reales.

### Recuperación de lecturas del equipo

En el puente compatible con Emerald BPEE rev. 0, el lector conserva la última estructura cifrada validada por slot, con un máximo de seis referencias. Si falla el checksum al descifrar, exige que la identidad, el checksum almacenado y los 48 bytes en claro coincidan exactamente con la referencia. Los PS, el nivel y las estadísticas siguen leyéndose del frame actual. Una lectura inválida o una discontinuidad detectada descarta la referencia. El lector del PC y el de oponentes conservan su validación anterior.

La huida pasó de dos avisos de inventario inválido a cero y de cinco snapshots a tres. El cruce del límite de nivel pasó de un aviso a cero y de nueve snapshots a ocho, y conservó el registro de infracción. La victoria de entrenador mantuvo dos avisos y nueve snapshots. El control de captura con OT alterado siguió indeterminado y las interrupciones de mGBA conservaron sus avisos. Pasaron nueve escenarios de ROM con TCP y SQLite, 162 pruebas Python y siete suites en cada versión de Lua. La comparación midió snapshots, no el coste de CPU ni la latencia en LAN.

Queda comprobar la frecuencia de avisos y las decisiones de reglas con esta versión en el piloto entre dos equipos.

### Reglas compartidas y preparación del piloto actualizado

`level-cap-crossing`, `wild-defeat` y `wild-escape-then-capture` con `--check-bridge` validaron tres decisiones producidas por Emerald en salas temporales. Un segundo miembro consultó la infracción de nivel 8→9, la exclusión que siguió vigente después de curar al Pokémon y la captura después de huir del primer encuentro de la zona. Las vistas coincidieron con SQLite y las referencias de cada decisión apuntaron al evento correspondiente en el historial sincronizado. Las pruebas se ejecutaron en HTTP de loopback. La regresión HTTPS de dos trackers, las 162 pruebas Python y siete suites por versión de Lua también pasaron.

Para el piloto físico, se registraron los cursores iniciales 266 y 346 y una huella del historial de cada jugador. El paquete local de actualización contiene solo cuatro archivos Lua y permite reanudar ambas partidas con el lector nuevo. La frecuencia de avisos durante el juego normal todavía requiere combates observados con esta versión. Las partidas existentes del piloto dejan las reglas desactivadas.

### Comparación del lector en dos equipos

Tras reabrir mGBA con el lector actualizado, el anfitrión publicó nueve resultados de combate y ocho avisos de inventario inválido. El invitado publicó ocho resultados y once avisos. En los tramos anteriores hubo 17 resultados y 80 avisos del anfitrión, y 15 resultados y 77 avisos del invitado. Al cruzar los frames por sesión, 142 avisos del tramo anterior y 18 del nuevo coincidieron con un combate observado. Eso equivale a 4,44 y 1,06 avisos por combate, respectivamente. Son tramos de juego normal con combates distintos y duraciones que pueden variar.

Los cursores avanzaron de 266 a 298 y de 346 a 382. Se comprobó que cada vista alcanzó su cursor, conservó su historial previo y volvió a observar sus medallas en una sesión nueva. El tramo actualizado también registró subidas de nivel en ambos equipos y un desmayo en el invitado. Quedan pendientes otro cambio de etapa y una decisión de reglas en una partida compartida con las reglas activadas.

### Regla de nivel y dos medallas en la misma partida

La primera versión de `rules-progression --check-bridge` partió de una copia del checkpoint de Oldale con el Pokémon preparado a un punto de experiencia del nivel 9. La victoria en Emerald completó el aumento de nivel. Los límites de prueba se configuraron en 8, 9 y 10 para las máscaras de medallas `0`, `1` y `3`. Los scripts nativos de Roxanne y Brawly otorgaron las medallas Piedra y Puño en la misma conexión de mGBA.

La sala temporal y la sala separada del piloto HTTPS publicaron la misma infracción de nivel 8→9. La evidencia siguió vinculada a la etapa sin medallas después de que el progreso avanzara a la segunda medalla. En el piloto la vista alcanzó el cursor 10 y una consulta autenticada con el token del invitado recuperó la misma vista y los mismos hechos desde el anfitrión. Chrome automatizado confirmó que el invitado veía ambas medallas y la infracción en el panel. El vínculo y el cursor de la partida original del anfitrión se conservaron.

Pasaron las 162 pruebas Python, siete suites en cada versión de Lua y las regresiones `badge-progress`, `badge-progression` y `level-cap-crossing` con el puente. El escenario se salta los combates de gimnasio. Queda pendiente observar esas transiciones y las reglas durante un recorrido normal con reglas activas.

### Partida jugable con reglas activadas

Se preparó una copia privada del guardado del anfitrión con nombre propio, una base de tracker separada y la sala «Partida piloto con reglas». Se activó muerte permanente y se fijaron límites de prueba de nivel 8 sin medallas y nivel 19 con la Medalla Piedra. El arranque de control en mGBA confirmó el inicio en Ruta 101 con un Pokémon de nivel 8 en el equipo. La sala recibió inventario y progreso hasta el cursor 4, con cero medallas y sin decisiones registradas todavía.

La Mac cambió de IP durante la preparación. El tracker nuevo sincroniza con un servidor HTTPS de loopback que usa la base de salas existente. Esto permite jugar desde el anfitrión y conservar el historial de la nueva sala. La consulta desde el segundo equipo queda pendiente de probar en la LAN. También quedan pendientes el aumento de nivel y la medalla durante el juego normal.

### Entrenamiento automatizado con experiencia normal

La sesión manual no se conectó al receptor. Para evitar repetirla a mano, `natural-level-crossing --check-bridge` parte del checkpoint privado de Oldale y juega con entradas automatizadas. El Pokémon subió del nivel 8 al 9 tras cinco victorias en Ruta 101 sin ajustar la experiencia inicial. SQLite registró una infracción de límite 8 ligada al evento de nivel y otro miembro pudo consultarla en una sala temporal.

`rules-progression --check-bridge` ahora reutiliza ese entrenamiento y ejecuta después las dos entregas nativas de medallas. La infracción permaneció asociada a la etapa sin medallas en la vista compartida. Pasaron los dos escenarios nuevos o ampliados, las regresiones `level-cap-crossing` y `badge-progression`, los once replays de `battle-suite`, las 162 pruebas Python y siete suites por versión de Lua. El control que detuvo el entrenamiento a los 4.000 frames falló como se esperaba. La partida manual se mantuvo separada. La prueba automatiza los combates de entrenamiento y aún omite los combates de gimnasio.

### Combate completo contra Roxanne

`python3 scripts/run_mgba_experiment.py roxanne-gym --check-bridge` parte de una copia del checkpoint privado de Oldale. La preparación de prueba sitúa al jugador frente a Roxanne con un Swampert de nivel 8 y Surf. Después de conectar el puente, el ensayo usa solo botones. Conserva la experiencia inicial, juega contra ambos Geodude y Nosepass y avanza el diálogo hasta que Emerald registra la victoria y entrega la Medalla Piedra y la MT.

El tracker registró el aumento de nivel 8→9 durante el combate. Otro miembro de la sala temporal verificó que la infracción seguía asociada a la etapa sin medallas. Después de la entrega, la observación inicial de nivel 12 con el nuevo tope de prueba 10 generó una revisión. El control de 10.400 frames ganó el combate y falló como se esperaba al terminar antes de la entrega de la medalla.

El escenario ejecutó 15.500 frames en 5,39 segundos de tiempo real con el puente y la sala local. También pasaron `natural-level-crossing`, `rules-progression`, `badge-progress` y `badge-progression` con el puente, las 162 pruebas Python y siete suites en cada versión de Lua. El trayecto previo a Rustboro y una sesión con reglas activas en la LAN siguen fuera de esta comprobación.

### Publicación de Roxanne en el servidor piloto

Se ejecutó el combate una vez más en una sala separada del servidor piloto. La sincronización empezó antes de conectar mGBA. Un cliente con la credencial del invitado observó por HTTPS el paso de cero a una medalla durante la repetición y consultó el mismo historial que SQLite hasta el cursor 20. Chrome automatizado confirmó que el panel mostraba la Medalla Piedra, la infracción de nivel 9 con límite 8 y la revisión de nivel 12 con límite 10.

La publicación y la consulta anterior se ejecutaron desde la Mac anfitriona. La sala conserva la evidencia para que el segundo equipo pueda abrir el panel cuando esté disponible. La prueba física del acceso desde ese equipo sigue pendiente.

### Rendimiento con el PC lleno

`python3 scripts/benchmark_mgba_inventory.py` mide el puente de producción, el receptor TCP, SQLite y una sala temporal en loopback. Usa una copia del checkpoint de Oldale y clona registros válidos con identidades distintas hasta ocupar las 420 ranuras. El escenario de cambios altera los PS del Pokémon del equipo cuatro veces en la copia de prueba. Se tomaron tres muestras de 2.400 frames headless por escenario en la Mac del proyecto. No hubo lecturas inválidas.

| Escenario | CPU de mGBA | Pico de RAM de mGBA | Snapshots | JSON al tracker | Cuerpo de hechos / vistas a la sala |
| --- | ---: | ---: | ---: | ---: | ---: |
| PC lleno sin puente | 0,63 s | 25,30 MiB | — | — | — |
| Cuatro Pokémon en PC, en reposo | 0,77 s | 24,56 MiB | 2 | 4.316 B | 1.295 B / 1.465 B |
| PC lleno, en reposo | 1,94 s | 28,27 MiB | 2 | 328.844 B | 1.299 B / 48.083 B |
| PC lleno, cuatro cambios de PS | 1,96 s | 29,17 MiB | 6 | 986.532 B | 1.299 B / 48.083 B |

El puente hizo 81 escaneos en cada escenario conectado. Con el PC lleno, cada cambio de PS añadió un snapshot de 164.422 bytes al enlace local. Los hechos de sala no crecieron en la mediana de las tres muestras. La vista final se publicó entre 0,057 y 2,034 s después del cierre del puente, con los intervalos de sincronización activos. Los archivos SQLite principales cerrados midieron 148 KiB en el tracker y entre 44 y 88 KiB en la sala. Esta prueba mide cuerpos JSON, archivos principales y recursos del proceso mGBA. Quedan por medir el coste de los procesos Python, el pico de WAL y la latencia y capacidad bajo carga concurrente en la LAN. Pasaron las 162 pruebas Python, siete suites por versión de Lua y la regresión `wild-capture-to-pc --check-bridge`.

### Reutilización del PC validado

El puente sigue leyendo el equipo en cada frame y comprobando el PC con la frecuencia anterior. Cuando la caja actual es válida, el puntero sigue en la misma dirección y los 33.600 bytes leídos coinciden con la validación anterior, reutiliza los registros del PC. Cuando también coincide el equipo, reutiliza la observación validada. Un cambio de puntero o de datos vuelve a pasar por la decodificación y los controles de integridad. Las discontinuidades y las lecturas inválidas descartan la referencia.

Se compararon tres ejecuciones de 2.400 frames por escenario desde el merge `a0763fd` y con el cambio aplicado. En reposo con el PC lleno, la CPU mediana de mGBA pasó de 1,92 a 0,82 s y el pico de RSS mediano pasó de 28,22 a 29,02 MiB. Con cuatro cambios de PS pasó de 2,03 a 0,91 s de CPU y de 29,09 a 29,52 MiB de RSS. Con cuatro Pokémon en el PC pasó de 0,79 a 0,74 s de CPU. Cada perfil mantuvo el número de escaneos, los snapshots y los bytes JSON del puente. Las mediciones corresponden a mGBA headless con un tracker y una sala de loopback.

La prueba Lua cubre un cambio de ranura, una relocalización, un registro inválido y una identidad duplicada entre equipo y PC. Pasaron las 162 pruebas Python, ocho suites en cada versión de Lua y seis escenarios con el puente: captura al PC, inventario inválido en captura, rebobinado, recuperación de sala, interrupciones y Roxanne.

### Nivel de los Pokémon guardados en el PC

`--inspect` y el panel de salas calculan el nivel del PC a partir de la experiencia guardada y de la curva de la especie en Emerald. La experiencia se conserva como dato original. Los huevos y los registros sin experiencia válida muestran el nivel como desconocido. Los niveles observados en el equipo siguen siendo la referencia para el motor de reglas.

`python3 scripts/build_emerald_catalog.py RUTA_A_POKEEMERALD --verify-rom roms/emerald.gba` contrastó las curvas de las 386 especies y los 600 umbrales de nivel con BPEE rev. 0. La regeneración del catálogo solo agregó esos datos. Una vista de sala anterior con el mismo cursor y snapshot admite completar niveles de PC que faltaban. Conserva la fecha de recepción y los niveles ya conocidos aunque un cliente anterior vuelva a enviar su vista.

En `wild-capture-to-pc --check-bridge`, el Wurmple salvaje de nivel 3 llegó al PC y el mismo nivel apareció en `--inspect` y en la vista consultada por un invitado. Chrome automatizado mostró «Nv. 3» en la fila del Wurmple. Pasaron las 165 pruebas Python, ocho suites Lua por versión y las regresiones de reapertura, cruce del límite de nivel y Roxanne. Se reutilizó el campo `level` del panel, que ya admite niveles desconocidos.

### Traslados entre el equipo y el PC

`python3 scripts/run_mgba_experiment.py pc-transfer --check-bridge` abre el PC del Centro Pokémon de Oldale y ejecuta un depósito y un retiro mediante los menús nativos. La copia de prueba incluye un segundo Pokémon para que Emerald permita guardar al primero. El Torchic original pasa del puesto 1 a la caja 1, ranura 1, y regresa al puesto 2. El juego conserva su PID, OT, especie y experiencia. El nivel derivado coincide con el nivel 8 observado al regresar.

Antes del ajuste, el puente marcó el inventario inválido durante el depósito y perdió ese evento. Emerald recalcula el contador del equipo al cerrar el PC. En esa pantalla, el lector del perfil verificado usa las marcas de las seis ranuras y conserva los controles de integridad. Ahora SQLite y la sala guardan los dos traslados del mismo Pokémon. La prueba comprueba que no aparezcan capturas ni lecturas inválidas en el recorrido.

Pasaron las 165 pruebas Python, ocho suites por versión de Lua, y las regresiones de captura al PC, inventario inválido, recuperación de sala e interrupciones. El benchmark corto con 420 Pokémon en el PC conservó sus conteos de escaneos y snapshots. El recorrido cubre los menús de depósito y retiro.

### Movimiento entre cajas

`python3 scripts/run_mgba_experiment.py pc-box-move --check-bridge` reutiliza la copia de Oldale y cambia el retiro por la opción nativa de mover Pokémon. En mGBA 0.10.5 con Emerald BPEE rev. 0, Torchic pasó de la caja 1, ranura 1, a la caja 2, ranura 3, con el mismo PID, OT, especie y experiencia. Mientras lo sostenía el cursor, su ubicación quedó temporalmente sin observar. Tras colocarlo, SQLite, `--inspect` y la vista consultada por otro miembro de la sala mostraron la ranura final y el nivel 8. El único hecho durable de traslado fue el depósito inicial. El replay truncado a 2.000 frames falló con el Pokémon todavía sin colocar.

Una prueba de integración con snapshots sintéticos publicó la ubicación inicial, la ausencia temporal y la ranura final con el mismo cursor del historial. La sala aceptó la secuencia de inventario posterior y rechazó el reenvío de la vista intermedia. En el replay real se consultó la sala después de completar el movimiento. Pasaron 166 pruebas Python, ocho suites en cada versión de Lua (5.4.7 y 5.5.1), y las regresiones de depósito y retiro y de captura al PC con `--check-bridge`. El escenario nuevo tardó 1,33 s de pared en loopback, incluidas las copias, mGBA, SQLite y HTTP. Queda pendiente medir la latencia en LAN.

### Liberación confirmada y cancelada desde una caja

`python3 scripts/run_mgba_experiment.py pc-release --check-bridge` y `pc-release-cancel --check-bridge` reutilizan la copia de Oldale y el depósito inicial. Ambos entran por el menú nativo de movimiento de Pokémon y verifican el estado de confirmación con Torchic en la caja 1, ranura 1. El ensayo de confirmación verifica `Task_ReleaseMon` en el estado 4 y la ranura borrada. El de cancelación verifica el regreso a la tarea principal del PC con el mismo Pokémon en la ranura. Ambos cierran la pantalla del PC. La identificación de la tarea está acotada a la ROM BPEE rev. 0 verificada por el runner. Emerald puede mostrar un mensaje de liberación también en la rama de retorno forzoso. [Referencia de la tarea de almacenamiento](https://github.com/pret/pokeemerald/blob/6794a61/src/pokemon_storage_system.c)

| Recorrido real | Señal del detector y resultado final |
|---|---|
| Confirmar | `POKEMON_NO_LONGER_OBSERVED` desde la caja 1, ranura 1. SQLite conserva esa última ubicación y marca la actual como `unknown`. La sala muestra un Pokémon sin observar |
| Cancelar | Torchic permanece en la caja 1, ranura 1, con nivel 8 visible en la terminal y la sala |
| Mover entre cajas | La misma señal de ausencia del caso confirmado, seguida de `POKEMON_OBSERVED_AGAIN` al colocar a Torchic en la caja 2, ranura 3 |

En los tres casos el depósito es el único hecho durable de esa identidad. El puente de producción observa el inventario y carece del oráculo nativo que usa la prueba.

Pasaron 166 pruebas Python, ocho suites por versión de Lua y cinco recorridos con `--check-bridge`, incluidos depósito y retiro y captura al PC. Los dos controles truncados a 2.030 frames observaron el menú y fallaron al faltar la resolución. Los casos de confirmación y cancelación tardaron 1,52 s y 1,74 s de pared en loopback. El puente aceptó cinco snapshots frente a cuatro. La desaparición produjo un snapshot adicional de 2.158 bytes JSON en este fixture. Las mediciones cubren estos recorridos locales e incluyen el arranque y la verificación HTTP.

### Liberación desde el cursor y rechazo por Surf

`python3 scripts/run_mgba_experiment.py pc-release-held --check-bridge` y `pc-release-blocked --check-bridge` depositan y levantan al mismo Torchic mediante los menús de Emerald. Para reproducir el rechazo, el ensayo modifica un movimiento en la copia privada antes de conectar el puente, valida el checksum a través del lector y verifica que el Pokémon por liberar sea el único que conoce Surf. El juego ejecuta la comprobación de liberación y todos los cambios posteriores.

| Resultado nativo | Evidencia observada en BPEE rev. 0 | Inventario y sala |
|---|---|---|
| Liberación desde el cursor | En el estado 1 la marca de retención está activa y el búfer contiene el PID y OT de Torchic. En el estado 4 la marca se desactiva y esos bytes siguen en el búfer | El puente ve la ausencia al levantarlo. SQLite conserva la última ranura y la sala muestra un Pokémon sin observar |
| Rechazo por Surf desde el cursor | En los estados 9 y 12 la marca sigue activa con la misma identidad. El Pokémon puede volver a colocarse | El puente observa la ausencia al levantarlo y su reaparición al colocarlo. La sala vuelve a mostrar el nivel 8 en la caja 1, ranura 1 |

El depósito fue el único hecho durable de esa identidad en ambos recorridos. El búfer del cursor puede contener datos residuales después del éxito. Ese hallazgo pasó a ser un criterio de validación para el lector.

Pasaron 166 pruebas Python, ocho suites en cada versión de Lua (5.4.7 y 5.5.1) y siete recorridos con `--check-bridge`. Los dos controles a 2.180 frames fallaron al faltar la resolución del menú. Los casos nuevos tardaron 1,51 s y 1,53 s de pared en loopback. El puente aceptó cinco y seis snapshots respectivamente. El sexto, de 2.553 bytes JSON, registró la vuelta de Torchic a la caja. La medición incluye la copia privada, mGBA, TCP, SQLite y la consulta de sala por HTTP.

### Liberación desde el equipo y cortes de observación

`pc-release-party`, `pc-release-party-gap-before` y `pc-release-party-gap-after` usan el menú de depósito del PC de Oldale para liberar directamente al Torchic de la primera ranura del equipo. La copia privada incluye un segundo Pokémon con el mismo PID y un OT distinto. En los tres recorridos, la tarea nativa entró en el estado 4 y borró la primera ranura 1.084 frames después de llegar al PC. El juego compactó después al segundo Pokémon a la primera ranura y mantuvo el PC intacto.

| Recorrido real | Evidencia del tracker |
|---|---|
| Continuo | El receptor observó la transición de ausencia desde la primera ranura. SQLite conservó la última ubicación |
| Corte de 210 frames que cubre el borrado | El puente registró `frame_gap` al volver. El receptor reinicializó la comparación de inventario con Torchic ya ausente |
| Corte de 60 frames posterior al borrado | El receptor ya había observado la transición de ausencia. La marca de corte quedó después de esa observación |

La prueba suspende únicamente las lecturas por frame del puente dentro del replay. La ROM y el probe nativo siguen avanzando y la conexión TCP permanece abierta. En los tres casos, otro miembro de la sala vio al Pokémon superviviente en la ranura 1 y un Pokémon sin observar. Los cortes se conservaron en el historial compartido. El tracker sigue representando la ausencia como estado del inventario.

Pasaron 166 pruebas Python, ocho suites en cada versión de Lua y diez recorridos con `--check-bridge`. El control truncado durante el diálogo falló al faltar el éxito nativo. Los tres casos nuevos tardaron 1,28 s, 1,19 s y 1,14 s de pared en loopback en ese orden. Los casos con corte aceptaron uno y dos snapshots adicionales respecto a la ejecución continua. Son resultados de un fixture local, con copias, mGBA, TCP, SQLite y HTTP.

### Lector Lua de liberaciones

`integrations/mgba/games/emerald/release.lua` usa el perfil BPEE rev. 0 verificado por CRC32. El lector observa por frame el comienzo de la tarea nativa y el diálogo, valida el registro seleccionado y conserva una sola identidad con su origen. En el primer frame del estado 3 contrasta el origen y la identidad. Emerald puede borrar la ranura mientras el estado aún es 3. La evidencia se entrega una sola vez al entrar al estado 4, con la ranura borrada o con el indicador del cursor desactivado, según el origen. El búfer residual del cursor queda fuera de la decisión de éxito.

La prueba real detectó cada liberación válida desde la caja, el cursor y el equipo, además de preservar la observación válida cuando el corte comenzó después del éxito. Se mantuvieron sin evidencia el intento cancelado, el rechazo por Surf, los traslados ordinarios y la liberación que ocurrió durante un corte. Las pruebas de memoria simulada cubrieron lectura parcial, salto y retroceso de frames, interrupción explícita, punteros inválidos, cambio de OT con el mismo PID y duplicación de muestras. Pasaron 166 pruebas Python y nueve suites por versión de Lua (5.4.7 y 5.5.1).

La prueba sintética contó una lectura de memoria por frame fuera del PC y cuatro en una muestra del PC con otra tarea. El lector descifra solo el Pokémon seleccionado al observar la entrada al diálogo, sin escanear equipo ni cajas. Queda pendiente la medición aislada de CPU y RAM.

### Transporte local de liberaciones

Con el envío habilitado, el puente transmite `pokemon_released` en la secuencia existente del contexto v3. El receptor valida PID, OT, especie, origen y orden de los frames. La opción permanece desactivada en el arranque habitual para conservar el flujo compatible con receptores anteriores.

La prueba de TCP confirmó una observación para cada liberación desde caja, cursor o equipo, incluida la liberación observada antes de un corte posterior. El receptor no recibió liberaciones para cancelación, rechazo por Surf, traslado, corte que cubre el éxito ni recarga del savestate durante el diálogo. La prueba cargó el estado en el mismo frame y notificó al puente con `nuzlocke_inventory_interrupt()`. El recorrido con la opción desactivada completó la liberación en la ROM y conservó el flujo habitual sin emitir el nuevo mensaje. Quedan pendientes las reconexiones durante un intento y las cargas nativas de interfaz que no cambian el contador de frames y carecen de notificación explícita.

Pasaron 168 pruebas Python, nueve suites en cada versión de Lua (5.4.7 y 5.5.1) y 13 escenarios de Emerald con `--check-bridge`. La liberación desde el equipo añadió un mensaje de 227 bytes JSON con el mismo número de snapshots de inventario. Esa medición corresponde a una sola liberación en loopback y excluye las cabeceras de transporte.

### Historial local de liberaciones

SQLite guarda cada `pokemon_released` en `context_events` usando la clave existente de sesión y secuencia. La identidad se conserva en `pokemon_id` y el payload contiene la especie, el origen y los frames de diálogo y éxito. El historial físico del inventario y las decisiones de reglas se actualizan por sus flujos habituales. `--inspect` muestra hasta las 20 observaciones de liberación más recientes en orden de recepción.

La prueba de retransmisión envió dos veces la misma secuencia y confirmó que queda una sola fila y que se marca el corte por desviación de secuencia. El caso de fallo de escritura cerró la sesión con `database_error` y preservó el checkpoint anterior. En mGBA, repetir la acción tras rebobinar produjo dos observaciones con los mismos frames y un `frame_rewind` entre ellas. Repetirla tras cerrar TCP y reabrir la partida produjo dos sesiones con sus secuencias independientes. Estos registros representan observaciones de cada ejecución.

La migración local a v10 añade un índice parcial para la consulta de liberaciones y ajusta el trigger de sincronización. Las pruebas conservaron las posiciones de sala ya confirmadas y comprobaron que una inscripción nueva tampoco exporta las liberaciones históricas en esta subfase.

Pasaron 171 pruebas Python, nueve suites en cada versión de Lua (5.4.7 y 5.5.1) y 15 escenarios con `--check-bridge`. El rebobinado tardó 1,55 s y la reapertura con dos conexiones, 1,99 s en loopback, incluyendo mGBA, SQLite y HTTP. Los payloads JSON de los casos de referencia ocupan de 75 a 89 bytes por observación, sin contar las columnas, el índice ni las páginas de SQLite.

### Liberaciones compartidas

La migración local a v11 incorpora las liberaciones pendientes al final del historial de las partidas ya vinculadas. Conserva las posiciones confirmadas y las referencias originales a sesión y secuencia. Las partidas inscritas por primera vez incorporan sus liberaciones en el orden histórico habitual. Los hechos nuevos siguen el flujo de sincronización existente. El servicio de salas v5 indexa las liberaciones recibidas y valida su identidad, origen y frames.

La pestaña **Liberaciones** muestra hasta 20 observaciones del jugador seleccionado, con origen, fecha y evidencia. El panel pide ese historial solo mientras la pestaña está activa. La consulta usa el índice parcial de liberaciones, consulta como máximo 21 filas y respeta el cursor de la vista publicada. La evidencia sigue disponible en el historial por lotes de la API.

En `pc-release-party-resume --check-bridge`, Emerald ejecutó una segunda liberación con el servicio HTTP detenido. Al volver, otro miembro vio ambas observaciones. Reenviar el primer lote conservó la misma cantidad de hechos. Una credencial ajena a la sala recibió 404. Una prueba sintética de actualización v10→v11 conservó el prefijo confirmado y añadió el hecho pendiente. Chrome headless mostró el origen y los frames en una sala con datos sintéticos, a 1280 y 390 px.

Pasaron 172 pruebas Python, nueve suites por versión de Lua (5.4.7 y 5.5.1) y 16 escenarios de Emerald con `--check-bridge`. La repetición del escenario de caída tardó 2,64 s de pared en loopback con mGBA, TCP, SQLite, HTTP y una segunda sincronización para verificar las observaciones. Queda pendiente probar la pestaña y las recuperaciones en una partida compartida por LAN.

### Verificación de la entrega del PC

En `test/emerald-pc-box-move`, basada en el merge `74df28e`, volvieron a pasar las 172 pruebas Python, nueve suites por versión de Lua, los 11 replays de `battle-suite`, 16 escenarios con `--check-bridge` y la comprobación del invitado en Chrome a 1280 y 390 px. La revisión comprobó que los archivos privados de prueba quedan fuera de Git.

Tres muestras de 2.400 frames con 420 Pokémon en el PC dieron medianas de CPU de mGBA de 0,83 s en reposo y 0,92 s con cuatro cambios de PS. El RSS mediano fue de 29,05 y 29,53 MiB, respectivamente. Los dos perfiles conservaron 81 escaneos, cero lecturas inválidas y los mismos bytes de inventario de la medición anterior. Este benchmark usa el puente en su configuración predeterminada, con el envío experimental de liberaciones desactivado. La medición aislada con la opción habilitada sigue pendiente.

### Recorrido continuo de Oldale a Petalburg

`python3 scripts/run_mgba_experiment.py oldale-petalburg --check-bridge` usa la copia privada de Oldale con Torchic de nivel 8. Una vez iniciado, el replay usa únicamente entradas del mando. Cruza Ruta 102, gana tres combates de entrenador, captura un Poochyena de nivel 4 en hierba y llega a Petalburg en el frame relativo 17.925. Torchic llega al nivel 10 y la partida sigue sin medallas.

SQLite conservó el primer cruce del límite de prueba, nivel 8 → 9, y la primera captura válida de Ruta 102 en la misma sesión. Ruta 101 quedó sin observar. Muerte permanente, excepción shiny y duplicados por familia estaban habilitados. El recorrido dejó una captura ordinaria válida y careció de desmayos observados. Otro miembro de una sala HTTP temporal consultó los dos Pokémon y vinculó el hallazgo de nivel con el hecho original del historial. La prueba valida ese tramo inicial, previo al tutorial de Wally y a la primera medalla.

El puente registró dos intervalos breves de lectura inválida por checksum durante combates de entrenador y recuperó el inventario. La captura y el cruce de nivel conservaron evidencia válida. El recorrido completo de prueba usó 19.200 frames, 35 snapshots aceptados y 83.751 bytes JSON de aplicación. Tardó 6,95 s de pared con mGBA, TCP, SQLite y una sala en loopback. El control de 15.000 frames falló al faltar la captura y la llegada. Pasaron 172 pruebas Python y nueve suites por versión de Lua.

### Tutorial de Wally y salida hacia Ruta 104

`python3 scripts/run_mgba_experiment.py petalburg-wally --check-bridge` extiende el mismo replay desde Oldale. El jugador habla con Norman, acompaña a Wally, vuelve al gimnasio y entra en Ruta 104 en el frame 31.078. Emerald informó resultado `7` con flags `0x204` en el tutorial. SQLite conservó el resultado como encuentro sin captura atribuida y preservó la primera captura válida de Ruta 102. Las oportunidades configuradas para Petalburg y Ruta 104 siguieron sin observarse.

El primer ensayo detectó que Emerald sustituye temporalmente a Torchic por el Zigzagoon de Wally antes de que el combate empiece. El puente llegó a guardar esa identidad temporal y una falsa recuperación de PS. Con el ajuste, el lector detecta la fase del guion que usa el equipo temporal y el puente marca `inventory_invalid` con razón `wally_tutorial`. El inventario se reanuda después de tres frames consecutivos con el puntero y el estado de historia estables fuera del tutorial. El receptor conserva la evidencia del combate y descarta la comparación entre inventarios durante la pausa.

Tras el ajuste, SQLite y la sala conservaron las seis identidades de la partida y la infracción original de nivel. El replay aceptó 36 snapshots y 87.589 bytes JSON de aplicación. En el ensayo inicial se habían aceptado 40 snapshots y 98.119 bytes, con el equipo temporal incluido. Las cifras describen este fixture local. Los casos simulados cubrieron cambios de puntero, saltos, retrocesos y adjuntar el lector durante el tutorial. El control de 29.000 frames observó la captura de Wally y falló al faltar la llegada a Ruta 104.

El replay completo tardó 11,51 s de pared con mGBA, TCP, SQLite y HTTP en loopback. Pasaron 172 pruebas Python, diez suites en cada versión de Lua, los 11 replays de combate y las regresiones de Oldale a Petalburg, captura al PC y Roxanne con el puente.

### Ruta 104 y Bosque Petalia

`python3 scripts/run_mgba_experiment.py petalburg-woods --check-bridge` prolonga el replay de Wally sin cargar otro savestate. El jugador entra al Bosque Petalia en el frame 34.368, derrota al recluta del Equipo Aqua y vuelve a Ruta 104 por la salida norte en el frame 48.627. Torchic termina en nivel 11 y Poochyena permanece en el equipo.

| Zona | Evidencia en la misma sesión |
|---|---|
| Ruta 102 | Se conserva la captura válida del Poochyena de nivel 4 |
| Ruta 104 | Marill fue el primer encuentro salvaje. La victoria sin captura dejó la oportunidad como `failed` |
| Bosque Petalia | Silcoon fue el primer encuentro y la oportunidad quedó como `failed`. Un Poochyena posterior produjo una exención por duplicados vinculada a la captura de Ruta 102 |

SQLite conservó las referencias independientes a los primeros encuentros de cada zona. Un invitado consultó por HTTP los cuatro combates posteriores a Wally, el vínculo de la exención con la captura original y la infracción previa de nivel. El replay de 50.000 frames tardó 18,66 s de pared en loopback y aceptó 63 snapshots, con 165.943 bytes JSON de aplicación. La medición abarca mGBA, TCP, SQLite y la verificación de sala.

El puente recuperó el inventario tras cuatro intervalos de lectura inválida dentro de combates. El control truncado a 45.000 frames falló al faltar la salida del bosque. Pasaron 172 pruebas Python, diez suites por versión de Lua y las regresiones con el puente de Oldale a Petalburg, el tutorial de Wally y la captura duplicada.

### Recorrido continuo de Oldale a la Medalla Piedra

`python3 scripts/run_mgba_experiment.py oldale-roxanne --check-bridge` extiende el mismo recorrido hasta el primer gimnasio. Tras cargar la copia privada de Oldale, usa solo el mando para llegar a Rustboro, curarse, entrenar en Ruta 116, evolucionar al Torchic original y vencer a Roxanne. Emerald entrega la Medalla Piedra y la MT39. El Poochyena capturado originalmente al nivel 4 termina en nivel 5 y Combusken termina en nivel 17.

SQLite y el invitado de la sala temporal conservan la captura de Ruta 102, las oportunidades independientes de Ruta 104 y el Bosque Petalia y la exención por duplicados vinculada a la captura. La infracción por subir del nivel 8 al 9 sigue asociada a la etapa sin medallas. Después de la victoria, la máscara cambia de `0` a `1` y observar al mismo Pokémon en nivel 17 contra el límite de prueba 10 genera una revisión. Las reglas de captura de este replay se verifican en las zonas configuradas hasta el bosque. Ruta 116 se usa para entrenar.

En la ejecución de verificación, el juego completó la entrega en el frame relativo 170.193. El replay de 185.000 frames tardó 70,64 s de pared, con mGBA, TCP, SQLite y HTTP en loopback. El puente aceptó 307 snapshots y registró 880.310 bytes JSON de aplicación. El invitado consultó las tres páginas del diario y confirmó los mismos 157 hechos que devolvió SQLite. Estas cifras corresponden al fixture local.

El puente registró 42 intervalos de inventario inválido dentro de combates y uno 98 frames antes del inicio observado de un encuentro de entrenamiento. El inventario se recuperó. La pausa explícita de Wally se verificó por separado. Queda pendiente atribuir la causa del intervalo previo al combate.

Pasaron 172 pruebas Python, diez suites en cada versión de Lua (5.4.7 y 5.5.1), los once replays de `battle-suite` y las regresiones `petalburg-woods` y `roxanne-gym` con el puente. El control truncado a 50.000 frames falló al faltar la entrega.

### Reanudación después de la Medalla Piedra

`python3 scripts/run_mgba_experiment.py oldale-roxanne-resume --check-bridge` guardó un savestate temporal generado por el recorrido y lo cargó en un segundo proceso de mGBA 0.10.5. El receptor reabrió la base de la misma partida. Antes de conectar, la medalla guardada constaba como última observación. Tras conectar, el tracker volvió a observarla como línea base de una sesión nueva.

El invitado de la misma sala comprobó que las seis identidades y ubicaciones seguían iguales y que los primeros 159 hechos se conservaban en orden con sus referencias. El cursor avanzó a 163 con cuatro hechos nuevos: inicialización de inventario, inicio de contexto, observación de la medalla y cierre de conexión. La captura y la exención por duplicados conservaron su evidencia original. El nivel 17 en la etapa con límite 10 generó una revisión de la nueva sesión, y la infracción del nivel 8 al 9 siguió referenciando la sesión anterior.

El ensayo tardó 73,62 s de pared, incluido el recorrido completo, la reapertura, TCP, SQLite y la sala en loopback. La sesión reanudada observó 600 frames, aceptó dos snapshots y registró 5.635 bytes JSON de aplicación. Pasaron 172 pruebas Python, diez suites por versión de Lua, los once replays de combate y la regresión `badge-progression --check-bridge`. El control truncado a 50.000 frames falló antes de producir el savestate. Queda pendiente la validación prolongada en LAN.

La revisión de entrega aplicó el parche en una copia limpia de `640a4e4`. Volvieron a pasar 172 pruebas Python, diez suites por versión de Lua y los once replays de combate. La regresión de liberaciones del PC pasó en 2,67 s y la reapertura del recorrido en 73,66 s. En esta repetición, el cursor pasó de 157 a 161 y se conservaron los 157 hechos originales.

## Criterio de cierre del tracker

El tracker debe permitir que los jugadores completen una partida compatible con seguimiento automático del inventario, las capturas y el progreso. Deben poder configurar las reglas, consultar las infracciones y los casos indeterminados, y retomar la sesión tras un corte. En salas, el progreso de cada jugador debe mantenerse separado y sincronizarse en vivo. Estas capacidades se validarán de extremo a extremo en una partida real.

## Extensión futura de PvP

Tras validar el tracker se evaluará el PvP con Pokémon Showdown restringido al inventario autorizado. El diseño del tracker conserva identidades, evidencia de origen y decisiones de reglas como datos de dominio reutilizables. La autorización de combates y el formato de integración con Showdown se definirán al retomar esta extensión.

## Game Context: criterios de finalización

- Confirmar temporalmente ubicación real y validez de mapa; no atribuir capturas a una ubicación pendiente.
- Probar inicio/fin y clasificación de combate, cuándo se reinicia outcome, si permanece residual y si menús, reset, title screen o carga de savestate interrumpen el seguimiento. Si se empieza a observar a mitad de combate, marcar parcial en vez de fabricar inicio. Diferenciar `not in battle` de partida activa.
- Conservar evidencia de encuentro y resultado incluso si no se obtiene Pokémon. Confirmar capturas con resultado explícito y aparición coherente en inventario, incluyendo party lleno y envío a PC; tratar casos especiales o desconocidos sin inventar hechos. Diferenciar regalos/intercambios/primera observación.
- Integrar solo después de validar lectores: protocolo versionado, contexto actual mínimo y eventos significativos; no escribir historial de desplazamientos ni guardar cada turno. No acoplar lecturas críticas a una actualización periódica de inventario si eso puede perder eventos. Considerar colas acotadas y señal de pérdida de seguimiento.
- Pruebas automatizadas y experimentales documentadas; no marcar completo si solo se probó memoria simulada. Pull request hacia develop y verificar que realmente se fusionó antes de crear otra rama.

## Deuda técnica y riesgos que conservar

1. Los intervalos de memoria inválida y los cortes TCP pueden ocultar hechos críticos. El receptor registra los límites observados, incluido el retroceso del contador por una carga nativa de Qt. Quedan pendientes las cargas nativas cuyo contador coincida con el esperado y la recuperación de eventos perdidos.
2. Cursor PC/guardería/liberación: ausencia no demuestra liberación. Mantener última ubicación, no confirmar sin evidencia.
3. La prueba de derrota de 3.3.1 verificó desmayo, curación y reapertura de SQLite. Los escenarios de Oldale verificaron equipo→PC→equipo y un movimiento entre cajas con la misma identidad. Sigue pendiente la auditoría del historial completo.
4. Validación de mapa filtrado en mGBA, partida activa y compatibilidad de ROM/revisión aún pendientes. Fuentes técnicas no sustituyen observación real.
5. Existe una línea base headless de CPU y RAM de mGBA y de tráfico con el PC lleno. Siguen pendientes los recursos de los procesos Python, la latencia LAN y la escalabilidad multijugador. El cliente sigue bajo el control del jugador.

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
- 2026-12-09: PR #7 fusionada en `develop` como `efc20ab`. Se inició 3.3 en `feature/nuzlocke-rules` y se validó la muerte permanente con derrota y recuperación en Emerald, TCP y SQLite.
- 2026-12-09: zonas configurables y primera oportunidad atribuible verificadas con captura, huida e interrupciones en Emerald por TCP y SQLite.
- 2026-12-09: decisiones de captura verificadas por TCP y SQLite. Se distinguieron una infracción en combate continuo, una reobservación tras rebobinar y una excepción shiny con un fixture preparado.
- 2026-12-09: lector de progreso validado con el script nativo de la Medalla Piedra, carga de savestate y evidencia durable por TCP hasta SQLite.
- 2026-12-09: límites optativos por etapa validados por TCP y SQLite. La misma subida real de nivel produjo infracción o revisión según el límite configurado.
- 2026-12-09: cláusula de duplicados validada con el catálogo de familias de Emerald, una captura duplicada preparada y la reobservación de una captura al rebobinar.
- 2026-12-09: PR #8 fusionada en `develop` como `9fea94a`. Inicio, listado y reanudación de partidas locales validados en 3.4.1, incluida la conservación de reglas y evidencia entre dos conexiones headless.
- 2026-12-10: consulta local de inventario y progreso validada en 3.4.2 con una captura real al PC y el escenario de medalla y rebobinado, ambos por TCP y SQLite hasta `--inspect`.
- 2026-12-10: revisión de reglas validada en 3.4.3 con siete escenarios de Emerald hasta `--review`, incluidos los dos resultados del límite de nivel y las primeras oportunidades de captura indeterminadas.
- 2026-12-10: cerrada la validación de entrega local con 11 de 11 combates headless y 18 escenarios TCP. La reapertura del segundo ciclo de huida se verificó con tiempos de entrada distintos. La regeneración aislada del fixture de combate permanece inconclusa.
- 2026-12-12. Verificado el merge de la PR #12 y validado el movimiento entre cajas en Emerald hasta la vista de sala.
- 2026-12-12. Confirmación y cancelación de liberaciones desde una caja reproducidas en Emerald. Contrastada la ausencia que ve el puente con el resultado de la tarea nativa.
- 2026-12-12. Verificadas la liberación desde el cursor y la devolución forzosa por Surf. La marca de retención distingue si el búfer del cursor todavía representa un Pokémon activo.
- 2026-12-12. Validada la liberación directa desde el equipo. Los cortes antes y después del borrado quedaron en SQLite y en la sala, con la identidad del superviviente preservada.
- 2026-12-12. Lector Lua de liberaciones validado con caja, cursor, equipo, rechazo, cancelación y cortes de observación. Integración con el puente pendiente.
- 2026-12-12. Transporte optativo de liberaciones verificado por TCP, incluida la recarga de savestate en el mismo frame con notificación explícita. Persistencia pendiente.
- 2026-12-12. Liberaciones observadas guardadas en SQLite y consultables con `--inspect`. Verificadas la migración v9, la retransmisión, el rebobinado y la reapertura de la partida.
- 2026-12-12. Liberaciones publicadas en salas. Verificadas la recuperación de una liberación grabada durante una caída del servicio y la vista de invitado en Chrome.
- 2026-12-12. Validado el recorrido continuo de Oldale a Petalburg en una sola sesión, con victoria de entrenador, nivel, captura y verificación por otro miembro de sala.
- 2026-12-12. El recorrido continuo llegó a Ruta 104 después del tutorial de Wally. Se verificó la separación entre el resultado de Wally, el inventario y las reglas del jugador.
- 2026-12-12. Bosque Petalia cruzado con el mismo equipo e historial. Verificadas dos oportunidades independientes y una exención de duplicados vinculada a Ruta 102.
- 2026-12-12. Recorrido continuo desde Oldale hasta la Medalla Piedra con el equipo original. SQLite y la sala preservaron la captura, la exención de duplicados y la infracción de nivel al cambiar de etapa.
- 2026-12-12. Reapertura del recorrido tras la Medalla Piedra validada en mGBA, SQLite y una sala temporal. El cursor pasó de 159 a 163 conservando las referencias de la sesión original.
- 2026-12-12. Subfase 5.3: el archivo Git exportado contiene el commit `9688a3a`. En Linux con Python 3.13.5 pasaron 172 tests antes del cambio (1,832 s) y 176 después (1,856 s); las diez suites Lua existentes pasaron con `texlua` (LuaTeX 1.18.0, memoria simulada). Se simplificó la preparación del script de mGBA sin cambiar lectores, reglas ni protocolos. El script generado también cargó un puente de prueba mediante `texlua` desde otro directorio, con espacios, Unicode y delimitadores Lua en la ruta. Se observaron tres avisos de conexiones SQLite sin cerrar tanto antes como después del cambio; no se abordaron en esta subfase. En el entorno Linux no se ejecutó mGBA ni el replay largo. No se hicieron commits ni se verificó la ascendencia en el repositorio local.

- 2026-12-12. Cierre técnico de 5.3 en macOS: el propietario confirmó `develop` limpio en `9688a3a`, creó `feature/simplify-startup` y aplicó el parche sin errores. Con una base de prueba separada (`.local/startup-smoke.sqlite3`), `--start` y `--resume` generaron el script, mGBA conectó por TCP y cada sesión aceptó dos snapshots con 1 Pokémon en equipo, 4 en PC y 5 identidades conocidas. La reanudación recuperó el snapshot anterior y la configuración guardada (reglas desactivadas en esta prueba), creó otra sesión y volvió a observar progreso sin medallas. El segundo snapshot de cada sesión no generó eventos ni escrituras de eventos redundantes; los cierres registraron `transport_closed`. Los logs verifican los conteos, no una comparación individual de los IDs. `python3 -m unittest discover -s tests -q`: 176 tests, 1,212 s, OK. `git diff --check` sin salida; `git status --short` mostró los seis archivos previstos. No se requiere repetir el replay largo para este cambio. Commit, push y PR pendientes de autorización; README ya actualizado con el flujo simplificado.

- 2026-12-12. PR #15 fusionada en `develop` como `b185f76`; el log del propietario confirma `3637eef`, `9688a3a` y `11e22d9` en el historial, con el árbol local limpio.

- 2026-12-12. Subfase 5.4: se reconstruyó la base de trabajo aplicando los dos parches de 5.3 al ZIP de `9688a3a`; coincidió con la copia previa y pasaron 176 tests Python (1,647 s). `--room-link` acepta el enlace del panel y, cuando falta la variable de entorno en una terminal interactiva, solicita el token sin eco. Se conserva el flujo anterior, la verificación TLS y los protocolos. Pasaron 182 tests Python (1,940 s), incluidos seis nuevos tests de enlaces, entrada de token, reanudación y errores. Los tests nuevos simulan el receptor, el worker y la entrada oculta; la conexión real con la nueva opción queda pendiente. Persisten tres advertencias SQLite preexistentes. No se tocaron los lectores Lua ni se ejecutó el replay largo.

- 2026-12-12. Cierre técnico de 5.4: el propietario aplicó el parche en `feature/simplify-room-connection` sobre `develop` en `b185f76`. `python3 -m unittest discover -s tests -q`: 182 tests, 1,262 s, OK; `git diff --check` sin salida. La CLI rechazó un enlace que contenía barras invertidas literales; se corrigió la entrada. El propietario informó que completó con éxito la prueba de conexión mediante el enlace de una sala local en el puerto 8771, mGBA y el navegador. La pérdida del token requirió recuperación de la credencial y volver a autenticarse en el navegador; simplificar esta gestión queda pendiente. La comprobación de uso real se basa en su confirmación, sin logs finales del worker ni verificación independiente de los datos publicados. No se realizó una prueba real separada de reanudación con `--room-link` ni de HTTPS con esta nueva opción; la cobertura automatizada y la validación previa del transporte se conservan. No se requiere replay largo. README ya documenta el nuevo flujo. Commit, push y PR pendientes de autorización.
- 2026-12-12. PR #16 fusionada en `develop` como `92e92fd`, con `424f744` en el historial. El propietario confirmó la sincronización de la rama y la eliminación de la rama de trabajo.
- 2026-12-12. Subfase 5.5: se reconstruyó la base de 5.4 y pasaron 182 tests Python (1,784 s). Se incorporó `--remember-token` con dependencia optativa `keyring`, selección explícita del almacén nativo y aislamiento por origen, sala y partida local. No se guarda el token en SQLite ni en archivos del proyecto. Pasaron 189 tests Python (1,597 s), incluidos siete nuevos con almacén simulado; persisten tres advertencias SQLite preexistentes. Pendiente instalación optativa autorizada y prueba real de guardar, cerrar y recuperar el token en macOS. Windows no se ha probado. No se modificó el navegador ni se ejecutó el replay largo.

- 2026-12-12. Cierre técnico de 5.5: el propietario confirmó PR #16 fusionada y ascendencia de `424f744` (`Ancestry OK`), creó `feature/remember-room-credentials` y aplicó el parche. `git diff --check` sin salida; 189 tests Python aprobados en 1,089 s. Homebrew rechazó la instalación global (PEP 668); se creó `.venv` con Python 3.14.3 y se instaló keyring 25.7.0. El tracker guardó la credencial en el llavero nativo, pero el receptor no pudo iniciar porque otro proceso ocupaba el puerto 8766. Tras detener ese proceso, se ejecutó `--resume` con `--room-link`, sin `--remember-token` y tras eliminar `NUZLOCKE_ROOM_TOKEN` del entorno. No solicitó el token; el receptor quedó escuchando y el worker informó `[SYNC] Room connected` en la sala local del puerto 8771. Esto valida guardado, recuperación y autenticación con la credencial recuperada, no una nueva lectura de mGBA ni publicación de inventario fresco. No se requiere replay largo. Windows, HTTPS con esta opción y reemplazo de una credencial revocada en almacén real quedan sin prueba manual separada. README actualizado con instalación en entorno virtual; los comandos de Windows no se ejecutaron. Commit, push y PR pendientes de autorización.

- 2026-12-12. El propietario confirmó haber completado la integración autorizada de 5.5 con «listo». No se recibió el log de Git final, número de PR ni hash del merge; no se verificó su ascendencia de forma independiente. Para 5.6 se reconstruyó el árbol exportado de `9688a3a` aplicando los seis parches de 5.3 a 5.5, todos sin conflictos; no es un clon del remoto. Antes del cambio pasaron 189 tests Python (1,770 s) con tres avisos de SQLite preexistentes.
- 2026-12-12. Subfase 5.6: perfiles optativos de creación `classic` y `hardcore`, basados en los JSON existentes y el catálogo de mapas BPEE; 77 zonas, 142 mapas y nueve etapas de límite de nivel en el perfil hardcore. Se preserva el flujo personalizado y la reanudación con reglas almacenadas. Pasaron 193 tests Python (1,702 s), cuatro nuevos para persistencia, agrupación, límites, conflictos de CLI y error sin crear partida. Una ejecución real de la CLI con SQLite temporal y receptor TCP en Linux inició una partida hardcore, cerró con SIGINT y la reanudó sin perfil, conservando todas las reglas; ambos procesos escucharon en 8766 y salieron con código 0. No se conectó mGBA ni se verificaron todas las zonas o etapas en juego real; el motor y los lectores no cambiaron, por lo que no se repitió el replay largo. Los límites de la política están en PROJECT_CONTEXT.md y README.md. Pendiente comprobación del parche en el repositorio del propietario antes de consolidar.

- 2026-12-12. Verificación posterior de 5.5: la salida de Git del propietario confirma la PR #17 fusionada en `a21d696`, con `abbd7f9` en el historial, árbol limpio, `develop` sincronizada con `origin/develop` y rama de trabajo eliminada local y remotamente.
- 2026-12-12. Cierre técnico de 5.6: el propietario creó `feature/simplify-rule-configuration` desde `a21d696`, aplicó el parche sin errores y obtuvo 193 tests Python aprobados en 1,056 s con Python 3.14.3 en macOS; `git diff --check` sin salida. Se comprobaron cinco archivos modificados y dos JSON nuevos. Con `.local/rules-smoke.sqlite3`, la CLI creó `prueba-hardcore` con `--rules hardcore`, habilitó las tres categorías de reglas y escuchó en 127.0.0.1:8766. Se detuvo con Ctrl+C y se reanudó sin especificar perfil. Ambas ejecuciones informaron muerte permanente activa, 77 zonas, excepción shiny y duplicados activos y nueve etapas de nivel; la segunda volvió a escuchar en el mismo puerto. No se registraron snapshots ni se conectó mGBA en esta prueba. No se validó individualmente cada zona, cada límite ni el perfil classic mediante gameplay real. No se repitió el replay largo porque el motor y los lectores no cambiaron. README revisado: ya describe el uso y las limitaciones; PROJECT_CONTEXT.md ya recoge la política y sus invariantes. Commit, push y merge pendientes de autorización.

- 2026-12-12. Subfase 5.7: el propietario pidió continuar tras autorizar la integración de 5.6, sin compartir el log del merge; no se presume verificada la ascendencia. Se reconstruyó el árbol con los ocho parches de 5.3 a 5.6 sobre el ZIP de `9688a3a`; no se obtuvo un clon del remoto. Antes del cambio pasaron 193 tests Python. Se añadió un lanzador Tkinter para crear, listar y reanudar partidas con perfiles existentes, configurar una sala y credenciales, abrir su panel y detener el tracker hijo sin shell ni terminación forzada. El receptor admite control optativo de cierre y la entrada de credenciales puede venir del lanzador; CLI, almacenamiento, protocolos y lectores conservan su flujo. Pasaron 199 tests Python en Linux (Python 3.13.5): seis nuevos para argumentos, privacidad de credenciales, contrato de llavero simulado, inicio/reanudación con cierre de sesión TCP, autenticación HTTP real con sala temporal y error sin token. La ventana Tk 8.6 ejecutada bajo Xvfb creó una partida hardcore, escuchó en 8766, aceptó un socket simulado, lo cerró mediante el botón Detener, mostró la partida guardada, la reanudó con las reglas intactas y cerró el proceso al cerrar la ventana. No se conectó una ROM ni se probó Tk nativo en macOS/Windows o el llavero real desde la ventana; no se repitieron los recorridos de gameplay. README y contexto actualizados con requisitos, uso, arquitectura y limitaciones. Pendiente aplicar en el repositorio del propietario, probar en macOS y consolidar.

- 2026-12-12. Cierre técnico de 5.7: el propietario encontró `ModuleNotFoundError: No module named '_tkinter'` con Python 3.14.3 de Homebrew. Se indicó instalar `python-tk@3.14`; posteriormente confirmó la apertura del lanzador en macOS. Confirmó la creación, detención y reanudación de partidas desde la ventana, la conexión a una sala local existente (`[SYNC] Room connected`), la recepción de registros de mGBA y la recuperación de credenciales al retomar sin introducir token. Estas comprobaciones se basan en sus confirmaciones, no en logs completos ni mediciones independientes. Los 199 tests Python corresponden a la validación previa en Linux; no se recibió una salida de esa suite en macOS para 5.7. No se repitió el recorrido largo de gameplay. Quedan pendientes Windows nativo, HTTPS desde el lanzador y una prueba con varios jugadores reales. README revisado: ya incluía la fórmula de Homebrew adecuada; se precisó el estado de validación. No se modificó código ni se añadieron dependencias. Falta confirmar el historial real de Git de 5.6 y consolidar 5.7 con autorización del propietario.

- 2026-12-13. Subfase 6.1.1: el registro del propietario confirma PR #18 (`9490b87`) y PR #19 (`41f903b`), árbol limpio y 199 tests Python en macOS 3.14.11, con tres ResourceWarning de SQLite. El ZIP nuevo coincide con el hash del merge; no se dispone de su historial Git en el contenedor. Antes de editar pasaron 199 tests en Linux 3.13.5. Se añadieron `Play.command`, `Play.cmd` y `scripts/launch_tracker.py` con comprobación de versión/Tk, creación o reutilización de `.venv`, instalación de keyring solo bajo opción explícita y arranque del lanzador existente. Pasaron 206 tests Python (siete nuevos); persisten las tres advertencias anteriores. Una copia en una carpeta temporal con espacios creó un entorno virtual real, lo reutilizó y abrió la ventana `Nuzlocke Tracker — Emerald` mediante `Play.command` desde otro directorio bajo Xvfb; cerró con código 0. No se descargaron paquetes externos ni se ejecutó `--install-keyring` real. No se ejecutó el archivo CMD ni el doble clic nativo de Finder/Explorer; quedan pendientes esas pruebas y el arranque desde una descarga limpia en macOS/Windows. No se repitieron recorridos de mGBA, porque no cambió el tracker. Se revisaron README y contexto. Pendiente consolidación.

- 2026-12-13. Cierre técnico de 6.1.1: el propietario confirmó que el nuevo arranque funciona en su Mac, con Python/Tk y `.venv` ya disponibles. No aportó logs, método de apertura exacto (Finder o terminal) ni resultado de los 206 tests en macOS; estos corresponden a la ejecución previa en Linux. No se presume validada una instalación limpia, el script CMD nativo ni la instalación opcional real de keyring. Las tres advertencias SQLite quedan registradas para investigación posterior. README y contexto revisados y actualizados; sin cambios de código ni necesidad de repetir gameplay. Pendiente consolidar con autorización y verificar ascendencia.

- 2026-12-13. Subfase 6.1.2: el propietario compartió 206 tests aprobados en macOS (2.794 s) y confirmó haber terminado la integración de 6.1.1 sin compartir el historial final. Se trabajó sobre el ZIP `41f903b` más los dos parches 6.1.1 aplicados, con índice Git temporal para comparar archivos, no sobre el repositorio remoto. Se añadió alta gráfica local del operador, lista de salas/miembros, creación atómica de sala/propietario e invitados con credenciales propias, rotación confirmada, copia separada de enlace/token y transferencia al lanzador. Se conservan esquema, protocolo HTTP y autenticación; no se abre un registro público. Tras los cambios iniciales pasaron los 206 tests anteriores; con seis nuevos pasaron 212 tests Python en Linux 3.13.5 (6.238 s). Los nuevos tests cubren persistencia, huellas en vez de tokens en SQLite, rollback de altas, rotación, enlaces y autorización con un servidor HTTP real en loopback (200 para dos miembros, 401 sin credencial, 404 para un tercero, 403 al intentar añadir miembros como invitado). Una prueba Tk bajo Xvfb abrió el lanzador y la administración con base temporal; creó sala, copió enlace y token, transfirió al lanzador, agregó invitado, rotó su token con confirmación simulada y cerró sin errores. Persisten tres ResourceWarning SQLite anteriores; no se investigan en esta entrega. Se revisaron README y contexto. Pendientes: prueba gráfica macOS/Windows, integración en Git, arranque del servicio aún por terminal, distribución privada de credenciales, panel web con autenticación separada y conectividad HTTPS entre redes. No se ejecutó mGBA: no se cambiaron lectores, reglas ni sincronización.

- 2026-12-13. Revisión de 6.1.2: el propietario comprobó la ventana de salas en macOS pero recibió `Set NUZLOCKE_ROOM_TOKEN` y no pudo entender la selección de participante/credencial. A petición suya se rediseñó la entrega sin cerrarla en Git. Se reconstruyó el ZIP `41f903b` con los dos parches de 6.1.1 y el parche de 6.1.2; índice temporal sin commits. Nueva migración de salas v6, invitación individual de 256 bits con huella, caducidad de 24 h y consumo transaccional, renovación sin perder identidad, acceso automático del anfitrión, selección vinculada a invitación, recuperación por partida en llavero y apertura web con permiso de 60 s de un solo uso. Se mantuvo la CLI anterior y no se modificaron mGBA, reglas, hechos ni vistas de dominio. Tras ajustar fixtures de migración pasaron los 212 tests anteriores y 220 en total con ocho nuevos en Linux Python 3.13.5 (6.330 s). Prueba Tk bajo Xvfb con vault simulado, servidor HTTP real, dos bases tracker y procesos consecutivos: alta del anfitrión, invitación de invitado, invalidación de la selección anterior, sincronización de ambos, parada y recuperación automática del invitado; la llamada al navegador se interceptó y confirmó la entrega del permiso. Los tests HTTP verificaron autenticación, caducidad de invitación, renovación, rechazo de reutilización y acceso web solo para miembros con permiso consumible y revocable. `node --check` pasó; Chromium bloqueó el acceso por política del entorno (`ERR_BLOCKED_BY_ADMINISTRATOR`), por lo que no se afirma una prueba visual del panel. Persisten los avisos SQLite anteriores. No se repitió mGBA. Se revisaron README y contexto. Pendientes: nuevo flujo en llaveros nativos, navegador real, servidor iniciado aún por terminal, conectividad HTTPS entre equipos/redes y consolidación.

- 2026-12-13. Validación del propietario de 6.1.2: `feature/room-administration` parte del merge `860944c` (PR #20, con `e06760e`); 212 tests en macOS 3.14.11 antes del rediseño y 220 aprobados tras aplicar el segundo parche, según su confirmación. En dos bases locales y procesos consecutivos confirmó `[SYNC] Room connected` para anfitrión e invitado, ambos nombres en el panel web y reconexión al retomar la partida del invitado sin otra invitación. No se afirma validación entre redes ni con dos emuladores. El propietario necesitó ayuda para copiar la invitación y para iniciar la partida tras pegarla. Se añadió un diálogo modal de elección de partida que reutiliza el inicio y la reanudación existentes: cancelar no prepara ni consume la invitación; confirmar inicia directamente; ante un fallo el lanzador mantiene el mecanismo previo de reintento. La administración muestra confirmación de copia. No se modifica autenticación, esquema, protocolo ni reglas. En una reconstrucción del ZIP y los cuatro parches previos, 221 tests Python 3.13.5 en Linux (7.244 s), incluido un test nuevo de despacho y cancelación. Bajo Xvfb, con HTTP real, worker real y llavero simulado, se comprobó copia, cancelación seguida del uso de la misma invitación, conexión automática, elección de partida guardada y reconexión posterior. Persisten tres avisos SQLite anteriores. README y contexto revisados. Pendientes: prueba del diálogo corregido en macOS, Windows nativo, consolidación; arranque del servicio y conectividad remota quedan para 6.1.3.

- 2026-12-13. Cierre funcional de 6.1.2: el propietario confirmó que aplicó el parche guiado y que la prueba final de interfaz y conexión funcionó en macOS. No compartió la salida final de los 221 tests en macOS; se conserva la evidencia de 220 aprobados en macOS y 221 en Linux. README y contexto actualizados. No se modificó código ni se repitieron pruebas de mGBA en este cierre documental. Persisten las advertencias SQLite conocidas; Windows nativo, conectividad entre redes y partida real con varios emuladores siguen pendientes. Commit, push y merge pendientes.

- 2026-12-13. Primera entrega de 6.1.3: el log del propietario confirma PR #21 fusionada en `develop` como `7027995`, árbol limpio, rama anterior eliminada y nueva rama `feature/remote-connectivity`. El ZIP incluye ese hash en su comentario; no contiene historial Git. Base: 221 tests Python 3.13.5 en Linux (7.937 s). Se incorporó arranque gráfico explícito del servicio propio en loopback y cierre ligado al lanzador, independiente del tracker. Cuatro nuevos tests con HTTP real cubren inicio/reinicio en el mismo puerto, persistencia de sala, canje de invitación y autenticación de ambos miembros, conflicto de puerto y confirmación de cierre. Pasaron 225 tests Python en Linux (7.593 s); persisten tres ResourceWarning SQLite previos. Bajo Xvfb, con comprobación de llavero simulada y base temporal, se abrió la administración desde el lanzador sin servicio previo, se creó sala, se preparó el anfitrión, se canjeó una invitación HTTP, se cerró la administración manteniendo el servidor y se cerró el lanzador deteniendo el servicio. No se usó mGBA, llavero real ni conexión remota. Se revisaron README y contexto. Propuesta de red privada: Tailscale Serve, sin integración externa todavía ni despliegue público. Pendiente aplicar y validar arranque local nativo, preparar HTTPS y probar entre redes/Windows; 6.1.3 continúa abierta.

- 2026-12-13. Segunda entrega de 6.1.3: el propietario confirmó arranque gráfico y 225 tests en macOS Python 3.14.11 (4.505 s), con tres ResourceWarning SQLite previos. Configuró Tailscale Serve hacia el puerto 8770; `serve status` confirma `tailnet only`. Aún no se ha comprobado la respuesta HTTPS de la API. Se separó el origen de invitaciones del origen loopback del anfitrión; configuración HTTPS persistente no secreta junto a la base, rechazo de orígenes inválidos, restauración de modo local y generación/renovación sin cambiar la identidad del participante. Pasaron 228 tests Python 3.13.5 en Linux (7.522 s), tres nuevos. Prueba Tk bajo Xvfb con servidor local real, diálogo de entrada simulado, alta local del anfitrión, invitación remota copiada, reapertura y borrado de la configuración. No se contactó el endpoint remoto ni se probó mGBA. README y contexto actualizados; quedan pendientes validar el proxy real, canje y reconexión desde otra red, Windows y consolidación.

- 2026-12-15. Tercera entrega de 6.1.3: el propietario confirmó `/health` y la invitación remota desde macOS, `/health` desde un segundo equipo Windows, clonación Git, arranque `Play.cmd` e instalación manual de keyring. El canje falló por `SSLCertVerificationError: certificate has expired` con Python 3.13 en Windows; sincronizar la hora no resolvió el fallo. El propietario confirmó respuesta `status: ok` al usar explícitamente `certifi` 2026.11.20. No se identificó el certificado caducado concreto. Se aplica la misma selección de CA al `RoomClient` en Windows para canje, sincronización y panel; se preservan CA explícitas y validación de hostname, sin fallback inseguro. Se distingue el error de certificado y se ofrece instalar los dos paquetes opcionales con consentimiento en el lanzador Windows. Se reconstruyó el ZIP de 6.1.3 con los dos parches anteriores; 235 tests Linux Python 3.13.5 (9.011 s), siete nuevos; prueba HTTPS loopback real con dos trackers, rechazo de certificado no confiable y hostname incorrecto, y CA explícita válida superada. Persisten tres advertencias SQLite. No se probó nativamente el parche en Windows ni mGBA; quedan pendientes el canje y reconexión, la confirmación de redes distintas y la consolidación. README y contexto actualizados.
