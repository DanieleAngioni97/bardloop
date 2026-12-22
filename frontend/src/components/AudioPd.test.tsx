import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { applicaAudio, type ImpostazioniAudio, type OpzioniAudio } from '../lib/audio-pd'
import { creaPredefiniti, PREDEFINITI_DI_FABBRICA } from '../lib/predefiniti'
import { VistaAudioPd } from './AudioPd'

const OPZIONI: OpzioniAudio = {
  api: [
    { id: 'predefinita', nome: 'Predefinita (PortAudio)' },
    { id: 'mmio', nome: 'MMIO (Windows classico)' },
  ],
  frequenze_hz: [22050, 32000, 44100, 48000, 88200, 96000],
  qualita: [
    { id: 'alta', nome: 'Alta', frequenza_hz: 48000, buffer_ms: 25 },
    { id: 'normale', nome: 'Normale', frequenza_hz: 32000, buffer_ms: 50 },
    { id: 'bassa', nome: 'Bassa', frequenza_hz: 22050, buffer_ms: 80 },
  ],
  predefiniti: { api_audio: 'predefinita', qualita: 'bassa', frequenza_hz: 22050, buffer_ms: 80 },
}

const DI_FABBRICA: ImpostazioniAudio = {
  api_audio: 'predefinita',
  qualita: 'bassa',
  frequenza_hz: null,
  buffer_ms: null,
}

const html = (props: Partial<Parameters<typeof VistaAudioPd>[0]> = {}) =>
  renderToStaticMarkup(
    <VistaAudioPd
      opzioni={OPZIONI}
      salvato={DI_FABBRICA}
      bozza={DI_FABBRICA}
      inCorso={false}
      errore={null}
      erroreMotore={null}
      avvisoFrequenza={null}
      valoriLetti
      onCambia={() => {}}
      onApplica={() => {}}
      onRipristina={() => {}}
      {...props}
    />,
  )

const pulsante = (pagina: string, nome: string) => new RegExp(`<button([^>]*)>${nome}</button>`).exec(pagina)

