# Aggiornare Bardloop

Per passare a una versione nuova scarichi di nuovo l'app e la installi sopra quella vecchia. Il link di download porta sempre all'ultima versione.

> [!TIP]
> **Non perdi niente.** Musica, schede, playlist e impostazioni stanno fuori dall'app, nelle cartelle dei dati: sostituire l'app non le tocca. Vedi [Dove stanno i tuoi dati](#dove-stanno-i-tuoi-dati).

| Sistema | Stato | Dove andare |
|---|---|---|
| 🪟 **Windows** | ✅ disponibile | [Aggiorna su Windows](#aggiorna-su-windows) |
| 🍎 **Mac** | ⏳ pacchetto in arrivo | [Aggiorna su Mac](#aggiorna-su-mac), oppure [dai sorgenti](#aggiorna-dai-sorgenti-per-chi-sviluppa) |
| 🐧 **Linux** | ⏳ pacchetto in arrivo | [Aggiorna su Linux](#aggiorna-su-linux) |

Tutte le versioni sono nella [pagina delle release](https://github.com/DanieleAngioni97/bardloop/releases).

## Aggiorna su Windows

1. **Chiudi Bardloop**, se è aperta.
2. **Scarica** [Bardloop-windows-setup.exe](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-windows-setup.exe).
3. **Apri il file** e segui la procedura guidata, come la prima volta. La versione nuova si installa sopra la vecchia.

Se Windows mostra di nuovo gli avvisi, procedi come nella [guida all'installazione](installazione.md#installa-su-windows).

## Aggiorna su Mac

> [!IMPORTANT]
> Il pacchetto per Mac non è ancora pubblicato. Se usi Bardloop costruita dai sorgenti, vai ad [Aggiorna dai sorgenti](#aggiorna-dai-sorgenti-per-chi-sviluppa).

Quando il pacchetto sarà disponibile:

1. **Chiudi Bardloop** con Cmd+Q, se è aperta.
2. **Scarica** il file del tuo Mac dalla [pagina delle release](https://github.com/DanieleAngioni97/bardloop/releases): `Bardloop-mac-arm64.dmg` per Apple Silicon, `Bardloop-mac-intel.dmg` per Intel. Se non sai quale Mac hai, vedi [Quale file ti serve](installazione.md#quale-file-ti-serve).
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

## In arrivo

- **Avviso di aggiornamento** dentro l'app, quando esce una versione nuova.
