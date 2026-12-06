# VÉRTICE

Asesor de compra de acciones de EE. UU. (solo largo). Cada día hábil propone al menos 5 ideas con sus razones, registra cuáles compraste y te avisa cuándo vender. **No se conecta a ningún broker ni envía órdenes**: tú compras y vendes a mano y lo confirmas en la interfaz.

Es un experimento educativo y medible, no asesoría financiera. La especificación completa está en [`ROADMAP.md`](ROADMAP.md) y las reglas no negociables en [`CLAUDE.md`](CLAUDE.md).

## Estado

| Fase | Contenido | Estado |
| --- | --- | --- |
| 0 | Cimientos: configuración, base de datos, reloj, calendario NYSE, logging | Terminada |
| 1 | Colectores de datos: Alpaca, Finnhub, FRED, SEC, RSS, calendario económico | Terminada |
| 2 | Motor de datos e indicadores: universo, datos normalizados, 62 métricas, régimen | Terminada |
| 3 | Filtro, 22 controles, Plan del día por reglas y modo replay | Terminada |
| 4 | Analista IA: dossier, Claude Code en modo headless, validación, presupuesto y caché | Terminada |
| 5 | Motor de riesgo, Plan del día guardado, confirmaciones "La compré / No la compré", sombras y máquina de estados | Terminada |
| 6 | Vigilante: 11 reglas de salida, alertas sin duplicados, Telegram con botones, precios en vivo y programador diario | Terminada |
| 7 | Dashboard en vivo: cabecera, flujo de nodos, Plan del día con botones, posiciones, alertas, curva de capital, lecciones y páginas de rendimiento, historial, configuración y registro | Terminada |
| 8 | Aprendizaje y métricas: revisión nocturna, resultado de cada idea, calibración de la IA (Brier e isotónica), lecciones con evidencia que impone la base de datos y Rendimiento contra SPY | Terminada |
| 9 | Despliegue y periodo en papel: Docker con Caddy y HTTPS, respaldos diarios, avisos si algo se cae, Claude Code en el servidor y puerta para dinero real | Construida; falta desplegarla en tu VPS y 4 semanas en papel |

## Cómo correrlo en local

