// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ImpostazioniAudio, OpzioniAudio } from '../lib/audio-pd'
import { VistaAudioPd } from './AudioPd'

const OPZIONI: OpzioniAudio = {
  api: [{ id: 'predefinita', nome: 'Predefinita (PortAudio)' }],
  frequenze_hz: [22050, 32000, 44100, 48000, 88200, 96000],
  qualita: [
    { id: 'alta', nome: 'Alta', frequenza_hz: 48000, buffer_ms: 25 },
    { id: 'normale', nome: 'Normale', frequenza_hz: 32000, buffer_ms: 50 },
    { id: 'bassa', nome: 'Bassa', frequenza_hz: 22050, buffer_ms: 80 },
  ],
  predefiniti: { api_audio: 'predefinita', qualita: 'bassa', frequenza_hz: 22050, buffer_ms: 80 },
}

const SCELTE: ImpostazioniAudio = { api_audio: 'predefinita', qualita: 'bassa', frequenza_hz: 96000, buffer_ms: 120 }

let radice: Root
let contenitore: HTMLElement

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  contenitore = document.createElement('div')
  document.body.appendChild(contenitore)
  radice = createRoot(contenitore)
})

afterEach(async () => {
  await act(async () => radice.unmount())
  contenitore.remove()
})

function scegli(select: HTMLSelectElement, valore: string) {
  act(() => {
    select.value = valore
    select.dispatchEvent(new Event('change', { bubbles: true }))
  })
}

describe('selettore Qualità', () => {
  const disegna = (onCambia: (b: ImpostazioniAudio) => void) =>
    act(() =>
      radice.render(
        <VistaAudioPd
          opzioni={OPZIONI}
          salvato={SCELTE}
          bozza={SCELTE}
          inCorso={false}
          errore={null}
          erroreMotore={null}
          avvisoFrequenza={null}
          valoriLetti
          onCambia={onCambia}
          onApplica={() => {}}
          onRipristina={() => {}}
        />,
      ),
    )
  const selettore = (nome: string) => contenitore.querySelector<HTMLSelectElement>(`select[aria-label="${nome}"]`)!

  it('cambiare livello toglie gli scavalcamenti di frequenza e buffer', () => {
    const onCambia = vi.fn()
    disegna(onCambia)
    scegli(selettore('Qualità'), 'normale')
    expect(onCambia).toHaveBeenCalledWith({
      api_audio: 'predefinita',
      qualita: 'normale',
      frequenza_hz: null,
      buffer_ms: null,
    })
  })

  it('scegliere «Automatica» nella frequenza torna al valore del livello', () => {
    const onCambia = vi.fn()
    disegna(onCambia)
    scegli(selettore('Frequenza'), 'automatica')
    expect(onCambia).toHaveBeenCalledWith({ ...SCELTE, frequenza_hz: null })
  })

  it('scegliere una frequenza la fissa', () => {
    const onCambia = vi.fn()
    disegna(onCambia)
    scegli(selettore('Frequenza'), '32000')
    expect(onCambia).toHaveBeenCalledWith({ ...SCELTE, frequenza_hz: 32000 })
  })
})
