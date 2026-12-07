#!/usr/bin/env bash
# Instala o actualiza VÉRTICE en un servidor Ubuntu o Debian (Fase 9 del ROADMAP).
#
#   curl -fsSL https://raw.githubusercontent.com/Luzore/Vertice/main/deploy/install.sh | sudo bash
#
# Lo que hace, en orden: instala Docker, git y make; deja abiertos solo SSH, HTTP y HTTPS;
# descarga el código en /opt/vertice; te pide el dominio, la contraseña del dashboard y
# las keys que falten en .env (las keys no se muestran al escribirlas); arranca Caddy
# (HTTPS), la API y el worker. Correrlo otra vez no borra nada: solo completa lo que falte.
#
# Variables opcionales: VERTICE_DIR (/opt/vertice), VERTICE_BRANCH (main),
# VERTICE_SKIP_FIREWALL=1 (no tocar el cortafuegos).
set -euo pipefail

REPO_URL="https://github.com/Luzore/Vertice.git"
DIR="${VERTICE_DIR:-/opt/vertice}"
BRANCH="${VERTICE_BRANCH:-main}"

say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
fail() { printf '\nNo se pudo: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "corre este script con sudo (o como root)."
# shellcheck disable=SC1091
. /etc/os-release
case "${ID:-}" in ubuntu | debian) ;; *) fail "este script es para Ubuntu o Debian." ;; esac

# Preguntas: se leen de la terminal aunque el script llegue por una tubería (curl | bash).
TTY=/dev/tty
ask() {  # ask "pregunta" [oculto]: imprime la respuesta (vacía si no hay terminal)
	local answer=""
	if [ -r "$TTY" ]; then
		if [ "${2:-}" = "oculto" ]; then
			read -rsp "$1" answer <"$TTY" || true
			printf '\n' >"$TTY"
		else
			read -rp "$1" answer <"$TTY" || true
		fi
	fi
	printf '%s' "$answer"
}

say "Paquetes base"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y -qq
apt-get install -y -qq ca-certificates curl git make openssl ufw >/dev/null

say "Docker"
if ! command -v docker >/dev/null 2>&1; then
	curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker >/dev/null
docker compose version >/dev/null 2>&1 || fail "falta el plugin 'docker compose'."

# Con menos de 3 GB de memoria la compilación de la imagen puede quedarse sin RAM.
memory_mb=$(awk '/MemTotal/ {print int($2 / 1024)}' /proc/meminfo)
if [ "$memory_mb" -lt 3000 ] && [ "$(swapon --show | wc -l)" -eq 0 ] && [ ! -f /swapfile ]; then
	say "Memoria de intercambio (el servidor tiene ${memory_mb} MB de RAM)"
	fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
	grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab
fi

if [ "${VERTICE_SKIP_FIREWALL:-}" != "1" ]; then
	say "Cortafuegos: solo SSH, HTTP y HTTPS"
	ssh_port=$(sshd -T 2>/dev/null | awk '/^port / {print $2; exit}')
	ufw allow "${ssh_port:-22}/tcp" >/dev/null  # primero SSH, para no quedarte fuera
	ufw allow 80/tcp >/dev/null
	ufw allow 443/tcp >/dev/null
	ufw allow 443/udp >/dev/null
	ufw --force enable >/dev/null
	echo "Abiertos: ${ssh_port:-22} (SSH), 80 y 443. Si tu proveedor tiene su propio firewall, abre ahí también 80 y 443."
fi

say "Código en $DIR"
if [ -d "$DIR/.git" ]; then
	git -C "$DIR" pull --ff-only
else
	git clone --branch "$BRANCH" "$REPO_URL" "$DIR"
fi
cd "$DIR"

say "Configuración (.env)"
[ -f .env ] || { cp .env.example .env; echo "Creado .env a partir de .env.example."; }
chmod 600 .env

