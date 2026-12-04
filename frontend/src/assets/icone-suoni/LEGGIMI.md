# Icone dei suoni

192 icone di [game-icons.net](https://game-icons.net) (repository [game-icons/icons](https://github.com/game-icons/icons)), scelte per i suoni da gioco di ruolo. Licenza [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/): testo originale in [license.txt](license.txt), autori in `elenco.ts` (`AUTORI_ICONE`) e nel file NOTICE del progetto.

- **Modifica**: dall'originale è tolto il quadrato nero di sfondo (`<path d="M0 0h512v512H0z"/>`) e il riempimento bianco, così l'icona fa da maschera CSS e prende il colore del tema. Il disegno è invariato.
- **Nome del file**: lo stesso del repository (`lorc/cannon.svg` → `cannon.svg`); è il valore di `icona` nel JSON del suono, quindi non si rinomina.
- **Aggiungere un'icona**: scarica l'SVG dal repository in una cartella temporanea, togli sfondo e `fill="#fff"`, controlla che contenga solo `<path>`, copialo qui e aggiungi la riga in `elenco.ts` con nome e parole in italiano. Se l'autore è nuovo, aggiungilo ad `AUTORI_ICONE` e a NOTICE.
