import type { Passaggio } from '../api'

/** Quel che serve all'anteprima delle sezioni per sapere che cosa suona e che cosa aspetta. */
export type Ascolto = {
  brano: string | null
  sezione: number | null
  inAttesa: number | null
  passaggio: Passaggio | null
}

/** Stessi significati della barra del lettore: ciano = adesso, ambra = in attesa della battuta. */
export function statoBox(ascolto: Ascolto, brano: string, indice: number): 'corrente' | 'in-attesa' | null {
  const { passaggio } = ascolto
  if (passaggio?.brano === brano && passaggio.sezione === indice) return 'in-attesa'
  if (ascolto.brano !== brano) return null
  if (ascolto.inAttesa === indice) return 'in-attesa'
  return ascolto.sezione === indice ? 'corrente' : null
}
