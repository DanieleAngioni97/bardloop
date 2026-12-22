# Sviluppare Bardloop

Questa pagina è per chi vuole leggere o modificare il codice. Per installare e usare l'app bastano le guide in [docs/guida/](guida/installazione.md).

## Come è fatto

```
finestra pywebview (o browser) ──HTTP + WebSocket, 127.0.0.1──► backend FastAPI
                                                                   │
                                     regista (Python puro) ──TCP──► Pure Data -nogui ──► uscita audio
```

- **Backend** Python (FastAPI, Pydantic, uvicorn): libreria, schede, playlist, soundboard, API REST e WebSocket per lo stato in tempo reale.
- **Regista**: le regole delle sezioni, in codice puro senza I/O. Riceve stato, scheda e azione e restituisce i comandi per il motore.
- **Motore**: Pure Data vanilla, processo figlio del backend, comandato via TCP. Fa solo l'audio e il tempo preciso al campione: loop, salti alla battuta, dissolvenze.
- **Interfaccia**: React, Vite e TypeScript, servita dal backend.
- **App desktop**: pywebview apre la finestra nello stesso processo di server e motore, quindi chiuderla ferma tutto. PyInstaller la impacchetta.

## Struttura del codice

| Cartella | Contenuto |
|---|---|
| `src/lettore/domain/` | scheda, sezioni, griglia, regista, soundboard: regole pure |
| `src/lettore/engine/` | avvio e sorveglianza di Pd, client del protocollo, uscita audio |
| `src/lettore/library/` | scansione, tag, conversione in WAV, copertine, album, importazione, brani spostati |
| `src/lettore/storage/` | repository su file JSON |
| `src/lettore/analysis/` | tempo, griglia, marcatori, sezioni suggerite |
| `src/lettore/api/` | app FastAPI, schemi, servizio |
| `src/lettore/` | `__main__.py` (CLI), `config.py` (cartelle), `checks.py` (`lettore controlla`), `desktop.py` (finestra), `freesound.py` |
| `engine/` | le patch Pd, scritte a mano: `motore.pd`, `deck.pd`, `voce~.pd`, `clic~.pd`, `soundboard~.pd` e le patch `sb-*` |
| `frontend/` | l'interfaccia React |
| `tests/` | pytest, divisi come il codice (`domain`, `engine`, `library`, `storage`, `analysis`, `api`) |
| `packaging/` | spec di PyInstaller, punto d'ingresso dell'app, icone, installer Windows, AppImage, Pd per i pacchetti |
| `scripts/` | installazione dell'app, certificato di firma, icona, prova dell'app installata |

## Il primo giorno su un computer nuovo

Questa guida porta un computer nuovo, senza niente, fino a un Bardloop che parte dai sorgenti e a test che passano. Vale per **macOS**, **Linux** (Arch, Debian e Ubuntu) e **Windows 10 e 11**. Non serve saper programmare: serve copiare i comandi, uno alla volta.

Alla fine avrai:

- Pure Data, Node.js e uv installati;
- le librerie di Python e dell'interfaccia scaricate;
- Chromium, il browser che usa Playwright per le prove dell'interfaccia;
- un comando, `make doctor`, che ti dice in ogni momento cosa manca.

### Cosa ti serve prima

- Una connessione a internet: si scaricano diverse centinaia di megabyte tra programmi, librerie e Chromium.
- La password del tuo utente (macOS e Linux) o il permesso di amministratore (Windows). Servono solo per installare i programmi: lo script **te lo dice prima** di ogni passo che li chiede, e aspetta che tu prema Invio.
- Da 10 a 30 minuti la prima volta, quasi tutti di attesa.

### 1. Apri il terminale

- **macOS**: Cmd+Spazio, scrivi «Terminale», premi Invio.
- **Linux**: cerca «Terminale» (o «Konsole», «Console») tra le applicazioni.
- **Windows**: premi il tasto Windows, scrivi «PowerShell», scegli **Windows PowerShell**. Non serve «Esegui come amministratore».

Per eseguire un comando: copialo, incollalo, premi Invio e aspetta che finisca (ricompare il cursore) prima del successivo.

### 2. Procurati git e il codice

`git` è il programma che scarica il codice.

