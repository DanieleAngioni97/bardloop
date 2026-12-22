import { describe, expect, it } from 'vitest'
import { secondiAlCambio } from './attesa'

describe('secondiAlCambio', () => {
  it('conta i secondi dalla posizione al confine della battuta', () => {
    expect(secondiAlCambio({ sezione: 2, al_secondo: 20.5 }, 19.0)).toBeCloseTo(1.5)
  })

  it('non va sotto zero e non ha valore finché il motore non indica il confine', () => {
    expect(secondiAlCambio({ sezione: 2, al_secondo: 20.5 }, 21.0)).toBe(0)
    expect(secondiAlCambio({ sezione: 2, al_secondo: null }, 1.0)).toBeNull()
    expect(secondiAlCambio(null, 1.0)).toBeNull()
  })
})
