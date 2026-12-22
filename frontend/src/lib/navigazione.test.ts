import { describe, expect, it } from 'vitest'
import { esitoEditor, indietro, inizio, PAGINA_SCORCIATOIE_EDITOR, vai } from './navigazione'

describe('PAGINA_SCORCIATOIE_EDITOR', () => {
  it('è la pagina Impostazioni sul gruppo dell\'editor', () => {
    expect(PAGINA_SCORCIATOIE_EDITOR).toEqual({ tipo: 'impostazioni', gruppo: 'editor-onda' })
  })

  it('è una pagina a sé nella cronologia, diversa da Impostazioni aperta dalla barra laterale', () => {
    const n = vai(inizio({ tipo: 'impostazioni' }), PAGINA_SCORCIATOIE_EDITOR)
    expect(n.pagine).toHaveLength(2)
    expect(vai(n, PAGINA_SCORCIATOIE_EDITOR)).toBe(n)
  })
})

describe('esitoEditor', () => {
  // l'editor si apre sopra la pagina 0; l'icona delle scorciatoie porta in Impostazioni (pagina 1)
  const dallEditor = vai(inizio({ tipo: 'album' }), PAGINA_SCORCIATOIE_EDITOR)

  it('con l\'editor in vista ogni cambio di pagina lo lascia (e chiede conferma se non è salvato)', () => {
    expect(esitoEditor(null, vai(inizio({ tipo: 'album' }), { tipo: 'brani' }))).toBe('lascia')
  })

  it('tornando indietro alla pagina da cui l\'editor era partito, l\'editor riprende', () => {
    expect(esitoEditor(0, indietro(dallEditor))).toBe('riprendi')
  })

  it('andando altrove l\'editor sospeso si lascia', () => {
    expect(esitoEditor(0, vai(dallEditor, { tipo: 'coda' }))).toBe('lascia')
    expect(esitoEditor(0, dallEditor)).toBe('lascia')
  })
})
