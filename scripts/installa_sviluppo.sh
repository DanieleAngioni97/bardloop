#!/usr/bin/env bash
# Prepara un Linux (Arch con pacman, Debian e Ubuntu con apt) per sviluppare Bardloop:
# Pure Data, Node.js, npm e uv, poi le dipendenze del progetto e Chromium per le prove
# dell'interfaccia. Lo lancia `make install`; si può lanciare anche da solo:
#
#   bash scripts/installa_sviluppo.sh [--prova] [--si] [--compila-pd]
#
#   --prova        stampa i comandi senza eseguirli
#   --si           non aspetta Invio prima dei comandi che chiedono la password
#   --compila-pd   compila Pd 0.56-5 (come la CI) se quello della distribuzione è più vecchio
#
# I comandi che chiedono la password (sudo) sono sempre annunciati prima. uv, se la
# distribuzione non lo ha, si installa con l'installer ufficiale, nella cartella dell'utente.
set -euo pipefail

PROVA=0
SI=0
COMPILA_PD=0
for arg in "$@"; do
	case "$arg" in
		--prova) PROVA=1 ;;
		--si) SI=1 ;;
		--compila-pd) COMPILA_PD=1 ;;
		*) printf 'Errore: opzione sconosciuta: %s\n' "$arg" >&2; exit 2 ;;
	esac
done

say() { printf '%s\n' "$*"; }
fail() { printf 'Errore: %s\n' "$*" >&2; exit 1; }

# stampa il comando e lo esegue, tranne con --prova
run() {
	say "  \$ $*"
	if [ "$PROVA" = 0 ]; then "$@"; fi
}

# annuncia un passo che chiede la password e aspetta Invio (solo da terminale, senza --si)
announce_sudo() {
	say ""
	say "$1"
	say "Il comando che segue chiede la password di amministratore (sudo)."
	if [ "$SI" = 0 ] && [ "$PROVA" = 0 ] && [ -t 0 ]; then
		read -r -p "Premi Invio per continuare, Ctrl+C per annullare. " _
	fi
}

