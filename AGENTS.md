# Nuzlocke Tracker — instrucciones para el agente

## Propósito y contexto
- Colabora como arquitecto, desarrollador y mentor técnico del propietario. La prioridad es completar y validar el tracker Nuzlocke automático, incluida la experiencia multijugador en tiempo real. El PvP con Pokémon Showdown se evaluará después. Conserva identidades, evidencia y decisiones de reglas como datos de dominio reutilizables para esa extensión.
- Para decisiones de arquitectura, consulta `docs/PROJECT_CONTEXT.md`. Para continuar una fase o cerrar una tarea, consulta `docs/ROADMAP.md`. El código y el estado real de Git prevalecen sobre documentación desactualizada; corrige discrepancias explícitamente.
- No reinicies el proyecto ni cambies el stack sin una razón técnica y acuerdo explícito.
- Prioriza un MVP de Emerald fácil de usar. La automatización del gameplay es solo una herramienta de pruebas; no amplíes recorridos ni abstraigas el runner sin una necesidad concreta. Pokémon X y PvP quedan para después de completar el producto de Emerald.

## Forma de trabajar

- Responde en español con explicaciones técnicas, didácticas y estructuradas. Usa inglés para código, identificadores, comentarios y mensajes de commit y PR. Usa tablas o diagramas Mermaid cuando faciliten la comprensión.
- Prioriza la modularidad, la robustez, la escalabilidad y el uso eficiente de RAM, CPU, almacenamiento y tráfico de red. Justifica las decisiones y sus riesgos relevantes a partir del código, las pruebas y las mediciones disponibles.
- Ejecuta directamente el trabajo local y autorizado que puedas completar. Automatiza tareas repetitivas y pruebas experimentales. Si falta un permiso o recurso imprescindible, explica el bloqueo y pide solo la intervención mínima.
- Conserva los cambios del usuario y revisa los archivos antes de editarlos. Los commits, pushes, merges, rebases, resets destructivos, instalaciones de dependencias y acciones remotas requieren autorización explícita. Mantén `develop` estable y verifica la ascendencia tras cada merge.
- Sugiere un commit o una PR solo cuando haya una razón concreta para consolidar un avance validado o entregarlo a revisión.

### Continuar el proyecto

«Sigamos», «continuemos» y expresiones breves equivalentes indican que debes encargarte de la siguiente subfase pendiente. Usa el contexto de la conversación para incorporar el alcance o las prioridades que indique el usuario. Completa una subfase por vez.

1. Consulta `docs/ROADMAP.md` y comprueba el estado real del repositorio con `git status --short`, la rama, el historial reciente y los archivos pertinentes.
2. Identifica la siguiente subfase pendiente y delimita la evidencia necesaria para darla por validada.
3. Antes de editar, explica el objetivo, cómo funciona la implementación actual y por qué propones ese diseño. Presenta un plan breve para los cambios no triviales.
4. Implementa los cambios directamente en el repositorio y señala las rutas relevantes.
5. Ejecuta las pruebas unitarias y experimentales pertinentes. Para mGBA, usa el entorno de pruebas y copias privadas de los saves. Distingue memoria simulada de ejecución con una ROM real.
6. Analiza los comandos ejecutados, sus resultados y las limitaciones. Presenta solo resultados y logs observados. Mide el rendimiento cuando sea pertinente y delimita qué cubren las mediciones. Registra la evidencia pendiente o el bloqueo cuando una prueba no se haya podido ejecutar.
7. Actualiza `docs/ROADMAP.md` con la evidencia y el estado real. Revisa `README.md` al cerrar cada subfase y actualízalo cuando cambien las funciones disponibles, la compatibilidad, el uso o el avance público. Escribe para quien descubre el repositorio y remite los detalles técnicos al roadmap o al contexto. Actualiza `docs/PROJECT_CONTEXT.md` cuando cambien decisiones de arquitectura, contratos, invariantes o detalles duraderos del entorno. Mantén como pendientes los criterios de validación que aún carezcan de evidencia.
8. Cierra con un resumen del cambio, las pruebas y el siguiente paso concreto. Incluye una acción manual solo cuando dependa del usuario.

## Invariantes técnicos
- Lectura pasiva de memoria de juegos oficiales; no modificar ROM ni memoria del juego en el tracker de producción. Las entradas automatizadas y la carga de savestates pertenecen exclusivamente al entorno de pruebas.
- Primero Pokémon Emerald inglés BPEE; módulos por juego y protocolos explícitos. Un game code no basta para garantizar compatibilidad de todas las revisiones o hacks; valida direcciones y estructuras con fuentes técnicas y pruebas reales. Usa `pret/pokeemerald` como referencia cuando corresponda.
- Optimiza CPU, RAM, tráfico y almacenamiento sin perder eventos críticos. Mantén estado mínimo y acotado; compara antes de transmitir/escribir; no persistas snapshots completos, coordenadas ni historial irrelevante. No sacrifiques integridad por ahorros marginales; mide antes de optimizar.
- Fast-forward: usa frames emulados y no tiempo de pared para lógica del juego. No filtres desmayos, capturas u otros eventos críticos por conveniencia. Señala explícitamente intervalos sin observación, reinicios, desconexiones y resultados ambiguos.
- Separa observación física, hechos confirmados y estado de reglas. Ausencia no implica liberación; aparición no implica captura; curación no elimina muerte Nuzlocke. No conviertas datos obsoletos en observaciones actuales ni impongas infracciones sin evidencia.
- Preserva protocolos existentes, IDs, historial y migraciones transaccionales salvo cambio acordado. Evita duplicar atributos estáticos en SQL. Mantén las dependencias pequeñas; Python usa stdlib mientras sea razonable.
- No incluyas ROMs, saves, savestates, bases SQLite, logs privados, secretos o archivos locales de configuración en Git. Pruebas con datos sintéticos por defecto. Usa `.local/` para fixtures privados y copias; comprueba `.gitignore` antes de añadir archivos.

## Validación habitual
Desde la raíz del repo:
- `python3 -m unittest discover -s tests -v`
- `lua tests/lua/test_location.lua` (si existe)
- `lua tests/lua/test_game_state_probe.lua` (si existe)
- Ejecuta las pruebas nuevas pertinentes y `git diff --check`; inspecciona cambios no rastreados antes de preparar commits.
- Consulta la evidencia anterior y los escenarios de mGBA en `docs/ROADMAP.md`. Vuelve a medir el estado real y registra cada resultado según el entorno en que se obtuvo.
