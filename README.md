# Bardloop

**La colonna sonora del tuo tavolo da gioco segue la scena, come nei videogiochi.**

> **Nuovo su Bardloop?** Il [manuale](https://danieleangioni97.github.io/bardloop/manuale/) ti accompagna passo per passo, con brevi video: dall'installazione al primo brano, fino a preparare la musica adattiva per la tua prossima sessione.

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

## ⬇️ Scarica

| Sistema | Download |
|---|---|
| 🪟 **Windows** 10 e 11, 64 bit | [**Bardloop-windows-setup.exe**](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-windows-setup.exe) |
| 🍎 **Mac** Apple Silicon (M1, M2, M3, M4…) | [**Bardloop-mac-arm64.dmg**](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-mac-arm64.dmg) |
| 🍎 **Mac** Intel | in arrivo; intanto puoi [installarla dai sorgenti](docs/guida/installazione.md#installa-dai-sorgenti-per-chi-sviluppa) |
| 🐧 **Linux** | in arrivo |

Non servono altri programmi. La prima volta Windows e macOS chiedono di confermare che vuoi aprire l'app: la guida ti porta passo per passo fino al primo brano, [su Windows](docs/guida/installazione.md#installa-su-windows) e [su Mac](docs/guida/installazione.md#installa-su-mac).

Tutte le versioni sono nella [pagina delle release](https://github.com/DanieleAngioni97/bardloop/releases).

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

Hai trovato un problema o hai un'idea? Scrivila nella pagina [Issues](https://github.com/DanieleAngioni97/bardloop/issues).

## 🎵 Musica e diritti

Bardloop **non include musica né effetti sonori**. Suoni i tuoi file audio, e sei tu responsabile di avere i diritti per usarli.

## Licenza

Bardloop è di Daniele Angioni, con licenza Apache-2.0: vedi [LICENSE](LICENSE). Se la ridistribuisci, conserva il file [NOTICE](NOTICE), che riporta anche i crediti di Pure Data, incluso nell'app.

## Per chi sviluppa

Struttura del codice, comandi, test e costruzione dell'app sono in [docs/sviluppo.md](docs/sviluppo.md).
