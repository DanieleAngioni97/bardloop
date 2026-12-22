# Bardloop

**La colonna sonora del tuo tavolo da gioco segue la scena, come nei videogiochi.**

> **Codice consultabile, non open source.** Puoi leggere il codice e usare l'app gratis per uso personale; copiarlo o riusarlo richiede il permesso dell'autore. Vedi [LICENSE](LICENSE).

Bardloop è un'app per chi fa da master nei giochi di ruolo. Suona la musica che hai sul computer. Quando i giocatori estraggono le spade, premi un pulsante: la musica passa alla battaglia **a tempo, sulla battuta, con una dissolvenza**. Nessun silenzio imbarazzante, nessun salto brusco.

![Bardloop mentre suona un brano adattivo: in basso la barra del lettore, sopra la striscia con le sezioni del brano](docs/guida/immagini/hero.png)

## 🎼 Come funziona

Dividi un brano in **sezioni**. Una sezione si ripete finché non ne scegli un'altra. Quando la scegli, il brano la raggiunge all'inizio della battuta successiva, sfumando.

```mermaid
flowchart LR
    A["INTRO"] --> B["ESPLORAZIONE"]
    B -- "si ripete" --> B
    B -- "clic su BATTAGLIA:<br/>cambio sulla battuta,<br/>con dissolvenza" --> C["BATTAGLIA"]
    C -- "si ripete" --> C
    C -- "clic su CODA" --> D["CODA"]
```

Per esempio: l'INTRO prosegue da sola nell'ESPLORAZIONE, che gira in loop mentre il gruppo cerca la strada. Scoppia lo scontro, clicchi BATTAGLIA, e la musica cambia senza perdere il tempo.

## ⬇️ Distribuzione

Scarica Bardloop dalla [pagina ufficiale](https://danieleangioni97.github.io/bardloop/): Mac con chip Apple, e Windows in beta. L'app ti avvisa da sola quando esce una versione nuova.

## ✨ Cosa fa

- **Una libreria come nelle app di streaming**: album, artisti, brani, ricerca, preferiti, playlist e coda.
- **Due modalità di ascolto**: in **Plain** il brano suona dritto; in **Adaptive** scegli la sezione e il brano la raggiunge alla battuta.
- **Un editor per preparare i brani**: vedi la forma d'onda, trascini le sezioni, e l'analisi automatica propone tempo e sezioni da sola.
- **Una soundboard** che suona sopra la musica: ambienti in loop, effetti, scene, un tasto fisso per ogni suono, una griglia da riordinare trascinando, Annulla per ogni modifica, ricerca di suoni su Freesound.
- **Scorciatoie da tastiera**, per suonare senza staccare gli occhi dal tavolo.

![L'editor della scheda: la forma d'onda di un brano divisa in sezioni colorate, con la griglia delle battute](docs/guida/immagini/editor-scheda.png)

![Una soundboard: riquadri di suoni d'ambiente ed effetti, ognuno con il suo tasto](docs/guida/immagini/soundboard.png)

## 📖 Guide

| Guida | Cosa trovi |
|---|---|
| [Installare](docs/guida/installazione.md) | dal download al primo brano, la cartella della musica, cosa fare se non parte o non si sente |
| [Usare Bardloop](docs/guida/uso.md) | libreria, sezioni, soundboard, scorciatoie, playlist |
| [Preparare un brano adattivo](docs/guida/schede.md) | l'editor della scheda, passo per passo |
| [Aggiornare](docs/guida/aggiornare.md) | passare a una versione nuova senza perdere niente |

## 🎵 Musica e diritti

Bardloop **non include musica né effetti sonori**. Suoni i tuoi file audio, e sei tu responsabile di avere i diritti per usarli.

## Licenza

Bardloop è di Daniele Angioni, tutti i diritti riservati: vedi [LICENSE](LICENSE). Il codice si può leggere, ma non copiare né riusare senza permesso; l'app si può usare gratis per uso personale. Chi usa Bardloop è responsabile di avere i diritti sui file audio che carica. Le versioni uscite prima dell'8 dicembre 2026 restano con licenza Apache-2.0. Il file [NOTICE](NOTICE) riporta le licenze dei componenti di terze parti, tra cui Pure Data, incluso nell'app.

## Per chi sviluppa

Struttura del codice, comandi, test e costruzione dell'app sono in [docs/sviluppo.md](docs/sviluppo.md).
