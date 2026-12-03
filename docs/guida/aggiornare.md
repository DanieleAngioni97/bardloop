# Aggiornare Bardloop

## Oggi: dai sorgenti

Bardloop si aggiorna scaricando il codice nuovo e ricostruendo l'app. Nel Terminale, dalla cartella del progetto:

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

**Schede, playlist, preferiti e impostazioni restano dove sono.** Stanno fuori dall'app, nelle cartelle dell'utente (vedi [schede](schede.md)), quindi reinstallare non li tocca.

Se hai creato il certificato personale (vedi [installazione](installazione.md)), macOS non richiede i permessi dopo l'aggiornamento. Senza certificato, al primo avvio premi di nuovo **Consenti** sull'accesso alla cartella Musica.

## In arrivo

Queste funzioni non ci sono ancora:

- **App pronta da scaricare**, con le release: niente Terminale per installare.
- **Avviso di aggiornamento** all'avvio, quando esce una versione nuova.
- **Aggiornamento automatico**, facoltativo, da attivare nelle Impostazioni.
- **Installer per Windows**.
