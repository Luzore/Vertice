# CLAUDE.md — VÉRTICE

Especificación completa: `ROADMAP.md`. Este archivo contiene las reglas que se respetan en todas las sesiones.

## Principios no negociables (ROADMAP §3, copiados tal cual)

Cualquier cambio de código que rompa estas reglas es un bug, aunque "funcione".

1. **Cero ejecución.** No existe código que envíe órdenes a un broker. El sistema solo recomienda y registra.
2. **Solo largo.** Prohibido: venta en corto, margen, opciones, ETFs apalancados o inversos (se excluyen del universo por lista y por nombre).
3. **Los números los calcula el código.** La IA nunca inventa precios ni métricas. Todo número que devuelva (stop, objetivo, zona de entrada) se valida contra los datos; si se sale de tolerancia, se corrige al nivel válido más cercano o la idea se descarta.
4. **La IA decide qué; el código decide cuánto.** El tamaño de posición, los límites de exposición y la distancia mínima del stop son deterministas.
5. **Los controles vetan a la IA, nunca al revés.** Un candidato que falla un control bloqueante no llega a COMPRAR, diga lo que diga la IA.
6. **Los stops no dependen de la IA.** Si la IA está caída o sin cuota, el vigilante sigue disparando alertas de stop, objetivo y tiempo.
7. **Una sola fuente de verdad: la base de datos.** Una posición real solo existe si confirmaste la compra. Toda transición de estado se registra con hora y origen (sistema o usuario).
8. **Todo es auditable.** Cada decisión guarda su dossier completo, la respuesta cruda de la IA, el resultado de cada control y las lecciones aplicadas. Debe poder reproducirse después.
9. **Las lecciones solo influyen si la base de datos lo permite:** ≥20 casos (≥10 posteriores a la suposición) y confianza ≥0.60, impuesto con una restricción `CHECK`, no con código de aplicación.
10. **Todo se mide contra un benchmark** (SPY) y contra las recomendaciones "sombra".
11. **Tiempo:** se guarda en UTC; el calendario de mercado se rige por `America/New_York`; la UI muestra hora de Nueva York y de Monterrey (`America/Monterrey`).
12. **Secretos solo en `.env`** (en `.gitignore`). Nunca se loguean ni se muestran en la UI.
13. **Cada fuente de datos tiene** limitador de tasa, caché, reintentos con backoff y detección de datos viejos. Si cae una fuente crítica, el estado pasa a PRECAUCIÓN y la UI dice cuál y por qué.
14. **Tests por nodo.** Ninguna fase se da por terminada con tests en rojo.
15. **Modo replay desde el día uno.** Todo el pipeline corre sobre días históricos con un reloj simulado, para probar cambios en minutos y no esperar a que el mercado abra.

## Convenciones del proyecto (ROADMAP §1)

- Interfaz, informes, alertas y razonamientos de la IA: en español.
- Código, nombres de variables, tablas y commits: en inglés.
- Nombre de trabajo del sistema: **VÉRTICE** (cámbialo en `config.yaml`).
- **R** = riesgo inicial por acción (precio de entrada − stop). Ganar "+2R" significa ganar el doble de lo que arriesgaste.
- **Sombra** = una recomendación que no compraste; el sistema la sigue de forma virtual para medir si sus ideas funcionan.
- **Dossier** = el paquete de datos ordenados que recibe la IA sobre un candidato.

## Forma de trabajo (ROADMAP §17 y §20)

- Construir por fases, en el orden de la sección 17. No empezar una fase sin el "OK fase N" de la anterior.
- Al terminar cada fase: correr todos los tests, mostrar cada criterio de aceptación con evidencia (salida de comandos), listar lo pendiente y detenerse.
- Nunca escribir API keys en el código ni pedirlas en el chat: usar `.env.example`; el usuario llena `.env`.
- Si algo del roadmap es ambiguo o contradictorio, o una API cambió sus límites o endpoints, preguntar antes de decidir y proponer el ajuste en `config/config.yaml`.
- La IA del sistema se invoca con `claude -p` en modo headless, salida JSON con `--json-schema`, desde `runs/ai_sandbox/`. En tests se usa siempre la IA simulada.
- Priorizar que funcione y sea verificable sobre que se vea bonito; el diseño del dashboard llega en la Fase 7.