- **macOS**: installa Homebrew da [brew.sh](https://brew.sh): la pagina ha un comando da incollare. Chiede la password e può impiegare diversi minuti. Homebrew installa anche gli Strumenti da riga di comando di Apple, che contengono `git`. Alla fine **leggi le ultime righe**: Homebrew indica due comandi da lanciare per trovare i suoi programmi; lanciali.
- **Arch**: `sudo pacman -S --needed git make`
- **Debian e Ubuntu**: `sudo apt-get update`, poi `sudo apt-get install -y git make`
- **Windows**: `winget install --id=Git.Git -e`, poi **chiudi e riapri PowerShell**.

Poi, su tutti i sistemi, scarica il codice ed entra nella cartella. Da qui in poi i comandi partono sempre da lì:

```sh
git clone https://github.com/DanieleAngioni97/bardloop.git
cd bardloop
```

### 3. Guarda cosa manca (facoltativo)

Su macOS e Linux:

```sh
make doctor
```

Su un computer nuovo vedrai diverse righe **MANCA**: è normale, è l'elenco di ciò che sta per essere installato. Sotto ogni riga c'è il comando che la sistema. Su Windows questo passo si fa dopo l'installazione, perché il controllo parte con `uv`.

### 4. Installa tutto

**macOS**

```sh
make install
```

- Usa Homebrew (il file `Brewfile`) per Pure Data, Node.js e uv, poi scarica le librerie e Chromium.
- Homebrew può chiedere la password. Se macOS avvisa che un programma è «scaricato da internet», è normale per un programma nuovo.

**Linux**

```sh
make install
```

Senza `make` è lo stesso: `bash scripts/installa_sviluppo.sh`.

- Lo script capisce se hai `pacman` (Arch) o `apt` (Debian, Ubuntu) e installa Pure Data, Node.js e npm. Per uv usa il pacchetto di Arch oppure, su Debian e Ubuntu, l'installer ufficiale di uv: non chiede la password e mette uv in `~/.local/bin`.
- **Prima di ogni comando che chiede la password**, lo script scrive cosa sta per fare e aspetta Invio. Per vedere tutti i comandi senza eseguirne nessuno: `bash scripts/installa_sviluppo.sh --prova`.
- Per Chromium, su Debian e Ubuntu Playwright installa anche le librerie di sistema che gli servono, e chiede di nuovo la password.

**Windows**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\installa_sviluppo.ps1
```

- Lo script usa `winget` (incluso in Windows 11 e nei Windows 10 aggiornati) per installare uv, Node.js LTS e Pure Data 0.56-5.
- Per Node.js e Pure Data Windows mostra la finestra **«Vuoi consentire a questa app di apportare modifiche?»**: premi **Sì**. Lo script lo scrive prima.
- Se `winget` non riesce con Pure Data, lo script lo prepara da sé, come fa la CI, nella cartella `%LOCALAPPDATA%\Bardloop-dev\pd`, e imposta per il tuo utente la variabile `PD_BIN`.
- Per vedere i comandi senza eseguirli aggiungi `-Prova` in fondo alla riga.

Durante l'installazione scorrono molte righe: non preoccuparti. Un errore si riconosce perché lo script si ferma e scrive «Errore» o «Comando fallito», con il comando che non è riuscito.

### 5. Controlla che sia andato tutto bene

Chiudi e riapri il terminale (così vede i programmi appena installati), torna nella cartella `bardloop` e lancia:

- **macOS e Linux**: `make doctor`
- **Windows**: `uv run python scripts\doctor.py`

Per ogni controllo c'è una riga:

| Esito | Significato |
|---|---|
| `ok` | c'è, e va bene |
| `MANCA` | serve per sviluppare: sotto c'è il comando che lo sistema; poi rilancia il controllo |
| `avviso` | c'è, ma qualcosa non è come atteso (per esempio un Pure Data più vecchio della 0.56): si lavora lo stesso, con cautela |
| `facoltativo` | serve solo per cose speciali, come le prove con audio vero |
| `da verificare` | non si può controllare ora (di solito manca uv o l'ambiente Python): sistema prima le righe sopra |

L'ultima riga dice se c'è tutto l'obbligatorio. Il comando esce con codice 0 solo in quel caso.

### 6. Prova che funziona

- **macOS e Linux**: `make test-rapido` lancia i test senza i file lenti. Poi `make start-senza-audio` avvia Bardloop **senza suonare**: apri http://127.0.0.1:8766 nel browser; per chiudere, Ctrl+C.
- **Windows** (non c'è `make`): `uv run pytest -m "not slow and not serie"`. Per guardare l'interfaccia: `npm run build --prefix frontend`, poi

  ```powershell
  $env:LETTORE_MOTORE_SENZA_AUDIO = "1"
  uv run lettore
  ```

  e apri http://127.0.0.1:8766 nel browser.

Nessuno di questi comandi fa uscire suoni dalle casse.

### Problemi noti

- **`sudo` non c'è o dice che non puoi usarlo** (Linux): il tuo utente non è tra gli amministratori. Chiedi a chi amministra il computer, o lancia lo script come root.
- **`uv: command not found` subito dopo l'installazione**: il terminale non vede ancora il programma nuovo. Chiudilo e riaprilo. Su Linux, se non basta: `export PATH="$HOME/.local/bin:$PATH"`.
- **«L'esecuzione di script è disabilitata» (Windows)**: usa il comando con `-ExecutionPolicy Bypass`, come nella guida. Vale solo per quel comando.
- **`winget` non trovato (Windows)**: installa «Programma di installazione app» dal Microsoft Store e rilancia lo script.
- **Pure Data troppo vecchio** (Ubuntu 24.04 ha la 0.54): il motore è provato con la 0.56. Lancia `bash scripts/installa_sviluppo.sh --compila-pd`: compila Pd 0.56-5 come fa la CI, in `~/.local/share/bardloop-dev/pd`, e scrive la riga `export PD_BIN=…` da aggiungere a `~/.bashrc`. Chiede la password una volta, per gli strumenti di compilazione.
- **Node.js troppo vecchio** (Debian 12 e Ubuntu 24.04 hanno la 18): l'interfaccia vuole la 20.19, la 22.12 o la 24 e successive. Lo script si ferma e lo dice. Installa una versione recente con [nvm](https://github.com/nvm-sh/nvm) o con [NodeSource](https://github.com/nodesource/distributions) e rilancia.
- **Chromium non parte su Arch**: Playwright non supporta Arch in modo ufficiale. Se mancano librerie, `sudo pacman -S chromium` le porta con sé.
- **Pure Data su macOS**: sta in `/Applications/Pd-0.56-5.app`, e Bardloop lo avvia da sola, senza finestra. Non serve aprirlo a mano.

### Audio: cosa è facoltativo

Per sviluppare e per i test **non serve nessuna scheda audio virtuale**: i test di Pd girano senza suonare. Servono solo per le prove con audio vero (`make prova-audio-blackhole`, vedi [pure-data.md](pure-data.md), «Underrun»), da lanciare solo dalla sessione principale e mai insieme ad altri lavori pesanti.

| Sistema | Cosa installare | Come |
|---|---|---|
| macOS | BlackHole 2ch | `brew install --cask blackhole-2ch` (chiede la password; può servire riavviare il Mac) |
| Linux | il modulo `snd-aloop`, oppure un null sink di PipeWire | `sudo modprobe snd-aloop` (dura fino al riavvio), oppure `pactl load-module module-null-sink sink_name=bardloop_prova` |
| Windows | VB-Cable | scarica l'installer da [vb-audio.com/Cable](https://vb-audio.com/Cable/), eseguilo come amministratore e riavvia Windows |

`make doctor` mostra la riga «Scheda audio virtuale» come `facoltativo` finché non l'hai installata: non è un errore.

## Comandi

Prima volta su un computer nuovo: segui [Il primo giorno su un computer nuovo](#il-primo-giorno-su-un-computer-nuovo). In breve, `make install` prepara tutto e `make doctor` dice cosa manca.

| Comando | Cosa fa |
|---|---|
| `make install` | prepara il computer: Pure Data, Node.js, uv, le dipendenze e Chromium (su Windows: `scripts\installa_sviluppo.ps1`) |
| `make doctor` | controlla cosa manca per sviluppare e dice come sistemarlo (su Windows: `uv run python scripts\doctor.py`) |
| `make start` | backend e motore su http://127.0.0.1:8766, da aprire nel browser |
| `make start-senza-audio` | come `start`, con il motore in `-noaudio`: per prove e screenshot, niente suoni |
| `make finestra` | l'app nella sua finestra, dai sorgenti |
| `make dev-api` | solo il backend, con ricarica automatica |
| `make dev-web` | il server di sviluppo dell'interfaccia |
| `make test` | `pytest` e i test dell'interfaccia (`vitest`) |
| `make lint` | `ruff format --check`, `ruff check` e il lint dell'interfaccia |
| `make format` | formatta il Python con `ruff format` |
| `make check` | `lint` e `test` |
| `make ci` | i controlli della CI (`ci.yml`): `lint`, `tsc` e i test rapidi (`test-rapido`) |
| `make cov` | i test rapidi con la coverage: `htmlcov/` e `coverage.xml` (Python, soglia `fail_under` in `pyproject.toml`), `frontend/coverage/` (vitest, soglie in `frontend/vite.config.ts`). In CI gira solo sul job Linux |
| `make app` | costruisce `dist/Bardloop.app` |
| `make installa` | chiude l'app, la ricostruisce e la sostituisce in Applicazioni |
| `make prova-app` | apre l'app installata senza audio e ne controlla le funzioni principali (screenshot in `/tmp/prova-app`) |

L'interfaccia si ricompila solo se un suo file è cambiato.

La CLI si chiama `lettore`:

| Comando | Cosa fa |
|---|---|
| `uv run lettore` | avvia il server |
| `uv run lettore app` | apre la finestra |
| `uv run lettore controlla` | verifica Pd, conversione audio, interfaccia, cartelle e porta |
| `uv run lettore analizza <file>` | bozza di scheda di un brano; `--salva` la scrive in `schede/`, `--forza` sostituisce quella esistente |
| `uv run lettore importa <cartella>` | copia i brani nella libreria; `--prova` mostra cosa farebbe |

Variabili d'ambiente utili: `LETTORE_LIBRERIA` sceglie la cartella della musica, `LETTORE_DATI` sposta schede, playlist e registro (per le prove, senza toccare i file veri), `LETTORE_MOTORE_SENZA_AUDIO=1` avvia il motore senza audio.

## Test

- **Regole e griglia**: test unitari puri del regista e delle schede.
- **Motore**: i test fanno suonare `engine/motore.pd` con Pd senza interfaccia e confrontano l'uscita con il brano campione per campione. Pd gira con `-batch` (più veloce del tempo reale) oppure in tempo reale con `-noaudio`: nessun suono esce dalle casse.
- **Interfaccia**: `vitest` per le funzioni pure (tempo, griglia, editor, scorciatoie).
- **Banchi di misura** (`scripts/banco_*.py`, `scripts/genera_libreria.py`): misure di efficienza per computer poco potenti, solo su Linux; uso nelle docstring, risultati in [efficienza.md](efficienza.md). Su Linux: `PD_BIN=/usr/bin/pd make test-rapido PROCESSI=4`, sotto `systemd-run` con una quota di CPU.
- **`test_comb_speed`** è sensibile al carico (fallisce con `-n 4` su una macchina occupata): non indebolirlo, rilancialo a macchina libera.

### Brani veri per i test

Alcuni test misurano analisi, motore e libreria su brani veri. I brani non stanno nel repository: li indica il file `tests/brani-locali.toml`, che git ignora.

1. Copia il modello:

   ```sh
   cp tests/brani-locali.esempio.toml tests/brani-locali.toml
   ```

2. Per ogni voce (`[a]`, `[b]`, …) scrivi `percorso`, `titolo` e, se serve, `artista` di un tuo file. Un percorso relativo parte da `audio/`; uno assoluto o con `~` può stare dove vuoi.

3. I commenti del modello dicono che cosa misura ogni voce (BPM, prima battuta, cambi di tempo): scegli brani con caratteristiche simili, o aspettati che quei test falliscano.

Senza il file, o senza un brano, i test che ne hanno bisogno si saltano.

## Regole

- **Pd sempre con `-nogui -noadc`**: niente interfaccia grafica e niente ingresso audio.
- **Solo `127.0.0.1`**: backend e motore ascoltano solo sul computer locale. Nessun servizio in rete, nessuna password.
- **Test senza casse**: i test di Pd usano `-noaudio` o `-batch`; per guardare l'interfaccia c'è `make start-senza-audio`. Chiudi i processi che avvii.
- **Patch scritte a mano**, piccole e commentate: niente patch generate da script.
- **Strumenti**: `uv`, `ruff` e `pytest` per il Python; `npm` e `vitest` per l'interfaccia.

## Costruire l'app

`make app` lancia PyInstaller con `packaging/lettore.spec` e produce `dist/Bardloop.app`. Dentro ci sono l'interfaccia compilata, le patch Pd e l'eseguibile di Pure Data con la sua licenza, copiati dal Pd installato in `/Applications` (serve solo a chi costruisce l'app). La versione viene solo da `pyproject.toml`.

Poi l'app viene firmata:

- con il certificato personale "Bardloop Firma", se esiste (lo crea `sh scripts/crea_certificato_firma.sh`): la firma resta uguale a ogni build e macOS ricorda i permessi;
- altrimenti con la firma ad hoc di PyInstaller, e macOS richiede i permessi dopo ogni build.

Dopo la firma, `make app` la verifica con `codesign --verify --deep --strict`: una firma incompleta farebbe dire al Mac di chi scarica che l'app è «danneggiata».

`make release` mette l'app in un'immagine disco, `dist/Bardloop-mac-arm64.dmg` su un Mac Apple Silicon e `dist/Bardloop-mac-intel.dmg` su uno Intel, con il collegamento ad Applicazioni, e ne scrive l'impronta SHA-256 (`.sha256`, formato di `sha256sum`). Il nome non contiene la versione, così il link `releases/latest/download/<nome>` porta sempre all'ultima.

### Pacchetti per tutti i sistemi (GitHub Actions)

`.github/workflows/build.yml` costruisce `Bardloop-windows-setup.exe` (Inno Setup, `packaging/bardloop.iss`) e il suo `.sha256`. I job per `Bardloop-mac-intel.dmg` e `Bardloop-linux-x86_64.AppImage` (`packaging/build_appimage.py`) sono sospesi; il dmg Apple Silicon si costruisce sul Mac con `make release`. I nomi stanno in `packaging/pacchetti.py`.

- **Parte solo a mano** (Actions > Build > Run workflow, o `gh workflow run build.yml`): costruisce, prova e carica i pacchetti come artifact. Non pubblica: niente build da push o da tag, niente release.

### Rilascio (`make rilascia`)

Una release ha `Bardloop-windows-setup.exe` (dalla CI) e `Bardloop-mac-arm64.dmg` (da questo Mac), entrambi provati, con le impronte. `scripts/rilascia.py` la prepara in due fasi; i due passi pubblici restano comandi a parte, stampati dallo script, così chiedono conferma ogni volta.

1. Aggiorna `version` in `pyproject.toml` e committa.
2. `make rilascia VERSIONE=x.y.z`: controlla versione, albero pulito, `.pubblico` su `main`, release non ancora esistente; poi `make pubblica`.
3. `git -C .pubblico push origin main`.
4. `make rilascia-pacchetti VERSIONE=x.y.z`: lancia `build.yml` sulla CI del repo pubblico e la aspetta, scarica l'exe, costruisce il dmg con `make release` e lo prova come lo apre l'utente (monta, copia, `codesign --verify`, `prova_pacchetto.py`), controlla le impronte. Tutto in `dist/rilascio-x.y.z/`. Bardloop installata dev'essere chiusa.
5. Il comando `gh release create vx.y.z … --latest` stampato alla fine.

**Prova dell'aggiornamento automatico** (Mac, dopo `make release`): `make prova-aggiornamento` copia l'app in `dist/prova-aggiornamento/`, serve in locale una release finta `v9.9.9` con il dmg, avvia l'app senza audio con `LETTORE_AGGIORNAMENTI_URL` verso quel server, chiede l'aggiornamento all'API e controlla sostituzione del bundle, firma e riapertura; poi chiude l'app riaperta. Bardloop installata dev'essere chiusa.
- **Pd** viene da `BARDLOOP_PD_DIR`, una cartella con `bin/pd` (o `bin/pd.exe`) e `LICENSE.txt`: `packaging/prepara_pd.py {windows,macos,linux} CARTELLA` la prepara (Pd 0.56-5, impronte fissate; su Linux lo compila senza JACK). In locale su Mac basta Pd in `/Applications`.
- **Prova di avvio**: `uv run python scripts/prova_pacchetto.py dist/Bardloop.app` (o l'`.exe`, o l'AppImage) avvia il pacchetto senza audio, con libreria e dati temporanei, e controlla server, motore, Pd del pacchetto, interfaccia e versione.
- **Icone**: `packaging/Bardloop.ico` e `Bardloop.png` si rigenerano con `uv run --with playwright python scripts/crea_icone_portabili.py`.

`make installa` (`scripts/installa_app.py`) chiude le copie aperte come farebbe Cmd+Q, quindi ferma anche il loro Pd, esegue `make app`, sposta nel Cestino la copia vecchia in `/Applications` e copia la nuova con `ditto`.

## Licenza

Apache-2.0: vedi [LICENSE](../LICENSE) e [NOTICE](../NOTICE).
