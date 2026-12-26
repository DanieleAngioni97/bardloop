import { describe, expect, it } from 'vitest'
import { type Ascolto, statoBox } from './anteprima'

const fermo: Ascolto = { brano: null, sezione: null, inAttesa: null, passaggio: null }
const suonaA: Ascolto = { brano: 'a', sezione: 1, inAttesa: null, passaggio: null }

describe('statoBox', () => {
  it('da fermo nessun box è acceso', () => {
    expect(statoBox(fermo, 'a', 1)).toBeNull()
  })

  it('accende di ciano la sezione che suona, solo nel brano che suona', () => {
    expect(statoBox(suonaA, 'a', 1)).toBe('corrente')
    expect(statoBox(suonaA, 'a', 2)).toBeNull()
    expect(statoBox(suonaA, 'b', 1)).toBeNull()
  })

  it('mette in ambra la sezione di un altro brano in attesa del passaggio', () => {
    const ascolto = { ...suonaA, passaggio: { brano: 'b', sezione: 2, caricato: false, titolo: 'B', nome_sezione: 'C', al_secondo: null } }
    expect(statoBox(ascolto, 'b', 2)).toBe('in-attesa')
    expect(statoBox(ascolto, 'b', 1)).toBeNull()
    expect(statoBox(ascolto, 'a', 1)).toBe('corrente')
  })

  it('mette in ambra anche un salto in attesa nel brano che suona', () => {
    expect(statoBox({ ...suonaA, inAttesa: 3 }, 'a', 3)).toBe('in-attesa')
  })
})