## Decisiones aprobadas que ajustan el ROADMAP

- **2026-11-10 · Calendario económico.** Finance Calendar cerró su plan gratuito. Las fechas de CPI, empleo y PIB salen del calendario de publicaciones de FRED, y las fechas FOMC de `fomc_dates` en `config/config.yaml`. No existe `FINCAL_API_KEY` y el enlace de atribución a financecalendar.com deja de ser obligatorio.

- **2026-11-10 · Conexiones en vivo (WebSocket).** En la Fase 1 las noticias y los precios se consultan por REST. El WebSocket de Alpaca (precios y noticias en tiempo real) se construye en la Fase 6 con el vigilante y se verifica en el VPS, porque el entorno de desarrollo en la nube no permite WebSocket.
- **2026-11-10 · Yahoo Finance.** Es solo un respaldo opcional del VIX intradía y nunca es fuente crítica: si falla, se usa el VIX diario de FRED.
- **2026-11-10 · Cliente HTTP.** Se usa `httpx2`, el sucesor de `httpx` que nombra el ROADMAP.
- **2026-11-10 · Respuestas crudas.** Se guardan 30 días como archivos comprimidos en `data/raw/`; la tabla `raw_snapshots` es su índice. Así los respaldos diarios de la base se mantienen pequeños.

- **2026-11-11 · Sentimiento de noticias sin IA.** Un clasificador por reglas (listas de palabras) puntúa los titulares de −1 a +1 y marca las noticias graves del control C21. Es el que funciona sin cuota de IA; el clasificador con IA de la Fase 4 lo refina.
- **2026-11-11 · Sector de cada empresa.** Sale del código SIC que publica la SEC, mapeado a los 11 ETFs sectoriales. Es una aproximación a la clasificación GICS de esos ETFs.
- **2026-11-11 · Universo y capitalización.** El universo se filtra por tipo de valor, precio y liquidez. La capitalización mínima (control C05) se revisa después, solo para los candidatos, porque cuesta una llamada a Finnhub por empresa.

- **2026-11-12 · Puntaje del filtro.** El ROADMAP dice qué da el máximo de cada componente; el crédito parcial se definió en `backend/engine/screener.py` con reglas simples (sí/no o una línea recta entre nada y todo).
- **2026-11-12 · Fechas de resultados históricas.** Salen de los 8-K con el ítem 2.02 que publica la SEC, porque Finnhub gratis solo da un mes hacia atrás. Los bancos grandes presentan tantos filings que su historia queda incompleta.
- **2026-11-12 · Spread sin precio en vivo.** El control C06 usa una estimación a partir del precio y la liquidez cuando no hay cotización; es una aproximación.
- **2026-11-12 · Replay.** No escribe en la base: deja su reporte y sus CSV en `runs/replay/`. El universo, la capitalización y el sector son los de hoy, lo que favorece los resultados pasados; el reporte lo dice.

- **2026-11-12 · Comando de la IA.** Al comando del ROADMAP se le agregan `--tools ""` (la IA no tiene herramientas: solo lee el dossier), `--setting-sources ""` (sin esto Claude Code lee este `CLAUDE.md` desde `runs/ai_sandbox/`), `--strict-mcp-config` y `--no-session-persistence`. El esquema se envía sin la línea `$schema`, que Claude Code rechaza.
- **2026-11-12 · Niveles de la IA.** Un nivel se acepta si está a 0.5% o menos de un nivel válido. Si no, se corrige al nivel válido más cercano cuando el error es de hasta 1 ATR; más lejos, la idea se descarta. Un stop solo es válido debajo de un nivel técnico y a la distancia que acepta el control C14.
- **2026-11-12 · Presupuesto de IA.** Lo que no es revisión de posiciones usa como máximo el 70% de las consultas del día (28 de 40); desde el 90% (36) solo se revisan posiciones; al 100% el estado es SIN CUOTA IA. Los intentos fallidos cuentan; las respuestas reutilizadas de la caché no.
- **2026-11-12 · Veredicto con IA.** COMPRAR exige que la IA diga COMPRAR, que los controles pasen con los niveles de la IA, y el puntaje y la probabilidad mínimos del perfil de riesgo. Un candidato que no entró entre los finalistas que vio la IA queda como máximo en VIGILAR.
- **2026-11-12 · Replay con IA.** Solo con la IA simulada, que responde con reglas fijas: prueba el dossier, la validación y el presupuesto, no el criterio de la IA real.
- **2026-11-12 · Noticias con IA.** La IA puede marcar un titular como grave, pero nunca quitar la marca que pusieron las reglas (alimenta el control C21).

