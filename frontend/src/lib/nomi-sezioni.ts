import type { Scheda } from './editor'

const ALFABETO = 26

/** A, B, …, Z, AA, AB, …: come le colonne di un foglio di calcolo (0 = A). */
function lettere(n: number): string {
  let nome = ''
  for (let k = n + 1; k > 0; k = Math.floor((k - 1) / ALFABETO)) nome = String.fromCharCode(65 + ((k - 1) % ALFABETO)) + nome
  return nome
}

/** I nomi standard di `quante` sezioni: INTRO, poi A, B, …, Z, AA, AB, … (END è il segnaposto della fine, non una sezione). */
export function nomiStandard(quante: number): string[] {
  return Array.from({ length: quante }, (_, i) => (i === 0 ? 'INTRO' : lettere(i - 1)))
}

/** La scheda con le sezioni, in ordine di inizio, coi nomi standard; la stessa scheda se i nomi sono già quelli. */
export function rinominaStandard(scheda: Scheda): Scheda {
  const nomi = nomiStandard(scheda.sezioni.length)
  if (scheda.sezioni.every((s, i) => s.nome === nomi[i])) return scheda
  return { ...scheda, sezioni: scheda.sezioni.map((s, i) => ({ ...s, nome: nomi[i] })) }
}
