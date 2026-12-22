import { describe, expect, it } from 'vitest'
import { coloreMedio } from './colore'

describe('coloreMedio', () => {
  it('fa la media dei pixel', () => {
    expect(coloreMedio(new Uint8ClampedArray([100, 0, 0, 255, 0, 0, 100, 255]))).toBe('rgb(50, 0, 50)')
  })

  it('scurisce le copertine chiare', () => {
    expect(coloreMedio(new Uint8ClampedArray([255, 255, 255, 255]))).toBe('rgb(110, 110, 110)')
  })

  it('senza pixel restituisce il colore dell\'asfalto', () => {
    expect(coloreMedio(new Uint8ClampedArray())).toBe('rgb(35, 38, 58)')
  })
})
