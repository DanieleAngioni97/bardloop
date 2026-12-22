/** L'elenco delle soundboard: miniature, nomi doppi, duplicare e rimettere una soundboard eliminata. */
import { suoniInOrdine, type Soundboard } from './soundboard'

/** Quanti riquadri mostra la miniatura (3 × 3). */
export const CELLE_MINIATURA = 9

/** Una cella della miniatura: il colore e l'icona (id del set) di un suono; `null` = cella vuota. */
export type CellaMiniatura = { colore: string | null; icona: string | null } | null

/** I primi nove suoni come nella griglia della pagina, poi celle vuote: la miniatura è la soundboard in piccolo. */
export function miniatura(tavola: Soundboard): CellaMiniatura[] {
  const suoni = suoniInOrdine(tavola).slice(0, CELLE_MINIATURA)
  return Array.from({ length: CELLE_MINIATURA }, (_, i) =>
    suoni[i] ? { colore: suoni[i].colore ?? null, icona: suoni[i].icona ?? null } : null,
  )
}

type Nomi = Pick<Soundboard, 'id' | 'nome'>[]

const chiave = (nome: string) => nome.trim().toLocaleLowerCase('it')

/** Il nome è già di un'altra soundboard (`escludi` è quella che si sta rinominando). Vuoto: mai doppio. */
export function nomeDoppio(nome: string, tavole: Nomi, escludi?: string): boolean {
  const k = chiave(nome)
  return k !== '' && tavole.some((t) => t.id !== escludi && chiave(t.nome) === k)
}

/** Il nome così com'è se è libero, altrimenti col primo numero libero: «Taverna» → «Taverna 2». */
export function nomeLibero(nome: string, tavole: Nomi): string {
  const base = nome.trim().replace(/\s+\d+$/, '') || nome.trim()
  if (!nomeDoppio(nome, tavole)) return nome.trim()
  for (let n = 2; ; n++) {
    const candidato = `${base} ${n}`
    if (!nomeDoppio(candidato, tavole)) return candidato
  }
}

/** Il nome di un duplicato: «Cripta copia», poi «Cripta copia 2». */
export function nomeCopia(nome: string, tavole: Nomi): string {
  return nomeLibero(`${nome.trim()} copia`, tavole)
}

/** Quello che serve del provider delle soundboard per creare e salvare. */
export type CreaESalva = {
  crea: (dati: { nome: string; ambientazione?: string }) => Promise<Soundboard>
  salva: (tavola: Soundboard) => void
}

/** Il server assegna l'id a ogni soundboard nuova: i dati si scrivono sotto quello. */
async function creaConDati(sb: CreaESalva, tavola: Soundboard): Promise<Soundboard> {
  const nuova = await sb.crea({ nome: tavola.nome, ambientazione: tavola.ambientazione ?? undefined })
  const completa = { ...tavola, id: nuova.id }
  sb.salva(completa)
  return completa
}

/** Rimette al suo posto una soundboard appena eliminata (Annulla): stessa POST + PUT della creazione. */
export const rimettiTavola = creaConDati

/** Una soundboard nuova con suoni e scene di `tavola`, e il nome della copia. */
export const duplicaTavola = (sb: CreaESalva, tavola: Soundboard, tavole: Nomi): Promise<Soundboard> =>
  creaConDati(sb, { ...tavola, nome: nomeCopia(tavola.nome, tavole) })