- **2026-11-13 · Convicción.** El factor va de 0.5 con la probabilidad mínima del perfil a 1.25 quince puntos arriba, en línea recta. Sin IA no hay probabilidad: el factor es 0.5 y la expectativa se calcula con la probabilidad mínima del perfil. Hasta que la Fase 8 calibre, la probabilidad calibrada es la que dio la IA.
- **2026-11-13 · Expectativa y tamaño.** La expectativa (EV_R ≥ 0.15) se mide entrando a la mitad de la zona; el tamaño, desde el tope de la zona, para que ninguna entrada dentro de ella pase del riesgo permitido. Los topes de agresividad son el máximo de posiciones y el máximo por posición; el riesgo por idea es la base que la convicción puede subir hasta 1.25 veces.
- **2026-11-13 · Efectivo.** `capital.cash_usd` es el dinero que el usuario metió a la cuenta (lo cambia al depositar o retirar). El efectivo disponible es eso menos las compras confirmadas más las ventas confirmadas.
- **2026-11-13 · Rotación.** Lo que le queda a una posición es p × distancia a su objetivo − (1 − p) × distancia a su stop, en R iniciales, con la probabilidad de su idea. Se propone rotar cuando una idea sin espacio o sin efectivo la supera por más de 0.5R. Es solo una propuesta.
- **2026-11-13 · Frenos.** El freno semanal y la pausa quedan activos hasta que el usuario los levanta. Al levantarlos, la misma pérdida no los vuelve a disparar: el semanal queda libre el resto de esa semana y la pausa mide la caída desde el capital de ese momento.
- **2026-11-13 · Correcciones.** Se puede corregir el precio, la cantidad, la hora o la comisión de una compra; convertir un "no la compré" (o una sombra) en compra; y anular una compra capturada por error mientras no tenga ventas. Todo deja rastro; una posición anulada no cuenta para el efectivo.
- **2026-11-13 · Sombras.** Una idea COMPRAR que no compraste se vuelve sombra al cierre si el precio del día tocó la zona; si no, queda "no ejecutable". Un ticker con una sombra abierta no abre otra. Las ideas VIGILAR y NO HOY solo expiran. Las sombras se siguen con barras diarias.
- **2026-11-13 · Plan repetido el mismo día.** Un plan nuevo reemplaza al del día mientras nadie lo haya contestado; después ya no se puede reemplazar.
- **2026-11-13 · Transición inválida.** No se aplica nada de esa operación y queda un incidente que pone el sistema en PRECAUCIÓN hasta que el usuario lo resuelve. Repetir "no la compré" sobre una idea ya rechazada no cuenta como incidente.

