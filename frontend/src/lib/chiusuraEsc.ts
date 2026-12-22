/** Le cose che Esc deve chiudere: i pannelli a tutta finestra e, senza blocco, modalità come «Modifica» di una playlist. */
type Chiusura = { chiudi: () => void; bloccaTasti: boolean }
const aperti: Chiusura[] = []

/**
 * Un pannello aperto si registra qui: finché c'è, Esc chiude lui (quello in cima, se sono più
 * d'uno) invece di sfumare i suoni. Restituisce la funzione che lo toglie alla chiusura.
 * Un pannello a tutta finestra ferma anche i tasti dei riquadri; una modalità che non copre la pagina
 * (`bloccaTasti: false`) prende solo Esc e lascia le scorciatoie come sono.
 */
export function registraChiusuraEsc(chiudi: () => void, opzioni: { bloccaTasti?: boolean } = {}): () => void {
  const voce = { chiudi, bloccaTasti: opzioni.bloccaTasti ?? true }
  aperti.push(voce)
  return () => {
    const i = aperti.lastIndexOf(voce)
    if (i >= 0) aperti.splice(i, 1)
  }
}

/** Chiude il pannello in cima; falso se non ce n'è nessuno, e Esc fa ciò che faceva prima. */
export function chiudiConEsc(): boolean {
  const voce = aperti[aperti.length - 1]
  if (!voce) return false
  voce.chiudi()
  return true
}

/** C'è un pannello a tutta finestra aperto: i tasti dei riquadri della soundboard non suonano sotto di lui. */
export function pannelloAperto(): boolean {
  return aperti.some((v) => v.bloccaTasti)
}
