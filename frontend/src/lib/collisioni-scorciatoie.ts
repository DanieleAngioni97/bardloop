/** Quali scorciatoie possono scontrarsi: ognuna vale in un contesto, e due tasti uguali si pestano
 * i piedi solo se i loro contesti sono attivi insieme. Lo usano il test sull'elenco unico
 * (collisioni-scorciatoie.test.ts) e la soundboard, per non dare ai riquadri i tasti del lettore. */

import { chiaveDa, eGesto, SCORCIATOIE, type ContestoVoce, type Sistema, type VoceScorciatoia } from './scorciatoie'

export type Contesto = ContestoVoce

export type Collisione = { tasto: string; contesti: [Contesto, Contesto]; fanno: [string, string] }

/** Il contesto di una voce: quello dichiarato; il lettore è sempre attivo, l'editor e la soundboard sono pagine. */
export function contestoDi(voce: VoceScorciatoia): Contesto {
  if (voce.contesto) return voce.contesto
  if (voce.soundboard) return 'soundboard'
  if (voce.comando) return 'editor'
  if (voce.azione) return 'lettore'
  if (voce.gruppo === 'soundboard') return 'soundboard'
  return voce.gruppo.startsWith('editor-') ? 'editor' : 'lettore'
}

/**
 * Due contesti possono essere attivi nello stesso momento? Il lettore sempre; l'editor e la
 * soundboard no: la soundboard riceve i tasti solo se l'editor è chiuso (`paginaSoundboard` in App.tsx,
 * controllato dal test).
 */
export function attiviInsieme(a: Contesto, b: Contesto): boolean {
  return !((a === 'editor' && b === 'soundboard') || (a === 'soundboard' && b === 'editor'))
}

/** Sovrapposizioni volute: lo stesso tasto in due contesti attivi insieme, con il perché. */
const VOLUTE: { tasto: string; contesti: [Contesto, Contesto]; perche: string }[] = [
  // nell'editor N crea una sezione e passa davanti al «brano successivo» del lettore (scorciatoie.ts)
  { tasto: 'n', contesti: ['lettore', 'editor'], perche: "nell'editor i suoi tasti vengono prima di quelli del lettore" },
  // nell'editor Mod+S salva la scheda e passa davanti allo shuffle del lettore (stessa precedenza di N)
  { tasto: 'cmd+s', contesti: ['lettore', 'editor'], perche: "nell'editor i suoi tasti vengono prima di quelli del lettore" },
  { tasto: 'ctrl+s', contesti: ['lettore', 'editor'], perche: "nell'editor i suoi tasti vengono prima di quelli del lettore" },
]

const ORDINE_MODIFICATORI = ['ctrl', 'cmd', 'alt', 'maiusc']

/**
 * Come si scrive un tasto per confrontarlo con gli altri: minuscolo, `Mod` sciolto in Cmd (Mac) o Ctrl
 * (altrove), modificatori in ordine fisso e il tasto per ultimo. `Mod+Z` e `Ctrl+Z` fuori dal Mac sono lo
 * stesso tasto, come `Alt+Maiusc+X` e `Maiusc+Alt+X`.
 */
export function normalizzaTasto(combinazione: string, sistema: Sistema): string {
  const pezzi = combinazione.toLowerCase().split('+')
  const tasto = pezzi.pop() ?? ''
  const modificatori = pezzi.map((m) => (m === 'mod' ? (sistema === 'mac' ? 'cmd' : 'ctrl') : m))
  modificatori.sort((a, b) => ORDINE_MODIFICATORI.indexOf(a) - ORDINE_MODIFICATORI.indexOf(b))
  return [...modificatori, tasto].join('+')
}

/**
 * Un menu aperto con il fuoco prende i suoi tasti prima di ogni pagina: frecce, Home, Fine, Invio, Spazio ed
 * Esc sono suoi, e nemmeno Esc sfuma i suoni (`inUnMenu` in App.tsx, controllato dal test). Un tasto del menu
 * uguale a uno di una pagina non è quindi una collisione; due cose diverse sullo stesso tasto *dentro* il menu sì.
 */