script_dir=${BASH_SOURCE[0]%/*}
if [ "$script_dir" = "${BASH_SOURCE[0]}" ]; then script_dir=.; fi
cd "$script_dir/.."

# --- gestore di pacchetti e sudo ---------------------------------------------------------------

manager="${BARDLOOP_GESTORE:-}"
if [ -z "$manager" ]; then
	if command -v pacman >/dev/null 2>&1; then
		manager=pacman
	elif command -v apt-get >/dev/null 2>&1; then
		manager=apt
	else
		fail "non trovo né pacman (Arch) né apt-get (Debian, Ubuntu). Installa a mano Pure Data 0.56 o più recente, Node.js 20.19 o più recente e uv, poi lancia: uv sync && npm ci --prefix frontend"
	fi
fi
case "$manager" in
	pacman | apt) ;;
	*) fail "gestore di pacchetti non supportato: $manager (supportati: pacman e apt)" ;;
esac
say "Gestore di pacchetti: $manager"

if [ "$(id -u)" = 0 ]; then
	SUDO=""
elif command -v sudo >/dev/null 2>&1; then
	SUDO="sudo"
else
	fail "servono i permessi di amministratore e sudo non c'è: rilancia come root"
fi

# --- pacchetti di sistema ----------------------------------------------------------------------

packages=()
if ! command -v pd >/dev/null 2>&1; then
	if [ "$manager" = pacman ]; then packages+=(pd); else packages+=(puredata-core); fi
fi
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
	packages+=(nodejs npm)
fi
if ! command -v uv >/dev/null 2>&1; then
	# Arch ha uv nei repository; per apt si usa l'installer ufficiale (sotto), che ha sempre l'ultima
	if [ "$manager" = pacman ]; then packages+=(uv); fi
fi
if [ "$manager" = apt ] && ! command -v uv >/dev/null 2>&1 && ! command -v curl >/dev/null 2>&1; then
	packages+=(curl ca-certificates)
fi

if [ "${#packages[@]}" -eq 0 ]; then
	say "Pure Data, Node.js, npm e uv ci sono già: niente da installare con $manager."
elif [ "$manager" = pacman ]; then
	announce_sudo "Installo con pacman: ${packages[*]}"
	run $SUDO pacman -S --needed "${packages[@]}"
else
	announce_sudo "Installo con apt: ${packages[*]}"
	run $SUDO apt-get update
	run $SUDO apt-get install -y "${packages[@]}"
fi

# --- uv con l'installer ufficiale (non chiede la password: va in ~/.local/bin) ------------------

if ! command -v uv >/dev/null 2>&1 && [ "$manager" = apt ]; then
	say ""
	say "uv: uso l'installer ufficiale di Astral. Non chiede la password e installa in ~/.local/bin."
	say "  \$ curl -LsSf https://astral.sh/uv/install.sh | sh"
	if [ "$PROVA" = 0 ]; then curl -LsSf https://astral.sh/uv/install.sh | sh; fi
fi
export PATH="$HOME/.local/bin:$PATH"

# --- versioni ----------------------------------------------------------------------------------

# l'interfaccia (vite) vuole Node 20.19, 22.12 o 24 e successive: lo stesso controllo di scripts/doctor.py
node_supported() {
	local version major rest minor
	version=$(node --version 2>/dev/null) || return 1
	version=${version#v}
	major=${version%%.*}
	rest=${version#*.}
	minor=${rest%%.*}
	[ "$major" -ge 24 ] || { [ "$major" -eq 22 ] && [ "$minor" -ge 12 ]; } ||
		{ [ "$major" -eq 20 ] && [ "$minor" -ge 19 ]; }
}

if [ "$PROVA" = 0 ] && ! node_supported; then
	fail "Node.js è troppo vecchio (serve la 20.19, la 22.12 o la 24 e successive). Installane uno più recente, per esempio con nvm (https://github.com/nvm-sh/nvm) o con NodeSource (https://github.com/nodesource/distributions), poi rilancia lo script."
fi

# Pd: il motore è provato con la 0.56; apt su Ubuntu 24.04 ha la 0.54
pd_too_old() {
	local version
	if [ "$manager" = apt ] && command -v dpkg-query >/dev/null 2>&1; then
		version=$(dpkg-query -W -f='${Version}' puredata-core 2>/dev/null) || return 1
	else
		return 1
	fi
	local major=${version%%.*}
	local rest=${version#*.}
	local minor=${rest%%[!0-9]*}
	[ "$major" -eq 0 ] && [ "$minor" -lt 56 ]
}

if [ "$PROVA" = 0 ] && pd_too_old && [ "$COMPILA_PD" = 0 ]; then
	say ""
	say "Attenzione: il Pd di questa distribuzione è più vecchio della 0.56, con cui è provato il motore."
	say "Per compilare la 0.56-5 come fa la CI rilancia: bash scripts/installa_sviluppo.sh --compila-pd"
fi

# --- Pd 0.56-5 compilato (come la CI: packaging/prepara_pd.py) -----------------------------------

if [ "$COMPILA_PD" = 1 ]; then
	if [ "$manager" = pacman ]; then
		build_packages=(base-devel autoconf automake libtool alsa-lib)
		announce_sudo "Installo gli strumenti per compilare Pd con pacman: ${build_packages[*]}"
		run $SUDO pacman -S --needed "${build_packages[@]}"
	else
		build_packages=(build-essential autoconf automake libtool libasound2-dev)
		announce_sudo "Installo gli strumenti per compilare Pd con apt: ${build_packages[*]}"
		run $SUDO apt-get install -y "${build_packages[@]}"
	fi
	pd_work="$HOME/.local/share/bardloop-dev/pd"
	if [ -e "$pd_work" ] && [ "$PROVA" = 0 ]; then
		fail "la cartella $pd_work esiste già: cancellala per ricompilare, oppure usa quella (vedi PD_BIN sotto)"
	fi
	say ""
	say "Compilo Pd 0.56-5 (qualche minuto). Non serve la password."
	say "  \$ uv run --no-project python packaging/prepara_pd.py linux $pd_work"
	if [ "$PROVA" = 0 ]; then
		pd_root=$(uv run --no-project python packaging/prepara_pd.py linux "$pd_work")
		say "Pd compilato in $pd_root"
	else
		pd_root="$pd_work/pd-0.56-5-linux"
	fi
	say "Perché l'app lo usi, aggiungi questa riga a ~/.bashrc (o al file della tua shell):"
	say "  export PD_BIN=$pd_root/bin/pd"
	if [ "$PROVA" = 0 ]; then export PD_BIN="$pd_root/bin/pd"; fi
fi

# --- dipendenze del progetto -------------------------------------------------------------------

say ""
say "Dipendenze del progetto"
run uv sync
run npm ci --prefix frontend
if [ "$manager" = apt ]; then
	announce_sudo "Chromium per le prove dell'interfaccia: Playwright installa anche le librerie di sistema che gli servono."
	run uv run --with playwright playwright install --with-deps chromium
else
	say "Chromium per le prove dell'interfaccia (Playwright non supporta Arch in modo ufficiale: se non parte, installa il pacchetto chromium)."
	run uv run --with playwright playwright install chromium
fi

say ""
say "Controllo finale:"
run uv run python scripts/doctor.py
