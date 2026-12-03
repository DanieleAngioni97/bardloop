# Bardloop

Bardloop è un'app desktop per chi fa da master nei giochi di ruolo da tavolo. Suona la musica che hai sul computer, come un normale lettore musicale. In più, un brano può diventare **adattivo**: lo dividi in sezioni (per esempio INTRO, STEALTH, BATTAGLIA, CODA), una sezione si ripete finché non ne scegli un'altra, e il cambio arriva a tempo, sulla battuta, con una dissolvenza. Come la musica dei videogiochi, ma al tavolo.

## Funzioni principali

- **Libreria** come nelle app di streaming: album, artisti, brani, ricerca, preferiti, playlist e coda.
- **Modalità Plain e Adaptive**: in Plain il brano suona dritto; in Adaptive scegli la sezione e il brano la raggiunge alla battuta.
- **Editor della scheda**: forma d'onda, sezioni trascinabili, griglia delle battute, analisi automatica che propone tempo e sezioni.
- **Soundboard**: ambienti in loop, effetti, scene, un tasto per ogni suono, ricerca di suoni su Freesound.
- **Scorciatoie da tastiera** per suonare senza staccare gli occhi dal tavolo.

Il motore audio è Pure Data senza interfaccia grafica, guidato da un backend Python (FastAPI). L'interfaccia è React dentro una finestra pywebview; l'app è impacchettata con PyInstaller.

## Stato

- **macOS** (13 o successivo): funziona. **Windows**: in arrivo.
- **App pronta da scaricare**: arriverà con le release. Per ora si installa dai sorgenti.

## Installazione rapida

Servono macOS 13 o successivo e [Homebrew](https://brew.sh). Nel Terminale:

```sh
git clone https://github.com/DanieleAngioni97/bardloop.git
cd bardloop
make install
make installa
```

`make installa` costruisce l'app e la mette in Applicazioni. La guida completa, con il primo avvio, è in [docs/guida/installazione.md](docs/guida/installazione.md).

## Guide

| Guida | Contenuto |
|---|---|
| [Installazione](docs/guida/installazione.md) | requisiti, installazione passo per passo, primo avvio, dove mettere la musica |
| [Aggiornare](docs/guida/aggiornare.md) | come si aggiorna oggi e cosa arriverà |
| [Uso](docs/guida/uso.md) | libreria, modalità, sezioni, soundboard, scorciatoie, playlist |
| [Schede](docs/guida/schede.md) | come rendere adattivo un brano con l'editor della scheda |
| [Sviluppo](docs/sviluppo.md) | struttura del codice, comandi, test, costruzione dell'app |

## Musica e diritti

Bardloop non include musica né effetti sonori. Suoni i tuoi file audio, e sei tu responsabile di avere i diritti per usarli.

## Licenza e crediti

Bardloop è di Daniele Angioni ed è distribuito con licenza Apache-2.0: vedi [LICENSE](LICENSE). Se lo ridistribuisci, o distribuisci un lavoro derivato, conserva il file [NOTICE](NOTICE) e cita l'autore. NOTICE riporta anche i crediti di Pure Data, che si installa a parte.
