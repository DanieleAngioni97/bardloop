import { describe, expect, it } from 'vitest'
import { ultimaRichiesta } from './ultima-richiesta'

function differita<T>() {
  let risolvi!: (v: T) => void
  let rifiuta!: (e: Error) => void
  const promessa = new Promise<T>((ok, ko) => {
    risolvi = ok
    rifiuta = ko
  })
  return { promessa, risolvi, rifiuta }
}

function registro() {
  const eventi: string[] = []
  return {
    eventi,
    esiti: {
      riuscita: (v: string) => eventi.push(`ok:${v}`),
      fallita: (e: Error) => eventi.push(`ko:${e.message}`),
      finita: () => eventi.push('finita'),
    },
  }
}

describe('ultimaRichiesta', () => {
  it("una risposta vecchia che arriva dopo la nuova non la sovrascrive e non spegne l'attesa", async () => {
    const ultima = ultimaRichiesta()
    const { eventi, esiti } = registro()
    const prima = differita<string>()
    const seconda = differita<string>()
    const p1 = ultima.leggi(() => prima.promessa, esiti)
    const p2 = ultima.leggi(() => seconda.promessa, esiti)
    seconda.risolvi('nuova')
    await p2
    prima.risolvi('vecchia')
    await p1
    expect(eventi).toEqual(['ok:nuova', 'finita'])
  })

  it("una risposta vecchia che arriva prima della nuova non fa spegnere l'attesa", async () => {
    const ultima = ultimaRichiesta()
    const { eventi, esiti } = registro()
    const prima = differita<string>()
    const seconda = differita<string>()
    const p1 = ultima.leggi(() => prima.promessa, esiti)
    const p2 = ultima.leggi(() => seconda.promessa, esiti)
    prima.risolvi('vecchia')
    await p1
    expect(eventi).toEqual([])
    seconda.risolvi('nuova')
    await p2
    expect(eventi).toEqual(['ok:nuova', 'finita'])
  })

  it("un errore dell'ultima richiesta arriva, quello di una vecchia no", async () => {
    const ultima = ultimaRichiesta()
    const { eventi, esiti } = registro()
    const prima = differita<string>()
    const seconda = differita<string>()
    const p1 = ultima.leggi(() => prima.promessa, esiti)
    const p2 = ultima.leggi(() => seconda.promessa, esiti)
    prima.rifiuta(new Error('vecchio'))
    seconda.rifiuta(new Error('nuovo'))
    await Promise.all([p1, p2])
    expect(eventi).toEqual(['ko:nuovo', 'finita'])
  })

  it('dopo annulla nessuna risposta in volo viene applicata', async () => {
    const ultima = ultimaRichiesta()
    const { eventi, esiti } = registro()
    const d = differita<string>()
    const p = ultima.leggi(() => d.promessa, esiti)
    ultima.annulla()
    d.risolvi('tardiva')
    await p
    expect(eventi).toEqual([])
  })

  it('una sola richiesta: esito e fine arrivano', async () => {
    const ultima = ultimaRichiesta()
    const { eventi, esiti } = registro()
    await ultima.leggi(() => Promise.resolve('x'), esiti)
    expect(eventi).toEqual(['ok:x', 'finita'])
  })
})