- **2026-11-14 · Vigilante y posiciones reales.** El vigilante nunca mueve un stop ni cierra nada: avisa y espera "Vendí", "Ya subí el stop" o "Ignorar". El stop de una posición real solo cambia cuando el usuario dice que lo subió. Una alerta de venta deja la posición en SELL_ALERT hasta que se contesta. Ignorar una alerta la calla ese día; un stop que sigue roto al día siguiente vuelve a avisar.
- **2026-11-14 · Alertas.** Una por posición y regla (un índice único en la base lo impide). Las ALTA se repiten cada 5 minutos, 3 veces. Stop, objetivos, stop móvil y régimen se evalúan con cada precio, como máximo cada 10 s por ticker; resultados, invalidación numérica, tiempo y horizonte, en la revisión de 30 minutos antes del cierre. El stop móvil solo pide subir el stop si mejora al menos 0.25 ATR.
- **2026-11-14 · Precios en vivo.** WebSocket de Alpaca (IEX, hasta 30 símbolos) y, si no conecta, consulta por HTTPS cada 10 s, que es lo que corre en la nube. Los precios en vivo no se guardan como respuestas crudas.
- **2026-11-14 · Disparadores de VIGILAR.** Una vela de 5 minutos que cierra entre el piso de la zona de entrada y el precio de no perseguir, pasados los primeros 15 minutos. No se revisa volumen. Solo suben a COMPRAR las ideas que esperaban precio, expectativa, efectivo o espacio, y todo se recalcula con el precio y la cuenta de ese momento.
- **2026-11-14 · IA sobre posiciones.** Solo con un motivo (noticia, movimiento de 1.5 ATR, cerca del stop o del objetivo, revisión de cierre) y una vez al día por motivo. Su respuesta se vuelve una alerta, nunca una acción; no puede bajar un stop ni proponer uno que no esté en su dossier. Una noticia grave según las reglas alerta aunque la IA opine distinto.
- **2026-11-14 · Telegram.** Solo obedece al chat de `TELEGRAM_CHAT_ID`. "La compré" y "Vendí" preguntan precio y cantidad por el chat (el formulario llega con el dashboard). Las respuestas se leen por consulta periódica, sin webhook.
- **2026-11-14 · Programador.** Un proceso aparte (`make worker`) con APScheduler en hora de Nueva York. Cada tarea del día corre una vez y lo que ya corrió queda en la base: un reinicio no repite ni salta tareas. Una tarea que falla se reintenta hasta 3 veces y avisa por Telegram.

- **2026-11-24 · Acceso al dashboard.** Una contraseña en `.env` (`DASHBOARD_PASSWORD`) y una sesión en cookie firmada (no la leen los scripts del navegador), válida 30 días. Sin contraseña nadie entra. Cinco intentos fallidos bloquean el acceso 5 minutos. Solo `/api/health` queda abierto, porque lo usa Docker y no dice nada privado.
- **2026-11-24 · Ajustes desde el dashboard.** Modo, agresividad, efectivo, comisiones y otros valores se cambian en la cabecera o en Configuración. Se guardan en la base encima de `config/config.yaml`, se validan igual que el archivo (todo o nada) y quedan registrados con el valor anterior. El vigilante y el plan usan lo mismo. El resto se cambia en el archivo.
- **2026-11-24 · Cambios en vivo.** El WebSocket solo avisa "algo cambió" y el navegador vuelve a pedir los datos por la API, con la sesión revisada ahí. El servidor detecta los cambios de la base (también los del vigilante) dos veces por segundo.
- **2026-11-24 · Modo presentación.** Oculta todo monto en $ (incluidos los mínimos del universo) y el número de acciones, porque deja adivinar el tamaño de la cuenta. Los precios de mercado se muestran sin "$" y se conservan porcentajes, R y razones.
- **2026-11-24 · Celular.** La cabecera fija solo en pantallas grandes; en el celular se desplaza y lo primero son las alertas, el Plan del día y las posiciones.
- **2026-11-24 · Estado DATOS CAÍDOS y fuentes en silencio.** Una fuente crítica caída o sin configurar pone DATOS CAÍDOS. Una fuente crítica sin datos nuevos por más de 4 días pone PRECAUCIÓN (suele ser que el vigilante no está corriendo).
- **2026-11-24 · "Explícame".** Pide a la IA una explicación didáctica de una idea ya decidida, con sus propios datos y sin montos. Gasta una consulta del presupuesto; la misma idea se responde de la caché por 30 minutos.
- **2026-11-24 · Curva del sistema.** La curva del sistema (reales + sombras) se registra desde el cierre de cada día.

