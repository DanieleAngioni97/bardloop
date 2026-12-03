# Usare Bardloop

## Parole da sapere

| Parola | Significato |
|---|---|
| **Scheda** | Il file che rende adattivo un brano: dice dove cadono le battute e dove cominciano le sezioni. Un brano senza scheda si ascolta solo in Plain. |
| **Sezione** | Un tratto del brano con un nome, per esempio STEALTH o BATTAGLIA. |
| **Battuta** | L'unità di tempo della musica (di solito quattro battiti). I cambi di sezione aspettano l'inizio di una battuta, così restano a tempo. |
| **Dissolvenza** | Il passaggio morbido: un tratto sfuma mentre l'altro entra. |

Le schede si preparano con l'editor: vedi [schede](schede.md).

## La finestra

- **Barra a sinistra**: Album, Artisti, Brani, Soundboard; sotto, "Le tue playlist" con Brani preferiti; in fondo Coda e Impostazioni.
- **Barra in alto**: Indietro, Avanti e la casella "Cerca brani, artisti, album".
- **Barra del lettore**, in basso e sempre visibile: brano in corso con il cuore dei preferiti, comandi, posizione, modalità e volume.

## Libreria

- **Suonare un brano**: doppio clic sulla sua riga.
- **Menu del brano**: il pulsante "⋯" sulla riga, oppure clic destro. Contiene Metti in coda, Crea (o Modifica) scheda adaptive, Aggiungi a playlist, Vai all'album, Vai all'artista. Esc lo chiude.
- **Preferiti**: il cuore nella barra del lettore aggiunge o toglie il brano da Brani preferiti.
- **Copertine**: Bardloop usa quella nei tag del file, oppure `cover.jpg` o `folder.jpg` nella cartella del brano.

## La barra del lettore

- **Brano precedente, play/pausa, brano successivo**. Il brano successivo entra con una dissolvenza, anche mentre una sezione si ripete.
- **Barra di posizione**: trascinala per spostarti nel brano.
- **Tempo trascorso**: un clic passa da minuti:secondi a battute e viceversa.
- **Muto e volume**.
- **Plain / Adaptive**: la modalità di ascolto (sotto).
- **Netto / Dissolvenza / Come le schede**: il pulsante a sinistra di Plain/Adaptive decide al volo come avvengono i cambi di sezione e i passaggi tra brani. Netto li fa secchi sulla battuta, Dissolvenza li sfuma, Come le schede segue quello che dice la scheda di ogni brano.

## Modalità Plain e Adaptive

- **Plain**: il brano suona dritto dall'inizio alla fine, come in qualunque lettore. Sezioni e loop non contano.
- **Adaptive**: valgono le sezioni della scheda. Si sceglie solo per i brani che hanno una scheda.

Si passa da una modalità all'altra mentre il brano suona, senza interromperlo.

## Scegliere una sezione

In Adaptive, sopra la barra del lettore compare la **striscia delle sezioni**: un pulsante per sezione, largo quanto la sezione dura.

1. **Clicca una sezione.** Il pulsante resta in attesa e sotto la striscia leggi fra quanti secondi arriverà il cambio.
2. **Alla battuta successiva** il brano salta lì, con la dissolvenza prevista.
3. **La sezione si ripete** (loop) finché non ne scegli un'altra, oppure prosegue da sola nella successiva, secondo la scheda.

Una nuova scelta prima del cambio sostituisce la precedente. Anche trascinare la barra di posizione sceglie una sezione: il brano riparte da quel punto e poi si ripete nella sezione in cui sei caduto.

Nella pagina **Brani**, accanto ai brani con scheda, ci sono i riquadri con i nomi delle loro sezioni. Un clic su una sezione di un altro brano lo mette in coda: alla battuta successiva il brano in corso sfuma e il nuovo parte da quella sezione.

## Frecce: due tempi per cambiare

| Tasti | Quando avviene il cambio |
|---|---|
| Freccia destra / sinistra | sezione dopo o prima, **alla fine del giro di loop** della sezione in cui sei |
| Maiuscolo + freccia destra / sinistra | sezione dopo o prima, **al prossimo giro di battute**, come con un clic |

Il **giro** è il numero di battute che un cambio aspetta, contato dall'inizio della sezione: di solito una battuta, ma la scheda può chiederne di più.

