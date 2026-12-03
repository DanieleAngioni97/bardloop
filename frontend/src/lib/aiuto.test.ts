import { describe, expect, it } from 'vitest'
import { fraseAiuto, SCORCIATOIE_EDITOR, ZONE_AIUTO } from './aiuto'

describe('riga di aiuto dell\'editor', () => {
  it('ha una frase per ogni zona dell\'onda e della lista', () => {
    for (const zona of ZONE_AIUTO) expect(fraseAiuto(zona).length).toBeGreaterThan(10)
  })

  it('su un segnaposto spiega come spostarlo, rinominarlo ed eliminarlo', () => {
    const frase = fraseAiuto('segnaposto')
    expect(frase).toMatch(/[Tt]rascina/)
    expect(frase).toMatch(/Invio|doppio clic/)
    expect(frase).toMatch(/Canc/)
  })

  it('fuori da ogni zona ricorda il pannello delle scorciatoie', () => {
    expect(fraseAiuto(null)).toMatch(/\?/)
  })
})

describe('pannello ?', () => {
  it('elenca le scorciatoie dell\'editor e quelle valide ovunque', () => {
    const dove = new Set(SCORCIATOIE_EDITOR.map((s) => s.dove))
    expect(dove).toEqual(new Set(['Editor della scheda', 'Ovunque']))
    expect(SCORCIATOIE_EDITOR.some((s) => s.comando === 'N')).toBe(true)
  })

  it('mette prima quelle dell\'editor e toglie quelle globali che l\'editor sostituisce', () => {
    expect(SCORCIATOIE_EDITOR[0].dove).toBe('Editor della scheda')
    const n = SCORCIATOIE_EDITOR.filter((s) => s.comando === 'N')
    expect(n.map((s) => s.descrizione)).toEqual(['Nuova sezione al cursore'])
  })
})