- **2026-11-25 · Resultado de cada idea.** Se mide con barras diarias desde la entrada: la compra real o la sombra; si no hubo ninguna, una orden límite en el tope de la zona el día del plan. Acierto = tocó el objetivo 1 antes que el stop; si un mismo día tocó los dos, cuenta como stop. El día de entrada solo cuenta el stop. El resultado en R sigue las reglas de salida con costos. Una idea que ese día no tocó su zona queda "sin entrada" y no cuenta.
- **2026-11-25 · Calibración.** El Brier usa la probabilidad cruda de la IA de las ideas reales y sombra con resultado. Antes de 50 resultados se encoge hacia 50%; desde 50, isotónica, re-entrenada cada sábado. La probabilidad calibrada se limita a 5%–95%.
- **2026-11-25 · Casos de una lección.** Un ticker cuenta una sola vez mientras su caso anterior sigue abierto. "Posterior" = plan de un día de mercado después de la hipótesis.
- **2026-11-25 · Fin de una lección.** En vigor: se retira si en sus últimos 20 casos la confianza baja de 0.50, o si deja de cumplir el mínimo de la base (20 casos, 10 posteriores, 0.60), aunque esté fijada. Fijar solo evita la primera regla. Una hipótesis se refuta cuando, con sus casos mínimos, se cumple en menos de la mitad con 95% de confianza.
- **2026-11-25 · Lecciones aplicadas.** `lessons_applied` lo calcula el código por ámbito (setup, régimen, sector) más las que cite la IA. Las de texto solo cuentan si la IA analizó la idea; las de peso y control, siempre. Un control tipo R reduce a la mitad; tipo B bloquea.
- **2026-11-25 · Oportunidades perdidas.** Ideas NO HOY cuyo mejor momento llegó a +2R.
- **2026-11-25 · Pruebas "antes que".** Una idea que venció sin tocar ni el stop ni el objetivo cuenta como "no" en las dos pruebas (objetivo antes que stop y stop antes que objetivo). Una hipótesis puede refutarse con casos anteriores a ella; para confirmarse necesita los 10 posteriores.
- **2026-11-25 · Brier en Rendimiento.** Solo el de la probabilidad que dio la IA. No se muestra un Brier "después de calibrar" porque se mediría con los mismos resultados con que se entrenó y se vería mejor de lo que es.
- **2026-11-25 · Sin mirar el futuro.** El resultado de una idea solo usa barras hasta el día del reloj, también en replay y en los tests.

- **2026-12-06 · Respaldos.** A las 17:30 NY, después de la revisión nocturna (el ROADMAP lo pone en el cierre de las 16:15), para que la copia incluya el día completo. Copia en línea de SQLite revisada con `integrity_check`, comprimida, en `data/backups/`; se conservan 14. Restaurar guarda la base anterior al lado y rechaza una copia dañada.
- **2026-12-06 · Avisos si algo se cae.** El worker deja un latido en la base cada minuto; sin latido por 5 minutos el dashboard pasa a PRECAUCIÓN y la API avisa por Telegram (una vez por caída, y otra al volver). El worker pregunta a la API cada minuto y avisa igual si no responde. Con `HEALTHCHECK_PING_URL`, el worker avisa "sigo vivo" a un monitor externo cada 5 minutos mientras ambos responden: es lo que avisa si cae el servidor entero. `/api/health?strict=1` responde 503 si la base o el worker fallan.
- **2026-12-06 · Despliegue.** Docker Compose con Caddy (HTTPS automático para `VERTICE_DOMAIN`); la API solo escucha en el servidor. Claude Code va dentro de la imagen con versión fijada y su sesión se guarda en un volumen (`make ai-login`). Los registros rotan. Sin sesión de Claude, la respuesta de la IA cuenta como "no disponible" y el plan sale sin IA diciendo que corras `make ai-login`.
- **2026-12-06 · Puerta para dinero real.** Umbrales fijos en el código, no en `config.yaml`. El periodo en papel empieza con el primer Plan del día y dura al menos 28 días. La caída máxima es la peor entre la cuenta real y el sistema. "Dos semanas sin incidentes" = ninguno abierto y ninguno abierto o resuelto en los últimos 14 días. El reporte honesto se cumple con datos del periodo; dice si SPY rindió más y el intervalo de 95% de la expectativa, sin bloquear por eso. El resumen semanal dice cuántos criterios se cumplen.
- **2026-12-06 · Variables privadas.** El proceso de la IA no recibe ninguna variable secreta de `.env` (tampoco la contraseña del dashboard ni la dirección del monitor).