## Soundboard

La soundboard suona ambienti ed effetti sopra la musica, con un volume suo.

- **Creare una soundboard**: pagina Soundboard → Nuova soundboard. Poi trascina i file audio sulla pagina, oppure "Oppure scegli i file…".
- **Tipi di suono**: **Loop** suona di continuo; **Colpo** suona una volta a ogni pressione; **Sparso** torna da solo a intervalli casuali. Un suono aggiunto sotto una certa durata (10 secondi di fabbrica, si cambia in Impostazioni → Soundboard) diventa un colpo, uno più lungo un loop.
- **Suonare**: clic sul riquadro, oppure il tasto scritto sul riquadro.
- **Scene**: un gruppo di suoni accesi insieme. In Modifica accendi i suoni che vuoi e premi "Salva i suoni accesi come scena"; poi un clic sulla scena li accende.
- **Modifica**: nomi, gruppi, ambientazione; un clic su un riquadro apre tipo, varianti, volume e dissolvenza di quel suono.
- **Abbassa la musica sotto i colpi**: mentre suona un colpo la musica scende e poi risale da sola. Quanto scende si regola in Impostazioni → Ascolto → Musica sotto i colpi.
- **Striscia della soundboard**, sopra la barra del lettore: dice cosa suona, ha il cursore "Volume soundboard" e il pulsante "Sfuma tutto".
- **Cerca suoni**: cerca e scarica suoni da Freesound dentro la soundboard. Servono le chiavi del tuo account Freesound, da chiedere una volta su freesound.org/apiv2/apply e da inserire in Impostazioni → Soundboard.

La soundboard continua anche quando cambi brano.

## Scorciatoie

I tasti non funzionano mentre scrivi in un campo di testo. L'elenco completo è anche in Impostazioni → Scorciatoie.

| Tasto | Cosa fa | Dove |
|---|---|---|
| Spazio | play / pausa | ovunque |
| M | muto sì / no | ovunque |
| Freccia su / giù | alza / abbassa il volume | ovunque |
| S | passa alla sezione successiva | ovunque |
| N | passa al brano successivo | ovunque |
| Freccia destra / sinistra | sezione dopo o prima, alla fine del giro di loop | brano in Adaptive |
| Maiuscolo + freccia destra / sinistra | sezione dopo o prima, al prossimo giro di battute | brano in Adaptive |
| 1, 2, 3 … 0, poi Q, W, E … | il suono del riquadro corrispondente, nell'ordine della griglia | pagina di una soundboard |
| Esc | sfuma tutta la soundboard in 2 secondi | ovunque, se la soundboard suona |
| Maiuscolo + Esc | ferma subito la soundboard | ovunque, se la soundboard suona |
| Doppio clic | suona il brano | elenco dei brani |
| Esc | chiude il menu del brano | elenco dei brani |

Le scorciatoie dell'editor della scheda sono in [schede](schede.md).

## Playlist e coda

- **Nuova playlist**: il "+" accanto a "Le tue playlist", oppure dal menu di un brano "Nuova playlist con questo brano".
- **Aggiungere un brano**: menu del brano → Aggiungi a playlist.
- **Togliere un brano**: dalla pagina della playlist, menu del brano → Togli da questa playlist.
- **Rinominare o eliminare** una playlist: clic destro sul suo nome nella barra a sinistra.
- **Coda**: menu del brano → Metti in coda. La pagina Coda mostra l'ordine; un clic su un titolo lo fa partire.

## Impostazioni

- **Ascolto**: l'uscita audio è quella scelta sul Mac (Centro di Controllo → Audio); se la cambi con l'app aperta, il brano riprende da dov'era sulla nuova uscita. Qui si regolano anche la dissolvenza tra brani e la musica sotto i colpi.
- **Libreria**: la cartella della musica, la cartella di schede e playlist, la dissolvenza dei salti nelle schede nuove, il registro delle schede salvate.
- **Soundboard**: soglia tra colpo e loop, volume all'avvio, chiavi di Freesound.
- **Scorciatoie**: l'elenco dei tasti.
- **Avanzate**: lo stato del motore audio e il pulsante "Riavvia motore", da usare solo se qualcosa non suona.
