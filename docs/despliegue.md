# Despliegue en tu VPS y periodo en papel (Fase 9)

VÉRTICE corre en tu servidor con Docker: **Caddy** (la única puerta desde internet, con HTTPS
automático), la **API con el dashboard** (pide tu contraseña) y el **worker** (Plan del día,
vigilante de stops, Telegram y respaldos). Nada envía órdenes a un bróker: solo recomienda y
registra.

## 1. Lo que necesitas

| Qué | Para qué | Notas |
| --- | --- | --- |
| Un VPS con Ubuntu 22.04/24.04 o Debian 12 | Donde corre todo | Mínimo 2 GB de RAM y 20 GB de disco. Si tiene menos de 3 GB, el script agrega 2 GB de memoria de intercambio. |
| Un nombre para el dashboard | El certificado HTTPS | Lo mejor: un dominio propio (unos 10 USD al año) con un registro **A** hacia la IP del servidor. Gratis: un subdominio de [DuckDNS](https://www.duckdns.org). Para probar sin cuenta: `IP-con-guiones.sslip.io` (por ejemplo `203-0-113-5.sslip.io`); suele funcionar, pero si el certificado no sale, usa una de las otras dos. |
| Tu cuenta de Claude (suscripción) | El analista IA (`claude -p`) | Inicias sesión una vez en el servidor con `make ai-login`. |
| Las keys de `.env` | Datos y alertas | Las mismas de las fases anteriores: Alpaca, Finnhub, FRED, SEC y Telegram. El script te las pide. |
| Una cuenta gratis en [healthchecks.io](https://healthchecks.io) | Aviso si el servidor entero se cae | Recomendado. Ver el punto 5. |

**Importante:** las keys que en algún momento pegaste en un chat (por ejemplo, la de Alpaca)
regenéralas en el sitio de cada proveedor antes de usarlas en el servidor.

## 2. Instalar

Entra a tu VPS por SSH y corre:

```bash
curl -fsSL https://raw.githubusercontent.com/Luzore/Vertice/main/deploy/install.sh | sudo bash
```

El script instala Docker, deja abiertos solo SSH, HTTP y HTTPS, descarga el código en
`/opt/vertice`, te pregunta el dominio, la contraseña del dashboard y las keys que falten (no
se ven mientras las escribes) y arranca todo. La primera vez tarda varios minutos. Puedes
correrlo de nuevo cuando quieras: no borra nada, solo completa lo que falte.

Si tu proveedor tiene un firewall propio (en su panel web), abre ahí también los puertos 80 y 443.

Los comandos de esta guía (`make …` y `docker compose …`) se corren dentro de `/opt/vertice`.
Si no entras al servidor como `root`, antepón `sudo` (por ejemplo `sudo make ai-login`).

## 3. Iniciar sesión en Claude Code (una sola vez)

```bash
cd /opt/vertice
```

```bash
make ai-login
```

Aparece un enlace: ábrelo en tu navegador, entra con tu cuenta de Claude y pega en la terminal
el código que te da. Para comprobarlo: `make ai-status`. La sesión queda guardada en el
servidor y la usan el Plan del día, la revisión de posiciones y el botón "Explícame". Si un día
la IA no tiene sesión, el plan sale "sin IA" y su nota dice que corras `make ai-login`.

## 4. Probar y descargar los datos

```bash
make server-check
```

```bash
make server-data
```

El primero prueba cada fuente de datos y te manda un mensaje de prueba por Telegram. El
segundo descarga el universo y dos años de historia (tarda varios minutos). Después abre
`https://tu-dominio` y entra con tu contraseña.

Desde ahí el sistema corre solo (hora de Nueva York): colectores a las 6:00, Plan del día a
las 9:00, revisión tras la apertura, vigilancia, cierre a las 16:15, revisión nocturna a las
17:00, respaldo a las 17:30 y resumen semanal los sábados a las 10:00.

## 5. Monitor externo: aviso si el servidor entero se cae

Dentro del servidor, el dashboard y el worker se vigilan entre sí y te avisan por Telegram si
el otro deja de responder más de 5 minutos. Pero si se cae el servidor completo, nadie adentro
puede avisarte. Para eso:

1. Crea una cuenta gratis en healthchecks.io y un *check* con **Period: 5 minutes** y
   **Grace: 10 minutes**.
2. En *Integrations*, conecta **Telegram** (o tu email).
3. Copia la *Ping URL* del check y ponla en `/opt/vertice/.env` como `HEALTHCHECK_PING_URL`
   (o corre otra vez el script de instalación, que te la pide).
4. Aplica el cambio con `make up`.

El worker avisa "sigo vivo" cada 5 minutos mientras el worker y el dashboard responden. Si los
avisos dejan de llegar, healthchecks.io te escribe. Trata esa dirección como una key.

También puedes usar un monitor que pregunte (por ejemplo UptimeRobot) a
`https://tu-dominio/api/health?strict=1`: responde 503 si la base o el worker fallan.

## 6. Respaldos

- Cada día de mercado a las 17:30 NY se guarda una copia comprimida y revisada de la base:
  `vertice-AAAA-MM-DD.db.gz`. Se conservan las 14 más recientes.
- Respaldo inmediato: `make server-backup`.
- Los respaldos viven en el mismo servidor. Para tener copia fuera de él, activa los
  respaldos o *snapshots* semanales de tu proveedor de VPS, y de vez en cuando bájalos a tu
  computadora:

```bash
docker compose cp worker:/app/data/backups /root/respaldos-vertice
```

**Restaurar un respaldo** (reemplaza la base actual; la anterior queda guardada al lado):

```bash
docker compose stop backend worker
```

```bash
docker compose run --rm --no-deps worker python -m ops.backup list
```

```bash
docker compose run --rm --no-deps worker python -m ops.backup restore /app/data/backups/vertice-AAAA-MM-DD.db.gz --yes
```

```bash
docker compose up -d
```

## 7. Si algo se cae

| Aviso | Qué significa | Qué hacer |
| --- | --- | --- |
| "ALERTA · El worker no da señales…" (Telegram, y PRECAUCIÓN en el dashboard) | No hay vigilante de stops ni Plan del día | Vigila tus stops en el bróker. En el servidor: `make status` y `make logs`. Para reiniciarlo: `docker compose restart worker`. |
| "ALERTA · El dashboard no responde…" (Telegram) | La API no contesta; el vigilante sigue | `make status`, `make logs`, `docker compose restart backend`. |
| healthchecks.io avisa que no recibe pings | El servidor entero o Docker no corre | Revisa el VPS en el panel de tu proveedor; reinícialo. Al arrancar, Docker levanta todo solo. |
| "Claude Code no tiene sesión iniciada" en el plan | La IA no puede analizar | `make ai-login`. |

Las tareas del día que faltaban corren solas en cuanto el worker vuelve. Los registros se
rotan solos (5 archivos de 10 MB por servicio) para no llenar el disco.

## 8. Actualizar

```bash
make update
```

Trae la última versión y reinicia. Los datos, los respaldos y la sesión de Claude se conservan.

## 9. Periodo en papel y puerta para dinero real

Durante al menos **4 semanas** sigue las ideas **sin dinero real**: contesta "No la compré"
(o no contestes) y el sistema las sigue como sombras; si quieres practicar la ejecución, usa
la cuenta *paper* de Alpaca y confirma ahí tus compras.

En **Rendimiento → Puerta para dinero real** (y en `make server-gate`) ves la lista. Todas
deben cumplirse:

| Criterio | Umbral |
| --- | --- |
| Periodo en papel | al menos 4 semanas desde el primer Plan del día |
| Ideas cerradas, reales y sombras | 50 o más |
| Expectativa después de costos | +0.10R o más |
| Caída máxima (la peor entre tu cuenta y el sistema) | menos de 10% |
| Brier de la IA | menos de 0.24 (decir siempre 50% da 0.25) |
| Incidentes de estado sin resolver | ninguno en las últimas 2 semanas |
| Reporte honesto contra SPY | con datos del periodo |

Los umbrales están fijos en el código: no se relajan si los números decepcionan. El reporte
dice si SPY rindió más y qué tan grande es la incertidumbre (con 50 operaciones, mucha). El
resumen semanal de Telegram te recuerda cuántos criterios se cumplen.

Aunque la puerta se abra: **empieza con un capital pequeño**. VÉRTICE es un experimento sin
ventaja demostrada hasta que sus números, en papel y contra SPY, digan lo contrario. No es
asesoría financiera.

## 10. Seguridad

- Desde internet solo se ven los puertos 80 y 443 (Caddy) y SSH. La API escucha solo dentro
  del servidor.
- Todo el dashboard pide contraseña; la sesión es una cookie firmada, solo por HTTPS.
- Cinco contraseñas equivocadas desde una misma conexión (IP) la bloquean 5 minutos; desde
  las demás se sigue entrando, así que nadie puede dejarte fuera a propósito. Por eso la
  contraseña debe ser larga: el script pide 12 caracteres o más, o genera una.
- `.env` queda con permisos 600 y nunca se sube a git. Las keys no se registran en los logs.
- Un túnel SSH también sirve para entrar sin pasar por internet:
  `ssh -L 8000:127.0.0.1:8000 usuario@servidor` y abre `http://127.0.0.1:8000`.
