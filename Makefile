.PHONY: install doctor start start-senza-audio finestra app installa prova-app prova-audio-blackhole release pubblica rilascia rilascia-pacchetti prova-aggiornamento dev-api dev-web test test-rapido test-serie lint format check typecheck ci cov

INTERFACCIA := frontend/dist/index.html
SORGENTI_INTERFACCIA := $(shell find frontend/src frontend/public -type f) \
	frontend/index.html frontend/package.json frontend/vite.config.ts $(wildcard frontend/tsconfig*.json)

# prepara un computer nuovo, un sistema per volta (poi scripts/doctor.py dice se manca qualcosa):
# macOS con brew bundle; Linux con scripts/installa_sviluppo.sh (pacman o apt, e uv); Windows con
# scripts/installa_sviluppo.ps1 (winget). Gli script annunciano i comandi che chiedono la password;
# `make install` su Linux e Windows fa anche uv sync, npm ci e Chromium di Playwright
install:
ifeq ($(OS),Windows_NT)
	powershell -NoProfile -ExecutionPolicy Bypass -File scripts/installa_sviluppo.ps1
else ifeq ($(shell uname -s),Darwin)
	brew bundle
	uv sync
	npm ci --prefix frontend
	uv run --with playwright playwright install chromium
else
	bash scripts/installa_sviluppo.sh
endif

# dice cosa manca per sviluppare (Python, uv, Node, Pd, dipendenze, Chromium, audio virtuale) e come
# sistemarlo; esce con 1 se manca qualcosa di obbligatorio. Solo libreria standard: gira prima di make install
doctor:
	python3 scripts/doctor.py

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
# Gli strumenti privati di sviluppo (commenti, versioni) restano fuori dal pacchetto per gli amici:
# interfaccia e app si ricostruiscono senza, un controllo lo verifica, poi l'interfaccia di tutti
# i giorni torna con loro (make start, make installa), anche se un passo fallisce
release:
	BARDLOOP_SENZA_PRIVATO=1 npm run build --prefix frontend
	BARDLOOP_SENZA_PRIVATO=1 $(MAKE) app \
	&& uv run python -m scripts.controlla_senza_privato dist/Bardloop.app build/lettore/PYZ-00.toc \
	&& rm -rf dist/dmg $(DMG) $(DMG).sha256 \
	&& mkdir -p dist/dmg \
	&& ditto dist/Bardloop.app dist/dmg/Bardloop.app \
	&& ln -s /Applications dist/dmg/Applicazioni \
	&& hdiutil create -quiet -volname "Bardloop $(VERSIONE)" -srcfolder dist/dmg -format UDZO $(DMG) \
	&& rm -rf dist/dmg \
	&& uv run python packaging/pacchetti.py checksum $(DMG); \
	esito=$$?; npm run build --prefix frontend; exit $$esito

# Copia il codice pulito in .pubblico/ (vetrina pubblica, nome in PUBLIC_REPO di scripts/pubblica.py) e fa un commit; mai push. Rifiuta un remote diverso dalla vetrina
pubblica:
	uv run python scripts/pubblica.py $(ARGS)

# Release sulla vetrina pubblica: `rilascia` pubblica in .pubblico/ e stampa il push; `rilascia-pacchetti` costruisce exe (CI) e dmg e stampa `gh release create`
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

# controllo dei tipi dell'interfaccia (tsc -b, come make app)
typecheck:
	npm run typecheck --prefix frontend

# i controlli della CI (.github/workflows/ci.yml, che su Windows lancia gli stessi comandi uno per
# uno): lint, tipi e test rapidi. Prima di aprire una PR, con make test al posto di test-rapido
ci: lint typecheck test-rapido

# come test-rapido, con la coverage: htmlcov/ e coverage.xml (Python, soglia fail_under in
# pyproject.toml), frontend/coverage/ (vitest, soglie in frontend/vite.config.ts). La parte
# in sequenza (serie) si somma a quella in parallelo con --cov-append
cov:
	uv run pytest -n $(PROCESSI) -m "not slow and not serie" --cov --cov-report= --cov-fail-under=0
	uv run pytest -m "serie and not slow" --cov --cov-append --cov-report=term --cov-report=html --cov-report=xml
	npm run test:cov --prefix frontend

# strumenti privati di sviluppo (non pubblicati con la vetrina)
-include sviluppo.mk
