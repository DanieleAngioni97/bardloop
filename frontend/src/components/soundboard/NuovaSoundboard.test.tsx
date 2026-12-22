import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { FormNuovaSoundboard } from './NuovaSoundboard'

const html = (creo = false) =>
  renderToStaticMarkup(
    <FormNuovaSoundboard
      nome=""
      ambientazione=""
      predefinito="Soundboard 3"
      ambientazioni={['Fantasy']}
      tavole={[]}
      creo={creo}
      onNome={vi.fn()}
      onAmbientazione={vi.fn()}
      onAnnulla={vi.fn()}
      onCrea={vi.fn()}
    />,
  )

describe('FormNuovaSoundboard', () => {
  it('«Crea» è il pulsante principale, «Crea e cerca suoni» il secondario', () => {
    const m = html()
    expect(m).toMatch(/<button type="submit" class="primario"[^>]*>Crea<\/button>/)
    expect(m).toMatch(/<button type="button"[^>]*>Crea e cerca suoni<\/button>/)
    expect(m).not.toMatch(/class="primario"[^>]*>Crea e cerca suoni/)
  })

  it('dice cosa succede dopo, senza promettere la ricerca', () => {
    expect(html()).toContain('Dopo la creazione la riempi trascinando i tuoi file, oppure cercando suoni su Freesound.')
  })

  it('mentre crea i due pulsanti sono fermi', () => {
    const m = html(true)
    expect(m.match(/disabled/g)?.length).toBe(2)
  })
})
