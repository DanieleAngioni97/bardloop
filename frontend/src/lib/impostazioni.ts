import type { Modifica } from '../api'

/** Le sezioni della pagina Impostazioni, nell'ordine in cui compaiono: l'indice le elenca così. */
export const SEZIONI_IMPOSTAZIONI = [
  { id: 'imp-ascolto', nome: 'Ascolto' },
  { id: 'imp-libreria', nome: 'Libreria' },
  { id: 'imp-soundboard', nome: 'Soundboard' },
  { id: 'imp-scorciatoie', nome: 'Scorciatoie' },
  { id: 'imp-avanzate', nome: 'Avanzate' },
] as const

/** Una riga per il registro chiuso: quanti salvataggi e l'ultimo. */
export function riassuntoRegistro(registro: Modifica[]): string {
  if (registro.length === 0) return 'Nessuna scheda salvata finora'
  const ultima = registro.reduce((a, b) => (Date.parse(b.quando) > Date.parse(a.quando) ? b : a))
  const quanti = registro.length === 1 ? '1 salvataggio' : `${registro.length} salvataggi`
  return `${quanti}; l'ultimo: «${ultima.dopo.titolo}», ${new Date(ultima.quando).toLocaleString('it-IT')}`
}
