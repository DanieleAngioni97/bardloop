#!/bin/sh
# Installa Bardloop su Linux, per l'utente corrente e senza password:
#   curl -fsSL https://github.com/DanieleAngioni97/bardloop/releases/latest/download/install-linux.sh | sh
# Per togliere tutto:
#   curl -fsSL …/install-linux.sh | sh -s -- --disinstalla
# Scarica l'AppImage dell'ultima release, ne controlla l'impronta SHA-256, la mette in
# ~/.local/bin e crea la voce nel menu delle applicazioni con l'icona.
set -eu

URL="${BARDLOOP_URL:-https://github.com/DanieleAngioni97/bardloop/releases/latest/download}"
APPIMAGE="Bardloop-linux-x86_64.AppImage"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/256x256/apps"
APP="$BIN_DIR/$APPIMAGE"
DESKTOP="$APPS_DIR/bardloop.desktop"
ICON="$ICON_DIR/bardloop.png"

say() { printf '%s\n' "$*"; }
fail() { printf 'Errore: %s\n' "$*" >&2; exit 1; }

# aggiorna la cache del menu, se il sistema ha il comando; altrimenti il menu la rilegge da solo
refresh_menu() {
	if command -v update-desktop-database >/dev/null 2>&1; then
		update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
	fi
}

main() {
	if [ "${1:-}" = "--disinstalla" ]; then
		rm -f "$APP" "$DESKTOP" "$ICON"
		refresh_menu
		say "Bardloop è stato tolto. La tua musica, le schede e le impostazioni restano dove sono."
		exit 0
	fi

	command -v curl >/dev/null 2>&1 || fail "serve curl"
	if command -v sha256sum >/dev/null 2>&1; then
		sha256() { sha256sum "$1" | cut -d' ' -f1; }
	elif command -v shasum >/dev/null 2>&1; then
		sha256() { shasum -a 256 "$1" | cut -d' ' -f1; }
	else
		fail "serve sha256sum per controllare il download"
	fi

	TMP="$(mktemp -d)"
	trap 'rm -rf "$TMP"' EXIT

	arch="$(uname -m)"
	[ "$arch" = "x86_64" ] ||
		fail "Bardloop per Linux esiste solo per processori x86_64 (questo è $arch)"

	say "Scarico Bardloop…"
	curl -fsSL -o "$TMP/$APPIMAGE" "$URL/$APPIMAGE" || fail "download non riuscito"
	curl -fsSL -o "$TMP/$APPIMAGE.sha256" "$URL/$APPIMAGE.sha256" || fail "impronta non scaricata"
	curl -fsSL -o "$TMP/bardloop.png" "$URL/bardloop.png" || fail "icona non scaricata"

	expected="$(cut -d' ' -f1 "$TMP/$APPIMAGE.sha256")"
	[ "$(sha256 "$TMP/$APPIMAGE")" = "$expected" ] ||
		fail "l'impronta del file scaricato non corrisponde: download rovinato, riprova"

	# senza FUSE l'AppImage non si monta: si estrae e parte lo stesso, solo un po' più lenta
	if command -v fusermount3 >/dev/null 2>&1 || command -v fusermount >/dev/null 2>&1; then
		launcher="\"$APP\""
	else
		launcher="env APPIMAGE_EXTRACT_AND_RUN=1 \"$APP\""
	fi

	mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICON_DIR"
	chmod +x "$TMP/$APPIMAGE"
	mv -f "$TMP/$APPIMAGE" "$APP"
	mv -f "$TMP/bardloop.png" "$ICON"
	cat >"$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Bardloop
Comment=Lettore musicale adattivo per giochi di ruolo da tavolo
Exec=$launcher
Icon=bardloop
Terminal=false
Categories=AudioVideo;Audio;Player;
EOF
	refresh_menu

	say "Bardloop è installato: lo trovi nel menu delle applicazioni."
	say "Per toglierlo: curl -fsSL $URL/install-linux.sh | sh -s -- --disinstalla"
}

main "$@"
