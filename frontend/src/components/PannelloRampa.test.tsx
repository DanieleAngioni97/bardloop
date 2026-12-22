import { isValidElement, type ReactElement, type ReactNode } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { fissa, inizioBattuta, type Griglia } from '../lib/tempo'
import { PannelloRampa, VistaRampa } from './PannelloRampa'

type Elemento = ReactElement<{ onClick?: () => void; disabled?: boolean; children?: ReactNode }>

/** Il pulsante col testo dato, cercato nell'albero degli elementi (la vista è una funzione pura). */
function pulsante(nodo: ReactNode, testo: string): Elemento | null {
  if (Array.isArray(nodo)) {
    for (const figlio of nodo) {
      const trovato = pulsante(figlio, testo)
      if (trovato) return trovato
    }
    return null
  }
  if (!isValidElement(nodo)) return null
  const el = nodo as Elemento
  if (el.type === 'button' && renderToStaticMarkup(<>{el.props.children}</>) === testo) return el
  return pulsante(el.props.children, testo)
}

describe('VistaRampa', () => {
  const props = (extra: Partial<Parameters<typeof VistaRampa>[0]> = {}) => ({
    bpmArrivo: '120',
    errore: null,
    onBpmArrivo: vi.fn(),
    onApplica: vi.fn(),
    ...extra,
  })

  it('mostra il campo del BPM di arrivo, precompilato, e il pulsante Rampa', () => {
    const markup = renderToStaticMarkup(<VistaRampa {...props()} />)
    expect(markup).toMatch(/<input[^>]*aria-label="BPM di arrivo"[^>]*value="120"/)
    expect(markup).toContain('>Rampa</button>')
    expect(markup).not.toContain('role="status"')
  })

  it('Rampa chiama onApplica', () => {
    const p = props()
    pulsante(VistaRampa(p), 'Rampa')?.props.onClick?.()
    expect(p.onApplica).toHaveBeenCalledTimes(1)
  })

  it('con un errore lo scrive in una regione annunciata e il pulsante è spento', () => {
    const el = VistaRampa(props({ bpmArrivo: '400', errore: 'Il BPM di partenza verrebbe -161,5' }))
    expect(renderToStaticMarkup(<>{el}</>)).toMatch(/role="status"[^>]*>Il BPM di partenza verrebbe -161,5</)
    expect(pulsante(el, 'Rampa')?.props.disabled).toBe(true)
  })
})

describe('PannelloRampa', () => {
  // 120 BPM dalla battuta 0 a 0,5 s; dalla battuta 60 a 100 BPM
  const base = fissa(120, 0.5, 4)
  const g: Griglia = { ...base, marcatori: [...base.marcatori, { battuta: 60, bpm: 100, battiti: 4, graduale: false }] }
  const da = inizioBattuta(g, 45)
  const a = inizioBattuta(g, 61)
  const html = (extra: Partial<Parameters<typeof PannelloRampa>[0]> = {}) =>
    renderToStaticMarkup(<PannelloRampa griglia={g} tratto={{ da, a }} battute={16} onApplica={vi.fn()} {...extra} />)

  it("precompila il BPM di arrivo con quello che c'è dopo il tratto", () => {
    // la battuta 61 sta nel tratto a 100 BPM
    expect(html()).toMatch(/aria-label="BPM di arrivo"[^>]*value="100"/)
  })

  it('un tratto che si può fare non mostra nessun messaggio', () => {
    expect(html()).not.toContain('role="status"')
  })

  it('un tratto che darebbe un BPM di partenza impossibile lo dice, con il BPM di arrivo massimo', () => {
    // 16 battute da 4 battiti in 3 s: la somma è 2560 BPM; arrivando a 100 si partirebbe da 2460
    const markup = html({ tratto: { da, a: da + 3 } })
    expect(markup).toContain('role="status"')
    expect(markup).toContain('il BPM di partenza verrebbe 2460')
    expect(markup).toMatch(/<button[^>]*disabled[^>]*>Rampa<\/button>/)
  })
})
