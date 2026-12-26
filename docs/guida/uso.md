# Usare Bardloop

Questa guida mostra come suonare la tua musica, cambiare sezione al volo e accompagnare la scena con la soundboard. Se non hai ancora installato l'app, parti dalla [guida all'installazione](installazione.md).

**In questa guida**: [Quattro parole da sapere](#quattro-parole-da-sapere) · [La finestra](#la-finestra) · [Suona la tua musica](#suona-la-tua-musica) · [Plain e Adaptive](#plain-e-adaptive) · [Cambia sezione al volo](#cambia-sezione-al-volo) · [Soundboard](#accompagna-la-scena-con-la-soundboard) · [Scorciatoie](#scorciatoie-da-tastiera) · [Playlist e coda](#playlist-e-coda) · [Impostazioni](#impostazioni)

## Quattro parole da sapere

| Parola | Significato |
|---|---|
| **Scheda** | Il file che rende adattivo un brano: dice dove cadono le battute e dove cominciano le sezioni. Un brano senza scheda si ascolta solo in Plain. |
| **Sezione** | Un tratto del brano con un nome, per esempio STEALTH o BATTAGLIA. |
| **Battuta** | L'unità di tempo della musica, di solito quattro battiti. I cambi di sezione aspettano l'inizio di una battuta, così restano a tempo. |
| **Dissolvenza** | Il passaggio morbido: un tratto sfuma mentre l'altro entra. |

Le schede si preparano con l'editor: vedi [Preparare un brano adattivo](schede.md).

## La finestra

![La libreria di Bardloop: a sinistra la barra con Album, Artisti, Brani e Soundboard, al centro la griglia degli album, in basso la barra del lettore](immagini/libreria.png)

| Zona | Cosa contiene |
|---|---|
| **Barra a sinistra** | Album, Artisti, Brani, Soundboard; sotto, «Le tue playlist» con Brani preferiti; in fondo Coda e Impostazioni |
| **Barra in alto** | Indietro, Avanti e la casella «Cerca brani, artisti, album» |
| **Barra del lettore**, in basso e sempre visibile | il brano in corso con il cuore dei preferiti, i comandi, la posizione, la modalità e il volume |

**Indietro e Avanti con il trackpad**: due dita verso destra tornano indietro, due dita verso sinistra vanno avanti, come in un browser. Sopra la forma d'onda dell'editor, e sopra le liste che scorrono di lato, la pagina non cambia mai.

## Suona la tua musica

- **Suonare un brano**: doppio clic sulla sua riga.
- **Menu del brano**: il pulsante «⋯» sulla riga, oppure clic destro. Contiene Riproduci dopo, Metti in coda, Crea (o Modifica) scheda adaptive, Aggiungi alla playlist, Vai all'album, Vai all'artista. **Aggiungi alla playlist** apre un sottomenu a lato (col mouse, col clic o con →): «Crea una nuova playlist», poi le playlist usate di recente e tutte le altre; quelle che hanno già il brano sono spente («Già presente»). ← o Esc chiudono il sottomenu; Esc dal menu lo chiude tutto.
- **Preferiti**: il cuore nella barra del lettore aggiunge o toglie il brano da Brani preferiti.
- **Copertine**: Bardloop usa quella nei tag del file, oppure `cover.jpg` o `folder.jpg` nella cartella del brano.

### La barra del lettore

- **Brano precedente, play/pausa, brano successivo.** Il brano successivo entra con una dissolvenza, anche mentre una sezione si ripete.
- **Barra di posizione**: trascinala per spostarti nel brano.
- **Tempo trascorso**: un clic passa da minuti:secondi a battute e viceversa.
- **Muto e volume.**
- **Plain / Adaptive**: la modalità di ascolto, spiegata [qui sotto](#plain-e-adaptive).
- **Netto / Dissolvenza / Come le schede**: il pulsante a sinistra di Plain/Adaptive decide al volo come avvengono i cambi di sezione e i passaggi tra brani.

| Scelta | Come suonano i cambi |
|---|---|
| **Netto** | secchi, sulla battuta |
| **Dissolvenza** | sfumati |
| **Come le schede** | come dice la scheda di ogni brano |

## Plain e Adaptive

| Modalità | Cosa succede |
|---|---|
| **Plain** | Il brano suona dritto dall'inizio alla fine, come in qualunque lettore. Sezioni e loop non contano. |
| **Adaptive** | Valgono le sezioni della scheda. Si sceglie solo per i brani che hanno una scheda. |

Puoi passare da una modalità all'altra mentre il brano suona, senza interromperlo.

## Cambia sezione al volo

In Adaptive, sopra la barra del lettore compare la **striscia delle sezioni**: un pulsante per sezione, largo quanto la sezione dura.

![Un brano in Adaptive: sopra la barra del lettore la striscia delle sezioni, con un pulsante per ogni sezione](immagini/adaptive.png)

1. **Clicca una sezione.** Il pulsante resta in attesa e la barra del lettore mostra quante battute mancano al cambio, con un puntino per ogni battito della battuta in corso: pieni quelli già passati. Senza griglia delle battute leggi «tra X s, alla prossima battuta».
2. **Alla fine della sezione in corso** il brano salta lì, con la dissolvenza prevista.
3. **La sezione si ripete** (loop) finché non ne scegli un'altra, oppure prosegue da sola nella successiva, secondo la scheda.

Cambi idea prima del salto? Clicca un'altra sezione: la nuova scelta sostituisce la precedente.

Anche trascinare la barra di posizione sceglie una sezione: il brano riparte da quel punto e poi si ripete nella sezione in cui sei caduto.

> [!TIP]
> **Passa a un altro brano da una sezione precisa.** Nella pagina **Brani**, accanto ai brani con scheda, ci sono i riquadri con i nomi delle loro sezioni. Un clic su una sezione di un altro brano prepara il passaggio a quel brano, con le stesse regole: alla fine della sezione in corso il brano che suona sfuma e il nuovo parte da quella sezione. Per passare subito usa Maiusc+Cmd+clic (Maiusc+Ctrl+clic su Windows) o il doppio clic.

### Tre tempi per cambiare

Il clic sulla sezione e le frecce destra e sinistra, che scelgono la sezione dopo o prima, hanno tre varianti:

| Quando avviene il cambio | Con il mouse, su una sezione | Con le frecce |
|---|---|---|
| **alla fine della sezione in corso** | clic | Freccia destra / sinistra |
| **al prossimo giro di battute** | Maiusc+clic | Maiusc+freccia destra / sinistra |
| **subito** | Maiusc+Cmd+clic (Maiusc+Ctrl+clic su Windows) o doppio clic | Cmd+Maiusc+freccia destra / sinistra (Ctrl+Maiusc su Windows) |

Il mouse vale sia nella striscia delle sezioni sia nei riquadri delle sezioni negli elenchi dei brani.

Il **giro** è il numero di battute che un cambio aspetta, contato dall'inizio della sezione: di solito una battuta, ma la scheda può chiederne di più.

## Accompagna la scena con la soundboard

La soundboard suona ambienti ed effetti sopra la musica, con un volume suo. Continua anche quando cambi brano.

![Una soundboard: riquadri di suoni, ognuno con il nome e il tasto che lo suona](immagini/soundboard.png)

### Le tue soundboard

La pagina **Soundboard** mostra le soundboard a schede, come gli album, raggruppate per ambientazione. Un clic su una scheda la apre. Il pulsante **⋯** o il clic destro su una scheda offre **Apri**, **Rinomina**, **Duplica** ed **Elimina**. Dopo **Elimina** compare per qualche secondo **Annulla**, che la rimette al suo posto.

### Crea una soundboard

1. Nella pagina **Soundboard** premi **Nuova soundboard**.
2. Scrivi **Nome** e **Ambientazione**.
3. Premi **Crea**. Con **Crea e cerca suoni** si apre anche la ricerca su Freesound (vedi [più sotto](#cerca-suoni-su-freesound)).
4. La soundboard nuova si apre in **Modifica**. Riempila in uno di tre modi: **Trascina i file qui**, **Scegli i file…** oppure **Cerca suoni**.

Ogni file diventa un riquadro, con il primo tasto libero.

### Suona e Modifica

In alto a destra un interruttore sceglie il momento: **Suona** o **Modifica**. Cmd+E (Ctrl+E su Windows) passa dall'uno all'altro.

| Momento | Cosa fa il clic su un riquadro |
|---|---|
| **Suona** | lancia o accende il suono |
| **Modifica** | seleziona il suono e apre l'Ispettore; i suoni non partono |

Passare da un momento all'altro non spegne i suoni accesi.

### Tre tipi di suono

| Tipo | Come suona |
|---|---|
| **Loop** | di continuo |
| **Colpo** | una volta a ogni pressione |
| **Sparso** | torna da solo a intervalli casuali |

Quando aggiungi un suono, Bardloop sceglie il tipo dalla durata: sotto una certa soglia diventa un colpo, sopra un loop. La soglia è di 10 secondi e si cambia in Impostazioni → Soundboard.

### Suona e salva le scene

- **Suonare**: in **Suona**, clic sul riquadro oppure il tasto scritto sul riquadro. I tasti dei riquadri valgono nella pagina della soundboard.
- **Scene**: un gruppo di suoni accesi insieme. Accendi i suoni che vuoi, poi premi **+ Salva i suoni accesi come scena** e dai un nome alla scena. In **Suona** un clic sulla scena li accende. In **Modifica** un doppio clic la rinomina e la **×** la elimina.
- **Abbassa la musica sotto i colpi**: mentre suona un colpo la musica scende e poi risale da sola. Quanto scende si regola in Impostazioni → Ascolto → Musica sotto i colpi.
- **Striscia della soundboard**, sopra la barra del lettore: dice cosa suona, ha il cursore **Volume soundboard** e il pulsante **Sfuma tutto**.

### Sistema la griglia

In **Modifica** una barra ricorda i gesti:

| Gesto | Cosa fa |
|---|---|
| **Trascina** un riquadro | lo sposta; lasciato su un altro riquadro, li scambia |
| **Option + trascina** (Alt + trascina su Windows) | duplica il suono |
| **Doppio clic** | rinomina il suono sul posto |
| **Clic destro** | apre il menu del suono |

**Ogni suono tiene il suo tasto**, anche quando lo sposti o ne elimini un altro. **Riordina i tasti come la griglia**, nell'Ispettore della soundboard, li rimette in fila da 1 in poi.

**Gruppi**: **+ Nuovo gruppo** ne crea uno, un doppio clic sul nome lo rinomina, la **×** lo elimina e i suoi suoni passano in un altro gruppo.

**Menu del suono**, con il clic destro:

- in **Suona**: **Modifica…**, che apre l'Ispettore senza lasciare Suona; **Rinomina**; **Passa a Modifica**;
- in **Modifica**: **Rinomina**, **Duplica**, **Cambia tasto…**, **Sostituisci file…**, **Tipo**, **Sposta in**, **Aggiungi alla scena**, **Mostra nell'Ispettore**, **Elimina**.

### Annulla e Ripristina

Non ci sono richieste di conferma: ogni modifica si disfa.

- **Annulla**: Cmd+Z (Ctrl+Z su Windows), oppure la freccia a sinistra nella barra dei gesti.
- **Ripristina**: Cmd+Maiusc+Z (Ctrl+Y su Windows).
- **Dopo un'eliminazione** compare un avviso con il pulsante **Annulla**.

L'unica eccezione è **Elimina la soundboard**, nell'Ispettore: chiede di confermare con **Elimina davvero**.

### L'Ispettore

In **Modifica** l'Ispettore sta fisso a destra della griglia.

- **Nessun suono selezionato**: nome e ambientazione della soundboard, **Riordina i tasti come la griglia**, **Elimina la soundboard**.
- **Un suono selezionato**: **Nome**, **Tipo**, **Volume**, **Dissolvenza in entrata e in uscita** (non per i colpi), **Tasto**, **Gruppo**, **Varianti e file** e **Aspetto**. In fondo **Duplica** ed **Elimina**.

Ogni modifica vale subito. Per cambiare tasto, clicca il tasto e premi quello nuovo. Se è già di un altro suono, scegli **Scambia i tasti** o **Lascia com'è**. I tasti vanno da 1 a B, sulla tastiera; S, N e M restano al lettore.

In **Suona**, **Modifica…** dal menu apre l'Ispettore per un ritocco veloce: i suoni accesi continuano.

### Tutti i tasti

Il pulsante **?** in alto, o il tasto ?, apre **Tasti della soundboard**: l'elenco dei tasti, diviso in **Ovunque**, **In Suona** e **In Modifica**.

### Riconosci i suoni a colpo d'occhio

Nell'Ispettore di un suono apri **Aspetto** e scegli come appare il suo riquadro:

| Scelta | Come funziona |
|---|---|
| **Icona** | 192 icone a tema gioco di ruolo. Cercale in italiano («cannone», «bosco», «pioggia»); sotto «Dal nome» trovi quelle suggerite dal nome del suono. **Togli l'icona** la toglie. |
| **Colore** | otto colori per il riquadro: rosso, arancio, giallo, verde, azzurro, blu, viola, rosa; oppure nessuno |
| **Immagine** | **Scegli un'immagine…** usa una tua immagine al posto dell'icona: PNG, JPG o WebP, fino a 2 MB. Dopo la scelta il pulsante diventa **Cambia immagine…**; **Togli l'immagine** torna all'icona |

### Cerca suoni su Freesound

**Cerca suoni** trova suoni su Freesound, un archivio di suoni online, e li scarica nella soundboard. Bardloop cerca solo suoni con licenza **Creative Commons 0 (CC0)**, cioè di pubblico dominio.

La prima volta colleghi Bardloop al tuo account Freesound, in due tappe:

| Cosa hai fatto | Cosa puoi fare | Stato accanto a «Freesound» in Impostazioni |
|---|---|---|
| niente | niente | non collegato |
| inserito le chiavi | cercare e ascoltare le anteprime | solo ricerca |
| inserito le chiavi e fatto l'accesso | anche scaricare nella soundboard | collegato |

#### Collegare Freesound

1. **Crea un account gratuito** su [freesound.org](https://freesound.org) e conferma l'indirizzo email con il messaggio che Freesound ti manda.
2. **Chiedi le chiavi.** Con l'account aperto, vai su [freesound.org/apiv2/apply](https://freesound.org/apiv2/apply) e compila il modulo:
   - **Name**: un nome a tua scelta, per esempio `Bardloop`.
   - **Description**: a cosa ti servono, per esempio «Uso personale: cerco e scarico suoni per la soundboard di Bardloop».
   - **Callback URL**: `https://freesound.org/home/app_permissions/permission_granted/`. È la pagina di Freesound che al passo 5 ti mostra il codice da copiare. Incollala solo nel modulo: se la apri nel browser, senza codice, mostra «Access has been denied», e non è un errore.

   Accetta le condizioni d'uso e invia il modulo.
3. **Trova le due chiavi.** Nella stessa pagina compare la tabella delle tue credenziali. Ti servono due colonne:

   | Colonna su Freesound | Campo in Bardloop |
   |---|---|
   | **Client id** | **Client id** |
   | **Client secret/Api key** | **Chiave API** |

4. **Inserisci le chiavi.** In Bardloop apri Impostazioni → Soundboard e scendi al riquadro **Freesound**. Alla riga **Chiavi** incolla i due valori nei campi **Client id** e **Chiave API**, poi premi **Salva le chiavi**. Lo stato diventa «solo ricerca».
5. **Accedi per scaricare.** Alla riga **Accesso**, comparsa sotto le chiavi, premi **Accedi a Freesound**. Freesound si apre nel browser: premi **Authorize**. Freesound mostra un codice; copialo, torna in Bardloop, incollalo nel campo **Codice mostrato da Freesound** e premi **Conferma**. Compare «Collegato a Freesound» e lo stato diventa «collegato».

Chiavi e accesso restano sul tuo computer, in un file che solo tu puoi leggere.

#### Cercare, ascoltare, scaricare

La ricerca occupa tutta la finestra: a sinistra i risultati, a destra la scheda del suono scelto.

1. **Apri la ricerca**: in una soundboard premi **Cerca suoni**. Una soundboard creata con **Crea e cerca suoni** la apre da sola. In **Modifica**, **+ Aggiungi suoni** in un gruppo la apre già su quel gruppo.
2. **Scegli dove arrivano i suoni**: in alto, **I suoni arrivano in** indica il gruppo.
3. **Cerca**: scrivi cosa ti serve, per esempio «pioggia», e premi Invio. Le parole inglesi trovano più suoni. Il tipo (**Tutti**, **Loop**, **Colpo**, **Sparso**) e la durata restringono i risultati; l'ordine li riordina. **Altri risultati** mostra la pagina successiva.
4. **Guarda la scheda**: un clic su un risultato mostra a destra forma d'onda, spettrogramma, autore, durata, licenza, voti, download, tag e descrizione. **Cerca suoni simili** trova suoni che somigliano a quello.
5. **Ascolta**: ▶ accanto al risultato, o sulla forma d'onda della scheda, fa partire l'anteprima; lo stesso pulsante la ferma.
6. **Aggiungi**: premi **Aggiungi** sulla riga, oppure **Aggiungi in «…»** nella scheda. Bardloop scarica un suono alla volta e lo porta nella soundboard.
7. **Torna alla soundboard** chiude la ricerca. Anche Esc la chiude, senza sfumare i suoni.

Senza l'accesso del passo 5 di [Collegare Freesound](#collegare-freesound) puoi cercare e ascoltare, ma i pulsanti per aggiungere restano spenti.

#### Se qualcosa non va

| Messaggio | Cosa fare |
|---|---|
| «Freesound non è configurato: inserisci client id e chiave API» | Ripeti i passi 3 e 4 di [Collegare Freesound](#collegare-freesound). |
| «Freesound rifiuta la chiave API: controllala nelle Impostazioni» | Premi **Cambia le chiavi** e incolla di nuovo i due valori: nel campo **Chiave API** va il **Client secret/Api key**. |
| «Per scaricare serve l'accesso a Freesound: premi Accedi a Freesound» | L'accesso manca o è scaduto: ripeti il passo 5. Serve anche dopo **Cambia le chiavi**. |
| «Prima premi Accedi a Freesound, poi incolla il codice» | Premi **Accedi a Freesound**, autorizza di nuovo e incolla il codice nuovo. |
| «Freesound non accetta il codice: premi di nuovo Accedi a Freesound» | Ripeti il passo 5 e copia il codice per intero. Se il messaggio torna, controlla le chiavi. |
| «Freesound non raggiungibile: controlla la connessione» | Controlla di essere collegato a internet e riprova. |
| «Troppe richieste a Freesound: riprova tra un minuto» | Aspetta un minuto e riprova. |
| «Nessun suono CC0 per …» | Prova parole in inglese o togli qualche filtro. |
| «…l'originale è in un formato che il motore non legge, aggiunta l'anteprima mp3» | Non devi fare niente: il suono è nella soundboard, nella versione dell'anteprima. |

## Scorciatoie da tastiera

I tasti non funzionano mentre scrivi in un campo di testo.

L'elenco completo sta in **Impostazioni → Scorciatoie**, diviso in gruppi: Riproduzione, Navigazione, Elenchi e menu, Soundboard e cinque gruppi per l'editor della scheda. La casella in alto cerca per azione o per tasto, per esempio «salva», «Canc» o «rombo». Sul Mac i tasti compaiono come Cmd e Option, su Windows e Linux come Ctrl e Alt.

| Tasto | Cosa fa | Dove |
|---|---|---|
| Spazio | play / pausa | ovunque |
| M | muto sì / no | ovunque |
| Freccia su / giù | alza / abbassa il volume | ovunque |
| S | passa alla sezione successiva, al prossimo giro di battute | ovunque, con un brano in Adaptive |
| N | passa al brano successivo | ovunque; nell'editor della scheda crea una sezione |
| Freccia destra / sinistra | sezione dopo o prima, alla fine della sezione in corso | brano in Adaptive |
| Maiuscolo + freccia destra / sinistra | sezione dopo o prima, al prossimo giro di battute | brano in Adaptive |
| Cmd+Maiusc+freccia destra / sinistra (Ctrl+Maiusc su Windows) | sezione dopo o prima, subito | brano in Adaptive |
| Clic su una sezione | cambia alla fine della sezione in corso | striscia delle sezioni, riquadri delle sezioni negli elenchi |
| Maiusc+clic su una sezione | cambia al prossimo giro di battute | striscia delle sezioni, riquadri delle sezioni negli elenchi |
| Maiusc+Cmd+clic (Maiusc+Ctrl+clic su Windows) o doppio clic su una sezione | cambia subito | striscia delle sezioni, riquadri delle sezioni negli elenchi |
| il tasto scritto sul riquadro (da 1 a B, senza S, N e M) | il suono di quel riquadro | pagina di una soundboard, in Suona |
| Cmd+E (Ctrl+E su Windows) | passa da Suona a Modifica e ritorno | pagina di una soundboard |
| ? | apre l'elenco dei tasti della soundboard | pagina di una soundboard |
| Cmd+Z / Cmd+Maiusc+Z (Ctrl+Z / Ctrl+Y su Windows) | annulla / ripristina | pagina di una soundboard |
| Esc | sfuma tutta la soundboard in 2 secondi | ovunque, se la soundboard suona |
| Maiuscolo + Esc | ferma subito la soundboard | ovunque, se la soundboard suona |
| Doppio clic | suona il brano | elenco dei brani |
| Clic destro | apre il menu delle azioni | un brano, un album o una playlist |
| Doppio clic sulla copertina | apre la scheda del brano che suona, o la crea | barra del lettore |
| Esc | chiude il menu o il pannello aperto | ovunque |
| Due dita a destra / a sinistra | Indietro / Avanti | trackpad |

Le scorciatoie dell'editor della scheda sono in [Preparare un brano adattivo](schede.md#tasti-delleditor).

## Playlist e coda

- **Nuova playlist**: il «+» accanto a «Le tue playlist», oppure dal menu di un brano **Aggiungi alla playlist → Crea una nuova playlist**.
- **Aggiungere un brano**: menu del brano → Aggiungi alla playlist → la playlist.
- **Togliere un brano**: dalla pagina della playlist, menu del brano → Togli da questa playlist.
- **Rinominare o eliminare** una playlist: clic destro sul suo nome nella barra a sinistra.
- **Coda**: menu del brano → Metti in coda. La pagina Coda mostra l'ordine; un clic su un titolo lo fa partire.
- **Brani pronti in anticipo**: Bardloop prepara solo i 2 brani dopo quello che suona, e il brano che scegli ha sempre la precedenza. I brani preparati occupano al massimo 4 GB sul disco: oltre, Bardloop toglie da solo quelli non ascoltati da più tempo.

## Impostazioni

![La pagina Impostazioni, con l'indice delle sezioni a sinistra: Ascolto, Libreria, Soundboard, Temi, Scorciatoie, Avanzate](immagini/impostazioni.png)

| Sezione | Cosa regoli |
|---|---|
| **Ascolto** | la dissolvenza tra brani e la musica sotto i colpi. L'uscita audio è quella scelta nel sistema: sul Mac da Centro di Controllo → Audio, su Windows dall'icona dell'altoparlante nella barra delle applicazioni, su Linux dalle impostazioni audio. Se la cambi con l'app aperta, sul Mac il brano riprende da dov'era sulla nuova uscita e su Linux il motore passa da solo alla nuova uscita; su Windows, se dopo il cambio non senti più niente, premi **Riavvia motore** in Avanzate. |
| **Libreria** | la cartella della musica, la cartella di schede e playlist, la dissolvenza dei salti nelle schede nuove, il registro delle schede salvate |
| **Soundboard** | la soglia tra colpo e loop, il volume all'avvio, le chiavi di Freesound |
| **Temi** | l'aspetto dell'app: vedi [Temi](#temi) |
| **Scorciatoie** | l'elenco dei tasti, a gruppi e con la ricerca |
| **Avanzate** | lo stato del motore audio e il pulsante **Riavvia motore**, da usare solo se qualcosa non suona. In **Audio di Pd** scegli API audio, frequenza e buffer: **Applica e riavvia il motore** riavvia il motore e il brano riprende dallo stesso punto. Su Windows, se non senti niente o senti disturbi, segui [Non si sente niente, o si sente male](installazione.md#non-si-sente-niente-o-si-sente-male) |
| **Diagnostica del motore** | i problemi audio del motore e un avviso se l'uscita lavora a una frequenza diversa da quella chiesta. **Copia** prepara il testo da incollare quando chiedi aiuto |

### Temi

In Impostazioni → Temi scegli tra 15 temi, divisi in 5 famiglie. Il tema cambia subito, con un clic.

| Famiglia | Temi |
|---|---|
| **Essenziale** | Base (il tema di sempre), Personale |
| **Steampunk** | Ottone, Cianotipo, Brevetto (fondo chiaro) |
| **Fantasy** | Taverna, Pergamena (fondo chiaro), Bosco, Lava |
| **Cyberpunk** | Neon, Militech, Afterlife, Manuale (fondo chiaro) |
| **Altre ambientazioni** | Roccia, Frontiera |

- **Personale**: scegli tu tre colori. **Fondo** è lo sfondo, scuro o chiaro; **Primario** è ciò che suona adesso (brano, sezione, testina); **Secondario** sono le sezioni e gli avvisi. Il resto si ricava da solo. Se un colore non si leggerebbe sul fondo, Bardloop lo ritocca e ti dice quale usa.
- **Decorazioni del tema**: filetti, grane e ornamenti di ogni tema. Se le spegni restano i colori e i caratteri.
