import { describe, expect, it, vi } from 'vitest'
import { copiaTesto, riepilogoDiagnostica, testoDiagnostica, type Diagnostica } from './diagnostica'

const DIAGNOSTICA: Diagnostica = {
  app: '0.9.1',
  sistema: 'Windows-10-10.0.19045-SP0',
  stato_motore: 'attivo',
  messaggio_motore: null,
  percorso_pd: 'C:\\Bardloop\\pd\\bin\\pd.exe',
  versione_pd: null,
  riga_di_comando: 'C:\\Bardloop\\pd\\bin\\pd.exe -nogui -noadc -stderr -portaudio -r 48000 -audiobuf 80',
  frequenza_hz: 48000,
  buffer_ms: 80,
  dispositivi: 'audio output devices:\n0. Altoparlanti\n',
  stderr: ['audio I/O stuck... closing audio', 'ok'],
  dispositivo_uscita: 'Altoparlanti',
  frequenza_dispositivo_hz: 44100,
  frequenza_dispositivo_nota: null,
  frequenza_vera_hz: 48000,
  problemi_audio: [],
}

describe('testoDiagnostica', () => {
  const testo = testoDiagnostica(DIAGNOSTICA)

  it('mette in testo semplice tutto ciò che serve a chi aiuta', () => {
    expect(testo).toContain('Bardloop 0.9.1')
    expect(testo).toContain('Sistema: Windows-10-10.0.19045-SP0')
    expect(testo).toContain('Motore: attivo')
    expect(testo).toContain('Frequenza chiesta: 48000 Hz')
    expect(testo).toContain('Buffer chiesto: 80 ms')
    expect(testo).toContain('-portaudio -r 48000 -audiobuf 80')
    expect(testo).toContain('0. Altoparlanti')
    expect(testo).toContain('audio I/O stuck... closing audio')
  })

  it('dice quando la versione di Pd non è nota', () => {
    expect(testo).toContain('Versione di Pd: non nota')
    expect(testoDiagnostica({ ...DIAGNOSTICA, versione_pd: '0.56-5' })).toContain('Versione di Pd: 0.56-5')
  })

  it('dice cosa manca invece di lasciare vuoti: Pd mai partito, nessun dispositivo, nessuna riga', () => {
    const vuota = testoDiagnostica({
      ...DIAGNOSTICA,
      percorso_pd: null,
      riga_di_comando: null,
      dispositivi: '',
      stderr: [],
      stato_motore: 'errore',
      messaggio_motore: 'Pd vanilla non trovato',
    })
    expect(vuota).toContain('Motore: errore (Pd vanilla non trovato)')
    expect(vuota).toContain('Pd non è partito')
    expect(vuota).toContain('Percorso di Pd: non trovato')
    expect(vuota).toContain('Pd non ha risposto')
    expect(vuota).toContain('Pd non ha scritto niente')
  })

  it('non è una pagina: nessun markup, righe separate da a capo', () => {
    expect(testo).not.toContain('<')
    expect(testo.split('\n').length).toBeGreaterThan(10)
  })
})

describe('testoDiagnostica: frequenze e problemi audio', () => {
  it("mette le tre frequenze e l'uscita nel testo da copiare", () => {
    const testo = testoDiagnostica(DIAGNOSTICA)
    expect(testo).toContain('Frequenza chiesta: 48000 Hz')
    expect(testo).toContain('Frequenza riportata da Pd: 48000 Hz')
    expect(testo).toContain("Frequenza dell'uscita audio: 44100 Hz")
    expect(testo).toContain('Uscita audio: Altoparlanti')
  })

  it("dice perché la frequenza dell'uscita non è nota, e che Pd non ha ancora riportato la sua", () => {
    const testo = testoDiagnostica({
      ...DIAGNOSTICA,
      frequenza_dispositivo_hz: null,
      frequenza_dispositivo_nota: 'Su Linux la decide il server audio',
      frequenza_vera_hz: null,
      dispositivo_uscita: null,
    })
    expect(testo).toContain("Frequenza dell'uscita audio: non letta (Su Linux la decide il server audio)")
    expect(testo).toContain('Frequenza riportata da Pd: non ancora')
    expect(testo).toContain('Uscita audio: non nota')
  })

  it('conta i problemi audio', () => {
    const problemi = [{ tipo: 'blocco' as const, riga: 'audio device not responding - closing audio' }]
    expect(testoDiagnostica({ ...DIAGNOSTICA, problemi_audio: problemi })).toContain(
      'Problemi audio visti nelle righe di Pd: 1',
    )
  })
})