describe('VistaAudioPd', () => {
  it('ha il titolo del blocco', () => {
    expect(html()).toContain('Audio di Pd')
  })

  it('elenca solo le API che il server dice di avere, con il loro nome', () => {
    const pagina = html()
    expect(pagina).toContain('Predefinita (PortAudio)')
    expect(pagina).toContain('MMIO (Windows classico)')
    const solo = html({ opzioni: { ...OPZIONI, api: [OPZIONI.api[0]] } })
    expect(solo).not.toContain('MMIO')
  })

  it('con una sola API il menu è fermo e lo dice', () => {
    const pagina = html({ opzioni: { ...OPZIONI, api: [OPZIONI.api[0]] } })
    expect(pagina).toMatch(/<select[^>]*disabled[^>]*aria-label="API audio"/)
    expect(pagina).toContain('una sola')
  })

  it('spiega «Predefinita» in parole semplici', () => {
    expect(html()).toContain('Predefinita» è quella che il sistema usa di solito')
  })

  it('le frequenze sono quelle del server, con quella scelta selezionata', () => {
    const pagina = html({ bozza: { ...DI_FABBRICA, frequenza_hz: 96000 } })
    for (const hz of OPZIONI.frequenze_hz) expect(pagina).toContain(`>${hz} Hz</option>`)
    expect(pagina).toMatch(/<option value="96000" selected="">96000 Hz<\/option>/)
  })

  it('a 96000 Hz avvisa del peso su memoria e disco, a 48000 Hz tace', () => {
    const pesante = html({ bozza: { ...DI_FABBRICA, frequenza_hz: 96000 } })
    expect(pesante).toContain('A 96000 Hz Pd usa circa 900 MB di memoria')
    expect(pesante).toContain('Su un PC lento meglio 44100 o 48000.')
    expect(html({ bozza: { ...DI_FABBRICA, frequenza_hz: 44100 } })).not.toContain('MB di memoria')
    expect(html()).not.toContain('MB di memoria')
    expect(html({ bozza: { ...DI_FABBRICA, qualita: 'alta' } })).not.toContain('MB di memoria')
  })

  it('col buffer automatico dice quanti ms fissa il livello e non mostra il campo', () => {
    const pagina = html()
    expect(pagina).toContain('Automatico (80 ms)')
    expect(pagina).not.toContain('type="number"')
    expect(html({ bozza: { ...DI_FABBRICA, qualita: 'normale' } })).toContain('Automatico (50 ms)')
  })

  it('senza una frequenza scelta il menu propone quella del livello', () => {
    expect(html()).toMatch(/<option value="automatica" selected="">Automatica \(22050 Hz\)<\/option>/)
    expect(html({ bozza: { ...DI_FABBRICA, qualita: 'alta' } })).toContain('Automatica (48000 Hz)')
  })

  describe('qualità', () => {
    it('un solo selettore con Alta, Normale e Bassa, quello scelto selezionato', () => {
      const pagina = html({ bozza: { ...DI_FABBRICA, qualita: 'normale' } })
      expect(pagina).toMatch(/<select[^>]*aria-label="Qualità"/)
      expect(pagina).toMatch(/<option value="alta">Alta<\/option>/)
      expect(pagina).toMatch(/<option value="normale" selected="">Normale<\/option>/)
      expect(pagina).toMatch(/<option value="bassa">Bassa<\/option>/)
      expect(pagina.match(/aria-label="Qualità"/g)).toHaveLength(1)
    })

    it('spiega il compromesso in parole semplici', () => {
      const pagina = html()
      expect(pagina).toContain('meno memoria e meno lavoro per il computer')
      expect(pagina).toContain('suono più pieno')
    })

    it('sta sopra frequenza e buffer, che restano sotto come opzioni avanzate', () => {
      const pagina = html()
      const avanzate = pagina.indexOf('<details')
      expect(avanzate).toBeGreaterThan(pagina.indexOf('aria-label="Qualità"'))
      expect(pagina).toMatch(/<summary>Opzioni avanzate<\/summary>/)
      expect(pagina.indexOf('aria-label="Frequenza"')).toBeGreaterThan(avanzate)
      expect(pagina.indexOf('aria-label="Buffer"')).toBeGreaterThan(avanzate)
    })

    it('le opzioni avanzate sono aperte solo se c’è uno scavalcamento', () => {
      expect(html()).not.toMatch(/<details[^>]*open/)
      expect(html({ bozza: { ...DI_FABBRICA, buffer_ms: 120 } })).toMatch(/<details[^>]*open/)
      expect(html({ bozza: { ...DI_FABBRICA, frequenza_hz: 44100 } })).toMatch(/<details[^>]*open/)
    })

    it('il selettore aspetta mentre il motore riparte', () => {
      expect(html({ inCorso: true })).toMatch(/<select[^>]*disabled[^>]*aria-label="Qualità"/)
    })
  })

  it('con il buffer scelto mostra i ms e i limiti da 10 a 500', () => {
    const pagina = html({ bozza: { ...DI_FABBRICA, buffer_ms: 120 } })
    expect(pagina).toMatch(/<input[^>]*type="number"[^>]*value="120"/)
    expect(pagina).toMatch(/<input[^>]*min="10"/)
    expect(pagina).toMatch(/<input[^>]*max="500"/)
    expect(pagina).toContain('da 10 a 500 ms')
  })

  it('ogni controllo ha una riga per chi non conosce Pd e una per chi lo conosce', () => {
    const pagina = html()
    expect(pagina.match(/class="imp-nota audio-pd-pd"/g)).toHaveLength(3)
    expect(pagina).toContain('-audiobuf')
    expect(pagina).toContain('<code>-r</code>')
    expect(pagina).toContain('-mmio')
    expect(pagina).toContain('-portaudio')
  })

  it('descrive «Predefinita» come l’API consigliata, senza dire che non aggiunge flag', () => {
    const pagina = html()
    expect(pagina).toContain('«Predefinita» è l&#x27;API consigliata per questo sistema')
    expect(pagina).not.toContain('nessun flag')
  })

  it('avvisa che l’audio si ferma un attimo e il brano riprende dallo stesso punto', () => {
    const pagina = html()
    expect(pagina).toContain('si interrompe un attimo')
    expect(pagina).toContain('dallo stesso punto')
  })

  it('dice cosa sta usando il motore adesso, anche se i controlli mostrano altro', () => {
    expect(html()).toContain('Ora: Predefinita (PortAudio), qualità Bassa, 22050 Hz, buffer 80 ms.')
    const pagina = html({
      salvato: { api_audio: 'mmio', qualita: 'alta', frequenza_hz: 96000, buffer_ms: 120 },
      bozza: DI_FABBRICA,
    })
    expect(pagina).toContain('Ora: MMIO (Windows classico), qualità Alta, 96000 Hz, buffer 120 ms.')
  })

  describe('pulsanti', () => {
    it('senza modifiche «Applica e riavvia il motore» è fermo', () => {
      expect(pulsante(html(), 'Applica e riavvia il motore')?.[1]).toContain('disabled')
    })

    it('con una modifica «Applica e riavvia il motore» si può premere', () => {
      const pagina = html({ bozza: { ...DI_FABBRICA, buffer_ms: 120 } })
      expect(pulsante(pagina, 'Applica e riavvia il motore')?.[1]).not.toContain('disabled')
    })

    it('finché i valori salvati non sono letti «Applica e riavvia il motore» è fermo, anche con una modifica', () => {
      const pagina = html({ valoriLetti: false, bozza: { ...DI_FABBRICA, buffer_ms: 120 } })
      expect(pulsante(pagina, 'Applica e riavvia il motore')?.[1]).toContain('disabled')
    })

    it('«Rimetti i predefiniti nei campi» è fermo se i controlli già li mostrano', () => {
      expect(pulsante(html(), 'Rimetti i predefiniti nei campi')?.[1]).toContain('disabled')
      const pagina = html({ bozza: { ...DI_FABBRICA, frequenza_hz: 44100 } })
      expect(pulsante(pagina, 'Rimetti i predefiniti nei campi')?.[1]).not.toContain('disabled')
    })
  })

  describe('mentre il motore riparte', () => {
    const pagina = html({ inCorso: true, bozza: { ...DI_FABBRICA, buffer_ms: 120 } })

    it('i controlli e i pulsanti aspettano', () => {
      expect(pagina).toMatch(/<select[^>]*disabled[^>]*aria-label="Frequenza"/)
      expect(pagina).toMatch(/<input[^>]*disabled/)
      expect(pulsante(pagina, 'Riavvio del motore…')?.[1]).toContain('disabled')
      expect(pulsante(pagina, 'Rimetti i predefiniti nei campi')?.[1]).toContain('disabled')
    })

    it('un indicatore lo annuncia', () => {
      expect(pagina).toMatch(/role="status"[^>]*>[^<]*Il motore sta ripartendo/)
    })
  })

  it('un errore del server compare vicino ai pulsanti, come avviso', () => {
    const pagina = html({ errore: 'valore non accettato (422)' })
    expect(pagina).toMatch(/role="alert"[^>]*>valore non accettato \(422\)/)
  })

  it('se il motore non riparte mostra il suo messaggio', () => {
    const pagina = html({ erroreMotore: 'Pd non ha aperto la scheda audio' })
    expect(pagina).toMatch(/role="alert"[^>]*>[^<]*Il motore non è ripartito[^<]*Pd non ha aperto la scheda audio/)
  })

  it('se Pd riporta un’altra frequenza lo dice accanto ai controlli', () => {
    const pagina = html({ avvisoFrequenza: 'Hai chiesto 48000 Hz, ma Pd riporta 44100 Hz' })
    expect(pagina).toMatch(/role="status"[^>]*>[^<]*Hai chiesto 48000 Hz, ma Pd riporta 44100 Hz/)
    expect(pagina.indexOf('Hai chiesto 48000')).toBeLessThan(pagina.indexOf('Applica e riavvia il motore'))
  })

  it('senza avvisi né errori non c’è nessuna nota di stato', () => {
    const pagina = html()
    expect(pagina).not.toContain('role="alert"')
    expect(pagina).not.toContain('role="status"')
  })

  it('finché le opzioni non arrivano dice che le legge e non offre scelte', () => {
    const pagina = html({ opzioni: null })
    expect(pagina).toContain('Leggo le opzioni…')
    expect(pagina).not.toContain('<select')
  })

  it('se le opzioni non arrivano mostra l’errore', () => {
    const pagina = html({ opzioni: null, errore: 'server non raggiungibile' })
    expect(pagina).toMatch(/role="alert"[^>]*>server non raggiungibile/)
  })
})