const delMenuControPagina = (a: Contesto, b: Contesto) => (a === 'menu') !== (b === 'menu')

const voluta = (tasto: string, a: Contesto, b: Contesto) =>
  delMenuControPagina(a, b) ||
  VOLUTE.some((v) => v.tasto === tasto && ((v.contesti[0] === a && v.contesti[1] === b) || (v.contesti[0] === b && v.contesti[1] === a)))

type Uso = { tasto: string; contesto: Contesto; fa: string; adaptive?: boolean }

/** Una voce solo per l'adaptive e una solo per gli altri brani non sono mai attive insieme. */
const brani = (a: Uso, b: Uso) => a.adaptive === undefined || b.adaptive === undefined || a.adaptive === b.adaptive

/** I tasti da tastiera di una voce, scritti in minuscolo; i gesti e i riquadri (che hanno i loro tasti) restano fuori. */
const tastiDa = (v: VoceScorciatoia) =>
  v.tasti
    .filter((c) => c.split('+').every((t) => !eGesto(t) && (['Mod', 'Ctrl', 'Alt', 'Maiusc'].includes(t) || chiaveDa(t) !== null)))


/**
 * I tasti che fanno due cose in contesti attivi insieme; `tastiRiquadri` sono quelli dati ai riquadri della
 * soundboard. Il confronto vale per ogni sistema in `sistemi` (di fabbrica Mac e non Mac): `Mod` è Cmd sul
 * Mac e Ctrl altrove, e una collisione che c'è in uno solo dei due si trova lo stesso.
 */
export function trovaCollisioni(
  voci: VoceScorciatoia[],
  tastiRiquadri: readonly string[],
  sistemi: readonly Sistema[] = ['mac', 'altro'],
): Collisione[] {
  const trovate = new Map<string, Collisione>()
  for (const sistema of sistemi) {
    const usi: Uso[] = voci.flatMap((v) =>
      tastiDa(v).map((tasto) => ({
        tasto: normalizzaTasto(tasto, sistema),
        contesto: contestoDi(v),
        fa: v.azione ?? v.comando ?? v.soundboard ?? v.id ?? v.descrizione,
        adaptive: v.adaptive,
      })),
    )
    // un riquadro suona anche con Maiuscolo premuto
    for (const t of tastiRiquadri) {
      for (const tasto of [t, `maiusc+${t}`]) usi.push({ tasto, contesto: 'soundboard', fa: `riquadro ${t}` })
    }
    usi.forEach((a, i) => {
      for (const b of usi.slice(i + 1)) {
        if (a.tasto !== b.tasto || a.fa === b.fa) continue
        if (!attiviInsieme(a.contesto, b.contesto) || voluta(a.tasto, a.contesto, b.contesto) || !brani(a, b)) continue
        trovate.set(`${a.tasto}|${a.contesto}|${b.contesto}|${a.fa}|${b.fa}`, {
          tasto: a.tasto,
          contesti: [a.contesto, b.contesto],
          fanno: [a.fa, b.fa],
        })
      }
    })
  }
  return [...trovate.values()]
}

/** I tasti singoli del lettore (minuscoli), che i riquadri della soundboard non possono prendere. */
export function tastiDelLettore(): Set<string> {
  const tasti = SCORCIATOIE.filter((v) => contestoDi(v) === 'lettore').flatMap((v) =>
    v.tasti.flatMap((c) => {
      const pezzi = c.split('+')
      const solo = pezzi.length === 1 || (pezzi.length === 2 && pezzi[0] === 'Maiusc')
      const chiave = solo ? chiaveDa(pezzi[pezzi.length - 1]) : null
      return chiave && [...chiave].length === 1 && /[\p{L}\p{N}]/u.test(chiave) ? [chiave.toLowerCase()] : []
    }),
  )
  return new Set(tasti)
}
