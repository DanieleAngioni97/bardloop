# Aggiornare Bardloop

Quando esce una versione nuova, Bardloop te lo dice all'avvio e si aggiorna da sola con un clic: vedi [Aggiorna dall'app](#aggiorna-dallapp). Se preferisci, puoi anche scaricarla di nuovo e installarla sopra quella vecchia: il link di download porta sempre all'ultima versione.

> [!TIP]
> **Non perdi niente.** Musica, schede, playlist e impostazioni stanno fuori dall'app, nelle cartelle dei dati: sostituire l'app non le tocca. Vedi [Dove stanno i tuoi dati](#dove-stanno-i-tuoi-dati).

| Sistema | Stato | Dove andare |
|---|---|---|
| 🍎 **Mac** Apple Silicon | ✅ disponibile | [Aggiorna su Mac](#aggiorna-su-mac) |
| 🪟 **Windows** | 🧪 beta, in lavorazione | [Aggiorna su Windows](#aggiorna-su-windows) |
| 🍎 **Mac** Intel | ⏳ pacchetto in arrivo | [dai sorgenti](#aggiorna-dai-sorgenti-per-chi-sviluppa) |
| 🐧 **Linux** | ⏳ pacchetto in arrivo | [Aggiorna su Linux](#aggiorna-su-linux) |

Tutte le versioni sono nella [pagina delle release](https://github.com/DanieleAngioni97/bardloop/releases).

## Aggiorna dall'app

Vale su Windows e sui Mac Apple Silicon, dalla versione 0.1.1 in poi. La 0.1.0 non ha l'avviso: per uscirne, aggiorna una volta a mano ([Windows](#aggiorna-su-windows), [Mac](#aggiorna-su-mac)).

1. **Apri Bardloop** con la connessione a internet attiva. Se c'è una versione nuova, in alto compare l'avviso «Bardloop X.Y.Z è disponibile».
2. **Premi Aggiorna.** Se stai modificando una scheda, Bardloop ti chiede prima di salvarla.
3. **Aspetta**: la barra mostra lo scaricamento, poi Bardloop controlla che il file sia integro e lo installa. Quando parte l'installazione la musica si ferma.
4. **Bardloop si chiude e si riapre da sola** con la versione nuova. Ci vogliono pochi secondi.

![L'avviso «Bardloop 0.1.1 è disponibile» in cima alla finestra, con i pulsanti Aggiorna e Più tardi](immagini/aggiornamento-avviso.png)

![La finestra «Aggiorno Bardloop alla 0.1.1» con la barra di scaricamento a 12 MB di 28 MB](immagini/aggiornamento-scarica.png)

Con **Più tardi** l'avviso sparisce e torna al prossimo avvio.

> [!NOTE]
> **Se l'avviso dice che non può aggiornarsi da sola**, spiega anche perché e ti porta alla pagina della versione nuova. Succede, per esempio, se su Mac apri Bardloop direttamente dal file `.dmg` invece che dalla cartella Applicazioni. In quel caso aggiorna a mano, con i passi qui sotto.

> [!NOTE]
> **Se lo scaricamento o il controllo non riescono**, Bardloop te lo dice e la versione che avevi resta com'era. Puoi riprovare al prossimo avvio o aggiornare a mano. Se dopo l'aggiornamento Bardloop non si riapre, aprila tu: su Mac, se l'installazione non è andata a buon fine, ritrovi la versione di prima.

> [!NOTE]
> **Se riaprendo Bardloop trovi «L'aggiornamento a X non è riuscito»**, l'installazione si è fermata e hai ancora la versione di prima. Chiudi Bardloop, apri la pagina della release dal link dell'avviso e aggiorna a mano ([Windows](#aggiorna-su-windows), [Mac](#aggiorna-su-mac)). Se serve capire perché, il file `aggiornamento.log` sta nella cartella dei file di registro ([Dove stanno i tuoi dati](#dove-stanno-i-tuoi-dati)).

## Aggiorna su Windows

1. **Chiudi Bardloop**, se è aperta.
2. **Scarica** [Bardloop-windows-setup.exe](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-windows-setup.exe).
3. **Apri il file** e segui la procedura guidata, come la prima volta. La versione nuova si installa sopra la vecchia.

Se Windows mostra di nuovo gli avvisi, procedi come nella [guida all'installazione](installazione.md#installa-su-windows).

### Se l'aggiornamento non riesce

Se l'aggiornamento dall'app dà problemi, togli Bardloop e installala da capo:

1. **Chiudi Bardloop**, se è aperta.
2. **Disinstalla Bardloop**: apri **Impostazioni** di Windows > **App**, cerca Bardloop e scegli **Disinstalla**.
3. **Scarica** [Bardloop-windows-setup.exe](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-windows-setup.exe) e installalo come la prima volta.

Soundboard, schede, playlist e impostazioni restano: stanno nella cartella dei dati, che la disinstallazione non tocca. Vedi [Dove stanno i tuoi dati](#dove-stanno-i-tuoi-dati).

## Aggiorna su Mac

> [!NOTE]
> Il pacchetto c'è per i Mac **Apple Silicon**; per i Mac Intel è in arrivo. Se usi Bardloop costruita dai sorgenti, vai ad [Aggiorna dai sorgenti](#aggiorna-dai-sorgenti-per-chi-sviluppa).

1. **Chiudi Bardloop** con Cmd+Q, se è aperta.
2. **Scarica** [Bardloop-mac-arm64.dmg](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-mac-arm64.dmg). Se non sai quale Mac hai, vedi [Quale file ti serve](installazione.md#quale-file-ti-serve).
3. **Apri il file** con un doppio clic e **trascina Bardloop sulla cartella Applicazioni**, come la prima volta.
4. macOS avvisa che in Applicazioni c'è già un'app con lo stesso nome: premi **Sostituisci**.

Se all'apertura macOS blocca di nuovo l'app, ripeti [Apri Bardloop la prima volta](installazione.md#apri-bardloop-la-prima-volta).

## Aggiorna su Linux

> [!IMPORTANT]
> Il pacchetto per Linux non è ancora pubblicato. I passi qui sotto valgono quando lo sarà.

Prima di aggiornare chiudi Bardloop con **Esci**, in fondo alla barra a sinistra dell'app.

- **Se hai installato con il comando da Terminale**: rilancia lo stesso comando. Scarica l'ultima versione al posto della vecchia.

  ```sh
  curl -fsSL https://github.com/DanieleAngioni97/bardloop/releases/latest/download/install-linux.sh | sh
  ```

- **Se usi il file AppImage**: scarica il nuovo `Bardloop-linux-x86_64.AppImage` dalla [pagina delle release](https://github.com/DanieleAngioni97/bardloop/releases), rendilo eseguibile come la prima volta (vedi [Con il file AppImage](installazione.md#con-il-file-appimage)) e usalo al posto del vecchio.

## Dove stanno i tuoi dati

Le cartelle dei dati portano il vecchio nome dell'app, «Lettore Adattivo».

| Sistema | Schede, playlist e soundboard | Impostazioni | File di registro |
|---|---|---|---|
| Windows | `C:\Users\<nome>\AppData\Local\Lettore Adattivo` | stessa cartella | `...\Lettore Adattivo\Logs\lettore.log` |
| Mac | `~/Library/Application Support/Lettore Adattivo` | stessa cartella | `~/Library/Logs/Lettore Adattivo/lettore.log` |
| Linux | `~/.local/share/Lettore Adattivo` | `~/.config/Lettore Adattivo` | `~/.local/state/Lettore Adattivo/log/lettore.log` |

La musica resta nella cartella che hai scelto, di solito la cartella Musica del tuo utente: Bardloop la legge e basta.

## Aggiorna dai sorgenti (per chi sviluppa)

Chi ha installato dai sorgenti aggiorna scaricando il codice nuovo e ricostruendo l'app. Nel Terminale, dalla cartella del progetto:

1. **Scarica le novità**:

   ```sh
   git pull
   ```

2. **Aggiorna gli strumenti**, se sono cambiate le dipendenze (male non fa):

   ```sh
   make install
   ```

3. **Ricostruisci e reinstalla l'app**:

   ```sh
   make installa
   ```

   Il comando chiude Bardloop se è aperta, la ricostruisce e sostituisce la copia in Applicazioni. La versione precedente va nel Cestino, con data e ora nel nome: se qualcosa non va, la rimetti a posto da lì.

Se hai creato il certificato personale (vedi [Certificato personale](installazione.md#certificato-personale-facoltativo)), macOS non richiede i permessi dopo l'aggiornamento. Senza certificato, al primo avvio premi di nuovo **Consenti** sull'accesso alla cartella Musica.
