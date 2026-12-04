/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { anteprimaDaCss, TEMI } from './temi'

describe('colori di anteprima di riserva', () => {
  // i pallini dell'elenco usano i colori del file del tema; quelli del registro valgono solo finché
  // il file non è letto (o se non li dichiara): non devono divergere
  const cartella = new URL('../temi/', import.meta.url)
  const conFile = TEMI.filter((t) => t.id !== 'base' && t.id !== 'personale')

  for (const tema of conFile) {
    it(`${tema.id}: il registro ha gli stessi --notte, --ciano e --ambra del suo file`, () => {
      const css = readFileSync(new URL(`${tema.id}.css`, cartella), 'utf8')
      const dalFile = anteprimaDaCss(css, tema.id)
      expect(dalFile, `${tema.id}.css deve dichiarare i tre colori in esadecimale`).not.toBeNull()
      expect(tema.anteprima).toEqual(dalFile)
    })
  }

  it('base: il registro ha i colori di index.css', () => {
    const css = readFileSync(new URL('../index.css', import.meta.url), 'utf8')
    const blocco = /:where\(:root\)\s*\{([^}]*)\}/.exec(css)![1]
    const colore = (nome: string) => new RegExp(`${nome}:\\s*(#[0-9a-f]{6})`).exec(blocco)![1]
    expect(TEMI.find((t) => t.id === 'base')!.anteprima).toEqual([colore('--notte'), colore('--ciano'), colore('--ambra')])
  })
})
