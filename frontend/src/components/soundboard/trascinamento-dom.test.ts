import { describe, expect, it } from 'vitest'
import { passoDiScorrimento } from './trascinamento-dom'

describe('scorrimento automatico durante il trascinamento', () => {
  it('lontano dai bordi non scorre', () => {
    expect(passoDiScorrimento(400, 100, 800)).toBe(0)
  })

  it('vicino al bordo alto scorre in su, più forte più si avvicina', () => {
    expect(passoDiScorrimento(130, 100, 800)).toBeLessThan(0)
    expect(passoDiScorrimento(110, 100, 800)).toBeLessThan(passoDiScorrimento(150, 100, 800))
  })

  it('vicino al bordo basso scorre in giù', () => {
    expect(passoDiScorrimento(780, 100, 800)).toBeGreaterThan(0)
  })

  it('oltre il bordo il passo non cresce più', () => {
    expect(passoDiScorrimento(-500, 100, 800)).toBe(passoDiScorrimento(100, 100, 800))
    expect(passoDiScorrimento(5000, 100, 800)).toBe(passoDiScorrimento(800, 100, 800))
  })
})
