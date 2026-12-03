# Bardloop

Bardloop è un'app desktop per chi fa da master nei giochi di ruolo da tavolo. Suona la musica che hai sul computer, come un normale lettore musicale. In più, un brano può diventare **adattivo**: lo dividi in sezioni (per esempio INTRO, STEALTH, BATTAGLIA, CODA), una sezione si ripete finché non ne scegli un'altra, e il cambio arriva a tempo, sulla battuta, con una dissolvenza. Come la musica dei videogiochi, ma al tavolo.

## Scarica

Scegli il file del tuo sistema. I link portano sempre all'ultima versione.

| Sistema | File |
|---|---|
| Mac con Apple Silicon (M1, M2, M3, M4…) | [Bardloop-mac-arm64.dmg](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-mac-arm64.dmg) |
| Mac con processore Intel | [Bardloop-mac-intel.dmg](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-mac-intel.dmg) |
| Windows 10 e 11, 64 bit | [Bardloop-windows-setup.exe](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-windows-setup.exe) |
| Linux 64 bit | [Bardloop-linux-x86_64.AppImage](https://github.com/DanieleAngioni97/bardloop/releases/latest/download/Bardloop-linux-x86_64.AppImage) |

**Quale Mac hai?** Menu Apple > Informazioni su questo Mac: se c'è la riga «Chip» hai Apple Silicon, se c'è «Processore» hai un Mac Intel.

Non servono altri programmi. Al primo avvio Mac e Windows avvisano che l'app non ha un certificato a pagamento: la [guida all'installazione](docs/guida/installazione.md) spiega i passi per ogni sistema, con le schermate.

## Funzioni principali

- **Libreria** come nelle app di streaming: album, artisti, brani, ricerca, preferiti, playlist e coda.
- **Modalità Plain e Adaptive**: in Plain il brano suona dritto; in Adaptive scegli la sezione e il brano la raggiunge alla battuta.
- **Editor della scheda**: forma d'onda, sezioni trascinabili, griglia delle battute, analisi automatica che propone tempo e sezioni.
- **Soundboard**: ambienti in loop, effetti, scene, un tasto per ogni suono, ricerca di suoni su Freesound.
- **Scorciatoie da tastiera** per suonare senza staccare gli occhi dal tavolo.

Il motore audio è Pure Data senza interfaccia grafica, guidato da un backend Python (FastAPI). L'interfaccia è React dentro una finestra pywebview; l'app è impacchettata con PyInstaller.

## Stato

- **macOS** (13 o successivo): disponibile, per Apple Silicon e Intel. Vedi [Scarica](#scarica).
- **Windows** (10 e 11, 64 bit): disponibile.
- **Linux** (64 bit): disponibile; l'interfaccia si apre nel browser.

Le versioni per Windows e Linux sono nuove: sono provate su GitHub Actions, non ancora su molti PC. Le segnalazioni sono benvenute, nella pagina [Issues](https://github.com/DanieleAngioni97/bardloop/issues).

## Guide

| Guida | Contenuto |
|---|---|
| [Installazione](docs/guida/installazione.md) | installare l'app su Mac, Windows e Linux, primo avvio, dove mettere la musica, installazione dai sorgenti |
| [Aggiornare](docs/guida/aggiornare.md) | come passare a una versione nuova |
| [Uso](docs/guida/uso.md) | libreria, modalità, sezioni, soundboard, scorciatoie, playlist |
| [Schede](docs/guida/schede.md) | come rendere adattivo un brano con l'editor della scheda |
| [Sviluppo](docs/sviluppo.md) | struttura del codice, comandi, test, costruzione dell'app |

## Musica e diritti

Bardloop non include musica né effetti sonori. Suoni i tuoi file audio, e sei tu responsabile di avere i diritti per usarli.

## Licenza e crediti

Bardloop è di Daniele Angioni ed è distribuito con licenza Apache-2.0: vedi [LICENSE](LICENSE). Se lo ridistribuisci, o distribuisci un lavoro derivato, conserva il file [NOTICE](NOTICE) e cita l'autore. NOTICE riporta anche i crediti di Pure Data, che è incluso nell'app.

## Per chi sviluppa

Per costruire Bardloop dai sorgenti servono macOS 13 o successivo e [Homebrew](https://brew.sh). Nel Terminale:

```sh
git clone https://github.com/DanieleAngioni97/bardloop.git
cd bardloop
make install
make installa
```

`make installa` costruisce l'app e la mette in Applicazioni. I dettagli sono nella [guida all'installazione](docs/guida/installazione.md#dai-sorgenti-per-chi-sviluppa); struttura del codice, comandi e test in [docs/sviluppo.md](docs/sviluppo.md).
