import { describe, expect, it } from 'vitest'
import type { Clic } from '../api'
import { clicSeEditorNonAttivo, clicUscendoDallEditor } from './clic-editor'

const clic = (acceso: boolean): Clic => ({ acceso, volume: 0.6, suono: 'hihat' })

describe('clicUscendoDallEditor', () => {
  it('con il clic acceso chiede di spegnerlo, senza toccare volume e suono', () => {
    expect(clicUscendoDallEditor(clic(true))).toEqual({ acceso: false })
  })

  it('con il clic già spento non manda niente', () => {
    expect(clicUscendoDallEditor(clic(false))).toBeNull()
  })

  it('senza stato del lettore non manda niente', () => {
    expect(clicUscendoDallEditor(null)).toBeNull()
  })
})

describe('clicSeEditorNonAttivo', () => {
  it('con l\'editor in vista non tocca il clic', () => {
    expect(clicSeEditorNonAttivo(true, clic(true))).toBeNull()
  })

  it('con l\'editor nascosto e il clic acceso chiede di spegnerlo', () => {
    expect(clicSeEditorNonAttivo(false, clic(true))).toEqual({ acceso: false })
  })

  it('con l\'editor nascosto e il clic spento (o senza stato) non manda niente', () => {
    expect(clicSeEditorNonAttivo(false, clic(false))).toBeNull()
    expect(clicSeEditorNonAttivo(false, null)).toBeNull()
  })
})