current() {  # current NOMBRE: el valor que ya tiene en .env, sin comillas
	sed -n "s/^$1=//p" .env | tail -n 1 | sed -e "s/^'\(.*\)'$/\1/" -e 's/^"\(.*\)"$/\1/'
}
set_env() {  # set_env NOMBRE VALOR: escribe NOMBRE='VALOR' en .env sin mostrar el valor
	local tmp
	tmp=$(mktemp)
	NAME="$1" VALUE="$2" awk '
		BEGIN { line = ENVIRON["NAME"] "='\''" ENVIRON["VALUE"] "'\''" }
		$0 ~ "^" ENVIRON["NAME"] "=" { if (!done) print line; done = 1; next }
		{ print }
		END { if (!done) print line }
	' .env >"$tmp"
	cat "$tmp" >.env
	rm -f "$tmp"
}
fill() {  # fill NOMBRE "qué es" [oculto]: pregunta solo si está vacía
	local value
	[ -n "$(current "$1")" ] && return 0
	value=$(ask "$2 ($1, Enter para dejarla vacía): " "${3:-}")
	case "$value" in *"'"*) echo "  Tiene una comilla simple: no la guardé; escríbela a mano en .env." ; return 0 ;; esac
	[ -n "$value" ] && set_env "$1" "$value"
	return 0
}

if [ -z "$(current VERTICE_DOMAIN)" ]; then
	ip=$(curl -fsS --max-time 10 https://api.ipify.org || true)
	suggestion=""
	[ -n "$ip" ] && suggestion="${ip//./-}.sslip.io"
	echo "El dashboard necesita un nombre que apunte a este servidor para tener HTTPS."
	echo "Si tienes un dominio, crea un registro A hacia ${ip:-la IP del servidor} y escríbelo aquí."
	domain=$(ask "Dominio [${suggestion:-ninguno}]: ")
	domain="${domain:-$suggestion}"
	[ -n "$domain" ] || fail "sin dominio no hay HTTPS; vuelve a correr el script cuando lo tengas."
	set_env VERTICE_DOMAIN "$domain"
fi

if [ -z "$(current DASHBOARD_PASSWORD)" ]; then
	# Los intentos fallidos se bloquean por conexión: a quien prueba desde muchas
	# conexiones solo lo frena una contraseña larga.
	while :; do
		password=$(ask "Contraseña para entrar al dashboard (12 caracteres o más; Enter para generar una): " oculto)
		if [ -z "$password" ] || [ "${#password}" -ge 12 ]; then break; fi
		echo "  Muy corta: usa 12 caracteres o más, o deja que el script genere una."
	done
	if [ -z "$password" ]; then
		password=$(openssl rand -base64 18 | tr -d '/+=')
		echo "Tu contraseña del dashboard es: $password"
		echo "Guárdala en tu gestor de contraseñas; también queda en $DIR/.env."
	fi
	case "$password" in *"'"*) fail "la contraseña no puede llevar comilla simple." ;; esac
	set_env DASHBOARD_PASSWORD "$password"
fi

echo "Ahora las keys que falten (no se ven mientras las escribes; Enter para saltar una)."
fill ALPACA_API_KEY "Key de Alpaca" oculto
fill ALPACA_API_SECRET "Secret de Alpaca" oculto
fill FINNHUB_API_KEY "Key de Finnhub" oculto
fill FRED_API_KEY "Key de FRED" oculto
fill SEC_USER_AGENT "Nombre y email para la SEC, p. ej. 'VERTICE Nombre Apellido tu@email.com'"
fill TELEGRAM_BOT_TOKEN "Token del bot de Telegram" oculto
fill TELEGRAM_CHAT_ID "Chat de Telegram (número)"
fill HEALTHCHECK_PING_URL "Dirección de ping del monitor externo (healthchecks.io)" oculto

say "Arrancando Caddy, la API y el worker (la primera vez tarda varios minutos)"
docker compose up -d --build

printf 'Esperando a la API'
for _ in $(seq 1 90); do
	if curl -fsS --max-time 3 http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
		printf ' lista.\n'
		break
	fi
	printf '.'
	sleep 2
done
curl -fsS --max-time 3 http://127.0.0.1:8000/api/health >/dev/null 2>&1 ||
	fail "la API no respondió; revisa con: cd $DIR && make logs"

say "Listo"
cat <<EOF
Dashboard: https://$(current VERTICE_DOMAIN)  (el certificado HTTPS puede tardar un minuto)

Lo que falta, desde $DIR:
  1. make ai-login     inicia sesión en Claude Code con tu cuenta (una sola vez).
  2. make server-check prueba cada fuente de datos y Telegram.
  3. make server-data  descarga el universo y 2 años de historia (tarda varios minutos).
Después el sistema corre solo: Plan del día 9:00 NY, vigilante, cierre y respaldo diario.
Guía completa: docs/despliegue.md
EOF
