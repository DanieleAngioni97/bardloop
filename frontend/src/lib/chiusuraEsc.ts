/** I pannelli a tutta finestra che Esc deve chiudere. */
const aperti: (() => void)[] = []

/**
 * Un pannello aperto si registra qui: finché c'è, Esc chiude lui (quello in cima, se sono più
 * d'uno) invece di sfumare i suoni. Restituisce la funzione che lo toglie alla chiusura.
 */
export function registraChiusuraEsc(chiudi: () => void): () => void {
  aperti.push(chiudi)
  return () => {
    const i = aperti.lastIndexOf(chiudi)
    if (i >= 0) aperti.splice(i, 1)
  }
}

/** Chiude il pannello in cima; falso se non ce n'è nessuno, e Esc fa ciò che faceva prima. */
export function chiudiConEsc(): boolean {
  const chiudi = aperti[aperti.length - 1]
  if (!chiudi) return false
  chiudi()
  return true
}

/** C'è un pannello a tutta finestra aperto: i tasti dei riquadri della soundboard non suonano sotto di lui. */
export function pannelloAperto(): boolean {
  return aperti.length > 0
}