describe('applicaAudio', () => {
  const risposta = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status })

  it('manda al server con una PUT tutti i predefiniti, con i tre valori nuovi', async () => {
    const nuovi: ImpostazioniAudio = { api_audio: 'mmio', qualita: 'normale', frequenza_hz: 44100, buffer_ms: 120 }
    const fetch = vi.fn((_url: string, init?: RequestInit) => Promise.resolve(risposta(JSON.parse(String(init?.body)))))
    const salvati = await applicaAudio(creaPredefiniti(fetch), nuovi)

    expect(fetch).toHaveBeenCalledTimes(1)
    expect(fetch.mock.calls[0][0]).toBe('/api/predefiniti')
    expect(fetch.mock.calls[0][1]?.method).toBe('PUT')
    expect(JSON.parse(String(fetch.mock.calls[0][1]?.body))).toEqual({ ...PREDEFINITI_DI_FABBRICA, ...nuovi })
    expect(salvati).toEqual(nuovi)
  })

  it('torna con quello che il server ha tenuto, non con quello che gli è stato chiesto', async () => {
    const tenuto = { ...PREDEFINITI_DI_FABBRICA, api_audio: 'predefinita' as const, buffer_ms: 500 }
    const fetch = vi.fn().mockResolvedValue(risposta(tenuto))
    const chiesto = { api_audio: 'mmio', qualita: 'alta', frequenza_hz: 48000, buffer_ms: 900 } as const
    const salvati = await applicaAudio(creaPredefiniti(fetch), chiesto)
    expect(salvati).toEqual({ api_audio: 'predefinita', qualita: 'bassa', frequenza_hz: null, buffer_ms: 500 })
  })

  it('se il server rifiuta lascia salire l’errore', async () => {
    const fetch = vi.fn().mockResolvedValue(risposta({ detail: 'no' }, 422))
    await expect(applicaAudio(creaPredefiniti(fetch), DI_FABBRICA)).rejects.toThrow('422')
  })
})
