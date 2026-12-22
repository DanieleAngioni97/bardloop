import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { RigaAiuto } from './RigaAiuto'

describe('RigaAiuto', () => {
  it('mostra la frase', () => {
    expect(renderToStaticMarkup(<RigaAiuto frase="Trascina una linea di battuta" />)).toContain(
      'Trascina una linea di battuta',
    )
  })

  it('lascia passare il mouse: appiccicata in basso e sempre alta due righe, senza questo copre la striscia delle battute', () => {
    const html = renderToStaticMarkup(<RigaAiuto frase="x" />)
    expect(html).toContain('pointer-events:none')
  })
})