- **2026-12-07 · Bloqueo por IP.** Cinco contraseñas equivocadas desde una misma IP (en IPv6, su red /64) bloquean el acceso desde esa IP 5 minutos; las demás siguen entrando. Detrás de Caddy la IP es la del visitante (uvicorn la toma del `X-Forwarded-For` que Caddy reescribe). Se recuerdan hasta 10 000 direcciones. El script de instalación pide una contraseña de 12 caracteres o más, o la genera.

## Comandos

Desde la raíz del repo (requiere `uv` y `make`):

- `make install`: instala las dependencias fijadas en `backend/uv.lock`.
- `make test`: corre todos los tests. Las advertencias cuentan como fallo.
- `make lint`: revisa estilo y errores comunes con ruff.
- `make migrate`: crea o actualiza la base de datos.
- `make dev`: levanta la API en http://127.0.0.1:8000 con recarga automática.
- `make worker`: levanta el programador y el vigilante (tareas del día, precios en vivo, alertas y Telegram).
- `make frontend`: compila el dashboard; `make dev` lo sirve en http://127.0.0.1:8000. `make frontend-dev` lo levanta con recarga automática en http://127.0.0.1:5173.
- `make telegram-test`: envía un mensaje de prueba al chat de Telegram configurado.
- `make check`: prueba cada fuente de datos con una llamada real y muestra estado y latencia.
- `make data`: descarga el universo, 2 años de barras diarias y los datos macro (tarda varios minutos).
- `make replay FROM=2026-05-01 TO=2026-10-30`: corre el sistema sobre días pasados con reloj simulado y deja un reporte en `runs/replay/`. Con `AI=simulated` los finalistas pasan por la IA simulada.
- `make preview`: muestra el plan que saldría con los datos ya descargados, sin guardarlo. `AI=simulated` usa la IA simulada; `AI=real` consulta a Claude y gasta una consulta del presupuesto diario.
- `make plan`: arma y guarda el Plan del día con la cuenta real. Usa la IA real; con `AI=simulated` o `AI=none` no gasta consultas.
- `make recheck`: revisión tras la apertura del plan guardado (gaps y precio de "no perseguir").
- `make close`: cierre del día: sombras, reglas de salida sobre las sombras y capital del día.
- `make nightly`: revisión nocturna: resultados de las ideas, calibración, Brier del día, hipótesis nuevas de la IA y evaluación de lecciones. `AI=simulated` o `AI=none` no gastan consultas.
- `make weekly`: resumen semanal contra SPY; re-entrena la calibración.
- `make gate`: puerta para usar dinero real (criterios del periodo en papel y reporte honesto contra SPY).
- `make backup`: respaldo inmediato de la base (se conservan 14 en `data/backups/`).

En el servidor (Docker, guía en `docs/despliegue.md`): `make up`, `make down`, `make status`, `make logs`, `make update`, `make ai-login`, `make ai-status`, `make server-check`, `make server-data`, `make server-backup` y `make server-gate`.

Los módulos del backend se ejecutan desde `backend/` (por ejemplo `cd backend && uv run python -m collectors.check`).

## Nota del entorno de desarrollo en la nube

- El entorno en la nube no permite conexiones WebSocket ni puertos distintos de HTTPS: el streaming de Alpaca no se puede probar ahí.
- Yahoo Finance responde 429 desde este entorno; es esperado y no cuenta como fallo.
- El entorno de Claude Code en la nube guarda una copia del Secret de Alpaca y la pone en el header `APCA-API-SECRET-KEY` de toda llamada a `data.alpaca.markets`, por encima del valor de `.env`. Si se regenera la key de Alpaca hay que actualizar también esa copia; si no, ese host responde 401 aunque `.env` esté bien. En el VPS esto no aplica: ahí solo cuenta `.env`.
