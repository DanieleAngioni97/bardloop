import { describe, expect, it } from 'vitest'
import { prossimaRipetizione, testiRipetizione, type Ripeti } from './ripeti'

describe('prossimaRipetizione', () => {
  it('gira come Spotify e Tidal: spenta, coda, brano, di nuovo spenta', () => {
    expect(prossimaRipetizione('off')).toBe('queue')
    expect(prossimaRipetizione('queue')).toBe('track')
    expect(prossimaRipetizione('track')).toBe('off')
  })

  it('tre clic riportano al punto di partenza', () => {
    const giro = (m: Ripeti) => prossimaRipetizione(prossimaRipetizione(prossimaRipetizione(m)))
    expect(giro('off')).toBe('off')
    expect(giro('queue')).toBe('queue')
    expect(giro('track')).toBe('track')
  })
})

describe('testiRipetizione', () => {
  it("dice com'è adesso e cosa farà il prossimo clic", () => {
    expect(testiRipetizione('off')).toEqual({ stato: 'Ripetizione spenta', clic: 'Ripeti la coda' })
    expect(testiRipetizione('queue')).toEqual({ stato: 'Ripeti la coda', clic: 'Ripeti il brano' })
    expect(testiRipetizione('track')).toEqual({ stato: 'Ripeti il brano', clic: 'Non ripetere' })
  })
})
