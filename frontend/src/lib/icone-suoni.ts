/** Aspetto dei riquadri della soundboard: icone del set incluso, ricerca in italiano, tavolozza. */
import type { CSSProperties } from 'react'
import { ELENCO_ICONE, type VoceIcona } from '../assets/icone-suoni/elenco'

export type { VoceIcona }

/** Le chiavi sono quelle del server (`colore` del suono); il colore vero è il token CSS `--suono-<chiave>`. */
export const COLORI_SUONO = [
  { chiave: 'rosso', nome: 'Rosso' },
  { chiave: 'arancio', nome: 'Arancio' },
  { chiave: 'giallo', nome: 'Giallo' },
  { chiave: 'verde', nome: 'Verde' },
  { chiave: 'azzurro', nome: 'Azzurro' },
  { chiave: 'blu', nome: 'Blu' },
  { chiave: 'viola', nome: 'Viola' },
  { chiave: 'rosa', nome: 'Rosa' },
] as const

export type ColoreSuono = (typeof COLORI_SUONO)[number]['chiave']

/** Il colore di un suono per il CSS (`--suono`), dal token del tema `--suono-<chiave>`. */
export const stileColore = (colore: string | null | undefined): CSSProperties | undefined =>
  colore ? ({ '--suono': `var(--suono-${colore})` } as CSSProperties) : undefined

// i file restano separati nel pacchetto (vite.config.ts): si scaricano solo quando si vedono
const URL_ICONE = import.meta.glob<string>('../assets/icone-suoni/*.svg', {
  eager: true,
  query: '?url',
  import: 'default',
})

const PER_ID = new Map(ELENCO_ICONE.map((v) => [v.id, v]))

export const iconaPerId = (id: string | null | undefined): VoceIcona | undefined => (id ? PER_ID.get(id) : undefined)

export const urlIcona = (id: string | null | undefined): string | undefined =>
  iconaPerId(id) && URL_ICONE[`../assets/icone-suoni/${id}.svg`]

/**
 * Cosa mostra il gettone di un suono: l'immagine (se non è quella che non si è caricata), altrimenti
 * l'icona; `null` se non c'è niente da mostrare. La usano insieme il gettone e il riquadro, così
 * il riquadro non riserva il posto di un gettone che poi non disegna.
 */
export function contenutoGettone(
  suono: { icona?: string | null; immagine?: string | null },
  rotta: string | null,
): { immagine: string | null; icona: string | null } | null {
  const immagine = suono.immagine && suono.immagine !== rotta ? suono.immagine : null
  const icona = immagine ? null : (urlIcona(suono.icona) ?? null)
  return immagine || icona ? { immagine, icona } : null
}

/** Minuscole, senza accenti né punteggiatura, divise in parole. */
const parole = (testo: string): string[] =>
  testo
    .toLowerCase()
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .split(/[^a-z0-9]+/)
    .filter(Boolean)

/** «lupi» trova «lupo», «nuvole» trova «nuvola»: dalle 4 lettere in su conta la radice (senza la vocale finale). */
const radice = (parola: string) => (parola.length >= 4 ? parola.replace(/[aeiou]$/, '') : parola)

type Indice = { voce: VoceIcona; nome: string[]; chiavi: string[] }

const INDICE: Indice[] = ELENCO_ICONE.map((voce) => ({
  voce,
  nome: parole(voce.nome),
  chiavi: [...new Set([...parole(voce.nome), ...voce.parole.flatMap(parole)])],
}))

/** Quanto una parola cercata somiglia a un'icona: 0 = per niente. */
function punti(cercata: string, voce: Indice): number {
  const r = radice(cercata)
  if (voce.nome.includes(cercata)) return 4
  if (voce.chiavi.includes(cercata)) return 3
  if (voce.nome.some((p) => p.startsWith(r))) return 2
  return voce.chiavi.some((p) => p.startsWith(r)) ? 1 : 0
}

/** Le icone che hanno tutte le parole cercate, le più vicine prima; senza testo, tutto il set. */
export function cercaIcone(testo: string): VoceIcona[] {
  const cercate = parole(testo)
  if (!cercate.length) return ELENCO_ICONE
  return INDICE.map((voce) => {
    const p = cercate.map((c) => punti(c, voce))
    return { voce: voce.voce, punti: p.includes(0) ? 0 : p.reduce((a, b) => a + b, 0) }
  })
    .filter((x) => x.punti > 0)
    .sort((a, b) => b.punti - a.punti)
    .map((x) => x.voce)
}

/** Le icone che il nome di un suono nomina («Lupi nel bosco» → lupo, bosco), al massimo sei. Solo un suggerimento. */
export function suggerisciIcone(nome: string): VoceIcona[] {
  const trovate = parole(nome)
    .filter((p) => p.length >= 4)
    .flatMap((p) =>
      INDICE.map((voce) => ({ voce: voce.voce, punti: punti(p, voce) }))
        .filter((x) => x.punti >= 2 || (x.punti === 1 && p.length >= 5))
        .sort((a, b) => b.punti - a.punti),
    )
  return [...new Set(trovate.map((x) => x.voce))].slice(0, 6)
}
