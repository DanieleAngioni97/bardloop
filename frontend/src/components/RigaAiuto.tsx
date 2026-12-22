/**
 * La riga di stato dell'editor: dice cosa fa il punto sotto il mouse. Sta appiccicata in basso e
 * alta sempre due righe, quindi a certe altezze della finestra copre il fondo della striscia delle
 * battute: il mouse la attraversa, così la striscia si prende su tutta la sua altezza.
 */
export function RigaAiuto({ frase }: { frase: string }) {
  return (
    <p className="riga-aiuto" aria-live="off" style={{ pointerEvents: 'none' }}>
      {frase}
    </p>
  )
}
