# Installare Bardloop

Questa guida ti porta dal download a Bardloop aperta che suona il tuo primo brano. Ci vogliono pochi minuti e non servono altri programmi: il motore che suona l'audio è già dentro l'app.

## Vai al tuo sistema

| Sistema | Stato | Dove andare |
|---|---|---|
| 🍎 **Mac** Apple Silicon (M1, M2, M3, M4…) | ✅ disponibile | [Installa su Mac](#installa-su-mac) |
| 🪟 **Windows** 10 e 11, 64 bit | 🧪 beta, in lavorazione | [Installa su Windows](#installa-su-windows) |
| 🍎 **Mac** Intel | ⏳ pacchetto in arrivo | [dai sorgenti](#installa-dai-sorgenti-per-chi-sviluppa) |
| 🐧 **Linux** 64 bit | ⏳ pacchetto in arrivo | [Installa su Linux](#installa-su-linux) |

Tutte le versioni pubblicate sono nella [pagina delle release](https://github.com/DanieleAngioni97/bardloop/releases).

## Prima di cominciare

- **Ti serve la tua musica.** Bardloop non include brani: suona i file audio che hai sul computer.
- **La prima volta il sistema ti chiede una conferma.** Bardloop è gratuita e non ha un certificato a pagamento, quindi Windows e macOS la trattano con prudenza. Il codice è pubblico, su GitHub. Confermi una volta sola.

---

## Installa su Windows

> [!WARNING]
> **La versione per Windows è una beta.** Ci sto ancora lavorando: l'audio e altre parti potrebbero non funzionare. Per ora Bardloop è pensata per il Mac. Se la provi e qualcosa non va, apri una segnalazione nella pagina [Issues](https://github.com/DanieleAngioni97/bardloop/issues).

Ti serve **Windows 10 o 11 a 64 bit**. Non serve la password di amministratore: l'app si installa nella tua cartella utente.

### 1. Scarica il file

1. Clicca qui: [**Bardloop-windows-setup.exe**](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-windows-setup.exe).
2. Il browser può avvisare che il file **non viene scaricato comunemente**. Tieni il file:
   - in **Edge** apri il menu **«…»** accanto al file e scegli **Mantieni**;
   - in **Chrome** premi **Mantieni comunque**.

> [!NOTE]
> L'avviso compare perché pochi hanno già scaricato questo file, non perché il browser ha trovato un problema.

### 2. Supera l'avviso di Windows

1. Apri la cartella **Download** e fai doppio clic su `Bardloop-windows-setup.exe`.
2. Compare una finestra blu: **«Windows ha protetto il PC»**. Premi la scritta **Ulteriori informazioni**.
3. Sotto il nome dell'app compare il pulsante **Esegui comunque**. Premilo.

> [!WARNING]
> Se nella finestra blu non c'è **Esegui comunque**, sul tuo PC è acceso Smart App Control. Vai a [Non vedi «Esegui comunque»](#non-vedi-esegui-comunque).

### 3. Segui la procedura guidata

1. Si apre la procedura di installazione, in italiano o in inglese.
2. Premi **Avanti** (e **Installa**, quando compare) fino all'ultima pagina.
3. Lascia spuntata la casella **Avvia Bardloop** e premi **Fine**.

Bardloop si apre da sola.

> [!NOTE]
> Su alcuni Windows 10 manca **WebView2**, il componente di Microsoft che disegna la finestra dell'app. La procedura lo installa da sola: vedi per un momento la scritta «Installo il componente WebView2 di Microsoft…».

### 4. Ritrova Bardloop le volte successive

Apri il **menu Start** e cerca **Bardloop**. Sul desktop non c'è un'icona.

Dalla seconda volta Bardloop si apre senza avvisi. Quando chiudi la finestra si ferma anche il motore audio.

Ora [fai suonare il primo brano](#fai-suonare-il-primo-brano).

### Disinstallare

Apri **Impostazioni** di Windows > **App**, cerca Bardloop e scegli **Disinstalla**. Musica, schede, playlist e impostazioni restano sul PC.

---

## Fai suonare il primo brano

### Dove Bardloop cerca la musica

All'apertura Bardloop legge la cartella **Musica** del tuo utente:

| Sistema | Cartella letta |
|---|---|
| Windows | la cartella **Musica** (o «Music») della tua cartella utente |
| Mac | la cartella **Musica**, compresi i brani dell'app Musica |
| Linux | la cartella **Musica** (o «Music») della tua cartella utente |

### Scegli un'altra cartella

Se la tua musica sta altrove, per esempio su un disco esterno:

1. Apri **Impostazioni**, in fondo alla barra a sinistra.
2. Nella sezione **Libreria**, alla riga **Musica**, premi **Scegli…** e indica la cartella.
3. **Chiudi e riapri Bardloop**: la cartella nuova vale dalla prossima apertura.

Se la pagina **Album** resta vuota, premi **Aggiorna libreria**, in alto nella pagina.

> [!NOTE]
> Il pulsante **Scegli…** c'è solo quando Bardloop ha una finestra sua, come su Windows e Mac. Su Linux, dove l'app si apre nel browser, non compare.

### Suona

1. Apri **Brani** nella barra a sinistra.
2. Fai **doppio clic** su un brano.

La musica parte. Per rendere un brano adattivo, con le sezioni da scegliere al volo, prosegui con la guida [Preparare un brano adattivo](schede.md). Per tutto il resto c'è [Usare Bardloop](uso.md).

---

## Se qualcosa non va su Windows

### Non vedi «Esegui comunque»

È acceso **Smart App Control**, una protezione di Windows 11 presente soprattutto sui PC nuovi. Blocca ogni app senza certificato a pagamento, Bardloop compresa, e non offre un pulsante per proseguire.

Per usare Bardloop devi spegnerlo:

1. Apri **Sicurezza di Windows** dal menu Start.
2. Scegli **Controllo app e browser**.
3. Apri **Impostazioni di Smart App Control** e scegli **Disattivato**.
4. Ripeti l'installazione dal [passo 2](#2-supera-lavviso-di-windows).

> [!WARNING]
> Spegnere Smart App Control riduce una protezione di Windows per tutte le app, non solo per Bardloop. La scelta è tua: se preferisci tenerlo acceso, Bardloop su quel PC non si può usare.

### L'antivirus blocca Bardloop

Un antivirus può segnalare Bardloop per errore. È un **falso positivo**, frequente con le app scritte in Python come questa: l'antivirus riconosce il modo in cui l'app è impacchettata, non un virus.

Il codice di Bardloop è pubblico, su GitHub: chiunque può leggerlo. Se ti fidi, nell'antivirus scegli di ripristinare il file o di consentire l'app, poi ripeti l'installazione. Se non ti fidi, non installarla.

### Non si sente niente, o si sente male

Prima controlla Windows: molti problemi audio si risolvono lì.

1. Clicca l'**icona dell'altoparlante** nella barra delle applicazioni: controlla che l'uscita scelta sia quella giusta (casse o cuffie) e che il volume non sia a zero.
2. Apri **Impostazioni** di Windows > **Sistema** > **Audio**, scegli la tua uscita e in **Formato** scegli **48000 Hz**.

Poi, in Bardloop, apri **Impostazioni** > **Avanzate** > **Audio di Pd** e cerca il tuo caso:

| Cosa succede | Cosa fare |
|---|---|
| **Crepitii, ronzio o piccoli buchi** | In **Buffer** scegli **Lo scelgo io** e scrivi **120** ms. Se non basta, prova **200** ms. Con un buffer più alto i tasti rispondono un po' più in ritardo. |
| **Non si sente niente** | In **API audio** scegli **PortAudio (WASAPI, ASIO)**. Se non cambia nulla, torna a **Predefinita (MMIO)**. |
| **Hai cambiato uscita con Bardloop aperta** (per esempio dalle casse alle cuffie) e ora tace | Premi **Riavvia motore**, sempre in **Avanzate**. |
| **Hai provato troppe cose** e vuoi ricominciare | Premi **Rimetti i predefiniti nei campi**. |

Dopo ogni cambio premi **Applica e riavvia il motore**. L'audio si ferma un attimo e il brano riprende dallo stesso punto.

> [!TIP]
> Lascia la **Frequenza** a **48000 Hz**, la stessa che hai scelto in Windows: frequenze diverse possono dare disturbi.

Se il problema resta, prepara cosa mandare:

1. In **Impostazioni** > **Diagnostica del motore** premi **Aggiorna**, poi **Copia**: incolla il testo nella tua segnalazione.
2. Allega anche il file di registro, come spiegato qui sotto.

### Manda il file di registro

Il **file di registro** è un diario dove Bardloop scrive cosa succede. Se l'app non parte o si comporta in modo strano, allegalo alla tua segnalazione.

1. Premi **Windows + R**, scrivi `%LOCALAPPDATA%\Lettore Adattivo\Logs` e premi **Invio**.
2. Nella cartella che si apre trovi `lettore.log`. Se il problema riguarda un aggiornamento, allega anche `aggiornamento.log`.

Il percorso completo è `C:\Users\<nome>\AppData\Local\Lettore Adattivo\Logs\lettore.log`, dove `<nome>` è il tuo utente di Windows. Apri una segnalazione nella pagina [Issues](https://github.com/DanieleAngioni97/bardloop/issues) e allega il file.

---

## Installa su Mac

### Quale file ti serve

Ti serve **macOS 13** o successivo. Il file dipende dal tuo Mac. Apri il menu Apple (in alto a sinistra) > **Informazioni su questo Mac**:

| Se vedi la riga… | Hai un Mac… | File |
|---|---|---|
| **«Chip»** (Apple M1, M2, M3, M4…) | Apple Silicon | [**Bardloop-mac-arm64.dmg**](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-mac-arm64.dmg) |
| **«Processore»** (Intel) | Intel | ⏳ in arrivo; intanto [installala dai sorgenti](#installa-dai-sorgenti-per-chi-sviluppa) |

Clicca il file del tuo Mac per scaricarlo.

### Copia l'app in Applicazioni

1. **Apri il file** scaricato con un doppio clic: lo trovi nella cartella Download. Si apre una finestra con Bardloop e la cartella Applicazioni.
2. **Trascina Bardloop sulla cartella Applicazioni**, nella stessa finestra.
3. **Chiudi la finestra.** Puoi espellere il disco «Bardloop» dalla barra laterale del Finder e cancellare il file scaricato: l'app ora sta in Applicazioni.

### Apri Bardloop la prima volta

La prima volta macOS blocca Bardloop, perché non ha il certificato Apple a pagamento. Confermi tu, una volta sola.

1. **Apri Bardloop** da Applicazioni o dal Launchpad, con un doppio clic.
2. Compare l'avviso «Bardloop non è stata aperta». Premi **Fine**. Su alcune versioni di macOS c'è anche **Sposta nel Cestino**: quello non premerlo.

   ![L'avviso di macOS «Bardloop non è stata aperta», con il solo pulsante Fine](immagini/mac-2-avviso.png)
3. Apri **Impostazioni di Sistema** dal menu Apple e scegli **Privacy e sicurezza** nella barra laterale.
4. Scorri fino alla sezione **Sicurezza**. Accanto al messaggio su Bardloop premi **Apri comunque**.
5. Conferma con la password del Mac o con Touch ID, poi premi **Apri**.

> [!TIP]
> Il pulsante **Apri comunque** resta in Privacy e sicurezza per circa un'ora dopo il tentativo di apertura. Se non lo vedi più, riapri Bardloop da Applicazioni e ripeti dal passo 2.

Dalla volta successiva Bardloop si apre normalmente, con un doppio clic.

### Dopo la prima apertura

- **Accesso alla cartella Musica**: macOS chiede se Bardloop può leggere la musica. Premi **Consenti**, altrimenti la libreria resta vuota. Se hai chiuso l'avviso senza rispondere: Impostazioni di Sistema > Privacy e sicurezza > File e cartelle (oppure «Contenuti multimediali e Apple Music») e accendi Bardloop.
- **Tenerla nel Dock**: con l'app aperta, clic destro sull'icona nel Dock > Opzioni > Mantieni nel Dock.
- **Chiuderla**: con Cmd+Q si ferma anche il motore audio.

Ora [fai suonare il primo brano](#fai-suonare-il-primo-brano).

### Se qualcosa non va su Mac

- **Manca «Apri comunque»** in Privacy e sicurezza: il pulsante compare solo dopo un tentativo di apertura e resta circa un'ora. Riapri Bardloop da Applicazioni, premi **Fine** e torna in Privacy e sicurezza.
- **L'app non si apre affatto**: controlla di aver scaricato [il file giusto per il tuo Mac](#quale-file-ti-serve).
- **La libreria è vuota**: controlla l'accesso alla cartella Musica, in [Dopo la prima apertura](#dopo-la-prima-apertura).
- **Il file di registro** è in `~/Library/Logs/Lettore Adattivo/lettore.log`; si apre anche con l'app Console. Allegalo se segnali un problema.

---

## Installa su Linux

> [!IMPORTANT]
> **Il pacchetto per Linux arriva presto.** Per ora non è ancora pubblicato, quindi il comando e il file qui sotto non funzionano ancora. Quando saranno pronti li trovi nella [pagina delle release](https://github.com/DanieleAngioni97/bardloop/releases).

Su Linux Bardloop si apre nel **browser predefinito**, in una scheda, non in una finestra sua. Ti servono **Linux a 64 bit** (x86_64) e un browser, per esempio Firefox o Chrome.

Ci sono due modi di installarla:

| Modo | Adatto a |
|---|---|
| [Con un comando da Terminale](#con-un-comando-da-terminale) | ogni distribuzione; crea la voce nel menu delle applicazioni |
| [Con il file AppImage](#con-il-file-appimage) | chi preferisce un file da aprire con un doppio clic |

### Con un comando da Terminale

1. Apri il **Terminale**, incolla questo comando e premi Invio:

   ```sh
   curl -fsSL https://github.com/DanieleAngioni97/bardloop/releases/latest/download/install-linux.sh | sh
   ```

   Il comando scarica l'app e controlla la sua impronta, cioè che il file sia arrivato intero e sia quello pubblicato. Poi la mette nella tua cartella utente (`~/.local/bin`) e crea la voce nel menu delle applicazioni.

2. **Apri Bardloop** dal menu delle applicazioni.

Per **togliere tutto**:

```sh
curl -fsSL https://github.com/DanieleAngioni97/bardloop/releases/latest/download/install-linux.sh | sh -s -- --disinstalla
```

### Con il file AppImage

1. **Scarica** il file `Bardloop-linux-x86_64.AppImage` dalla pagina delle release.
2. **Rendilo eseguibile**: clic destro sul file > **Proprietà** > **Permessi**, e spunta **«Consenti l'esecuzione come programma»**. In alternativa, dal Terminale nella cartella del file:

   ```sh
   chmod +x Bardloop-linux-x86_64.AppImage
   ```

3. **Apri il file** con un doppio clic.

### Chiudere Bardloop su Linux

Premi **Esci**, in fondo alla barra a sinistra dell'app.

Chiudere solo la scheda del browser lascia l'app accesa. Si spegne da sola dopo circa un minuto, ma non finché sta suonando qualcosa: il minuto riparte quando la musica si ferma.

Aprire Bardloop una seconda volta non avvia un'altra copia: riapre la scheda dell'app già accesa.

### Se qualcosa non va su Linux

- **L'AppImage non parte, con un errore su FUSE**: dal Terminale, nella cartella del file, avviala così:

  ```sh
  ./Bardloop-linux-x86_64.AppImage --appimage-extract-and-run
  ```

- **L'audio**: Bardloop suona attraverso ALSA e funziona con PipeWire e PulseAudio, che le distribuzioni recenti usano già. Non devi installare altro.
- **Il file di registro** è in `~/.local/state/Lettore Adattivo/log/lettore.log`. Allegalo se segnali un problema.
- **Il browser non si apre** (o non vuoi che si apra, per esempio in una prova su un computer senza schermo): avvia l'app con `BARDLOOP_NO_BROWSER=1`. L'app parte lo stesso e scrive l'indirizzo da aprire nel registro, in una riga `l'indirizzo è http://127.0.0.1:…/?t=…`.

---

## Installa dai sorgenti (per chi sviluppa)

Questa strada serve a chi vuole modificare Bardloop o provare le novità prima della release, e oggi anche a chi vuole Bardloop sul Mac. Scarichi il codice e il Mac costruisce l'app, con pochi comandi nel Terminale.

### Cosa ti serve

- **macOS 13** o successivo.
- **Homebrew**, il programma che installa gli altri strumenti. Si installa da [brew.sh](https://brew.sh) seguendo le istruzioni della pagina. Durante l'installazione Homebrew aggiunge anche gli Strumenti da riga di comando di Apple, che contengono `git`, il programma che scarica il codice.

Il resto lo installa `make install`:

| Strumento | A cosa serve |
|---|---|
| Pure Data (vanilla) | il motore che suona l'audio, durante lo sviluppo |
| Node.js | compila l'interfaccia |
| uv | installa Python e le librerie del backend |

La conversione dei file audio usa `afconvert`, già presente su macOS.

### Apri il Terminale

Il Terminale è l'app dove si scrivono i comandi. Aprilo da Applicazioni > Utility > Terminale, oppure con Cmd+Spazio: scrivi «Terminale» e premi Invio.

Per eseguire un comando: copialo, incollalo nel Terminale e premi Invio. Aspetta che finisca (ricompare il cursore) prima di passare al successivo.

### Costruisci e installa l'app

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

Se preferisci solo costruire l'app senza installarla, `make app` la crea in `dist/Bardloop.app`; poi la trascini tu in Applicazioni. Se al primo avvio macOS la blocca, segui [Apri Bardloop la prima volta](#apri-bardloop-la-prima-volta).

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

### Usa Bardloop senza costruire l'app

Dalla cartella del progetto:

- `make finestra` apre Bardloop nella sua finestra.
- `make start` avvia il server; poi apri http://127.0.0.1:8766 nel browser. Per chiudere: Ctrl+C nel Terminale.

### Controlla l'installazione

Dalla cartella del progetto:

```sh
uv run lettore controlla
```

Il comando verifica Pure Data, la conversione audio, l'interfaccia, le cartelle della libreria e dei dati e la porta, e per ogni problema dice come rimediare.

Struttura del codice, comandi e test sono in [sviluppo](../sviluppo.md).

---

Altre guide: [Usare Bardloop](uso.md) · [Preparare un brano adattivo](schede.md) · [Aggiornare](aggiornare.md)
