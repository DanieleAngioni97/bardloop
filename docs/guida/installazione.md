# Installare Bardloop

Questa guida porta da zero all'app aperta, su Mac, Windows o Linux. Scarichi un file, installi l'app e la apri: non servono altri programmi. Pure Data, il motore che suona l'audio, è già dentro l'app.

Serve una cosa sola su ogni sistema: **i tuoi file audio**. Bardloop non include musica.

| Sistema | File da scaricare |
|---|---|
| Mac con Apple Silicon (M1, M2, M3, M4…) | [Bardloop-mac-arm64.dmg](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-mac-arm64.dmg) |
| Mac con processore Intel | [Bardloop-mac-intel.dmg](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-mac-intel.dmg) |
| Windows 10 e 11, 64 bit | [Bardloop-windows-setup.exe](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-windows-setup.exe) |
| Linux 64 bit | [Bardloop-linux-x86_64.AppImage](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-linux-x86_64.AppImage) |

I link portano sempre all'ultima versione. Vai alla sezione del tuo sistema: [Mac](#mac), [Windows](#windows), [Linux](#linux). Chi vuole costruire l'app dal codice trova i passi in fondo, in [Dai sorgenti (per chi sviluppa)](#dai-sorgenti-per-chi-sviluppa).

Bardloop è gratuita e non ha un certificato a pagamento. Per questo Mac e Windows, la prima volta, la bloccano e chiedono a te di confermare che vuoi aprirla. Il codice dell'app è pubblico, su GitHub. La conferma serve una volta sola.

## Mac

### Requisiti

- **macOS 13** o successivo.
- **Il file giusto per il tuo Mac**. Apri il menu Apple (in alto a sinistra) > **Informazioni su questo Mac**:
  - se c'è la riga **«Chip»** (Apple M1, M2, M3, M4…), scarica `Bardloop-mac-arm64.dmg`;
  - se c'è la riga **«Processore»** (Intel), scarica `Bardloop-mac-intel.dmg`.

### Passi

1. **Scarica** il file del tuo Mac dalla tabella in cima.

2. **Apri il file** scaricato con un doppio clic: lo trovi nella cartella Download. Si apre una finestra con Bardloop e la cartella Applicazioni.

3. **Trascina Bardloop sulla cartella Applicazioni**, nella stessa finestra.

   ![Finestra del file .dmg di Bardloop: a sinistra l'icona di Bardloop, a destra la cartella Applicazioni su cui trascinarla](immagini/mac-1-dmg.png)

4. **Chiudi la finestra**. Puoi espellere il disco «Bardloop» dalla barra laterale del Finder e cancellare il file scaricato: l'app ora sta in Applicazioni.

### Primo avvio su Mac

La prima volta macOS blocca Bardloop, perché non ha il certificato Apple a pagamento. Confermi tu, una volta sola.

1. **Apri Bardloop** da Applicazioni o dal Launchpad, con un doppio clic.

2. Compare un avviso con due pulsanti, «Fine» e «Sposta nel Cestino». **Premi «Fine»**, non il Cestino.

   ![Avviso di macOS alla prima apertura di Bardloop, con i pulsanti «Fine» e «Sposta nel Cestino»](immagini/mac-2-avviso.png)

3. **Apri Impostazioni di Sistema** (dal menu Apple in alto a sinistra) e scegli **Privacy e sicurezza** nella barra laterale.

4. **Scorri fino alla sezione «Sicurezza»**. Accanto al messaggio su Bardloop premi **Apri comunque**.

   ![Impostazioni di Sistema, Privacy e sicurezza: nella sezione Sicurezza il messaggio su Bardloop con il pulsante «Apri comunque»](immagini/mac-3-privacy.png)

5. **Conferma** con la password del Mac o con Touch ID, poi premi **Apri**.

   ![Finestra di conferma di macOS con il pulsante «Apri» per avviare Bardloop](immagini/mac-4-conferma.png)

Il pulsante «Apri comunque» resta in Privacy e sicurezza per circa un'ora dopo il tentativo di apertura. Se non lo vedi più, riapri Bardloop da Applicazioni e ripeti dal passo 2.

Dalla volta successiva Bardloop si apre normalmente, con un doppio clic.

### Dopo la conferma su Mac

- **Accesso alla cartella Musica**: macOS chiede se Bardloop può leggere la musica. Premi **Consenti**, altrimenti la libreria resta vuota. Se hai chiuso la finestra senza rispondere: Impostazioni di Sistema > Privacy e sicurezza > File e cartelle (oppure «Contenuti multimediali e Apple Music») e accendi Bardloop.
- **Tenerla nel Dock**: con l'app aperta, clic destro sull'icona nel Dock > Opzioni > Mantieni nel Dock.

Chiudendo l'app con Cmd+Q si ferma anche il motore audio.

### Se qualcosa non parte su Mac

- **Manca «Apri comunque»** in Privacy e sicurezza: il pulsante compare solo dopo un tentativo di apertura e resta circa un'ora. Riapri Bardloop da Applicazioni, premi «Fine» e torna in Privacy e sicurezza.
- **L'app non si apre affatto**: controlla di aver scaricato il file giusto per il tuo Mac, come spiegato nei [Requisiti](#requisiti).
- **La libreria è vuota**: controlla il permesso per la cartella Musica, descritto in [Dopo la conferma su Mac](#dopo-la-conferma-su-mac).
- **Il registro dell'app** è in `~/Library/Logs/Lettore Adattivo/lettore.log`; si apre anche con l'app Console. Allegalo se segnali un problema.

## Windows

### Requisiti

- **Windows 10 o 11**, a 64 bit.
- **Nessuna password di amministratore**: l'installer mette l'app nella tua cartella utente.

### Scaricare il file

1. **Scarica** [Bardloop-windows-setup.exe](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-windows-setup.exe).

2. Il browser può avvisare che il file **non viene scaricato comunemente**. Tieni il file:
   - **Edge**: apri il menu «…» accanto al file e scegli **Mantieni**;
   - **Chrome**: premi **Mantieni comunque**.

   ![Avviso del browser sul file scaricato, con il comando «Mantieni»](immagini/win-1-mantieni.png)

### Installare

1. **Apri il file** scaricato con un doppio clic: lo trovi nella cartella Download.

2. Compare una finestra blu, **«Windows ha protetto il PC»**. Premi **Ulteriori informazioni**.

   ![Finestra blu «Windows ha protetto il PC», con il collegamento «Ulteriori informazioni»](immagini/win-2-smartscreen.png)

3. Sotto il nome dell'app compare il pulsante **Esegui comunque**: premilo.

   ![La stessa finestra con il pulsante «Esegui comunque»](immagini/win-3-esegui.png)

4. **Segui l'installer** fino alla fine. Se sul PC manca WebView2, il componente di Microsoft che disegna la finestra dell'app, l'installer lo scarica da solo. Succede di rado, su alcuni Windows 10.

5. **Apri Bardloop** dal menu Start. Dalla volta successiva si apre senza avvisi.

Chiudendo la finestra dell'app si ferma anche il motore audio.

Per **disinstallare**: Impostazioni > App, cerca Bardloop e scegli Disinstalla. Musica, schede, playlist e impostazioni restano sul PC.

### Smart App Control

Smart App Control è una protezione di Windows 11, attiva soprattutto sui PC nuovi. Se è accesa, blocca Bardloop **senza un pulsante per proseguire**: la finestra blu non offre «Esegui comunque».

Il motivo è lo stesso dell'avviso: Bardloop è gratuita e non ha un certificato a pagamento. Smart App Control blocca ogni app senza certificato.

Per usare Bardloop devi spegnerlo:

1. Apri **Sicurezza di Windows** dal menu Start.
2. Scegli **Controllo app e browser**.
3. Apri **Impostazioni di Smart App Control** e scegli **Disattivato**.

Spegnerlo riduce una protezione di Windows, per tutte le app e non solo per Bardloop. La scelta è tua. Se non vuoi spegnerlo, Bardloop su quel PC non si può usare.

### Se l'antivirus la segnala

Un antivirus può segnalare Bardloop per errore. È un **falso positivo**, comune con le app scritte in Python come questa: l'antivirus riconosce lo schema con cui l'app è impacchettata, non un virus.

Il codice di Bardloop è pubblico, su GitHub: chiunque può leggerlo. Se ti fidi, nell'antivirus scegli di ripristinare il file o di consentire l'app, poi ripeti l'installazione. Se non ti fidi, non installarla.

### Se qualcosa non parte su Windows

- **Non vedi «Esegui comunque»**: è probabile che Smart App Control sia acceso, vedi [Smart App Control](#smart-app-control).
- **Il registro dell'app** è in `C:\Users\<nome>\AppData\Local\Lettore Adattivo\Logs\lettore.log`, dove `<nome>` è il tuo utente di Windows. Allegalo se segnali un problema.

## Linux

Su Linux l'interfaccia di Bardloop si apre nel **browser predefinito**, in una scheda, non in una finestra sua. Ci sono due modi di installarla: un comando da Terminale, che vale per ogni distribuzione e crea la voce nel menu, oppure il file AppImage da aprire con un doppio clic.

### Requisiti

- **Linux a 64 bit** (x86_64).
- **Un browser**, per esempio Firefox o Chrome.

### Con un comando da Terminale

1. Apri il **Terminale** e incolla questo comando, poi premi Invio:

   ```sh
   curl -fsSL https://github.com/DanieleAngioni97/bardloop/releases/latest/download/install-linux.sh | sh
   ```

   Il comando scarica l'app, verifica la sua impronta (cioè che il file sia arrivato intero e sia quello pubblicato), la mette nella tua cartella utente (`~/.local/bin`) e crea la voce nel menu delle applicazioni.

2. **Apri Bardloop** dal menu delle applicazioni.

Per **togliere tutto**:

```sh
curl -fsSL https://github.com/DanieleAngioni97/bardloop/releases/latest/download/install-linux.sh | sh -s -- --disinstalla
```

### Con il file AppImage

1. **Scarica** [Bardloop-linux-x86_64.AppImage](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-linux-x86_64.AppImage).

2. **Rendilo eseguibile**: clic destro sul file > **Proprietà** > **Permessi**, e spunta **«Consenti l'esecuzione come programma»**. In alternativa, dal Terminale nella cartella del file:

   ```sh
   chmod +x Bardloop-linux-x86_64.AppImage
   ```

3. **Apri il file** con un doppio clic.

### Chiudere Bardloop su Linux

Per chiudere l'app premi **Esci**, in fondo alla barra a sinistra dell'app. Chiudere solo la scheda del browser lascia l'app accesa: si spegne da sola dopo circa un minuto, ma non finché sta suonando qualcosa: il minuto riparte quando la musica si ferma.

### Se qualcosa non parte su Linux

- **L'AppImage non parte con un errore su FUSE**: dal Terminale, nella cartella del file, avviala così:

  ```sh
  ./Bardloop-linux-x86_64.AppImage --appimage-extract-and-run
  ```

- **L'audio**: Bardloop suona attraverso ALSA e funziona con PipeWire e PulseAudio, che le distribuzioni recenti usano già. Non devi installare altro.
- **Il registro dell'app** è in `~/.local/state/Lettore Adattivo/log/lettore.log`. Allegalo se segnali un problema.
- **Il browser non si apre** (o non vuoi che si apra, per esempio in uno script di prova su un computer senza schermo): avvia l'app con `BARDLOOP_NO_BROWSER=1`. L'app parte lo stesso e scrive l'indirizzo da aprire nel registro, in una riga `l'indirizzo è http://127.0.0.1:…/?t=…`.
- **Aprire Bardloop due volte** non avvia una seconda copia: riapre la scheda dell'app già accesa.

## Dove mettere la musica

Bardloop legge la cartella Musica del tuo utente: su Mac anche i brani dell'app Musica, su Windows e Linux la cartella «Musica» (o «Music») della tua cartella utente. Puoi scegliere un'altra cartella in Impostazioni > Libreria > Musica: la scelta vale dalla prossima apertura dell'app.

## Dai sorgenti (per chi sviluppa)

Questa strada serve a chi vuole modificare Bardloop o provare le novità prima della release. Scarichi il codice e il Mac costruisce l'app, con pochi comandi nel Terminale.

### Requisiti

- **macOS 13** o successivo.
- **Homebrew**, il programma che installa gli altri strumenti: si installa da [brew.sh](https://brew.sh) seguendo le istruzioni della pagina. Durante l'installazione Homebrew aggiunge anche gli Strumenti da riga di comando di Apple, che contengono `git`, il programma che scarica il codice.

Il resto lo installa `make install`:

| Strumento | A cosa serve |
|---|---|
| Pure Data (vanilla) | il motore che suona l'audio, durante lo sviluppo |
| Node.js | compila l'interfaccia |
| uv | installa Python e le librerie del backend |

La conversione dei file audio usa `afconvert`, già presente su macOS.

### Aprire il Terminale

Il Terminale è l'app dove si scrivono i comandi. Aprilo da Applicazioni > Utility > Terminale, oppure con Cmd+Spazio, scrivendo «Terminale» e premendo Invio.

Per eseguire un comando: copialo, incollalo nel Terminale e premi Invio. Aspetta che finisca (ricompare il cursore) prima di passare al successivo.

### Installazione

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

Se preferisci solo costruire l'app senza installarla, `make app` la crea in `dist/Bardloop.app`; poi la trascini tu in Applicazioni. Se al primo avvio macOS la blocca, segui il [Primo avvio su Mac](#primo-avvio-su-mac).

### Certificato personale (facoltativo)

Ogni volta che ricostruisci l'app, macOS la vede come un'app nuova e ti richiede i permessi, per esempio l'accesso alla cartella Musica. Un certificato personale evita il problema: tutte le build hanno la stessa firma, e macOS ricorda i permessi.

1. Crea il certificato, una volta per Mac:

   ```sh
   sh scripts/crea_certificato_firma.sh
   ```

   Lo script crea il certificato "Bardloop Firma" nel portachiavi login. Se esiste già, non fa niente.

2. Al primo `make app` (o `make installa`) dopo il certificato, macOS chiede che `codesign` possa usare la chiave: scrivi la password del Mac e premi **Sempre**.

3. Apri Bardloop e premi **Consenti** sull'accesso alla cartella Musica. Le build successive non lo chiederanno più.

Senza certificato l'app funziona lo stesso, con una firma provvisoria: cambia solo che i permessi tornano a ogni ricostruzione.

### La musica dai sorgenti

Con `make finestra` o `make start` Bardloop legge la cartella `audio/` dentro il progetto, non la cartella Musica del Mac.

Per copiare nella libreria i brani di un'altra cartella:

```sh
uv run lettore importa <cartella>
```

Il comando copia i file come `Artista dell'album/Album/1-04 Titolo.mp3`, senza sovrascrivere né spostare gli originali. Con `--prova` mostra cosa copierebbe, senza copiare.

### Usare Bardloop senza costruire l'app

Dalla cartella del progetto:

- `make finestra` apre Bardloop nella sua finestra.
- `make start` avvia il server; poi apri http://127.0.0.1:8766 nel browser. Per chiudere: Ctrl+C nel Terminale.

### Controllare l'installazione

Dalla cartella del progetto:

```sh
uv run lettore controlla
```

Il comando verifica Pure Data, la conversione audio, l'interfaccia, le cartelle della libreria e dei dati e la porta, e per ogni problema dice come rimediare.

Struttura del codice, comandi e test sono in [sviluppo](../sviluppo.md).

Altre guide: [aggiornare](aggiornare.md), [uso](uso.md), [schede](schede.md).
