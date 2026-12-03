# Le schede

## Che cos'è una scheda

Una **scheda** è il file che rende adattivo un brano. Contiene tre cose:

- **la griglia**: dove cadono le battute, ricavata dal tempo (BPM) e dalla posizione della prima battuta;
- **le sezioni**: i tratti del brano con un nome, per esempio INTRO, STEALTH, BATTAGLIA, CODA;
- **le dissolvenze**: quanto durano i passaggi morbidi tra una sezione e l'altra.

Un brano senza scheda suona solo in Plain. Con la scheda puoi passarlo in Adaptive e scegliere le sezioni (vedi [uso](uso.md)).

## Aprire l'editor

Dal menu "⋯" di un brano scegli **Crea scheda adaptive** (o **Modifica scheda adaptive**, se la scheda c'è già). Una scheda nuova ha una sola sezione, INTRO, che parte da 0:00, e la fine (END) in fondo al brano.

## Il modo più rapido

1. **Premi Analizza** e aspetta qualche secondo. L'analisi propone la griglia e le sezioni dall'audio. È una bozza: l'orecchio decide.
2. **Controlla la griglia**: accendi il metronomo (l'icona a destra della griglia), clicca sulla forma d'onda e premi "Ascolta dal cursore". Il clic deve cadere sui colpi della musica.
3. **Sistema le sezioni**: trascina i segnaposti dove cambia la musica.
4. **Premi Salva** (o Cmd+S).

## L'editor, parte per parte

### Forma d'onda e cursore

- **Forma d'onda**: il volume del brano nel tempo, come indizio visivo di dove cambia la musica.
- **Cursore**: un clic sulla forma d'onda lo sposta. "Ascolta dal cursore" fa partire il brano da lì.
- **Doppio clic**: sposta il cursore; se il brano suona o è in pausa, la musica salta lì.
- **Zoom**: i pulsanti Avvicina e Allontana.

### Segnaposti e sezioni

Un **segnaposto** è una linea con un nome sulla forma d'onda: segna dove comincia una sezione. Una **sezione** va da un segnaposto al successivo.

- **Spostare**: trascina il segnaposto. Se l'aggancio è attivo (l'icona della calamita), si aggancia alla battuta più vicina; tieni premuto Maiuscolo per sospenderlo.
- **Aggiungere**: il pulsante "Nuova sezione al cursore", oppure il tasto N.
- **Rinominare**: Invio o doppio clic sul nome; oppure scrivi nella tabella delle sezioni.
- **Eliminare**: Canc, oppure il cestino nella tabella. Il tratto passa alla sezione precedente.

La **tabella delle sezioni**, sotto la forma d'onda, ha per ogni sezione:

| Colonna | Cosa contiene |
|---|---|
| Sezione | il nome |
| Inizio | in secondi e in battute |
| Pre-sezione | l'interruttore e l'inizio della pre-sezione (sotto) |
| A fine sezione | **si ripete** oppure **prosegue** |
| Azioni | avanzate, ascolta da dove si entra, elimina |

### La griglia

- **Griglia**: l'interruttore che la accende. Un brano senza tempo regolare può farne a meno: i cambi avvengono subito, con la dissolvenza.
- **s al primo uno**: dove cade il primo battito forte del brano.
- **Frecce della griglia**: spostano tutta la griglia di un movimento (un battito) o di una battuta. Servono per i brani che partono in levare.
- **L'uno è qui**: il battito più vicino alla testina (o al cursore, da fermo) diventa il primo della battuta.
- **×2 e ÷2**: tempo doppio o metà, se l'analisi ha preso il battito alla velocità sbagliata.
- **Linee di battuta**: nella striscia dei numeri in fondo alla forma d'onda puoi trascinare una battuta; con Alt si sposta solo lei.

### Marcatori di tempo

Se il tempo cambia a metà brano, servono più **marcatori di tempo**. Ognuno è un rombo sulla striscia delle battute e vale dalla sua battuta fino al marcatore dopo.

- **Scegliere un marcatore**: clic sul rombo. Il pannello "Dalla battuta …" mostra BPM, battiti per battuta e l'interruttore **graduale** (il tempo cresce o cala per gradi fino al marcatore dopo).
- **Aggiungere**: "+ Marcatore", sulla battuta del cursore.
- **Togliere**: "Togli", oppure doppio clic sul rombo. Il primo marcatore resta sempre.
- **Punti da controllare**: dopo l'analisi, dei segnetti sulla forma d'onda indicano dove l'analisi è incerta. I tasti punto (.) e virgola (,) portano il cursore al punto dopo o prima.
- **Analizzare un tratto**: trascina su un punto vuoto della forma d'onda per selezionare un tratto, poi "Analizza questo tratto". Cambiano solo i marcatori lì. "BPM dal tratto" calcola il tempo se inizio e fine del tratto sono due battiti forti.

### Dissolvenze e giro del brano

In alto, per tutto il brano:

- **netto / dissolvenza**: come si entra in un'altra sezione. Netto è un cambio secco sulla battuta, senza click; dissolvenza sfuma per i millisecondi scritti accanto (1000 di fabbrica).
- **Dissolvenza del loop**: la sfumatura nel punto in cui una sezione ricomincia (30 ms di fabbrica), perché la giunzione non si senta.
- **giro ogni N battute**: i cambi di sezione aspettano ogni N battute, contate dall'inizio della sezione che suona.

### Transizione e giro per sezione

L'icona **avanzate** (due cursori) su una riga della tabella apre il pannello di quella sezione:

- **Transizione**: "come il brano", "netta" o "dissolvenza" con una durata sua. Vale per l'entrata nella sezione e per il punto del suo loop.
- **Giro**: quello del brano, oppure un numero di battute solo per questa sezione.

L'icona resta evidenziata quando la sezione ha una transizione o un giro suoi.

### Salvare e annullare

- **Salva** o Cmd+S. Accanto al titolo, "non salvata" indica modifiche in sospeso.
- **Cmd+Z** annulla, **Cmd+Maiuscolo+Z** ripete. L'icona dell'orologio apre il registro delle modifiche: un clic su una riga torna a quel punto.
- **Annulla modifiche** torna alla scheda salvata.
- Se chiudi la finestra o cambi pagina con modifiche non salvate, Bardloop chiede conferma.

## Le regole delle sezioni

Queste regole decidono cosa succede in Adaptive.

- **Fine di una sezione**: una sezione finisce dove comincia la successiva, oppure dove comincia la pre-sezione della successiva.
- **A fine sezione**: una sezione in **si ripete** (loop) torna al suo inizio; una sezione in **prosegue** passa nella successiva. Esempio: INTRO prosegue in STEALTH, e STEALTH si ripete.
- **Pre-sezione**: un tratto facoltativo prima di una sezione, per esempio un crescendo di qualche secondo. Si sente solo quando si **entra** nella sezione da un'altra; il loop della sezione non la ripete. Appartiene alla sezione di arrivo, e il loop della sezione prima non la suona mai.
- **Entrare in una sezione**: alla battuta (o al giro) successiva il brano salta all'inizio della pre-sezione, se c'è, altrimenti all'inizio della sezione, con la dissolvenza.
- **Richiesta in attesa**: dal clic al salto il pulsante resta in attesa; una scelta nuova sostituisce la precedente.
- **Senza griglia**: i cambi avvengono subito, con la dissolvenza.
- **Corpo vuoto**: se una pre-sezione copre tutta la sezione precedente, quella sezione non ha più niente da ripetere. L'editor la segnala con "corpo vuoto" e la sezione non va in loop.
- **Dissolvenze a potenza costante**: durante una dissolvenza il volume percepito non cala a metà.

## Dove si salvano

| Come usi Bardloop | Cartella delle schede |
|---|---|
| App installata | `~/Library/Application Support/Lettore Adattivo/schede/` |
| Dai sorgenti | `schede/` nella cartella del progetto |

La cartella si cambia in Impostazioni → Libreria → Schede e playlist; accanto alle schede stanno anche playlist, preferiti e il registro dei salvataggi (`registro/registro.jsonl`). Nella cartella del progetto, git ne conserva la storia.

Il nome del file viene dal percorso del brano nella libreria: minuscole, e ogni gruppo di caratteri che non sono lettere o cifre diventa un trattino. `Album/01 - Notte al porto.mp3` diventa `album-01-notte-al-porto.json`. Se sposti o rinomini un file audio, alla scansione successiva Bardloop riconosce il brano da dimensione, durata e titolo, e la scheda lo segue.

Una bozza si può creare anche dal Terminale, dalla cartella del progetto: `uv run lettore analizza <file>` la mostra, con `--salva` la salva in `schede/`, e con `--forza` sostituisce una scheda esistente.

## Il formato, in breve

Una scheda è un file JSON:

```json
{
  "versione_formato": 2,
  "file": "Album/01 - Notte al porto.mp3",
  "titolo": "Notte al porto",
  "durata_s": 240.0,
  "fine_s": 240.0,
  "griglia": {
    "prima_battuta_s": 0.5,
    "marcatori": [
      {"battuta": 0, "bpm": 120.0, "battiti": 4, "graduale": false}
    ]
  },
  "dissolvenze_ms": {"salto": 1000, "loop": 30},
  "giro_battute": 1,
  "sezioni": [
    {"nome": "INTRO", "inizio_s": 0.0, "pre_s": null, "a_fine": "prosegui"},
    {"nome": "STEALTH", "inizio_s": 16.5, "pre_s": null, "a_fine": "loop"},
    {"nome": "BATTAGLIA", "inizio_s": 64.5, "pre_s": 60.5, "a_fine": "loop", "dissolvenza_ms": 0}
  ]
}
```

| Campo | Significato |
|---|---|
| `file`, `titolo`, `durata_s` | il brano, con il percorso relativo alla libreria |
| `fine_s` | il segnaposto END: di solito la fine del brano, spostabile per tagliare la coda |
| `griglia` | prima battuta in secondi e marcatori di tempo; `null` per un brano senza tempo regolare |
| `marcatori` | almeno uno, il primo sulla battuta 0; `battiti` è la metrica, `graduale` fa crescere il tempo fino al marcatore dopo |
| `dissolvenze_ms` | salto tra sezioni e giunzione del loop, in millisecondi |
| `giro_battute` | ogni quante battute un cambio può avvenire |
| `sezioni` | in ordine: nome, inizio, inizio della pre-sezione (o `null`), `loop` o `prosegui` |
| `giro_battute`, `dissolvenza_ms` di una sezione | facoltativi: se mancano vale il valore del brano; `0` ms è un cambio netto |

Le posizioni sono in secondi, anche per i brani senza griglia. I nomi delle sezioni devono essere diversi tra loro, ed END è riservato alla fine del brano.
