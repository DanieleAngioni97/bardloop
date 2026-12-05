import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import type { Diagnostica } from '../lib/diagnostica'
import { VistaDiagnostica } from './DiagnosticaMotore'

const DATI: Diagnostica = {
  app: '0.9.1',
  sistema: 'Windows-10',
  stato_motore: 'attivo',
  messaggio_motore: null,
  percorso_pd: 'C:\\Bardloop\\pd.exe',
  versione_pd: '0.56-5',
  riga_di_comando: 'pd.exe -nogui -r 48000 -audiobuf 80',
  frequenza_hz: 48000,
  buffer_ms: 80,
  dispositivi: '0. Altoparlanti',
  stderr: ['una riga di Pd'],
  dispositivo_uscita: 'Altoparlanti',
  frequenza_dispositivo_hz: 44100,
  frequenza_dispositivo_nota: null,
  frequenza_vera_hz: 48000,
  problemi_audio: [{ tipo: 'interruzione', riga: 'restart alsa output' }],
}

const html = (props: Partial<Parameters<typeof VistaDiagnostica>[0]> = {}) =>
  renderToStaticMarkup(
    <VistaDiagnostica dati={DATI} errore={null} inCorso={false} onAggiorna={() => {}} onCopia={() => {}} {...props} />,
  )

describe('VistaDiagnostica', () => {
  it('mostra i dati in un blocco di testo selezionabile', () => {
    const pagina = html()
    expect(pagina).toContain('<pre')
    expect(pagina).toContain('pd.exe -nogui -r 48000 -audiobuf 80')
    expect(pagina).toContain('una riga di Pd')
  })

  it('ha i pulsanti Aggiorna e Copia, attivi quando i dati ci sono', () => {
    const pagina = html()
    expect(pagina).toMatch(/<button(?![^>]*disabled)[^>]*>Aggiorna<\/button>/)
    expect(pagina).toMatch(/<button(?![^>]*disabled)[^>]*>Copia<\/button>/)
  })

  it('mentre carica non si può copiare né riaggiornare', () => {
    const pagina = html({ dati: null, inCorso: true })
    expect(pagina).toContain('Leggo il motore…')
    expect(pagina).toMatch(/<button[^>]*disabled[^>]*>Aggiorno…<\/button>/)
    expect(pagina).toMatch(/<button[^>]*disabled[^>]*>Copia<\/button>/)
    expect(pagina).not.toContain('<pre')
  })

  it("se la lettura fallisce lo dice e lascia riprovare", () => {
    const pagina = html({ dati: null, errore: 'motore non raggiungibile' })
    expect(pagina).toContain('motore non raggiungibile')
    expect(pagina).toMatch(/<button(?![^>]*disabled)[^>]*>Aggiorna<\/button>/)
  })

  it('mostra in testa le frequenze e gli avvisi, prima del blocco di testo', () => {
    const pagina = html()
    expect(pagina).toContain('Uscita audio (Altoparlanti): 44100 Hz')
    expect(pagina).toContain('Il sistema converte da 48000 a 44100 Hz')
    expect(pagina).toContain('Pd ha segnalato 1 interruzione')
    expect(pagina.indexOf('Il sistema converte')).toBeLessThan(pagina.indexOf('<pre'))
  })

  it("gli avvisi si annunciano come note di stato, e senza avvisi il riquadro non c'è", () => {
    expect(html()).toContain('role="status"')
    const quieta = html({ dati: { ...DATI, frequenza_dispositivo_hz: 48000, problemi_audio: [] } })
    expect(quieta).not.toContain('role="status"')
    expect(quieta).toContain('Uscita audio (Altoparlanti): 48000 Hz')
  })

  it('mostra il problema di frequenza come gli altri avvisi, con il consiglio', () => {
    const pagina = html({
      dati: {
        ...DATI,
        problemi_audio: [{ tipo: 'frequenza', riga: 'x', frequenza_chiesta_hz: 48000, frequenza_usata_hz: 44100 }],
      },
    })
    expect(pagina).toContain('role="status"')
    expect(pagina).toContain('(44100 Hz)')
    expect(pagina).toContain('Scegli la stessa frequenza nelle impostazioni avanzate')
  })

  it('spiega a cosa serve il pulsante Copia', () => {
    expect(html()).toContain('incollalo')
  })
})