Requisitos: [uv](https://docs.astral.sh/uv/), `make` y Python 3.12 (uv lo consigue si falta).

```bash
cp .env.example .env
```

```bash
make install
```

```bash
make test
```

```bash
make dev
```

Con `make dev` la API queda en http://127.0.0.1:8000 y el chequeo de salud en http://127.0.0.1:8000/api/health. El sistema arranca aunque `.env` esté vacío.

### El dashboard

1. Escribe una contraseña larga en `.env`, en la línea `DASHBOARD_PASSWORD=`. Sin ella nadie puede entrar.
2. Compílalo (requiere Node 22):

```bash
make frontend
```

3. Con `make dev` corriendo, abre http://127.0.0.1:8000 y entra con tu contraseña.

Se actualiza solo: cualquier cambio en la base (una alerta, una compra confirmada, el plan nuevo) aparece en menos de un segundo sin recargar. El ojo de la cabecera activa el modo presentación, que oculta todos los montos en $ y deja porcentajes, R y razones, para compartir pantalla. En el celular se ven primero las alertas, el Plan del día y tus posiciones.

Para cambiar el diseño con recarga automática: `make frontend-dev` (abre http://127.0.0.1:5173 y usa la API de `make dev`).

Para probar las fuentes de datos con tus keys:

```bash
make check
```

Muestra el estado y la latencia de cada fuente. Las que no tienen key salen como "SIN CONFIGURAR" y no se consultan.

Para ver el plan que el sistema publicaría con los datos ya descargados:

```bash
make preview AI=simulated
```

`AI=none` usa solo reglas, `AI=simulated` pasa los finalistas por la IA simulada y `AI=real` consulta a Claude (gasta una consulta del presupuesto diario y necesita Claude Code instalado y con sesión iniciada).

Las tres corridas del día, a mano (el programador que las lanza a su hora llega con el vigilante):

```bash
make plan
```

```bash
make recheck
```

```bash
make close
```

`make plan` arma y guarda el Plan del día con tu cuenta real (efectivo y posiciones confirmadas). `make recheck` es la revisión de las 9:45: una compra que abrió arriba de su precio de "no perseguir" pasa a VIGILAR. `make close` cierra el día: las ideas que no contestaste se siguen como sombras y se registra tu capital.

El proceso que hace todo eso solo, a su hora, y vigila tus posiciones durante la sesión:

```bash
make worker
```

Lanza las tareas del día (colectores 6:00, plan 8:45, publicación 9:00, revisión 9:45, revisión de cierre 30 minutos antes del cierre, cierre 15 minutos después y revisión nocturna a las 17:00, hora de Nueva York; el resumen semanal sale el sábado a las 10:00), revisa los precios cada 10 segundos y atiende lo que contestes en Telegram. Si lo detienes y lo vuelves a arrancar, sigue donde iba: no repite tareas ni alertas.

Para comprobar que los mensajes llegan a tu chat de Telegram:

```bash
make telegram-test
```

La revisión nocturna también se puede correr a mano:

```bash
make nightly
```

Mide el resultado de cada idea con las barras diarias, recalibra la probabilidad de la IA, guarda el Brier del día, pide a la IA hasta 3 hipótesis nuevas (gasta una consulta; `AI=simulated` o `AI=none` no gastan) y evalúa las lecciones: una hipótesis solo pasa a lección en vigor si la base de datos lo permite (20 casos, 10 posteriores a la hipótesis y confianza de 0.60). `make weekly` muestra el resumen de la semana contra SPY.

En Telegram, cada compra del plan trae los botones "La compré" y "No la compré", y cada alerta de venta trae "Vendí", "Ya subí el stop" o "Ignorar". Comandos del bot: `/plan`, `/estado`, `/pendientes`.

Con `make dev` corriendo, el plan y las confirmaciones están en la API:

- `GET /api/plan`: el plan de hoy.
- `POST /api/ideas/{id}/bought` con precio y cantidad: "La compré".
- `POST /api/ideas/{id}/declined`: "No la compré".
- `POST /api/positions/{id}/sold`: "Vendí" (parcial o total).
- `GET /api/alerts`, `POST /api/alerts/{id}/ignore`, `POST /api/positions/{id}/stop-raised`.
- `GET /api/account`, `GET /api/positions`, `GET /api/status`.

El sistema nunca envía órdenes: solo registra lo que tú le dices que hiciste.

Respaldo de la base cuando quieras (el worker hace uno solo cada día a las 17:30 NY; se conservan 14):

```bash
make backup
```

Puerta para usar dinero real: la lista de criterios del periodo en papel y el reporte honesto contra SPY (también está en Rendimiento):

```bash
make gate
```

`make` sin argumentos lista todos los comandos.

## Despliegue en tu VPS

Todo corre con Docker: Caddy (HTTPS automático), la API con el dashboard y el worker. En el servidor basta un comando:

```bash
curl -fsSL https://raw.githubusercontent.com/Luzore/Vertice/main/deploy/install.sh | sudo bash
```

Después, `make ai-login` (sesión de Claude Code), `make server-check` y `make server-data`. La guía completa, con el monitor externo, los respaldos, qué hacer si algo se cae y la puerta para dinero real, está en [`docs/despliegue.md`](docs/despliegue.md).

## Dónde está cada cosa

- `config/config.yaml`: todos los parámetros. Un valor inválido detiene el arranque y dice qué campo corregir.
- `.env`: las API keys. Nunca se sube a git; `.env.example` lista los nombres.
- `backend/core/`: configuración, reloj (real o simulado), calendario NYSE y logging.
- `backend/collectors/`: un colector por fuente, con límite de llamadas, caché, reintentos y detección de datos viejos. Los límites de cada proveedor están en la sección `data` de `config.yaml`.
- `backend/engine/`: universo, motor de datos (sin datos del futuro), indicadores, régimen, filtro, controles, analista IA, motor de riesgo, Plan del día, confirmaciones, sombras y máquina de estados.
- `prompts/` y `schemas/`: las instrucciones que recibe la IA y el formato JSON que debe devolver.
- `frontend/`: el dashboard (React, Vite, TypeScript y Tailwind). La API lo sirve ya compilado desde `frontend/dist/`.
- `runs/`: dossiers enviados a la IA, la carpeta vacía desde la que corre (`ai_sandbox/`) y los reportes de replay. No se sube a git.
- `backend/replay/`: corre días pasados con reloj simulado y compara el resultado con SPY.
- `backend/notify/`: mensajes y bot de Telegram.
- `backend/scheduler.py`: el proceso que lanza las tareas del día, el vigilante y el latido que vigila la API.
- `backend/ops/`: respaldos diarios de la base y avisos cuando el worker o el dashboard dejan de responder.
- `backend/learning/gate.py`: la puerta para usar dinero real.
- `deploy/` y `docker-compose.yml`: Caddy, el script de instalación del VPS y los servicios.
- `backend/db/`: tablas y migraciones. La base vive en `data/vertice.db`.
- `data/raw/`: respuestas crudas de las fuentes, comprimidas, por 30 días.
- `backend/tests/`: tests de cada pieza.
