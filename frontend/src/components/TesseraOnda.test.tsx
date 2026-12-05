import { renderToStaticMarkup } from 'react-dom/server'
import { beforeEach, describe, expect, it, vi } from 'vitest'

// il disegno su canvas non si può eseguire senza un browser: qui si controlla solo QUANDO viene pianificato
const { effetto, effettoLayout } = vi.hoisted(() => ({ effetto: vi.fn(), effettoLayout: vi.fn() }))
vi.mock('react', async (importa) => ({
  ...(await importa<typeof import('react')>()),
  useEffect: effetto,
  useLayoutEffect: effettoLayout,
}))

import { TesseraOnda } from './TesseraOnda'

describe('TesseraOnda', () => {
  beforeEach(() => {
    effetto.mockClear()
    effettoLayout.mockClear()
  })

  it('disegna prima che il browser dipinga: reimpostare la larghezza del canvas lo svuota, e un frame vuoto sfarfalla', () => {
    renderToStaticMarkup(
      <TesseraOnda
        indice={0}
        larghezzaTotale={1000}
        altezza={120}
        picchi={[0.5, 0.5]}
        puntiAlSecondo={1}
        pixelAlSecondo={20}
        segni={[]}
        tema={0}
      />,
    )
    expect(effettoLayout).toHaveBeenCalledTimes(1)
    expect(effetto).not.toHaveBeenCalled()
  })
})
