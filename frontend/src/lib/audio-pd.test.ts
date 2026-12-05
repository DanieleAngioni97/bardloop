import { describe, expect, it } from 'vitest'
import {
  audioDiFabbrica,
  audioSalvato,
  audioUguale,
  avvisoFrequenza,
  avvisoPesoFrequenza,
  memoriaPdMb,
  ATTESA_AVVIO_MS,
  ATTESA_DOPO_RIAVVIO_MS,
  bufferValido,
  MAX_ATTESE_AVVIO,
  dopoApplicazione,
  type OpzioniAudio,
  type StatoMotore,
} from './audio-pd'
import type { Diagnostica } from './diagnostica'
import { PREDEFINITI_DI_FABBRICA } from './predefiniti'

const OPZIONI: OpzioniAudio = {
  api: [
    { id: 'predefinita', nome: 'Predefinita (PortAudio)' },
    { id: 'mmio', nome: 'MMIO (Windows classico)' },
  ],
  frequenze_hz: [44100, 48000, 88200, 96000],
  predefiniti: { api_audio: 'predefinita', frequenza_hz: 48000, buffer_ms: 80 },
}

const DIAGNOSTICA = { frequenza_hz: 48000, frequenza_vera_hz: 48000 } as Diagnostica

describe('audioSalvato', () => {
  it('prende dai predefiniti solo API, frequenza e buffer', () => {
    const p = { ...PREDEFINITI_DI_FABBRICA, api_audio: 'mmio' as const, frequenza_hz: 96000 as const, buffer_ms: 120 }
    expect(audioSalvato(p)).toEqual({ api_audio: 'mmio', frequenza_hz: 96000, buffer_ms: 120 })
  })
})

describe('audioDiFabbrica', () => {
  it('è la predefinita del sistema, alla frequenza di sempre e col buffer automatico', () => {
    expect(audioDiFabbrica(OPZIONI)).toEqual({ api_audio: 'predefinita', frequenza_hz: 48000, buffer_ms: null })
  })
})

describe('audioUguale', () => {
  const base = { api_audio: 'predefinita', frequenza_hz: 48000, buffer_ms: null } as const
  it('confronta i tre valori', () => {
    expect(audioUguale(base, { ...base })).toBe(true)
    expect(audioUguale(base, { ...base, api_audio: 'mmio' })).toBe(false)
    expect(audioUguale(base, { ...base, frequenza_hz: 44100 })).toBe(false)
    expect(audioUguale(base, { ...base, buffer_ms: 80 })).toBe(false)
  })
})

describe('bufferValido', () => {
  it('accetta gli interi da 10 a 500 ms', () => {
    for (const ms of [10, 80, 500]) expect(bufferValido(ms)).toBe(true)
  })
  it('rifiuta il resto', () => {
    for (const ms of [9, 501, 0, -5, 25.5, Number.NaN]) expect(bufferValido(ms)).toBe(false)
  })
})

describe('avvisoFrequenza', () => {
  it('tace se Pd riporta la frequenza chiesta', () => {
    expect(avvisoFrequenza(DIAGNOSTICA)).toBeNull()
  })
  it('tace finché Pd non ha detto la sua', () => {
    expect(avvisoFrequenza({ ...DIAGNOSTICA, frequenza_vera_hz: null })).toBeNull()
  })
  it("dice le due frequenze se Pd ne riporta un'altra", () => {
    const avviso = avvisoFrequenza({ ...DIAGNOSTICA, frequenza_vera_hz: 44100 })
    expect(avviso).toContain('48000')
    expect(avviso).toContain('44100')
  })
})

describe('memoriaPdMb', () => {
  it('2 deck x 300 s x frequenza x 2 canali x 8 byte', () => {
    expect(memoriaPdMb(48000)).toBeCloseTo(460.8, 1)
    expect(memoriaPdMb(96000)).toBeCloseTo(921.6, 1)
  })
})

