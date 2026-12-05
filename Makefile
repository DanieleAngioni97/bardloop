.PHONY: install start start-senza-audio finestra app installa prova-app prova-audio-blackhole release pubblica rilascia rilascia-pacchetti prova-aggiornamento dev-api dev-web test test-rapido test-serie lint format check

INTERFACCIA := frontend/dist/index.html
SORGENTI_INTERFACCIA := $(shell find frontend/src frontend/public -type f) \
	frontend/index.html frontend/package.json frontend/vite.config.ts $(wildcard frontend/tsconfig*.json)

install:
	brew bundle
	uv sync
	npm install --prefix frontend

# l'interfaccia si ricompila solo se un suo file è cambiato
$(INTERFACCIA): $(SORGENTI_INTERFACCIA)
	npm run build --prefix frontend

# avvia backend (e motore) su http://127.0.0.1:8766, da aprire nel browser
start: $(INTERFACCIA)
	uv run lettore

# come start, ma il motore gira con -noaudio: per prove e screenshot, niente suoni
start-senza-audio: $(INTERFACCIA)
	LETTORE_MOTORE_SENZA_AUDIO=1 uv run lettore

# il lettore nella sua finestra, dai sorgenti
finestra: $(INTERFACCIA)
	uv run lettore app

# certificato personale (scripts/crea_certificato_firma.sh): firma uguale a ogni build,
# così macOS ricorda i permessi; senza certificato resta la firma ad hoc di PyInstaller.
# Vale anche il certificato col nome di prima: cambiarlo farebbe richiedere i permessi
FIRMA ?= $(if $(shell security find-identity -p codesigning 2>/dev/null | grep '"Bardloop Firma"'),Bardloop Firma,Undertone Firma)

# l'app per macOS in dist/Bardloop.app (da copiare in Applicazioni)
app: $(INTERFACCIA)
	uv run pyinstaller --noconfirm --distpath dist --workpath build packaging/lettore.spec
	@if security find-identity -p codesigning | grep -q '"$(FIRMA)"'; then \
		codesign --force --deep --sign "$(FIRMA)" dist/Bardloop.app; \
	else \
		echo "Certificato «$(FIRMA)» assente: firma ad hoc, macOS chiederà di nuovo i permessi"; \
		codesign --force --deep --sign - dist/Bardloop.app; \
	fi
	codesign --verify --deep --strict dist/Bardloop.app

# ricostruisce l'app e la sostituisce in Applicazioni (la vecchia nel Cestino); se è aperta si ferma e chiede Cmd+Q
installa:
	uv run python scripts/installa_app.py

# apre l'app installata senza audio, controlla libreria, play, schede, doppio clic, sezioni e playlist, la richiude (screenshot in /tmp/prova-app)
prova-app:
	uv run --with playwright python scripts/prova_app_installata.py /tmp/prova-app

# il motore suona SOLO dentro BlackHole 2ch (mai dalle casse), un secondo Pd registra, si contano
# buchi e crepitii con CPU libera e carica e buffer diversi (docs/pure-data.md, «Underrun»). Una prova
# alla volta (lock audio-blackhole, preso dallo script: non avvolgerlo in exclusive.py). Passa
# parametri con ARGS, per esempio ARGS="--buffer 25,80 --secondi 10"
prova-audio-blackhole:
	uv run python scripts/prova_audio_blackhole.py $(ARGS)

VERSIONE = $(shell uv run python -c "from lettore.version import VERSION; print(VERSION)")

# l'app per una release: immagine disco con l'app e il collegamento ad Applicazioni, e la sua
# impronta SHA-256, in dist/. Il nome non contiene la versione (il link «latest/download» del
# README non cambia) ma il processore: il Mac Intel e quello Apple Silicon hanno app diverse.
# I nomi stanno in packaging/pacchetti.py; la CI (build.yml) costruisce lo stesso file con questo target
MAC_ARCH := $(if $(filter arm64,$(shell uname -m)),arm64,intel)
DMG := dist/Bardloop-mac-$(MAC_ARCH).dmg
release: app
	rm -rf dist/dmg $(DMG) $(DMG).sha256
	mkdir -p dist/dmg
	ditto dist/Bardloop.app dist/dmg/Bardloop.app
	ln -s /Applications dist/dmg/Applicazioni
	hdiutil create -quiet -volname "Bardloop $(VERSIONE)" -srcfolder dist/dmg -format UDZO $(DMG)
	rm -rf dist/dmg
	uv run python packaging/pacchetti.py checksum $(DMG)

# copia la parte pubblica in .pubblico/ (clone del repo pubblico) e la committa lì, se non
# contiene nomi di brani; il push resta a mano. Solo controllo: make pubblica ARGS=--solo-controllo
pubblica:
	uv run python scripts/pubblica.py $(ARGS)

# rilascio in due fasi (scripts/rilascia.py); push e gh release create restano comandi a parte,
# stampati alla fine di ogni fase. Uso: make rilascia VERSIONE=x.y.z, poi make rilascia-pacchetti
rilascia:
	uv run python scripts/rilascia.py prepara $(VERSIONE)

rilascia-pacchetti:
	uv run python scripts/rilascia.py pacchetti $(VERSIONE)

# aggiornamento automatico vero sul Mac, con una release finta in locale (dopo make release)
prova-aggiornamento:
	uv run python scripts/prova_aggiornamento.py

dev-api:
	uv run uvicorn --factory lettore.api.app:create_app --host 127.0.0.1 --port 8766 --reload

dev-web:
	npm run dev --prefix frontend

# i test Python girano in parallelo (pytest-xdist), un file per volta su ogni processo;
# PROCESSI=0 o make test-serie per la prova in sequenza, utile a diagnosticare
PROCESSI ?= 4

# i test marcati serie misurano ritardi di millisecondi o cambiano il dispositivo audio del Mac:
# girano da soli, dopo gli altri
test:
	uv run pytest -n $(PROCESSI) -m "not serie"
	uv run pytest -m serie
	npm test --prefix frontend

# durante lo sviluppo: senza i file lenti (Pd vero, analisi); prima del merge serve make test
test-rapido:
	uv run pytest -n $(PROCESSI) -m "not slow and not serie"
	uv run pytest -m "serie and not slow"
	npm test --prefix frontend

# come test, ma i test Python uno dopo l'altro (come la CI)
test-serie:
	uv run pytest
	npm test --prefix frontend

lint:
	uv run ruff format --check .
	uv run ruff check .
	npm run lint --prefix frontend

format:
	uv run ruff format .

check: lint test
