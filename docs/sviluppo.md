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
| `packaging/` | spec di PyInstaller, punto d'ingresso dell'app, icona |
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

`make app` lancia PyInstaller con `packaging/lettore.spec` e produce `dist/Bardloop.app`. Dentro ci sono l'interfaccia compilata e le patch Pd; Pure Data invece resta installato a parte. La versione viene solo da `pyproject.toml`.

Poi l'app viene firmata:

- con il certificato personale "Bardloop Firma", se esiste (lo crea `sh scripts/crea_certificato_firma.sh`): la firma resta uguale a ogni build e macOS ricorda i permessi;
- altrimenti con la firma ad hoc di PyInstaller, e macOS richiede i permessi dopo ogni build.

`make installa` (`scripts/installa_app.py`) chiude le copie aperte come farebbe Cmd+Q, quindi ferma anche il loro Pd, esegue `make app`, sposta nel Cestino la copia vecchia in `/Applications` e copia la nuova con `ditto`.

## Licenza

Apache-2.0: vedi [LICENSE](../LICENSE) e [NOTICE](../NOTICE).
