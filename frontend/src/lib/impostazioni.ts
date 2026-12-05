import type { Modifica } from '../api'

/** Le sezioni della pagina Impostazioni, nell'ordine in cui compaiono: l'indice le elenca così. */
export const SEZIONI_IMPOSTAZIONI = [
  { id: 'imp-ascolto', nome: 'Ascolto' },
  { id: 'imp-libreria', nome: 'Libreria' },
  { id: 'imp-soundboard', nome: 'Soundboard' },
  { id: 'imp-temi', nome: 'Temi' },
  { id: 'imp-scorciatoie', nome: 'Scorciatoie' },
  { id: 'imp-avanzate', nome: 'Avanzate' },
  { id: 'imp-diagnostica', nome: 'Diagnostica del motore' },
] as const

/** Una riga per il registro chiuso: quanti salvataggi e l'ultimo. */
export function riassuntoRegistro(registro: Modifica[]): string {
  if (registro.length === 0) return 'Nessuna scheda salvata finora'
  const ultima = registro.reduce((a, b) => (Date.parse(b.quando) > Date.parse(a.quando) ? b : a))
  const quanti = registro.length === 1 ? '1 salvataggio' : `${registro.length} salvataggi`
  return `${quanti}; l'ultimo: «${ultima.dopo.titolo}», ${new Date(ultima.quando).toLocaleString('it-IT')}`
}

/** Dove si sceglie l'uscita audio, secondo il sistema: il motore usa quella predefinita. */
export function uscitaAudio(userAgent: string): { valore: string; nota: string } {
  if (/Windows/.test(userAgent)) {
    return {
      valore: 'Quella predefinita di Windows',
      nota:
        "Si sceglie dall'icona dell'altoparlante nella barra delle applicazioni. Se la cambi con l'app aperta " +
        'e non senti più niente, premi Riavvia motore in Avanzate.',
    }
  }
  if (/Macintosh|Mac OS X/.test(userAgent)) {
    return {
      valore: 'Quella scelta sul Mac',
      nota:
        "Si sceglie da Centro di Controllo → Audio. Se la cambi con l'app aperta, il motore passa da solo " +
        "alla nuova uscita e il brano riprende da dov'era.",
    }
  }
  return {
    valore: 'Quella predefinita del sistema',
    nota: "Si sceglie dalle impostazioni audio del sistema. Se la cambi con l'app aperta, il motore passa da solo alla nuova uscita.",
  }
}
