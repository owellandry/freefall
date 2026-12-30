# Propuesta de evolución: Freefall Local Real — Rust frente a Blood

**Estado: propuesta para evaluar, no aprobada ni implementada.**  
**Base:** [`owellandry/freefall:dev`, commit remoto `4ce51b73927f375a263eabac1969f4ecbd1acd24`](https://github.com/owellandry/freefall/tree/4ce51b73927f375a263eabac1969f4ecbd1acd24). Fecha: 30 de diciembre de 2026.  
Este documento complementa el plan OpenCode anterior; no lo sustituye y no modifica la configuración, código, permisos ni comportamiento actual. Cinco revisiones independientes aportan arquitectura, viabilidad de Blood, rendimiento, plataformas/seguridad y decisión económica.

## Resumen ejecutivo

**Recomendación: Rust como objetivo para el cerebro y librerías de procesamiento locales; migración por etapas, no reescritura total en un solo salto.** Mantener Swift en macOS mientras ofrece integración nativa, y usar los clientes Windows y Linux en Rust existentes. Mantener Python como cerebro de referencia hasta demostrar equivalencia y poder retirar su distribución sin perder funcionalidades. Blood merece observación o un pequeño experimento no crítico, no ser el nuevo núcleo del producto en esta etapa. **Primer paso inmediato:** cualificar el modo offline en la base Python/Rust actual y medir. El objetivo estratégico Rust no exige reescribir nada antes de saber qué costo real tiene la orquestación Python.

Hay una razón particularmente favorable a Rust: `clients/Cargo.toml:1–8` ya incluye el proceso de migración a Rust, y `clients/MONOREPO.md:7–30` documenta tres crates para el cerebro (`pycompat`, `gate`, `lines`). Estos contienen compatibilidad con semántica Python, reglas puras y el parser, pero **no equivalen a un ejecutable del cerebro completo**. En la base de desarrollo se contabilizaron 154 archivos Python (68.267 líneas físicas), 120 Swift (37.314) y 76 Rust (41.817). Las líneas físicas sirven para dimensionar, no miden esfuerzo, calidad ni código que debamos reescribir necesariamente. Los 11 E2E que acabamos de aprobar ejercitan clientes Rust con el cerebro Python y escritorio/modelo ficticios, no un cerebro Rust completo.

### Lo que significa «local real»

- El objetivo principal es una edición que ejecute planificación visual, reconocimiento de voz, decisiones de seguridad, captura y actuación **en el propio equipo**, sin que prompts, pantalla, audio, notas, accesibilidad o telemetría privada necesiten salir de la máquina para que la tarea funcione.
- Una vez instalados programa y modelos compatibles (archivos y licencias verificados), debe funcionar con la conectividad externa desactivada. Descargas de modelos/actualizaciones son operaciones separadas, explícitas y verificables; no descarga automática durante una tarea. Un endpoint `127.0.0.1` por sí solo no prueba inferencia on-device. Tampoco una CLI local de OpenCode con backend hospedado.
- OpenRouter y los adaptadores existentes siguen siendo compatibles en una modalidad legado separada y explícita si Owell desea mantenerla. Nunca fallback remoto desde Local Real. No confundir la capacidad de un modelo para recibir imágenes con sus resultados en grounding visual/seguridad. No se requiere pago por API para la operación local; sí recursos físicos, electricidad, tamaño del modelo y tiempo de cómputo.
- El primer camino local debe ser inferencia directa mediante un servidor/proceso de modelos controlado por Freefall. Por ejemplo, `llama.cpp` admite modelos multimodales a través de [su soporte oficial de visión](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md); en muchos modelos hay un GGUF de pesos y un proyector multimodal compatible. No es una garantía de precisión, rendimiento, uso de herramientas ni soporte para todos los equipos. El servidor debe quedar restringido a inferencia sin capacidades de ejecución independiente, y el modelo se verifica con fixtures. [ONNX Runtime](https://onnxruntime.ai/docs/api/) permite integrar los modelos de voz con su C API; el API de Rust aparece como comunitario, por lo que no debe prometerse una migración de audio sin pruebas y revisión de dependencias.
- OpenCode es una integración adicional condicionada, no un requisito para un MVP offline. El estado de la rama `dev` sigue siendo diagnóstico V2.7.0 sintético; no se debe intentar convertirlo en soporte Drive simplemente cambiando el lenguaje del cerebro. Si se usa OpenCode más adelante, habrá que demostrar que el modelo ejecuta en el equipo, no tiene herramientas independientes, no reenvía datos ni activa un proveedor cloud.

### Arquitectura objetivo conceptual

```text
Native client (Swift macOS / Rust Win/Linux)
  │ captura autorizada, AX enmascarada, audio local; IPC versionado
  ▼
Rust brain: orchestration → model adapter (local VLM) → parser → safety gate
  │                           local speech / local model runtime             │
  │                    no third-party control or tool execution              │
  └──────────────────────────── authorized commands only ──────────────────► client
                                     stop / consent / readback
```

Separar crates hexagonales por responsabilidades como `brain-domain`, `planner`, `model-runtime`, `speech`, `session`, `egress`, `storage` y `diagnostics`, reutilizando los crates ya existentes y sin duplicar parser, gate o protocolo. Son nombres propuestos, no directorios ya creados. El modelo no controla directamente el sistema; el ejecutor y consentimiento de Freefall continúan como barrera. La opción de Blood en un experimento no debe introducir dependencias de producción, transporte de datos sensibles, credenciales, lógica de seguridad ni acceso a UI.

**Por qué no un cambio masivo:** Blood tiene propuestas interesantes de compilación incremental, propiedad y concurrencia, pero su [README oficial](https://github.com/anomalyco/blood) advierte que es pre-alpha, que todavía hay huecos en el análisis de propiedad y que su criptografía/TLS carecen de auditoría. Aunque el producto sea offline, importan madurez del compilador, seguridad de memoria, FFI con motores de inferencia y plataformas. Rust ya es parte del proyecto; reduce el riesgo de dos nuevos runtimes y facilita aprovechar pruebas y dependencias fijadas. La rapidez de inferencia de un VLM depende principalmente de modelo, cuantización, resolución, hardware, backend, caché y cantidad de tokens; no atribuir automáticamente a Rust o Blood una mejora del tiempo del modelo.

**Criterio de decisión:** fases pequeñas con artefactos verificables. Mantener el plan Freefall/OpenCode y la rama `dev` preservados; no reescribir código al preparar esta propuesta. La migración debe ganar de forma demostrable en RAM de orquestación, arranque, CPU local, mantenibilidad o distribución, con ninguna regresión en funcionalidad y seguridad. El usuario decidirá cuándo pasar de propuesta a implementación.

---

## Índice

- [01. Arquitectura: llevar el cerebro a Rust sin reescribir los clientes](#seccion-01)
- [02. Blood: qué mejoraría y qué pondría en riesgo](#seccion-02)
- [03. Rendimiento: qué ganaría Freefall al cambiar de lenguaje](#seccion-03)
- [04. Plataforma, privacidad y distribución: qué no conviene reescribir](#seccion-04)
- [05. Decisión de inversión: qué pagaríamos con tiempo de ingeniería](#seccion-05)
- [Apéndice de datos sintéticos](#evidencia-sintetica)

---

<a id="seccion-01"></a>

## 01. Arquitectura: llevar el cerebro a Rust sin reescribir los clientes

**Recomendación:** conservar Swift donde ya resuelve macOS; conservar Python como implementación de referencia; portar primero el parser y la política determinista mediante un comparador sin efectos. El objetivo de Owell es procesamiento e inferencia en el mismo equipo, sin API en la nube. OpenRouter queda sólo como compatibilidad heredada fuera del perfil local. Reescribir el mecanismo de proveedores no habilita OpenCode: cualificar esa ruta y migrar de lenguaje son decisiones independientes. Tampoco se puede atribuir a Rust una mejora en el tiempo o el coste del modelo sin medirlos.

**Base:** [árbol público `dev` usado para las referencias](https://github.com/owellandry/freefall/tree/4ce51b73927f375a263eabac1969f4ecbd1acd24), árbol git `14d92cfe18f152fbdc6a5cc6b60f4eecc8af4e35`, también presente en el commit local `a24dcc6`. Las líneas siguientes se refieren a ese árbol; los archivos marcados “nuevo” son diseños, no implementaciones. No se ejecutó inferencia ni un benchmark de rendimiento para esta propuesta.

## Qué hay realmente

- [`clients/MONOREPO.md:3–32,58–86`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/MONOREPO.md#L3-L32): hoy planifica el proceso Python; el cliente de cada SO captura y actúa. Windows/Linux ya son Rust. macOS ya es Swift. El documento dice que el cerebro distribuido sigue siendo Python; no describe un servidor Rust completo. [`clients/Cargo.toml:1–34`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/Cargo.toml#L1-L34) documenta a la vez la reconstrucción gradual.
- El workspace tiene **siete miembros**. `brain/pycompat` reproduce diferencias de `str`/expresiones regulares de Python, incluidas tablas Unicode. `brain/lines` depende de `pycompat`: gramática de líneas, elementos, teclas, coordenadas y construcción de eventos planeados. `brain/gate` depende de ambos: reglas puras de denegación, combinaciones de teclas, decisión de solicitar un chequeo y lectura de umbrales. **No** sustituye a `SafetyGate` entera ni a `WireGate`, ni ofrece un servicio de sesión. `protocol` contiene los tipos; `core` contiene lógica de los clientes y dobles de prueba; `windows` y `linux` tienen los backends. En [`clients/core/Cargo.toml:17–20`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/core/Cargo.toml#L17-L20), `freefall-lines` es **sólo de prueba**. No hay un binario de servidor en los tres crates del cerebro.
- Frontera ya desplegada: [`protocol/README.md:3–42`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/protocol/README.md#L3-L42), WebSocket `/v1/session`, envolturas JSON y cabecera binaria de medios de 13 bytes. La especificación describe dirección por evento, campos, modos y capacidades. Preservar además orden, ciclo de vida, cancelación, identidad del servidor, consentimiento y tiempos de espera: no los garantiza por sí sola una validación de esquema.

### Superficie Python medida

Se enumeraron los `*.py` **versionados** de `src/freefall` con `git ls-files`, contando líneas físicas incluidas vacías y comentarios; no se usaron números de dependencias ni de código generado como estimaciones de esfuerzo. Se inspeccionaron imports estáticos, también relativos; la tabla usa enlaces representativos, no pretende ser un grafo exhaustivo de llamadas.

| Área | Archivos / líneas | Dependencias y consecuencias para el port |
|---|---:|---|
| `brain/` | 26 / 20.055 | Usa acciones, captura, decisiones, proveedores y seguridad. `brain/loop.py` solo ocupa **13.258** líneas; no conviene traducirlo como un único PR. |
| `safety/` | 8 / 8.763 | Cruza reglas de texto, acciones, config, decisiones y política de salida de datos. `safety/gate.py` tiene 6.887 líneas; el crate homónimo porta un subconjunto. |
| `server/` | 4 / 6.439 | Agrupa sesiones, captura, voz, decisiones, proveedores y tareas; `server/session.py` tiene 3.225 líneas. Separar la máquina de estados de WebSocket y del despacho. |
| `providers/` + `decide/` | 21 / 6.165 + 13 / 2.472 | Contrato del proveedor, streaming, errores y rutas; `decide` importa proveedores. Congelar primero el comportamiento corregido en esta rama. |
| `live/` + `audio/` | 10 / 3.759 + 11 / 2.681 | Voz/tiempo real, medios y modelos; STT local usa extras ONNX según Python/SO. Verificar recursos, formatos y disponibilidad por arquitectura antes de retirar Python. |
| `act/` + `capture/` + `point/` | 12 / 2.569 + 8 / 955 + 4 / 936 | También existe una ruta CLI Python con backends de SO y dependencias externas. El cliente Rust no la sustituye automáticamente. |
| `tasks/` + `mcp/` | 3 / 714 + 1 / 264 | Rutinas dependen de comandos, seguridad y persistencia; MCP depende del servidor y su configuración. Probar ambas interfaces por separado. |
| Módulos en raíz | 33 / 12.495 | CLI, config, catálogo, consentimiento, privacidad y actualización; conservar entrypoint y archivos del usuario, no confundir migrar servidor con migrar CLI. |
| **Total** | **154 / 68.267** | No incluye `tests/`, Rust, Swift ni dependencias vendorizadas en el entorno. |

Inventario primario: [`src/freefall/`](https://github.com/owellandry/freefall/tree/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall) y [`pyproject.toml:19–110`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/pyproject.toml#L19-L110). Allá se fijan MCP, HTTP/WS, imagen, PyObjC por SO, voz opcional y el entrypoint `freefall.cli:main`. Migrar el parser no elimina por sí solo estas dependencias.

## Plan de decisiones, no de sustitución automática

| Hito | Referencia actual → intervención propuesta | Para promover o para volver atrás |
|---|---|---|
| **0. Congelar contratos y alcance** | Usar `docs/FREEFALL-OPENCODE-ROADMAP-AUDITORIA.md` sin editar y `docs/OPENCODE-DEV-STATUS.md:5–34`. Completar inventario de capacidades por CLI/MCP/GUI, proveedor, plataforma, privacidad, modo y voz. Tomar un baseline reproducible con el mismo ordenador, corpus, compilación y proveedor falso. | Publicar resultados separados: pasó, falló, bloqueado, no ejecutado. No convertir una omisión de cobertura en “pasó”. |
| **1. Comparador offline (primer PR propuesto, sin cambio de producto)** | Mantener `src/freefall/commands.py:1012` (`LineParser`), `safety/gate.py:4553` y sus fixtures como referencia. Usar `clients/brain/{lines,gate,pycompat}/src`. Si las suites existentes no capturan el cruce parser→regla, agregar **sólo** `clients/brain/gate/tests/decision_trace.rs`, `tests/test_decision_trace_fixture.py` y un corpus sintético asociado. Comparar comando normalizado, aceptación/rechazo, veredicto, razón y orden. | Exigir cero diferencia no explicada. Cualquier permiso más amplio, nueva excepción o pérdida de contexto invalida la promoción. Comparador sin red, sin capturas reales ni despacho; si no aporta casos nuevos, no crear herramienta duplicada. |
| **2. Máquina de sesión pura y servidor experimental** | Anclas: `server/__init__.py:507` (`serve`), `server/session.py:467` (`Session`), `server/dispatch.py:161` (`WireGate`), `brain/loop.py:2635` (`Brain`). Nuevo `clients/brain/session/src/{state,transition,ports}.rs`: entrada tipada → estado + **intenciones**, sin sockets ni escritorio. Nuevo ejecutable `clients/brain/runner/src/main.rs`; el adaptador de transporte usa `clients/protocol`. Puertos mínimos: reloj, flujo del modelo, observación y salida de eventos; implementaciones iniciales todas falsas. | Reproducir desconexión, ACK/NACK, cancelación, expiración y confirmación. Normalizar IDs aleatorios y origen del reloj, **no** el orden causal ni una acción faltante. Cero accesos externos; Python sigue como único servidor predeterminado. |
| **3. Primer flujo vertical sin efectos** | Usar `clients/core/tests/brain_e2e.rs`, `clients/scripts/fake_brain.py`, `tests/test_protocol_spec.py`, `clients/protocol/tests/spec.rs` y `app/Tests/FreefallCoreTests/ProtocolSpecTests.swift`. Añadir adaptador de modelo grabado y ejecutar el mismo guion dos veces, una por motor, contra clientes falsos. | Mismos eventos semánticos, razón de finalización y número de acciones planeadas; ningún input publicado. En sombra: no conectar simultáneamente ambos cerebros al mismo escritorio o proveedor real. Los 11 E2E históricos eran cliente Rust + **cerebro Python**, no certificación del nuevo binario. |
| **4. Proveedores y rutinas, por contrato** | Extraer el contrato de `providers/base.py:245`; implementar primero un adaptador de modelo con pesos residentes en el equipo. Mantener `providers/openrouter.py:67` en el perfil heredado, nunca como alternativa automática al local. Respetar `safety/egress.py:177–203`, `consent.py`, `server/routines.py` y `tasks/routines.py`; mantener los fixtures de rutas `protocol/fixtures/egress-cases.json`. Diseñar más adaptadores sólo por necesidad demostrada. | Reproducir SSE fragmentado, interrupción, contabilidad, rutas efectivas, denegación antes de captura y confirmación. **OpenCode continúa exclusivamente donde hoy está cualificado**: probar contrato offline, nunca usar Drive ni permitir fallback silencioso. Un puerto local tampoco prueba inferencia local. |
| **5. Distribución por plataforma, después** | Conservar UI y permisos Swift (`app/Sources/FreefallClient/{BrainProcess,BrainConnection}.swift`) y backends Rust. Evaluar CLI, MCP y voz por separado. Activos a revisar en etapa autorizada: `scripts/dmg_brain.py`, `clients/windows/packaging/build-msi.ps1`, `clients/linux/packaging/build-appimage.sh`; no tocarlos en el piloto. | Prueba real en cada SO/arquitectura y modalidad soportada: instalación limpia, actualización, arranque, parada, sesiones simultáneas y rollback. Elegir motor **antes de comenzar** una sesión; si falla con ACK incierto, detener, no reintentar en el otro cerebro. Mantener Python y su entorno de recuperación hasta demostrar cobertura completa. |

Las rutas propuestas son límites lógicos, no una obligación de crear un crate por cada función. El módulo de dominio no importa los backends de SO ni el adaptador de proveedor; el ejecutable ensambla los puertos. Se evita un puente Python↔Rust de ida y vuelta en cada evento hasta que el perfil demuestre su necesidad. Usar el contrato de proceso ya existente reduce los cambios de ABI y no exige rediseñar los tres clientes.

## Evidencia de paridad ya utilizable y límites

Al inspeccionar las matrices de los JSON versionados había **27.518** entradas en `lines_cases.json:lines`, **422** en `sessions`, **13.362** en `gate_cases.json:cases` y **3.796** casos de configuración. Son entradas, no un número de pruebas ejecutadas aquí. Las listas `rules` y `texts` de [`pending_rust.json`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/brain/gate/tests/pending_rust.json) están vacías en esta revisión: no hay excepciones **declaradas** en ellas, no una garantía universal. En caso de divergencia de seguridad, no promediar ni elegir la respuesta permisiva. El procedimiento del repositorio admite registrar diferencias pendientes para el desarrollo; bloquear su uso como política única de producción mientras existan pendientes.

[`Makefile:112–137`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/Makefile#L112-L137) proporciona `make test-gate-parity`, `make test-lines-parity`, `make test-protocol` y `make test-clients`. La parte Swift de protocolo requiere macOS. `make parity-fixtures` se menciona para el repositorio de desarrollo, pero **no hay tal target en el Makefile de este checkout**: si se necesita regenerar grandes fixtures, obtener o documentar el generador reproducible antes de cambiarlos; no reemplazar resultados esperados para que pasen. La revisión aquí fue estática; [el estado de dev](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/docs/OPENCODE-DEV-STATUS.md#L52-L59) distingue la ejecución previa real de las pruebas bloqueadas o no corridas.

**Mediciones para decidir:** separar arranque de proceso→listo, parser+gate por lote, input sintético→primer plan, cancelación→parada, RAM en reposo y pico, bytes de distribución instalada y éxito por tarea. No mezclar ejecución en frío/caliente ni comparar Rust compilado en debug con el binario de release. Medir latencia del proveedor por separado con los mismos deltas grabados. Si no aparece una mejora que el usuario perciba o un ahorro de mantenimiento/distribución demostrado con umbrales acordados *antes* de medir, mantener el comparador y detener la migración en ese punto.


### Condición adicional de Owell: demostrar «local real»

Definir un perfil **offline estricto** que no herede el proveedor predeterminado ni las credenciales de nube. El límite no es el lenguaje. Hoy [`src/freefall/safety/egress.py:40–109`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall/safety/egress.py#L40-L109) puede clasificar algunas rutas autohospedadas por su host de loopback y ya distingue etiquetas cloud de Ollama; no convertir esa heurística en prueba de dónde corre el modelo. Si se usa OpenCode, comprobar también el proceso y proveedor aguas arriba, directorio dedicado, pesos disponibles y que no transmite entradas; hasta entonces seguir con su fixture sintético y el bloqueo actual.

Prueba de aceptación nueva: en cada OS y hardware objetivo, preinstalar pesos de un modelo con visión, tokenizer y, si se desea voz, STT local. Registrar sus versiones/procedencia sin transcripciones; distinguir el aprovisionamiento voluntario inicial de ejecutar Freefall offline. Sin credenciales, sin red externa para el árbol completo de procesos, sin captura real y con un escritorio sintético, completar una tarea no guionizada con inferencia efectiva local; el fake solo verifica el contrato. Verificar el caso negativo: sin pesos, con alias cloud, puente/proveedor desconocido o voz exclusivamente remota, mostrar «no disponible» antes de capturar, no pedir claves ni activar fallback. Comprobar por separado planificación, decisión, visión, voz, puntero y telemetría, incluidos procesos hijos: un puerto 127.0.0.1 es un destino inmediato, no evidencia del siguiente salto. Tras aprobar el ensayo aislado, probar con consentimiento y sin red la sesión nativa en el equipo objetivo. Reportar modelo y cuantización, RAM/VRAM pico, primer token, tiempo de tarea, tasa de éxito y experiencia con memoria insuficiente. Hasta hacerlo, **no hay afirmación de rendimiento ni de capacidad local real verificada en el hardware de Owell**.

---

<a id="seccion-02"></a>

## 02. Blood: qué mejoraría y qué pondría en riesgo

**Decisión: no hacer Blood una dependencia del usuario ni del proceso que controla su escritorio.** Sí tiene un uso de investigación: una herramienta separada, sin permisos ni red, que inspeccione metadatos de modelos de laboratorio sin cargarlos ni generar tokens. Si no se identifica una mejora que justifique mantener un cuarto lenguaje, tampoco haría ese piloto. No instalaría Blood para añadir OpenCode: son proyectos distintos; usar el lenguaje del mismo propietario no aporta compatibilidad con el protocolo.

**Base, 30 de diciembre de 2026.** Freefall: árbol local de `dev` `a24dcc6`, enlazado abajo por el commit público equivalente `4ce51b7`. Blood: [revisión de desarrollo 7fa5b74](https://github.com/anomalyco/blood/commit/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8), no una promesa de una futura versión estable. Investigación documental; no instalamos ni ejecutamos Blood ni medimos una versión de Freefall escrita en él.

### Qué ofrece realmente

| Dimensión | Evidencia primaria y consecuencia para Freefall |
|---|---|
| Estabilidad y mantenimiento | El proyecto se declara prealfa temprana y no promete compatibilidad antes de 1.0. El compilador se autohospeda; el lenguaje y sus bibliotecas principales viven en el mismo repositorio. Licencia MIT; aceptan incidencias, pero no PR externos en esta revisión. Poder mantener un fork no equivale a poder enviar y recibir una corrección del proveedor rápidamente. [Estado](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/README.md#L19-L33) · [repositorio y contribuciones](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/README.md#L224-L241). |
| Propiedad y aislamiento | Hay comprobación de propiedad, sin recolector, pero los mantenedores advierten que el verificador acepta algunos programas inseguros. El código nativo vinculado posee los privilegios del proceso; las declaraciones de capacidades **no son una caja de aislamiento**. Un contrato comprobado durante la ejecución no es una prueba formal. No colocar el lenguaje dentro del proceso que ya tiene permisos sobre pantalla, micrófono, teclado o accesibilidad. [Política del propio proyecto](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/.github/SECURITY.md#L25-L40). |
| Red y proveedores | Hay HTTP, JSON, gRPC, RPC y herramientas de pruebas sin sockets. Su propia política desaconseja en producción su criptografía y TLS por falta de auditoría independiente. Poder integrar una biblioteca externa no acredita una nueva ruta de datos ni su comportamiento con credenciales. Mantener el transporte actual y el bloqueo de OpenCode; ni siquiera un broker local demuestra inferencia local. [Bibliotecas](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/README.md#L183-L218) · [aviso de los autores](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/.github/SECURITY.md#L36-L42) · [bloqueo antes de crear proveedor](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall/providers/opencode.py#L21-L33). |
| Concurrencia y tests | Tareas en un ámbito, carrera/cancelación y espera de finalización; servicios sustituibles (p. ej., reloj), pruebas por propiedades y verificación de modelos **finitos**. Útil para comprobar determinismo; no demuestra que se cancele a tiempo la captura real ni que un servidor remoto haya parado. En WASM el runtime documenta un único hilo. [Modelo](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/README.md#L25-L31) · [simulación](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/README.md#L104-L117) · [límite WASM](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/docs/guide/ffi.md#L55-L63). |
| Interoperabilidad | Puede exportar ABI C, cabeceras y bibliotecas dinámicas; las estáticas no están disponibles para todos los objetivos. Los búferes cruzan como puntero y longitud: propiedad, aliasing y errores requieren un contrato explícito. Ciertas trampas nativas se comunican como retorno cero más un estado por hilo; confundir cero con éxito sería un fallo de integración. No incrustarlo por FFI para el primer ensayo: un proceso de prueba desechable limita el alcance de un fallo. [Contrato](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/docs/guide/ffi.md#L22-L29) · [artefactos](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/docs/guide/ffi.md#L47-L57). |
| Empaquetado reproducible | Sin registro central; dependencias desde Git y catálogo propio. Permite fijar versión del compilador y revisión de dependencias, guardar `package.lock` y prohibir descargas automáticas (`--frozen`/modo sin red con las dependencias preparadas). Windows maneja la instalación de versiones de otra manera. Añadirlo al instalador crearía otra cadena de compilación, verificación y actualizaciones; no trasladar trabajo ni descargas al usuario de Freefall. [Dependencias y bloqueo](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/docs/guide/packages.md#L46-L80). |

### ¿Dónde funcionaría? Compilar no es soportar

- **Mac:** Freefall declara macOS **14+ en Apple Silicon** y no distribuye para Intel ([README:44](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/README.md#L40-L45); [SwiftPM:41](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/app/Package.swift#L37-L44)). Blood documenta macOS **15.0** para su binario arm64 oficial. Su objetivo Intel exclusivamente cruzado no resuelve esa diferencia. No elevar el mínimo de Freefall ni confundir una opción de despliegue del compilador con soporte verificado en Sonoma.
- **Linux:** x86-64 cuenta con CI del proyecto y binario de distribución; el arm64 se compila de forma cruzada y tiene prueba de humo en QEMU. Su entorno de desarrollo con glibc exige glibc 2.27+ y Clang 16+, y declara familias concretas de CPU por defecto; compilaciones genéricas requieren configuración. La interfaz nativa además añade Vulkan, wgpu-native y bibliotecas de escritorio. Un ejecutable de consola que funciona en Ubuntu **no** demuestra paridad de captura, portales, accesibilidad o AppImage en hardware real.
- **Windows:** x64 experimental, incluso con binario y CI; ARM64 principalmente cruzado. La guía distingue la comprobación reciente del compilador/empaquetado de las pruebas de UI y ABI, que no se habían repetido tras la reescritura del almacenamiento del compilador. El compilador necesita Clang y MSVC/SDK; son requisitos de compilación, no necesariamente del cliente final. Un bridge C no elimina la validación nativa de MSI, cancelación y permisos.
- **WebAssembly:** `wasm32-unknown-unknown` ofrece una vía para un cálculo aislado; WASI presenta límites de E/S e hilos. Carecer de imports de host en **un módulo concreto** no demuestra que cualquier programa Blood sea inocuo; el aislante sigue siendo el host y sus límites de memoria/tiempo.

Fuentes: [matriz oficial, con nivel de evidencia por objetivo](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/docs/targets.md#L7-L21), [requisitos del compilador](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/README.md#L54-L65), [requisitos adicionales de UI](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/README.md#L152-L159), [alcance real de las pruebas Windows](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/docs/windows-bootstrap.md#L1-L25).

### Qué significan sus benchmarks para este producto

Los autores midieron **25–27 % menos bytes comprimidos** en un módulo WASM de seis cargas, no 25–27 % menos tiempo, RAM o consumo de tokens. Por ejemplo, optimizando por tamaño: 56.040 B de Blood frente a 74.777 B de Rust bajo gzip. La [tabla reproducible del proyecto](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/bench/wasm/README.md#L131-L146) especifica las versiones; el [apartado de límites](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/bench/wasm/README.md#L156-L179) identifica una comparación regex con algoritmos distintos, excluida del recuento de victorias. Nada de ello mide un DMG, un MSI, un AppImage, el transporte SSE, la accesibilidad o la espera del modelo en Freefall. El benchmark [de Freefall](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/scripts/latency_bench.py#L15-L30) separa tiempos locales y espera sintética del proveedor: medir ambos por separado, no prometer que el cliente acelera el modelo remoto.

### Requisito local real: pesos, voz e inferencia en el equipo

**No confundir cuatro operaciones diferentes:** leer el contenedor del modelo, ejecutar sus capas en CPU/GPU, transformar audio a texto y autorizar acciones de escritorio. Blood tiene [un lector de GGUF v2/v3](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/pkg/gguf/README.md#L1-L23). Lee cabeceras, pares clave-valor y descriptores de tensores sin ejecutar el modelo; varias operaciones declaran no reservar memoria de heap. Eso **no** significa inferencia sin memoria ni descompresión de los pesos en GPU. En el [inventario de paquetes de esta revisión](https://github.com/anomalyco/blood/tree/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/pkg) hay soporte numérico, BLAS, GPU, audio y GGUF; no encontré un backend de inferencia ONNX, llama.cpp ni transcripción Whisper listo para sustituir los de Freefall. Es una conclusión sobre el repositorio inspeccionado, no una afirmación universal sobre el ecosistema.

- **Planificador:** un runtime como [llama.cpp](https://github.com/ggml-org/llama.cpp) sabe ejecutar modelos GGUF compatibles. Para una variante multimodal hay que certificar el modelo **y** los componentes visuales correspondientes; el sufijo GGUF no acredita comprensión de capturas ni precisión de coordenadas. Con un runtime separado se conserva el motor nativo; con una FFI Blood→C se conserva también ese motor, pero se asumen de nuevo propiedad de búferes, colas, cancelación, versiones ABI y empaquetado. Ninguna de las opciones abarata por sí sola la inferencia.
- **Voz:** el proyecto ya fija [onnx-asr y ONNX Runtime](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/pyproject.toml#L81-L90) y describe [pesos locales verificados](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/README.md#L467-L477) y un [servidor Whisper local](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/README.md#L259-L273). Una futura migración de host podría mantener la [API C de ONNX Runtime](https://onnxruntime.ai/docs/get-started/with-c.html); faltaría portar y validar pre/postprocesamiento, segmentación y selección de dispositivo, no sólo invocar una sesión. El modo local de la voz no impide que un planificador distinto mande el texto a la nube.
- **Memoria y contabilidad:** medir RSS del árbol de procesos, memoria dedicada/compartida de la GPU bajo la misma plataforma (sin sumar dos veces memoria unificada), pico de arranque, modelo caliente, tamaño y cuantización idénticos, contexto y caché KV, visor/proyector y STT residentes simultáneos. Registrar latencia a primer token, tokens/s, transcripción por segundo de audio, y tiempo hasta liberar memoria al cancelar. No deducir ninguno de ellos de los bytes comprimidos del programa o del lector GGUF.
- **Frontera offline:** preparar explícitamente binarios, pesos, licencias, cuantización y versiones antes de la prueba; alternativamente, aprovisionarlos desde almacenamiento local ya verificado. Probar el arranque en frío sin internet con **todos** los procesos y descendientes sin salida externa. Mantener sólo el IPC necesario y autorizado (socket local o loopback autenticado y con destino fijado, según plataforma). Sin descargas perezosas, proxy, actualización, telemetría, plugins externos ni fallback a OpenRouter; este último puede seguir en el producto, pero no en este perfil. Si falta un peso o auxiliar, fallar de forma explícita **antes de capturar**. TLS no interviene en un cálculo puro; sí importaría al introducir descargas o canales TLS, sin cambiar la advertencia del proveedor. Una respuesta de OpenCode en loopback sólo prueba dónde está el intermediario.

### Un experimento pertinente, sin tocar el escritorio

**Pregunta:** ¿aporta valor una utilidad local que identifique e inspeccione el formato de modelos GGUF de prueba antes de cargarlos, frente a usar la biblioteca ya necesaria para la inferencia? Si la meta exclusiva es tener un Freefall offline funcional, empezar por los motores existentes y omitir incluso este piloto; un inspector no produce texto ni transcribe.

1. **Si se aprueba:** por ejemplo, en una rama temporal, `experiments/blood-gguf-inspect/`, sin referencias desde la construcción normal. Recibir por stdin exclusivamente cabeceras/extractos sintéticos con tamaño de archivo declarado y límite explícito de bytes; devolver JSON de estado, versión, número de tensores y arquitectura cuando exista. Usar el paquete [gguf ya publicado en el árbol](https://github.com/anomalyco/blood/blob/7fa5b744a0f966f4250ef1c42d55f6b97feb9bb8/pkg/gguf/README.md#L7-L23), sin descargar pesos reales y sin lanzar el modelo. Una cabecera válida no verifica integridad de pesos, seguridad, soportabilidad, existencia de proyector ni capacidad visual.
2. **Oráculo:** fijar el escritor/lector GGUF de referencia de [ggml](https://github.com/ggml-org/ggml/blob/master/docs/gguf.md) o llama.cpp a un commit y generar datos independientes. Probar archivos mínimos v2/v3, sin metadatos opcionales, múltiples tensores, cabecera incompleta y formato fuera de soporte; distinguir «faltan bytes», «datos rechazados» y «válido sólo como metadatos». Definir un subconjunto común y documentar divergencias en vez de concederle siempre la razón al mismo lector; nunca alimentar el resultado a una autorización de ejecución.
3. **Ejecutar en entorno desechable** sin red, credenciales ni acceso al escritorio; compilador y dependencias fijados y verificados antes de desconectar. Comparar con la herramienta del backend ya necesario, no con un producto hipotético. Registrar fidelidad del JSON esperado, bytes leídos, pico de memoria de proceso, latencia fría y por lote, instalación/compilación limpia, tamaño y mantenimiento; publicar también resultados sin mejora. Este ensayo no mide inferencia ni exige licencia de redistribución de un modelo real.
4. **Cierre propuesto:** máximo dos jornadas de ingeniería, no garantía de esfuerzo. Exigir todas las salidas esperadas, errores reproducibles, compilación sin descargas y repetición en entorno limpio. Si ya resuelve la necesidad el backend de inferencia, mantenerlo y no crear un duplicado. Abandonar si requiere enlazarlo con el proceso privilegiado, perder soporte de plataforma o publicar binarios prealfa a usuarios. No añadirlo al instalador y mantener los tests de Freefall independientes.

**Qué queda expresamente fuera:** HTTP/SSE real de OpenCode/OpenRouter; secretos, TLS y políticas de consentimiento; clasificador de seguridad y ejecución de acciones; captura de pantalla/audio, cancelación de teclado y ruta Drive; Swift/Accessibility en macOS; clientes Rust nativos; instaladores y actualizador. Los [bloqueos FF-05, FF-07 y FF-08](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/docs/OPENCODE-DEV-STATUS.md#L21-L31) son requisitos del producto, no problemas que desaparecen al cambiar de lenguaje. Reabrir la decisión sólo cuando haya continuidad del compilador, soporte de los sistemas de Freefall y una ventaja de producto reproducible que Rust en la misma carga no dé con menos coste.

---

<a id="seccion-03"></a>

## 03. Rendimiento: qué ganaría Freefall al cambiar de lenguaje

**Dictamen:** no hay una medida que justifique reescribir el programa. Hay una candidata a experimento: el filtro de cambios de imagen de la captura Python, **si** el perfil del cliente que se distribuirá confirma que pasa por él. No es el filtro de permisos del agente. Los crates Rust existentes de líneas y políticas sirven para comprobar paridad; tampoco demuestran por sí mismos dónde se consume el tiempo. Adelantar el primer feedback, enviar menos imágenes y reducir llamadas innecesarias son objetivos distintos de reducir CPU. Mantendría Python como referencia ejecutable y OpenCode limitado al diagnóstico.

**Referencia de código:** árbol de [Freefall `a24dcc6`](https://github.com/owellandry/freefall/tree/a24dcc6c3de8b00de806335c9b3834fee6f5e374). Los números históricos vienen de versiones y máquinas documentadas en el repo; no son benchmarks nuevos de `dev`.

## Qué se sabe

| Pregunta | Evidencia y límites |
|---|---|
| ¿Dónde se van los segundos antes del primer clic? | En la [misma versión simulada](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/BENCHMARKS.md#L131-L169), con 20 tareas por escenario en M1 Pro, el p50 hasta la primera acción de clic fue **26 ms** con planner y decisor inmediatos, **1660 ms** al inyectar 1200 ms a primer token y 400 ms a decisión, con jitter. Scroll sin modelo: **4 vs 6 ms**. STT fue instantáneo en ambos. No es una medición del OpenRouter actual ni un 98 % de tiempo atribuible a la red; tampoco mide la velocidad de Python frente a otros lenguajes. |
| ¿Hay otras mejoras sin cambiar de lenguaje? | En otro [experimento histórico](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/BENCHMARKS.md#L211-L250) con banner animado, imágenes enviadas por clic bajaron de **7,7 a 5,0** de media; en búsqueda, de 6,8 a 5,4 y el p50 de fin de tarea pasó de 3064 a 3056 ms. Menos imágenes no son necesariamente menos dinero o tareas más rápidas. El [ensayo Codex](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/BENCHMARKS.md#L171-L209) adelantó el inicio de un servidor simulado con 1500 ms de espera inyectada; muestra cómo se desplaza trabajo fuera del camino crítico, no que se elimine ese coste ni que convenga arrancar servicios antes de autorizar la ruta. |
| ¿Arranque lento? | [20 procesos nuevos en M1 Pro](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/BENCHMARKS.md#L313-L329): escucha WebSocket p50/p90 **148/162 ms**; primer frame de cliente simulado **158/173 ms**. No incluye arranque gráfico, gestor de permisos ni inicialización de captura real. Medir también primera tarea tras arrancar: diferir imports puede trasladar la espera. |
| ¿El informe antiguo mide captura real? | [No](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/BENCHMARKS.md#L287-L307): captura y JPEG del simulador dibujan con PIL; edad del frame, ciclo de inferencia simulado, acción, app y verificación tienen relojes diferentes. Los percentiles de etapas solapadas no se suman. |
| ¿OpenCode es más rápido/barato? | [`create` falla antes de cualquier verificación remota](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall/providers/opencode.py#L23-L35). La fixture mide interoperabilidad, no inferencia. Esta investigación no usó claves, facturación ni modelos y no propone levantar ese bloqueo para medir. |

### Medición nueva: CPU y memoria del filtro visual, sin dispositivos

Ejecuté el [harness del repo](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/tests/bench/capture_gate_cost.py#L1-L50) contra el SHA indicado en Linux x86_64, AMD EPYC 9V74, Python 3.12.16 y Pillow 13.0.0, máquina compartida. Dos imágenes RGB sintéticas de 1280×800. Ocho procesos frescos por escenario; un frame de calentamiento dentro de cada proceso y 100 frames medidos por proceso. Se alternaron escenarios en bloques ABBA/BAAB, no implementaciones. Los números son **medianas entre los ocho resultados de cada proceso**, no percentiles agrupados de los 800 frames ni intervalos de confianza.

| Escenario | p50 CPU/frame | p95 CPU/frame | Rango de p95 entre procesos | Mediana del RSS pico del proceso |
|---|---:|---:|---:|---:|
| Misma imagen blanca | 1,03 ms | 3,69 ms | 2,04–6,62 ms | 31,4 MiB |
| Alternancia blanco/negro | 5,62 ms | 12,45 ms | 7,33–24,76 ms | 32,4 MiB |

El pico incluye intérprete, bibliotecas e imágenes de prueba; no es memoria exclusiva del algoritmo ni RAM de Freefall. No se midieron JPEG, backend de pantalla, tráfico, GUI ni comparativa Rust/Blood. La dispersión impide usar diferencias pequeñas como decisión. La carga blanco/negro **no** representa animación pequeña, una pestaña real ni cambios de color sin cambio de luminancia.

Reproducción en un entorno con las versiones indicadas (cada invocación, proceso nuevo):
```sh
# Desde el checkout de referencia, con el intérprete/venv fijado.
for mode in idle churn churn idle churn idle idle churn idle churn churn idle churn idle idle churn; do
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/src" python tests/bench/capture_gate_cost.py "$mode"
done
```
Los 16 registros con metadatos se conservan en el apéndice de datos sintéticos de este documento.

## Dónde perfilar antes de portar

1. **Contabilidad engañosa, no necesariamente lentitud.** En [`capturer.py:64–91`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall/capture/capturer.py#L64-L91), `t1` se toma al salir de `grab`; después se ejecuta `gate.check` y solo para frames aceptados se codifica JPEG. El `encode_ms` actual incluye **gate + JPEG** y no se actualiza en frames descartados. Añadir en un experimento contadores separados por todos los frames (`grab_ms`, `gate_ms`, `jpeg_ms` con N/A para descartados), `kept/total`, `changed`, edad del frame más reciente y bytes resultantes. Versionar el significado de la métrica vieja antes de cambiarlo.
2. **Copias, no “Python” en abstracto.** [`gate.py:97–145`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall/capture/gate.py#L97-L145) materializa `rgb.tobytes()` incluso para píxeles idénticos: 1280×800×3 = 3 072 000 bytes antes de comparar. Una imagen distinta puede disparar conversión a gris, remuestreo y diferencias locales. Pillow ya realiza operaciones de imagen por biblioteca; traducir el bucle sin evitar copias o añadiendo otra copia en FFI/IPC podría perder. Perfilar tiempo exclusivo, asignaciones, origen del frame y distancia hasta el consumidor por plataforma; no copiar pantallas a un proceso nuevo solo para demostrar un benchmark.
3. **Latencia de decisión, inferencia y coste son distintos.** Marcar en el monotónico de cada proceso: referencia de solicitud → solicitud preparada → primer token/evento → primera línea válida → decisión sobre la acción → confirmación del cliente simulado → evidencia de finalización. Si hay dos relojes, correlacionar por ID de tramo y medir duración por proceso, no restar relojes sin calibrar. Contar llamadas de planner y decisor, cancelaciones, reintentos, imágenes y bytes por **tarea exitosa**, y publicar fallos y coste total del lote. Ahorro monetario solo con uso facturado verificable de la misma ruta/modelo y precios aplicables; un mock cuesta cero y no estima una factura. No registrar prompts, pantallas, tokens de autenticación ni contenido de acciones.
4. **RAM y arranque.** Medir por separado arranque de servicio hasta escucha, sesión, primer frame, primera acción válida, RSS del proceso y memoria de todo el árbol al estar listo y tras 10/100 tareas. Pico y estable no son iguales. Usar PSS si se agrega memoria compartida en Linux; otra métrica nativa debidamente etiquetada por sistema. Distinguir un proceso recién creado con caché de archivos caliente de un arranque en frío del sistema. Registrar tamaño comprimido del instalador y desplegado independientemente; el tamaño de Wasm de otro programa no resuelve ninguna de estas métricas.

## Si el objetivo es inferencia realmente local: medir el motor y el producto por separado

Una interfaz Python, Rust o Blood puede enviar exactamente el mismo trabajo al **mismo motor local**. Ningún resultado anterior dice cuánto tardará el modelo en la máquina de Owell ni demuestra que cambiar el lenguaje del host acelere sus kernels de CPU/GPU. Tampoco es suficiente que el proceso escuche en localhost: la ruta completa de planner, decisión y, si se usa, voz debe funcionar sin Internet, sin fallback a servicios externos. El [README de Freefall](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/README.md#L121) ya menciona un modo Local con Ollama en Mac; eso no certifica que OpenCode ni otro motor de inferencia queden cualificados en las tres plataformas.

**Prueba de aceptación futura en el equipo objetivo, no ejecutada aquí**; usar solo pesos licenciados, disponibles localmente y aprobados. No hacen falta credenciales externas: sin red saliente y con pantallas/entradas sintéticas. Separar cuatro tramos:

| Tramo | Comparación controlada | Métricas que permiten decidir |
|---|---|---|
| 1. Carga y reposo del motor | Proceso frío (distinguir caché de disco caliente), primera carga de pesos frente a proceso y modelo residentes; medir host solo y host+motor. | Tiempo hasta listo y hasta primera respuesta válida, RSS/PSS del árbol en reposo y pico, VRAM dedicada usada/reservada o presión de memoria unificada; no sumar RAM y VRAM si son la misma memoria física. Anotar si hay aproximaciones, intercambio a disco, OOM o degradación térmica. |
| 2. Prompt visual y prefill | Mismos bytes de entrada sintética, dimensiones, número de frames, preprocesador, tokens de texto/imagen, plantilla, modelo/proyector y cuantización. Incluir texto sin imagen como control; distinguir caché de prefijo fría y caliente. | Tiempo de recodificación/copia, preprocesado y codificador visual; tiempo de prefill (procesamiento del prompt), TTFT de pared, tokens de entrada/s si el motor lo expone. Medir visión por separado: un benchmark exclusivamente de texto no la incluye. |
| 3. Decodificación y verificación | Misma longitud máxima, parámetros de muestreo/semilla, contexto, KV/cache, motor/versiones, configuración de CPU/hilos, offload y dispositivo; anotar diferencias de kernels si no se controlan. Separar una llamada del planner de eventuales llamadas del decisor. | Milisegundos entre tokens y tokens generados/s tras el primero, primera línea válida, porcentaje de outputs válidos y éxito por tarea. Comparar tareas completadas, no premiar texto corto incorrecto ni omitir las comprobaciones. |
| 4. Producto y consumo | Ejecutar la misma batería a través de cada host, con el mismo runtime ya configurado, flujo de entrada simulado y política de autorización idéntica; CPU sola y acelerada se reportan **por separado**. | p50/p95 hasta feedback, primera acción válida y fin; llamadas, reintentos, min de CPU/GPU por tarea, energía (Wh/tarea si hay contador validado); coste local no equivale a “gratis”. Si no hay contador de energía o tarifa especificada, no inventar coste monetario. |

Para separar motores, [llama.cpp documenta mediciones de procesamiento del prompt, generación y capas en GPU](https://github.com/ggml-org/llama.cpp/blob/master/tools/llama-bench/README.md); [ONNX Runtime documenta trazas de sus operadores](https://onnxruntime.ai/docs/performance/tune-performance/profiling-tools.html). Son instrumentos condicionales, **no** una recomendación de ejecutar dos runtimes en producción ni resultados actuales de Freefall. Si cambia simultáneamente host, runtime, cuantización o hardware, la comparación deja de atribuir una ganancia al lenguaje. Antes de anunciar «local en equipos con X GB», exigir la tarea visual completa, con un tope acordado de memoria y sin inferencia remota; publicar los equipos/configuraciones que no la completaron.

## Experimento de decisión, no cronograma de reescritura

- **A, B y C:** A = versión Python fijada; B = una pieza de Rust con la misma entrada/salida; C = Blood solo si existe un adaptador probado para este mismo contrato (si no, «no medido»). No instrumentar tres caminos productivos. Mantener iguales el mecanismo de transporte, salida observable y límites; si se prueba un proceso separado frente a FFI, incluir ese coste y declararlo como variante distinta. Medir también A optimizada para no vender como ventaja del lenguaje un algoritmo mejor.
- **Dos niveles.** Prueba pura con secuencias sintéticas idénticas: reposo, animación parcial, cambio de tamaño, cursor, cambio de color de igual luminancia, cambio grande/heartbeat. Verificar por frame `keep`, `changed`, rectángulo y puntuación (tolerancia preregistrada); no aceptar una ganancia por omitir imágenes relevantes. Prueba integrada con **cliente y destinos simulados**: respuesta, clic simple, scroll, tarea multietapa, fallo y cancelación; salida y decisión esperadas por tarea. Simular también espera y variabilidad (demoras/jitter) con misma semilla, no usar proveedores reales. No relajar autorizaciones, prueba de finalización ni rechazo ante incertidumbre; nunca usar escritorio real, datos o claves de usuario para este experimento.
- **Protocolo reproducible:** fijar SHA de código/fixtures, entorno y arquitectura, intérprete/Pillow y lockfile o compilador y flags de release. Controlar caché y calentamiento. Alternar al menos ocho rondas por par e invertir el orden; por escenario/ronda al menos 30 tareas y fresh process para arranque/RSS. Publicar latencia de reloj de pared de primera acción y terminación p50/p95, muestras por tarea, CPU/frame, llamadas, RSS, bytes y todos los fallos. Registrar hardware y competencia por CPU; intervalos de confianza mediante remuestreo **por ronda** de diferencias emparejadas, además de medidas brutas. Usar [`latency_bench.py:363–392,405–433`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/scripts/latency_bench.py#L363-L433) para no aceptar una versión veloz que no complete las mismas tareas. Su parámetro [`--compare REF --alternate R --runs N`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/scripts/latency_bench.py#L496-L526) compara checkouts; para un ejecutable experimental el runner debe ejercer realmente el candidato y registrar su identidad, no medir dos veces el Python de referencia.
- **Puerta propuesta (no resultado):** paridad funcional/privacidad en todos los casos y plataformas objetivo, mismo o menor número de llamadas/imágenes para las mismas decisiones. Antes de mirar resultados, elegir un objetivo de producto. Por ejemplo, para interactividad: bajar p95 de primera acción o tarea exitosa **al menos 10 % y 50 ms** en el escenario objetivo, con intervalo del beneficio excluyendo cero y sin degradar el otro tiempo p95 más de 5 %. Para batería: al menos **25 % menos CPU por minuto** al mismo ritmo/calidad visual y sin regresión perceptible en la tarea; para memoria: **20 % y 10 MiB menos** en el proceso/árbol de producción definido previamente, no solo en el harness. Son mínimos de ejemplo a acordar, no estimaciones sobre lenguajes. Si solo mejora un microbenchmark y no el objetivo elegido, no adoptar esa pieza.
- **Límite de lo que puede ganar:** si el perfil identifica una fracción serial local `f` del tiempo *de la misma tarea* y la pieza acelera `s` veces, el incremento teórico de velocidad es `1 / ((1−f) + f/s)`, antes de copias o IPC. Para tareas solapadas usar trazas del camino crítico. Sin `f` y `s` comparables no hay porcentaje defendible para Rust ni para Blood. Si ninguna variante cambia una métrica que le importa al usuario, mantener Python y destinar el esfuerzo a completar las garantías que hoy bloquean OpenCode.

---

<a id="seccion-04"></a>

## 04. Plataforma, privacidad y distribución: qué no conviene reescribir

**Recomendación:** conservar Swift en Mac y los clientes Rust de Windows y Linux. Si una medición justifica sacar una parte del cerebro Python, hacerlo detrás del contrato existente. No empezar por captura, micrófono ni ejecución de órdenes: están sujetos a reglas del sistema operativo y cambiar su lenguaje no simplifica su validación. Investigación estática; los resultados de pruebas mencionados a continuación son los registrados en `dev`, no una nueva certificación.

### La frontera ya existe

En [el mapa del repo, líneas 3–29](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/MONOREPO.md#L3-L29), el cliente tiene acceso al escritorio; el cerebro planifica. Ya hay crates Rust para el protocolo, compatibilidad de cadenas/regex con Python, parte del filtro de seguridad y la gramática de órdenes. **No son un cerebro autónomo que se pueda distribuir en lugar de Python.** El [contrato v1, líneas 3–42](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/protocol/README.md#L3-L42) define un WebSocket por sesión, sobres JSON y medios binarios con cabecera de 13 bytes, y describe cómo comprobar compatibilidad entre cuatro implementaciones. [BrainConnection.swift:4–23](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/app/Sources/FreefallClient/BrainConnection.swift#L4-L23) confirma WebSocket también en Mac: **no hay que portar una interfaz XPC para reemplazar el cerebro**. No introducir un nuevo protocolo local ni una biblioteca cargada en el proceso de escritorio sin necesidad demostrada. Una implementación experimental debería recibir únicamente fixtures, nunca una segunda copia de una sesión real.

### Qué preservar y qué verificar en cada sistema

| Plataforma y soporte actual | Qué conservar | Prueba de salida propuesta (datos ficticios, entorno propio) |
|---|---|---|
| **macOS 14+, Apple silicon.** Intel no es una plataforma distribuida. Swift mantiene ScreenCaptureKit, AVFoundation, Speech, ApplicationServices, AppKit y CoreAudio. | Dejar en Swift la identidad de la app, selección de ventana, accesibilidad, lectura de audio, pantalla de consentimiento, llavero y parada. No dar al nuevo cerebro permisos de micrófono ni de automatización. No declarar notarización si el artefacto solo tiene firma ad hoc. | Sobre macOS 14 y una versión más reciente: instalar, actualizar y desinstalar el DMG, aceptar y denegar cada permiso por separado, cambiar de ventana y revocar captura; cerrar el cerebro mientras hay audio en cola. Exigir que no se grabe, muestre ni envíe contenido de otro proceso y que ningún evento se ejecute tras parar. Confirmar que no pide un permiso nuevo por haber sustituido el ejecutable; prueba real del paquete además de los tests Swift. |
| **Windows x64 (preview).** Cliente Rust con Windows.Graphics.Capture, UI Automation y mecanismos distintos para entrada en primer y segundo plano. El MSI incluye Python. | Mantener el enlace a la identidad de la ventana/proceso y la negativa ante foco ajeno o campo sensible. No reemplazar UIA ni mover a otro proceso la parada de emergencia para unificar lenguajes. | Instalar/actualizar MSI en Windows limpio. Con aplicación de fixture: cambiar el foco durante una acción, cerrar ventana, probar campo protegido, usar escalado DPI y monitores distintos. Ningún clic o texto fuera del objetivo y liberar las teclas retenidas al parar. `cargo check` para MSVC desde Linux solo prueba tipos, no el comportamiento del escritorio. |
| **Linux x86-64 (AppImage, preview).** X11 y Wayland dan capacidades diferentes. | Mantener X11 Composite/AT-SPI; en Wayland, diálogo de selección del portal, PipeWire y el portal RemoteDesktop solo donde exista. No degradar silenciosamente la captura privada a pantalla completa. No prometer ocultar gestores de contraseñas en pantalla completa en Wayland: el portal entrega una imagen ya compuesta, sin la lista de ventanas de X11. | Por separado: X11 con ventana oculta/redimensionada y PID reutilizado; Wayland con selector cancelado, fuente revocada, tamaño omitido y nodo PipeWire equivocado, más compositor sin RemoteDesktop. No pedir selección antes de autorizar el destino, no cambiar de nodo, no reintentar con más permisos y no habilitar Drive sin soporte. Xvfb es útil para X11, nunca evidencia del portal Wayland. |

Evidencia: [plataformas realmente distribuidas](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/README.md#L44), [frameworks Swift y macOS mínimo](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/app/Package.swift#L39-L74), [permisos del cerebro macOS](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/app/Resources/Brain.entitlements), [Windows: captura e input](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/windows/README.md#L60-L76), [X11 y Wayland](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/README.md#L66-L75) y [elección de la fuente PipeWire](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/README.md#L142-L154).

### Proveedores y voz: condiciones que no negocia una migración

1. **El destino efectivo, no la etiqueta.** El adaptador OpenRouter existente es independiente. OpenCode 2.7.0 admite descubrimiento limitado de metadatos y pruebas sintéticas del contrato; el conector de planificación real no está homologado y rechaza la tarea. Un servidor en loopback puede reenviar datos a un proveedor remoto. Prohibir cualquier sustitución silenciosa por OpenRouter y no reinterpretar `dry-run` como «no captura ni envía». Probar con transportes simulados que hay **cero** frames, audio, lectura de estado, generación o entrada antes de establecer y autorizar la ruta. Un cambio de modelo, gateway, alcance o verificador invalida la autorización pertinente. [Estado FF-01–FF-12 y diagnóstico](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/docs/OPENCODE-DEV-STATUS.md#L7-L42).
2. **Voz es una ruta distinta.** Comprobar por separado quién recibe voz para transcripción, quién recibe texto para decidir si el usuario se dirigía a Freefall, quién ve pantalla y qué servicios auxiliares se activan. Mantener el modo de voz local sin llamadas salientes; probar cancelación con fragmentos en cola y que un fallo de transcripción no se convierta en una orden. Un puerto a Rust no elimina el motor ONNX ni los modelos offline; inventariarlos antes de prometer un binario menor o eliminar Python. [Reglas de salida](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall/safety/egress.py#L1-L22), [clasificación de transcriptores](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall/safety/egress.py#L79-L90), [modelos de voz y distribución](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/README.md#L464-L478).
3. **Un solo ejecutor.** Comparar dos motores con entradas grabadas *sintéticas*, normalizando solo IDs/relojes no semánticos. Conservar alcance, clase de datos, orden de las decisiones, motivo de denegación, cancelación, relación petición/respuesta y número de efectos. Una reconexión o evento SSE duplicado no debe repetir una acción. Si una respuesta ambigua impide saber si se aplicó, detener, no reintentar automáticamente en Python. Reversión del motor solo al iniciar una sesión nueva. Conservar negativa del cliente en modo guía aunque el cerebro emita una orden de entrada.

### Distribución y decisión sobre Blood

El [workspace Rust](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/Cargo.toml#L1-L30) fija dependencias y checksums; la [semántica de Cargo](https://doc.rust-lang.org/cargo/commands/cargo-build.html#manifest-options) distingue mantener el lock (`--locked`) de impedir acceso a la red (`--offline`); lo primero no garantiza una compilación sin red. Conservar los locks/runtimes Python mientras los use el producto. Inventariar binarios, bibliotecas, licencias y procedencia en cada paquete, probar sin SDK ni herramientas instaladas, medir tamaño comprimido **y tras instalación**, y validar instalación/actualización/vuelta a la versión anterior. No confundir la política de [targets de Rust](https://doc.rust-lang.org/rustc/platform-support.html) con haber probado la aplicación en hardware. La [receta de publicación](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/.github/workflows/release.yml#L1-L14) especifica DMG, AppImage y MSI, sumas, SBOM, evidencias de procedencia y publicación en borrador; mantener esos controles. No hizo falta activar ningún flujo de publicación para esta revisión.

Blood no es un reemplazo transparente: [sus targets oficiales](https://github.com/anomalyco/blood/blob/dev/docs/targets.md) sitúan el mínimo documentado del destino macOS arm64 en **15.0**, frente al **14** de Freefall. Windows x64 es experimental y no lista salida `staticlib`. Un WASM no implementa por sí solo captura, autorización ni cancelación nativas. Su [propio README](https://github.com/anomalyco/blood#readme) advierte que el lenguaje es prealfa, que la compatibilidad no está garantizada y que sus implementaciones criptográficas/TLS no están auditadas ni recomendadas para producción. **Por ahora, no incluir Blood en los instaladores, en el camino de credenciales, escritorio o red.** Si se desea evaluarlo, un proceso descartable que transforma fixtures puramente sintéticas, sin red, secretos, escritorio ni permisos, sirve para comparar resultados y coste. Su resultado solo justificaría otra investigación, no aprobar Drive ni abandonar una plataforma.

**Veto al despliegue:** cualquiera de estas condiciones bloquea sustituir Python: pérdida de macOS 14; diferencias de consentimiento o de efectos; discrepancias en cancelación; pruebas nativas/paquetes no realizadas; o eliminación del runtime antes de sustituir voz local y otras capacidades usadas. El [informe de pruebas de dev](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/docs/OPENCODE-DEV-STATUS.md#L52-L59) sí registra integración Rust–Python con modelo y escritorio simulados; no certifica el hardware, ni afirma que se ejecutara toda la suite Python o la compilación nativa Swift.

### Condición de producto: «local real», no solo una URL local

**Diferencia observable en esta rama.** [`egress.py:105–174`](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall/safety/egress.py#L105-L174) ya reconoce etiquetas `:cloud` y `-cloud`, evita auxiliares remotos implícitos y puede informar que la pantalla se queda en la máquina. Esa función de informe **no es una barrera** y las selecciones auxiliares explícitas se conservan. Por tanto, no basta para afirmar inferencia exclusivamente en la máquina del usuario. Sin embargo, sí es posible hacer la demostración con un backend local ya existente, sin esperar ni al port a Rust ni a homologar OpenCode.

**Diseño propuesto.** Perfil local estricto por defecto: planificador de visión y transcriptor de voz con pesos presentes y verificados en disco; verificador local, puntero local o desactivado, voz Live remota y herramientas/plugins no autorizados desactivados. Si falta un artefacto, avisar *antes* de iniciar captura y ofrecer importación local; cualquier descarga es una operación de aprovisionamiento explícita y separada, nunca el primer uso encubierto. Una lista negra de nombres no acredita un modelo local: comprobar identidad del ejecutable, motor y de los pesos; el broker, motor y procesos hijos deben quedar dentro de la misma prohibición de salida. Loopback sirve como transporte a ese proceso conocido, no como permiso para hablar con cualquier proxy. Si el SO/configuración no permite verificar o imponer esa frontera, no mostrar «local real» ni iniciar la ruta solicitada. **OpenRouter**, si se conserva por compatibilidad, en perfil remoto distinto que el usuario debe seleccionar expresamente, nunca como alternativa al no encontrar GPU/modelo o perder una conexión. Dentro del perfil local ni un «sí» genérico ni una clave existente pueden habilitarlo. El OpenCode de hoy sigue limitado al diagnóstico.

**Aceptación cuantificable, sin tráfico a terceros.** En cada SO y en perfil limpio, preinstalar pesos/modelos desde un medio controlado; bloquear DNS e Internet para cliente, cerebro, broker, motor y descendientes desde el inicio, permitir solo IPC local previsto y registrar intentos, incluso fallidos. Probar arranque frío, modelo ausente, retirada de GPU/servicio, alias remoto, proxy local no verificado, cambio de modelo durante una sesión y cancelación. Caso positivo: interpretar un patrón visual que cambia entre fixtures y transcribir un clip sintético no vacío usando pesos reales locales, claves vacías, sin consultar la red. Caso negativo: si falla cualquier requisito, rechazar sin imágenes, sonido ni fallback. Exigir **0 intentos de salida no local, 0 datos enviados fuera y 0 acciones tras la parada**, además de la salida semántica correcta en los casos positivos. Una prueba con modelo `fake`, solo desactivar Wi-Fi o ver un servidor en `127.0.0.1` no demuestra los tres puntos. No se ha ejecutado esa prueba en esta investigación.

---

<a id="seccion-05"></a>

## 05. Decisión de inversión: qué pagaríamos con tiempo de ingeniería

**Aprobaría una comparación offline, no una reescritura.** El objetivo obligatorio es completar una tarea con modelo, voz y captura en el equipo, sin cuentas ni APIs remotas. Mantendría el cerebro Python para coordinar la ruta local, Swift en macOS y el Rust existente. OpenRouter puede conservarse como modo online aparte, nunca como requisito, fallback automático ni pieza del benchmark local. OpenCode solo cuenta como local si la inferencia subyacente y los servicios auxiliares también lo son. Si un tramo local resulta caro, compararía una mejora pequeña en Python con **un solo módulo Rust**. Blood es una opción de investigación, no un requisito del próximo instalador. El criterio es qué mejora recibe la persona que instala y usa Freefall, no cuánto código cambia de lenguaje.

### Lo que ya estamos pagando y lo que falta demostrar

- El inventario de archivos rastreados de `dev` da **154 archivos y 68.267 líneas físicas** bajo `src/freefall` (incluye comentarios y blancos). Por subconjunto: `brain/` 26 y 20.055; `providers/` 21 y 6.165; `server/` 4 y 6.439; `safety/` 8 y 8.763. Bajo `tests/` hay 563 archivos Python, 132.128 líneas con utilidades y datos de prueba incluidos. Son indicadores de la superficie que hay que comprender, **no una conversión de líneas a días**.
- [Mapa del repositorio, líneas 3–43 y 58–85](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/MONOREPO.md#L3-L85): el cerebro planifica; los clientes capturan, consultan accesibilidad y actúan; hay un contrato común. El workspace ya declara siete crates, incluidos `pycompat`, `gate` y `lines`, con dependencias fijadas [en el manifiesto, líneas 1–32](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/clients/Cargo.toml#L1-L32). «Probar Rust» no exige volver a portar estos tres. Tampoco implica sustituir Swift.
- [Estado de OpenCode, líneas 19–33 y 52–59](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/docs/OPENCODE-DEV-STATUS.md#L19-L59): existen regresiones específicas y E2E con modelo y escritorio simulados. Los 17.300 casos de la línea base se **recogieron**, no se ejecutaron todos. La rama no ha calificado OpenCode para controlar un escritorio real ni la nueva ruta en los tres sistemas. Portar ahora duplicaría comportamiento que aún no tiene veredicto operativo.
- [Benchmarks, líneas 29–53](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/BENCHMARKS.md#L29-L53): hay relojes para arranque, primer feedback, respuesta y fin de tarea; buena base para repetir mediciones. Las esperas del modelo en estas tablas son simuladas. No son evidencia de que Python, Rust o Blood sea el cuello de botella de OpenCode.

### El producto local se califica antes que el lenguaje

1. **Inventario, no promesa.** El repo ya tiene rutas Ollama/compatibles y transcripción local ([README, líneas 198–210](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/README.md#L198-L210), [voz, líneas 255–268](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/README.md#L255-L268)). Hay modelos STT con runtime ONNX opcional y modo Whisper en loopback. No confundirlos con el Demo simulado ni con Live remoto. Revisar *todas* las funciones: captura y accesibilidad, STT, planificación visual, localización de coordenadas, decisión/seguridad, voz de salida si se ofrece, herramientas/plugins, diagnósticos y actualizaciones. Si falta un activo o motor, fallo explícito o función declarada no disponible; nunca cambiar silenciosamente de destino. [El control de egress distingue etiquetas Ollama cloud y bloquea OpenCode no calificado](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/src/freefall/safety/egress.py#L105-L145).
2. **Prueba que detecta una dependencia remota aunque se llame «local».** Tras preparar pesos y runtime mediante paquete offline o descarga previa explícita, retirar claves, deshabilitar salida a Internet para cliente, cerebro, motor y procesos hijos, manteniendo IPC/loopback. Arranque frío con configuración limpia. Completar tareas sintéticas con el modelo local real, imagen artificial y voz de prueba (incluido español); verificar contenido y decisiones, contabilizar intentos de salida, no solo conexiones exitosas. Retirar pesos y comprobar fallo explicativo *antes* de micrófono/captura sin descarga automática ni salto a OpenRouter. Repetir al actualizar runtime, artefacto de pesos o backend. Distinguir «funciona desconectado tras provisionar» de «se instala sin conexión»: para el segundo, probar desde equipo limpio con bundle ya preparado. No utilizar cuentas ni datos de usuarios.
3. **Memoria y coste total.** Antes de recomendar GPU, medir en hardware accesible: perfil CPU sin GPU, GPU con VRAM dedicada y memoria unificada si se pretende cubrir Mac. Registrar arquitectura, RAM/VRAM física, runtime/backend, cuantización, contexto efectivo, dimensiones/ritmo de imagen y si STT y visión están residentes a la vez. Contabilizar tamaño en disco, pico total observado de RAM y pico de VRAM por separado, presión/paginación, latencia al primer token y fin de tarea, fallos por memoria, éxito de tarea y consumo energético si hay instrumento. En memoria unificada no sumar RSS y VRAM como dos reservas independientes. Un modelo de 7 mil millones de parámetros a 4 bits tiene **≈3,5 GB decimales de carga matemática de pesos** antes de escalas, buffers, KV, codificador de imagen, contexto y runtime: **no significa que una GPU de 4 GB baste**, ni que ese modelo resuelva la tarea. No presuponer GPU, comparar carga y calidad bajo cuantización y contexto elegidos. Para coste por tarea: (Wh medidos por tarea / 1000) × precio local del kWh, más amortización opcional si hay compra; reportar por **tarea exitosa** y no confundir cero factura por API con ejecución gratis. No hay precios, hardware mínimo ni calidad certificados aquí.
4. **Veredicto.** El perfilador local con modelo simulado solo separa el coste propio del programa. La comparación decisiva es con el mismo modelo **local real**, pesos/digest, contexto, CPU/GPU y política de privacidad. Si faltan máquinas, queda «sin calificar» por perfil; si el cuello es VRAM del VLM o espera de inferencia, comparar cuantización, contexto/carga de frames y residencia de STT *con verificación de precisión*, antes de portar el orquestador. La licencia MIT del programa no cubre los pesos: verificar condiciones de redistribución, uso comercial, avisos y derechos del modelo concreto antes de incluirlo en un instalador.

### Comparación ponderada para la próxima decisión, no para siempre

Filtro previo para todas las opciones: no hay ninguna nota que compense dependencia de Internet, fuga de datos o una ruta no calificada. La tabla ordena las arquitecturas candidatas **si** cada una preserva ese filtro, no certifica que el producto actual ya lo cumpla. Escala 1–5; 5 = más favorable. Pesos de trabajo para este producto: **30%** conservar conducta/privacidad, **25%** entregar una mejora pronto, **15%** distribuirla en los tres SO, **15%** mantenerla, **10%** potencial de bajar coste local (CPU/memoria/arranque), **5%** revertir sin bloquear el programa. Resultado sobre 100 = suma de `peso × nota / 5`. Son juicios explícitos, no resultados experimentales. Una salvaguarda que falle veta el lanzamiento aunque la media sea alta.

| Opción | Conducta | Entrega | Distribución | Mantener | Potencial local | Revertir | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| A. Python medido/optimizado; clientes actuales | 5 | 5 | 4 | 5 | 2 | 5 | 91 |
| B. Rust por tramos, con Python como referencia | 4 | 4 | 4 | 4 | 5 | 5 | 83 |
| C. Reescribir todo el cerebro en Rust de una vez | 2 | 1 | 2 | 3 | 5 | 1 | 43 |
| D. Python/Rust + Blood **como dependencia de producto** | 2 | 2 | 1 | 1 | 3 | 3 | 37 |
| E. Reescribir el producto en Blood | 1 | 1 | 1 | 1 | 3 | 1 | 24 |

La puntuación de C **ya da por preservados los clientes**. Si «todo en Rust» incluye sustituir la interfaz Swift, es otro proyecto: rehacer permisos, accesibilidad, interfaz, firma y pruebas en Mac; no concedería ese coste sin una ventaja de usuario separada. Un laboratorio Blood que no se distribuye **no** es D: puede merecer un presupuesto pequeño precisamente porque no hereda las responsabilidades de un producto instalado. No atribuir al lenguaje mejoras de precio, tokens ni tiempo de inferencia del proveedor.

**Sensibilidad:** con una carga local demostrada y decisiva para el usuario sería razonable dar al potencial local un 30% en vez de 10%, quitando 10 puntos a conducta y 10 a entrega (los vetos permanecen). A pasa a **79**, B a **87**. Es la evidencia concreta que cambiaría el orden, no un cambio de gustos sobre lenguajes. Sin esa evidencia, A y el experimento acotado de B son complementarios.

### Cuánto invertir antes de decidir

Unidad: **día-persona de trabajo técnico**, no días naturales ni presupuesto confirmado. Los rangos son límites de planificación para personas familiarizadas con el repo; no dependen de que haya seis agentes, no incluyen esperas por hardware ni revisión de terceros y no sustituyen un presupuesto de ingeniería. El número de personas no divide el camino crítico.

| Lote | Alcance y dependencia | Esfuerzo orientativo | Confianza y entrega |
|---|---|---:|---|
| 0. Baseline común | Elegir una métrica y una tarea, fijar máquina, datos sintéticos y proveedor simulado; registrar distribución y número de tareas válidas | 1–3 | Media; receta, datos brutos sin contenido sensible y coste local desglosado. Si no hay fricción, parar. |
| 1A. Referencia Python mejorada | Un tramo medido de CPU/espera o arranque, sin cambiar contrato ni modelo; misma carga y pruebas | 1–4 | Media; cambio mínimo contra baseline; si cumple el objetivo, no se mantiene una segunda implementación. |
| 1B. Contrincante Rust | Un tramo determinista con fixture y API acotada; reusar un crate existente si cabe; ejecutar offline en paralelo lógico, **no** duplicar acciones, peticiones ni capturas | 2–6 tras lote 0 | Media para un módulo puro; baja si incluye cruce de procesos o nuevo ABI. Incluye coste de cruce en el resultado. No incluye distribución. |
| 1C. Blood opcional, solo laboratorio | El mismo cálculo puro sobre datos sintéticos, salida comprobable; límite estricto, sin red, UI, claves, tránsito de capturas ni instalador | Tope de 2 | Baja para el resultado; **alta para el coste si se respeta el tope**. Entregar resultado negativo si no compila de forma reproducible. |
| 2. Validar el ganador fuera del laboratorio | Pruebas de contrato, rollback, instalación y diagnóstico por SO; sin habilitar las rutas de OpenCode no calificadas | 3–8 para una pieza acotada, con máquinas y accesos ya listos | Baja hasta probar las tres plataformas; separar espera de trabajo. Un instalador fallido en un SO revierte la decisión de distribuir allí. |
| C o E completos | Múltiples protocolos, sesiones, streaming, permisos, privacidad, empaquetado y posibles APIs nativas | **Sin cifra total defendible** | Muy baja. Primero una muestra de tres familias (pura, estado/E/S, adaptación de SO) hasta pasar los mismos criterios. Cotizar por familia y dependencias, no por número de archivos. |

Para proyectar una migración mayor tras esas muestras: inventariar por **capacidad observable** (por ejemplo «cancelar una generación», no «traducir archivo X»); asignar tamaño S/M/L según si es puro, asíncrono o nativo; multiplicar el recuento por el intervalo observado para cada familia. Añadir por separado pruebas de integración, empaquetado, doble mantenimiento y retirada del camino viejo. Publicar una horquilla suponiendo tanto reutilización alta como baja; si falta una muestra, dejar esa línea como no estimada. No proyectar la velocidad de un parser puro sobre el sistema de sesiones.

### Cuándo abortar, cuándo cambiar de opinión

1. **Separar latencia que el lenguaje puede cambiar.** Particionar tiempo hasta feedback en espera de modelo simulado, E/S y cómputo local; incluir arranque frío aparte. Por ejemplo, si el tramo candidato representa solo el 5% de la ruta crítica, hacerlo instantáneo reduce como máximo el 5% de **esa latencia**. Eso no descarta un beneficio en RSS o batería, pero obliga a medirlo por separado. No mezclar medianas de fases para inferir un percentil total.
2. **Medir antes de puntuar.** Propuesta: comparación pareada con misma semilla, caso, máquina, versión, carga y resultado esperado; alternar A/B y guardar mediciones por ejecución; resumir p50/p95 e intervalo de incertidumbre. Distinguir frío/caliente y procesos completos de funciones sueltas. No mezclar tareas fallidas con rápidas ni comparar compilación de un lenguaje con ejecución de otro. Si los resultados no distinguen mejora de ruido, repetir o declarar inconcluso.
3. **Umbral para asumir deuda.** Fijar *antes* una mejora visible (ejemplo: bajar un p95 local preseleccionado ≥20% **y** ≥50 ms, o RSS del sistema completo ≥20% bajo presión de memoria). Son umbrales **propuestos**, no promesas ni mediciones. Si gana Python, conservarlo; si gana Rust solo al medir la función, no distribuirlo. Pedir igualdad de salidas normalizadas, códigos de error, orden de eventos y cierres bajo cancelación, no solo igualdad de texto feliz. Toda divergencia sobre privacidad, consentimiento o publicación de acciones veta el cambio. Incluso sin migración, un bug detectado por comparación vale como regresión para ambas rutas.
4. **Coste de reversión.** Para autorizar un módulo Rust en producto, demostrar arranque y recuperación con él ausente; con fallo en sesión, parar sin realizar acciones ni repetirlas, no reintentar por otra ruta a escondidas. Evitar dos fuentes de verdad duraderas: contrato y corpus versionados, dueño del componente y fecha de decisión de retirar experimento, mantener referencia como oráculo offline o migrar tras calificación. Una segunda implementación que nadie puede mantener no pasa.
5. **La puerta Blood se abre solo con pruebas nuevas.** Fijar compilador y referencias, verificar procedencia, reproducibilidad en limpio y soporte de los targets concretos; aceptar que una actualización puede requerir reescritura. Revisar independencia del componente respecto de APIs experimentales e identificar dos personas capaces de diagnosticar/retirar el artefacto. Ser rápido en Wasm no basta para un agente de escritorio nativo. En el [README oficial de Blood](https://github.com/anomalyco/blood#readme) el proyecto declara fase pre-alpha, ausencia de compatibilidad previa a 1.0, lagunas en comprobación de propiedad y Windows experimental. Su advertencia sobre TLS/criptografía descarta usarlos en producción; estas áreas no son candidatas al experimento. El canal estable de Rust tiene una [política explícita de estabilidad](https://doc.rust-lang.org/book/appendix-07-nightly-rust.html), que no exime de probar dependencias.

### Quién mantiene qué, qué se publica y qué se puede vender

- **Reparto de seis funciones, no seis cambios simultáneos al mismo contrato:** 1 define la métrica y el caso de uso; 2 congela el comportamiento esperado en fixtures; 3 construye el control A; 4 compara B; 5 verifica reproducción e instalación en los tres SO; 6 revisa de forma independiente la decisión, evidencia y rollback. 1 y 2 fijan el contrato antes de 3 y 4; 5 y 6 pueden vetar el envío. Si no hay recursos, dos personas pueden repartirse esas funciones en serie; los números no presuponen que haya seis mantenedores humanos para siempre.
- **Distribución:** Freefall produce DMG, AppImage y MSI y prevé un borrador con procedencia e inventario de componentes [en su workflow, líneas 1–14](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/.github/workflows/release.yml#L1-L14). Un ejecutable Rust adicional no elimina Python si todavía lo usan otros módulos. Contar el conjunto desplegado: bytes del instalador y tras instalar, RSS de procesos, arranque hasta listo, tiempo hasta diagnosticar un fallo, restauración, desinstalación y actualización desde versión previa. Nada requiere publicar, cambiar CI ni incurrir en gasto para este estudio.
- **Licencias:** [Freefall](https://github.com/owellandry/freefall/blob/4ce51b73927f375a263eabac1969f4ecbd1acd24/LICENSE#L1-L17) y [Blood](https://github.com/anomalyco/blood/blob/dev/LICENSE) declaran MIT. Guardar avisos y revisar lo redistribuido, no solo la licencia de la cabecera: Blood mantiene [avisos de terceros específicos por archivo](https://github.com/anomalyco/blood/blob/dev/THIRD-PARTY-NOTICES.md). Distinguir herramientas de compilación de artefactos incorporados; actualizar el inventario de dependencias y archivos de aviso del instalador. Usar la licencia del proyecto no concede automáticamente nombres, servicios de proveedores ni permiso de acceso a datos.
- **Prueba comercial:** «hecho en Rust» no es por sí solo una razón para pagar. Las propuestas contrastables son, por ejemplo, *abre más rápido en equipos modestos*, *requiere menos soporte durante instalación* o *permite operar con garantías de destino en una configuración validada*. Para seleccionar un beneficio, conservar la instalación y tarea que producen el problema y el criterio de éxito que notaría quien lo sufre. La oferta más fiel a la meta sería «tareas útiles sin conexión en el equipo que ya tienes», una vez probada en una configuración nombrada. Si se presenta como piloto con OpenCode, priorizar su calificación completamente local; un puerto del lenguaje no la sustituye. No afirmar ahorro, mayor privacidad, menor factura ni ingresos sin mediciones adecuadas; aquí no se contactó con clientes ni se realizó gasto.

---

<a id="evidencia-sintetica"></a>

## Apéndice: resultados crudos del experimento visual

El SHA local `a24dcc6` tenía exactamente el mismo árbol de código que el commit GitHub `4ce51b7` (verificado antes de esta propuesta). Se mide CPU del filtro visual Python/Pillow con imágenes sintéticas y sin dispositivos, no inferencia ni un equivalente Rust o Blood.

```json
{
  "commit": "a24dcc6c3de8b00de806335c9b3834fee6f5e374",
  "python": "3.12.16",
  "pillow": "13.0.0",
  "os": "Linux",
  "arch": "x86_64",
  "kernel": "6.18.64",
  "cpu": "AMD EPYC 9V74 80-Core Processor",
  "experiment": "Synthetic CPU time, not wall time or real graphics. 4 ABBA/BAAB blocks, each child in a new process; shared cloud machine.",
  "runs": [
    {
      "mode": "idle",
      "frames": 100,
      "cpu_p50_ms": 1.07,
      "cpu_p95_ms": 2.14,
      "process_peak_rss_kib": 32212.0,
      "run": 1
    },
    {
      "mode": "churn",
      "frames": 100,
      "cpu_p50_ms": 6.01,
      "cpu_p95_ms": 15.8,
      "process_peak_rss_kib": 33272.0,
      "run": 2
    },
    {
      "mode": "churn",
      "frames": 100,
      "cpu_p50_ms": 5.76,
      "cpu_p95_ms": 14.1,
      "process_peak_rss_kib": 33156.0,
      "run": 3
    },
    {
      "mode": "idle",
      "frames": 100,
      "cpu_p50_ms": 0.99,
      "cpu_p95_ms": 3.88,
      "process_peak_rss_kib": 32220.0,
      "run": 4
    },
    {
      "mode": "churn",
      "frames": 100,
      "cpu_p50_ms": 5.51,
      "cpu_p95_ms": 10.79,
      "process_peak_rss_kib": 33148.0,
      "run": 5
    },
    {
      "mode": "idle",
      "frames": 100,
      "cpu_p50_ms": 0.89,
      "cpu_p95_ms": 2.04,
      "process_peak_rss_kib": 32100.0,
      "run": 6
    },
    {
      "mode": "idle",
      "frames": 100,
      "cpu_p50_ms": 1.36,
      "cpu_p95_ms": 4.65,
      "process_peak_rss_kib": 32156.0,
      "run": 7
    },
    {
      "mode": "churn",
      "frames": 100,
      "cpu_p50_ms": 6.58,
      "cpu_p95_ms": 24.76,
      "process_peak_rss_kib": 33176.0,
      "run": 8
    },
    {
      "mode": "idle",
      "frames": 100,
      "cpu_p50_ms": 1.84,
      "cpu_p95_ms": 6.62,
      "process_peak_rss_kib": 32108.0,
      "run": 9
    },
    {
      "mode": "churn",
      "frames": 100,
      "cpu_p50_ms": 5.72,
      "cpu_p95_ms": 17.05,
      "process_peak_rss_kib": 33244.0,
      "run": 10
    },
    {
      "mode": "churn",
      "frames": 100,
      "cpu_p50_ms": 4.78,
      "cpu_p95_ms": 7.45,
      "process_peak_rss_kib": 33192.0,
      "run": 11
    },
    {
      "mode": "idle",
      "frames": 100,
      "cpu_p50_ms": 0.83,
      "cpu_p95_ms": 3.49,
      "process_peak_rss_kib": 32140.0,
      "run": 12
    },
    {
      "mode": "churn",
      "frames": 100,
      "cpu_p50_ms": 4.48,
      "cpu_p95_ms": 7.33,
      "process_peak_rss_kib": 33244.0,
      "run": 13
    },
    {
      "mode": "idle",
      "frames": 100,
      "cpu_p50_ms": 1.13,
      "cpu_p95_ms": 5.28,
      "process_peak_rss_kib": 32240.0,
      "run": 14
    },
    {
      "mode": "idle",
      "frames": 100,
      "cpu_p50_ms": 0.8,
      "cpu_p95_ms": 2.54,
      "process_peak_rss_kib": 32164.0,
      "run": 15
    },
    {
      "mode": "churn",
      "frames": 100,
      "cpu_p50_ms": 5.07,
      "cpu_p95_ms": 8.39,
      "process_peak_rss_kib": 33232.0,
      "run": 16
    }
  ]
}
```
