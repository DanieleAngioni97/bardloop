# Aggiornare Bardloop

Per passare a una versione nuova scarichi di nuovo l'app e la installi sopra quella vecchia. I link portano sempre all'ultima versione.

**Musica, schede, playlist e impostazioni restano dove sono.** Stanno nelle cartelle dei dati, fuori dall'app (vedi [Dove stanno i dati](#dove-stanno-i-dati)), quindi sostituire l'app non li tocca.

## Mac

1. **Chiudi Bardloop** con Cmd+Q, se è aperta.
2. **Scarica** il file del tuo Mac: [Bardloop-mac-arm64.dmg](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-mac-arm64.dmg) per Apple Silicon, [Bardloop-mac-intel.dmg](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-mac-intel.dmg) per Intel. Se non sai quale Mac hai, vedi i [requisiti](installazione.md#requisiti).
3. **Apri il file** con un doppio clic e **trascina Bardloop sulla cartella Applicazioni**, come la prima volta (vedi [installazione](installazione.md#mac)).
4. macOS avvisa che in Applicazioni c'è già un'app con lo stesso nome: premi **Sostituisci**.

Se all'apertura macOS blocca di nuovo l'app, ripeti il [primo avvio](installazione.md#primo-avvio-su-mac).

## Windows

1. **Chiudi Bardloop**, se è aperta.
2. **Scarica** [Bardloop-windows-setup.exe](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-windows-setup.exe).
3. **Apri il file** e segui l'installer: installa la versione nuova sopra la vecchia. Se Windows mostra di nuovo gli avvisi, procedi come la prima volta (vedi [installazione](installazione.md#windows)).

## Linux

Prima di aggiornare chiudi Bardloop con **Esci**, nella barra a sinistra dell'app.

- **Se hai installato con il comando da Terminale**: rilancia lo stesso comando. Scarica l'ultima versione al posto della vecchia.

  ```sh
  curl -fsSL https://github.com/DanieleAngioni97/bardloop/releases/latest/download/install-linux.sh | sh
  ```

- **Se usi il file AppImage**: scarica il nuovo [Bardloop-linux-x86_64.AppImage](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-linux-x86_64.AppImage), rendilo eseguibile come la prima volta (vedi [installazione](installazione.md#con-il-file-appimage)) e usa questo al posto del vecchio.

## Dove stanno i dati

Le cartelle dei dati tengono il nome di prima dell'app, «Lettore Adattivo».

| Sistema | Schede, playlist e soundboard | Impostazioni | Registro dell'app |
|---|---|---|---|
| Mac | `~/Library/Application Support/Lettore Adattivo` | stessa cartella | `~/Library/Logs/Lettore Adattivo/lettore.log` |
| Windows | `C:\Users\<nome>\AppData\Local\Lettore Adattivo` | stessa cartella | `...\Lettore Adattivo\Logs\lettore.log` |
| Linux | `~/.local/share/Lettore Adattivo` | `~/.config/Lettore Adattivo` | `~/.local/state/Lettore Adattivo/log/lettore.log` |

La musica resta nella cartella che hai scelto, di solito la cartella Musica del tuo utente: Bardloop la legge e basta.

## Dai sorgenti (per chi sviluppa)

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

Se hai creato il certificato personale (vedi [installazione](installazione.md#certificato-personale-facoltativo)), macOS non richiede i permessi dopo l'aggiornamento. Senza certificato, al primo avvio premi di nuovo **Consenti** sull'accesso alla cartella Musica.

## In arrivo

- **Avviso di aggiornamento** dentro l'app, quando esce una versione nuova.
