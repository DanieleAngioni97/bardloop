# Installare Bardloop

Questa guida porta da zero all'app aperta sul Mac. Per ora Bardloop si installa dai sorgenti: scarichi il codice e il Mac costruisce l'app. Ci vogliono pochi comandi nel Terminale, spiegati uno per uno.

## Requisiti

- **macOS 13** o successivo.
- **Homebrew**, il programma che installa gli altri strumenti: si installa da [brew.sh](https://brew.sh) seguendo le istruzioni della pagina. Durante l'installazione Homebrew aggiunge anche gli Strumenti da riga di comando di Apple, che contengono `git`, il programma che scarica il codice.
- **Spazio per la musica**: i tuoi file audio. Bardloop non ne include.

Il resto lo installa `make install`:

| Strumento | A cosa serve |
|---|---|
| Pure Data (vanilla) | il motore che suona l'audio |
| Node.js | compila l'interfaccia |
| uv | installa Python e le librerie del backend |

La conversione dei file audio usa `afconvert`, già presente su macOS.

## Aprire il Terminale

Il Terminale è l'app dove si scrivono i comandi. Aprilo da Applicazioni → Utility → Terminale, oppure con Cmd+Spazio, scrivendo "Terminale" e premendo Invio.

Per eseguire un comando: copialo, incollalo nel Terminale e premi Invio. Aspetta che finisca (ricompare il cursore) prima di passare al successivo.

## Installazione dai sorgenti

1. **Scarica il codice** nella tua cartella Inizio:

   ```sh
   git clone https://github.com/DanieleAngioni97/bardloop.git
   ```

2. **Entra nella cartella** del progetto. Da qui in poi tutti i comandi partono da lì:

   ```sh
   cd bardloop
   ```

3. **Installa gli strumenti** (Pure Data, Node.js, uv e le librerie). La prima volta richiede qualche minuto:

   ```sh
   make install
   ```

4. **Costruisci l'app e mettila in Applicazioni**:

   ```sh
   make installa
   ```

   Il comando chiude Bardloop se è aperta, la ricostruisce (circa un minuto) e la copia in `/Applications`. Se c'era già una copia, quella vecchia finisce nel Cestino, non viene cancellata.

Se preferisci solo costruire l'app senza installarla, `make app` la crea in `dist/Bardloop.app`; poi la trascini tu in Applicazioni.

## Primo avvio

Apri Bardloop da Applicazioni o dal Launchpad, con un doppio clic.

- **"Impossibile verificare lo sviluppatore"**: macOS blocca le app che non vengono da uno sviluppatore registrato presso Apple (è il controllo chiamato Gatekeeper). Vai in Impostazioni di Sistema → Privacy e sicurezza e premi **Apri comunque**. Serve una volta sola.
- **Accesso alla cartella Musica**: macOS chiede se Bardloop può leggere la musica. Premi **Consenti**, altrimenti la libreria resta vuota. Se hai chiuso la finestra senza rispondere: Impostazioni di Sistema → Privacy e sicurezza → File e cartelle (oppure "Contenuti multimediali e Apple Music") e accendi Bardloop.
- **Tenerla nel Dock**: con l'app aperta, clic destro sull'icona nel Dock → Opzioni → Mantieni nel Dock.

Chiudendo l'app con Cmd+Q si ferma anche il motore audio.

## Certificato personale (facoltativo)

Ogni volta che ricostruisci l'app, macOS la vede come un'app nuova e ti richiede i permessi, per esempio l'accesso alla cartella Musica. Un certificato personale evita il problema: tutte le build hanno la stessa firma, e macOS ricorda i permessi.

1. Crea il certificato, una volta per Mac:

   ```sh
   sh scripts/crea_certificato_firma.sh
   ```

   Lo script crea il certificato "Bardloop Firma" nel portachiavi login. Se esiste già, non fa niente.

2. Al primo `make app` (o `make installa`) dopo il certificato, macOS chiede che `codesign` possa usare la chiave: scrivi la password del Mac e premi **Sempre**.

3. Apri Bardloop e premi **Consenti** sull'accesso alla cartella Musica. Le build successive non lo chiederanno più.

Senza certificato l'app funziona lo stesso, con una firma provvisoria: cambia solo che i permessi tornano a ogni ricostruzione.

## Dove mettere la musica

| Come usi Bardloop | Dove legge la musica |
|---|---|
| App installata | la cartella Musica del Mac, quindi anche i brani dell'app Musica; oppure la cartella scelta in Impostazioni → Libreria → Musica |
| Dai sorgenti (`make finestra` o `make start`) | la cartella `audio/` dentro il progetto |

Una cartella nuova scelta nelle Impostazioni vale dalla prossima apertura dell'app.

Per copiare nella libreria i brani di un'altra cartella:

```sh
uv run lettore importa <cartella>
```

Il comando copia i file come `Artista dell'album/Album/1-04 Titolo.mp3`, senza sovrascrivere né spostare gli originali. Con `--prova` mostra cosa copierebbe, senza copiare.

## Usare Bardloop senza costruire l'app

Dalla cartella del progetto:

- `make finestra` apre Bardloop nella sua finestra.
- `make start` avvia il server; poi apri http://127.0.0.1:8766 nel browser. Per chiudere: Ctrl+C nel Terminale.

## Se qualcosa non parte

Dalla cartella del progetto:

```sh
uv run lettore controlla
```

Il comando verifica Pure Data, la conversione audio, l'interfaccia, le cartelle della libreria e dei dati e la porta, e per ogni problema dice come rimediare.

Il registro dell'app installata è in `~/Library/Logs/Lettore Adattivo/lettore.log`; si apre anche con l'app Console.

Altre guide: [aggiornare](aggiornare.md), [uso](uso.md), [schede](schede.md).