describe('riepilogoDiagnostica', () => {
  it("mette le frequenze una accanto all'altra", () => {
    expect(riepilogoDiagnostica(DIAGNOSTICA).frequenze).toEqual([
      'Uscita audio (Altoparlanti): 44100 Hz',
      'Chiesta a Pd: 48000 Hz',
      'Riportata da Pd: 48000 Hz',
    ])
  })

  it('se il sistema converte tra due frequenze lo dice in italiano semplice', () => {
    expect(riepilogoDiagnostica(DIAGNOSTICA).avvisi).toEqual([
      "Il sistema converte da 48000 a 44100 Hz: di solito va bene, ma se senti disturbi prova a impostare l'uscita a 48000 Hz.",
    ])
  })

  it('con le frequenze uguali non avvisa di niente', () => {
    expect(riepilogoDiagnostica({ ...DIAGNOSTICA, frequenza_dispositivo_hz: 48000 }).avvisi).toEqual([])
  })

  it("se l'uscita non si legge dice perché e non inventa una conversione", () => {
    const riepilogo = riepilogoDiagnostica({
      ...DIAGNOSTICA,
      dispositivo_uscita: null,
      frequenza_dispositivo_hz: null,
      frequenza_dispositivo_nota: 'Windows non permette di leggerla.',
      frequenza_vera_hz: null,
    })
    expect(riepilogo.frequenze).toEqual([
      'Uscita audio: frequenza non letta. Windows non permette di leggerla.',
      'Chiesta a Pd: 48000 Hz',
      'Riportata da Pd: non ancora',
    ])
    expect(riepilogo.avvisi).toEqual([])
  })

  it('confronta con la frequenza chiesta finché Pd non ha riportato la sua', () => {
    expect(riepilogoDiagnostica({ ...DIAGNOSTICA, frequenza_vera_hz: null }).avvisi).toHaveLength(1)
  })

  it('conta le interruzioni e consiglia un buffer più grande', () => {
    const interruzione = { tipo: 'interruzione' as const, riga: 'restart alsa output' }
    const uno = riepilogoDiagnostica({ ...DIAGNOSTICA, frequenza_dispositivo_hz: 48000, problemi_audio: [interruzione] })
    expect(uno.avvisi).toEqual(['Pd ha segnalato 1 interruzione: prova un buffer più grande.'])
    const tre = riepilogoDiagnostica({
      ...DIAGNOSTICA,
      frequenza_dispositivo_hz: 48000,
      problemi_audio: [interruzione, interruzione, interruzione],
    })
    expect(tre.avvisi).toEqual(['Pd ha segnalato 3 interruzioni: prova un buffer più grande.'])
  })

  it("spiega l'apertura fallita e il blocco dell'uscita", () => {
    const { avvisi } = riepilogoDiagnostica({
      ...DIAGNOSTICA,
      frequenza_dispositivo_hz: 48000,
      problemi_audio: [
        { tipo: 'apertura', riga: 'error opening audio: x' },
        { tipo: 'blocco', riga: 'audio device not responding - closing audio' },
      ],
    })
    expect(avvisi).toEqual([
      "Pd non è riuscito ad aprire o usare l'uscita audio: controlla che sia collegata e libera.",
      "L'uscita audio ha smesso di rispondere: controlla che sia collegata, poi riavvia il motore.",
    ])
  })
})

describe('problemi di frequenza', () => {
  const frequenza = {
    tipo: 'frequenza' as const,
    riga: 'warning: requested samplerate 48000 not supported, using 44100.',
    frequenza_chiesta_hz: 48000,
    frequenza_usata_hz: 44100,
  }
  const conFrequenza = { ...DIAGNOSTICA, frequenza_dispositivo_hz: 48000, problemi_audio: [frequenza] }

  it("nell'elenco dei problemi spiega la differenza di frequenza e cosa fare", () => {
    expect(riepilogoDiagnostica(conFrequenza).avvisi).toEqual([
      "L'uscita audio non usa la frequenza chiesta a Pd (48000 Hz): Pd ne ha usata un'altra (44100 Hz). Scegli la stessa frequenza nelle impostazioni avanzate o nel pannello audio di Windows.",
    ])
  })

  it('senza i numeri dal motore dà lo stesso consiglio, un solo avviso anche con più righe', () => {
    const senza = { tipo: 'frequenza' as const, riga: 'requested samplerate x not supported' }
    const { avvisi } = riepilogoDiagnostica({ ...conFrequenza, problemi_audio: [senza, senza] })
    expect(avvisi).toEqual([
      "La frequenza dell'uscita audio è diversa da quella chiesta a Pd. Scegli la stessa frequenza nelle impostazioni avanzate o nel pannello audio di Windows.",
    ])
  })

  it('il testo da copiare li conta e li racconta', () => {
    const testo = testoDiagnostica(conFrequenza)
    expect(testo).toContain('Problemi audio visti nelle righe di Pd: 1')
    expect(testo).toContain('Frequenza non retta dall\'uscita: chiesti 48000 Hz, Pd ne ha usati 44100 Hz')
    expect(testo).not.toContain('Frequenza non retta dall\'uscita: chiesti undefined')
  })

  it('il testo da copiare non ha la riga se non ci sono problemi di frequenza', () => {
    expect(testoDiagnostica(DIAGNOSTICA)).not.toContain('Frequenza non retta')
  })
})

describe('copiaTesto', () => {
  it('scrive il testo negli appunti e dice che è andata', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    expect(await copiaTesto('ciao', { writeText })).toBe(true)
    expect(writeText).toHaveBeenCalledWith('ciao')
  })

  it('senza appunti o con un rifiuto dice che non è andata, senza lanciare', async () => {
    expect(await copiaTesto('ciao', undefined)).toBe(false)
    const writeText = vi.fn().mockRejectedValue(new Error('negato'))
    expect(await copiaTesto('ciao', { writeText })).toBe(false)
  })
})