describe('avvisoPesoFrequenza', () => {
  it('tace a 44100 e 48000', () => {
    expect(avvisoPesoFrequenza(44100)).toBeNull()
    expect(avvisoPesoFrequenza(48000)).toBeNull()
  })
  it('a 96000 dice 900 MB di memoria, il doppio su disco e cosa scegliere', () => {
    expect(avvisoPesoFrequenza(96000)).toBe(
      'A 96000 Hz Pd usa circa 900 MB di memoria e i brani convertiti occupano il doppio su disco. Su un PC lento meglio 44100 o 48000.',
    )
  })
  it('a 88200 calcola dalla frequenza: 850 MB e quasi il doppio', () => {
    const avviso = avvisoPesoFrequenza(88200)
    expect(avviso).toContain('A 88200 Hz Pd usa circa 850 MB di memoria')
    expect(avviso).toContain('quasi il doppio su disco')
  })
  it('oltre 96000 cresce con la frequenza', () => {
    const avviso = avvisoPesoFrequenza(192000)
    expect(avviso).toContain('circa 1850 MB')
    expect(avviso).toContain('il quadruplo su disco')
  })
})

describe('dopoApplicazione', () => {
  const prova = (stato: () => StatoMotore, vivo: () => boolean = () => true) => {
    const eventi: string[] = []
    const fatto = dopoApplicazione({
      motore: stato,
      aggiorna: async () => {
        eventi.push('leggi')
      },
      avviso: (t) => eventi.push(`avviso:${t}`),
      attendi: async (ms) => {
        eventi.push(`attendi:${ms}`)
      },
      vivo,
    })
    return { eventi, fatto }
  }
  const attivo: StatoMotore = { stato: 'attivo', messaggio: null }
  const inErrore: StatoMotore = { stato: 'errore', messaggio: 'Pd non parte' }

  it('motore attivo: legge, aspetta, dà l’avviso e rilegge la diagnostica', async () => {
    const { eventi, fatto } = prova(() => attivo)
    await fatto
    expect(eventi).toEqual(['leggi', `attendi:${ATTESA_DOPO_RIAVVIO_MS}`, 'avviso:Audio di Pd applicato', 'leggi'])
  })

  it('motore in errore: niente avviso di successo, ma la diagnostica si rilegge', async () => {
    const { eventi, fatto } = prova(() => inErrore)
    await fatto
    expect(eventi).toEqual(['leggi', `attendi:${ATTESA_DOPO_RIAVVIO_MS}`, 'leggi'])
  })

  it('lo stato del motore si guarda dopo l’attesa, non prima', async () => {
    let stato = attivo
    const eventi: string[] = []
    await dopoApplicazione({
      motore: () => stato,
      aggiorna: async () => {},
      avviso: (t) => eventi.push(t),
      attendi: async () => {
        stato = inErrore
      },
      vivo: () => true,
    })
    expect(eventi).toEqual([])
  })

  it('se la vista è stata smontata durante l’attesa non fa più niente', async () => {
    let vivo = true
    const eventi: string[] = []
    await dopoApplicazione({
      motore: () => attivo,
      aggiorna: async () => {
        eventi.push('leggi')
      },
      avviso: (t) => eventi.push(t),
      attendi: async () => {
        vivo = false
      },
      vivo: () => vivo,
    })
    expect(eventi).toEqual(['leggi'])
  })

  it('motore ancora in avvio: aspetta che diventi attivo prima dell’avviso', async () => {
    const stati: StatoMotore[] = [
      { stato: 'avvio', messaggio: null },
      { stato: 'avvio', messaggio: null },
      attivo,
    ]
    const eventi: string[] = []
    await dopoApplicazione({
      motore: () => stati[0],
      aggiorna: async () => {},
      avviso: (t) => eventi.push(t),
      attendi: async (ms) => {
        eventi.push(`attendi:${ms}`)
        if (eventi.length > 1) stati.shift()
      },
      vivo: () => true,
    })
    expect(eventi).toEqual([
      `attendi:${ATTESA_DOPO_RIAVVIO_MS}`,
      `attendi:${ATTESA_AVVIO_MS}`,
      `attendi:${ATTESA_AVVIO_MS}`,
      'Audio di Pd applicato',
    ])
  })

  it('motore che resta in avvio: dopo un tempo massimo niente avviso di successo', async () => {
    const attese: number[] = []
    const eventi: string[] = []
    await dopoApplicazione({
      motore: () => ({ stato: 'avvio', messaggio: null }),
      aggiorna: async () => {},
      avviso: (t) => eventi.push(t),
      attendi: async (ms) => {
        attese.push(ms)
      },
      vivo: () => true,
    })
    expect(eventi).toEqual([])
    expect(attese).toHaveLength(1 + MAX_ATTESE_AVVIO)
  })
})
