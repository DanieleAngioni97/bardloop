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

## Comandi

Prima volta: `make install` (Pure Data, Node.js e uv con `brew bundle`, poi le dipendenze Python e dell'interfaccia).

| Comando | Cosa fa |
|---|---|
| `make start` | backend e motore su http://127.0.0.1:8766, da aprire nel browser |
| `make start-senza-audio` | come `start`, con il motore in `-noaudio`: per prove e screenshot, niente suoni |
| `make finestra` | l'app nella sua finestra, dai sorgenti |
| `make dev-api` | solo il backend, con ricarica automatica |
| `make dev-web` | il server di sviluppo dell'interfaccia |
| `make test` | `pytest` e i test dell'interfaccia (`vitest`) |
| `make lint` | `ruff format --check`, `ruff check` e il lint dell'interfaccia |
| `make format` | formatta il Python con `ruff format` |
| `make check` | `lint` e `test` |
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
