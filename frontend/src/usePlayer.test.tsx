// @vitest-environment jsdom
import { act, useEffect } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import type { StatoLettore } from './api'
import type { Scheda } from './lib/editor'
import { sezioneCheSuona } from './lib/editor'
import { creaPlayerStore, type PlayerStore } from './lib/player-store'
import { PlayerStoreContesto, useDallaPosizione, usePosizione } from './usePlayer'

const scheda = {
  durata_s: 60,
  fine_s: 60,
  sezioni: [
    { nome: 'INTRO', inizio_s: 0, pre_s: null, a_fine: 'loop' },
    { nome: 'VERSE', inizio_s: 10, pre_s: null, a_fine: 'loop' },
  ],
} as unknown as Scheda

const messaggio = (extra: Partial<StatoLettore> = {}) =>
  ({ trasporto: 'suona', brano: { id: 'a' }, posizione_s: 0, sezioni: [], ...extra }) as unknown as StatoLettore

let radice: Root
let contenitore: HTMLElement
let store: PlayerStore
const disegni = { editor: 0, testina: 0 }

/** Come l'editor: si ridisegna solo quando cambia la sezione che suona; dentro, la testina segue la posizione. */
function Editor() {
  useEffect(() => {
    disegni.editor += 1
  })
  const suona = useDallaPosizione((p) =>
    sezioneCheSuona({ brano: { id: 'a' }, trasporto: store.stato()?.trasporto ?? 'fermo', posizione_s: p }, 'a', scheda),
  )
  return (
    <div>
      <output id="suona">{String(suona)}</output>
      <Testina />
    </div>
  )
}

function Testina() {
  useEffect(() => {
    disegni.testina += 1
  })
  return <output id="testina">{usePosizione().toFixed(2)}</output>
}

const manda = (m: StatoLettore) => act(() => store.applica(m))
const dentro = (id: string) => contenitore.querySelector(`#${id}`)?.textContent

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  store = creaPlayerStore()
  disegni.editor = 0
  disegni.testina = 0
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
})

describe('posizione e sezione che suona nell\'editor', () => {
  it('la testina segue ogni messaggio, la sezione che suona cambia solo entrando in un\'altra', async () => {
    store.applica(messaggio({ posizione_s: 1 }))
    await act(async () =>
      radice.render(
        <PlayerStoreContesto.Provider value={store}>
          <Editor />
        </PlayerStoreContesto.Provider>,
      ),
    )
    expect(dentro('suona')).toBe('0')
    const primaDelloEditor = disegni.editor
    for (let i = 1; i <= 30; i++) await manda(messaggio({ posizione_s: 1 + i * 0.1 }))
    expect(dentro('testina')).toBe('4.00')
    expect(dentro('suona')).toBe('0')
    expect(disegni.editor).toBe(primaDelloEditor)
    expect(disegni.testina).toBeGreaterThan(30)

    await manda(messaggio({ posizione_s: 10.5 }))
    expect(dentro('suona')).toBe('1')
    await manda(messaggio({ posizione_s: 60 }))
    expect(dentro('suona')).toBe('fine')
  })

  it('da fermo non evidenzia nessuna sezione, anche se la posizione cambia', async () => {
    store.applica(messaggio({ trasporto: 'fermo', posizione_s: 12 }))
    await act(async () =>
      radice.render(
        <PlayerStoreContesto.Provider value={store}>
          <Editor />
        </PlayerStoreContesto.Provider>,
      ),
    )
    expect(dentro('suona')).toBe('null')
  })
})
