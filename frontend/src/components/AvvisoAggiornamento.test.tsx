import { isValidElement, type ReactElement, type ReactNode } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import type { Vista } from '../lib/aggiornamento'
import { VistaAvviso, type AzioniAvviso } from './AvvisoAggiornamento'

const PAGINA = 'https://github.com/DanieleAngioni97/bardloop/releases/tag/v0.1.1'

const azioni = (): AzioniAvviso => ({
  aggiorna: vi.fn(async () => {}),
  salvaEAggiorna: vi.fn(async () => {}),
  annulla: vi.fn(),
  piuTardi: vi.fn(),
  chiudi: vi.fn(),
})

const html = (vista: Vista) => renderToStaticMarkup(<VistaAvviso vista={vista} azioni={azioni()} />)

type Elemento = ReactElement<{ onClick?: () => void; children?: ReactNode }>

/** Il pulsante col testo dato, cercato nell'albero degli elementi (le viste sono funzioni pure). */
function pulsante(nodo: ReactNode, testo: string): Elemento | null {
  if (Array.isArray(nodo)) {
    for (const figlio of nodo) {
      const trovato = pulsante(figlio, testo)
      if (trovato) return trovato
    }
    return null
  }
  if (!isValidElement(nodo)) return null
  const el = nodo as Elemento
  if (typeof el.type === 'function') return pulsante((el.type as (p: unknown) => ReactNode)(el.props), testo)
  if (el.type === 'button' && renderToStaticMarkup(<>{el.props.children}</>) === testo) return el
  return pulsante(el.props.children, testo)
}

function premi(vista: Vista, testo: string, a: AzioniAvviso) {
  const bottone = pulsante(VistaAvviso({ vista, azioni: a }), testo)
  expect(bottone, `pulsante «${testo}»`).not.toBeNull()
  bottone!.props.onClick!()
}

describe('VistaAvviso', () => {
  it('senza aggiornamento non disegna niente', () => {
    expect(html({ tipo: 'nessuna' })).toBe('')
  })

  it('disponibile: dice la versione e offre Aggiorna e Più tardi, in una regione annunciata', () => {
    const markup = html({ tipo: 'disponibile', versione: '0.1.1' })
    expect(markup).toContain('Bardloop 0.1.1 è disponibile')
    expect(markup).toContain('role="status"')
    expect(markup).toContain('>Aggiorna</button>')
    expect(markup).toContain('>Più tardi</button>')
    expect(markup).not.toContain('role="dialog"')
  })

  it('disponibile: Aggiorna e Più tardi chiamano le azioni', () => {
    const a = azioni()
    premi({ tipo: 'disponibile', versione: '0.1.1' }, 'Aggiorna', a)
    expect(a.aggiorna).toHaveBeenCalledTimes(1)
    premi({ tipo: 'disponibile', versione: '0.1.1' }, 'Più tardi', a)
    expect(a.piuTardi).toHaveBeenCalledTimes(1)
  })

  it('non installabile: il motivo e il link alla pagina, senza Aggiorna', () => {
    const markup = html({
      tipo: 'manuale',
      versione: '0.1.1',
      motivo: "Aggiornamento automatico solo dall'app installata",
      url: PAGINA,
    })
    expect(markup).toContain('Bardloop 0.1.1 è disponibile')
    expect(markup).toContain('Aggiornamento automatico solo dall&#x27;app installata')
    expect(markup).toContain(`href="${PAGINA}"`)
    expect(markup).toContain('target="_blank"')
    expect(markup).toContain('rel="noopener noreferrer"')
    expect(markup).toContain('>Più tardi</button>')
    expect(markup).not.toContain('>Aggiorna</button>')
  })

  it('non installabile e senza pagina: niente link', () => {
    const markup = html({ tipo: 'manuale', versione: '0.1.1', motivo: 'Cartella non scrivibile', url: null })
    expect(markup).not.toContain('<a ')
  })

  it('aggiornamento di prima non riuscito: messaggio, link alla pagina della release e Chiudi', () => {
    const vista: Vista = {
      tipo: 'fallito',
      versione: '0.1.1',
      messaggio: "L'aggiornamento a 0.1.1 non è riuscito: chiudi Bardloop e installa a mano dalla pagina della release.",
      url: PAGINA,
    }
    const markup = html(vista)
    expect(markup).toContain('role="alert"')
    expect(markup).toContain('L&#x27;aggiornamento a 0.1.1 non è riuscito: chiudi Bardloop e installa a mano')
    expect(markup).toContain(`href="${PAGINA}"`)
    expect(markup).toContain('>Chiudi</button>')
    expect(markup).not.toContain('>Aggiorna</button>')
    expect(markup).not.toContain('role="dialog"')
    const a = azioni()
    premi(vista, 'Chiudi', a)
    expect(a.chiudi).toHaveBeenCalledTimes(1)
  })

  it('aggiornamento di prima non riuscito e senza pagina: niente link', () => {
    expect(html({ tipo: 'fallito', versione: '0.1.1', messaggio: 'Non riuscito', url: null })).not.toContain('<a ')
  })

  it('scheda non salvata: chiede di salvare, con Salva e aggiorna e Annulla', () => {
    const vista: Vista = { tipo: 'conferma', versione: '0.1.1', messaggio: '' }
    const markup = html(vista)
    expect(markup).toContain('modifiche non salvate')
    expect(markup).toContain('>Salva e aggiorna</button>')
    expect(markup).toContain('>Annulla</button>')
    expect(markup).not.toContain('role="alert"')
    const a = azioni()
    premi(vista, 'Salva e aggiorna', a)
    premi(vista, 'Annulla', a)
    expect(a.salvaEAggiorna).toHaveBeenCalledTimes(1)
    expect(a.annulla).toHaveBeenCalledTimes(1)
  })

  it('scheda non salvata e salvataggio fallito: lo dice in un avviso', () => {
    const markup = html({
      tipo: 'conferma',
      versione: '0.1.1',
      messaggio: "Scheda non salvata: l'aggiornamento non è partito.",
    })
    expect(markup).toContain('role="alert"')
    expect(markup).toContain('Scheda non salvata: l&#x27;aggiornamento non è partito.')
  })

  it('scarico: finestra che blocca, barra con la percentuale, peso e fase annunciata', () => {
    const markup = html({
      tipo: 'installa',
      versione: '0.1.1',
      stato: { fase: 'scarica', scaricati: 40_000_000, totale: 80_000_000, messaggio: '' },
    })
    expect(markup).toContain('role="dialog"')
    expect(markup).toContain('aria-modal="true"')
    expect(markup).toContain('role="progressbar"')
    expect(markup).toContain('aria-valuenow="50"')
    expect(markup).toContain('aria-valuemin="0"')
    expect(markup).toContain('aria-valuemax="100"')
    expect(markup).toContain('40 MB di 80 MB')
    expect(markup).toMatch(/aria-live="polite"[^>]*>Scarico l&#x27;aggiornamento…/)
    expect(markup).not.toContain('<button')
  })

  it('verifica e installazione: barra senza misura e il testo della fase', () => {
    const verifica = html({
      tipo: 'installa',
      versione: '0.1.1',
      stato: { fase: 'verifica', scaricati: 80, totale: 80, messaggio: '' },
    })
    expect(verifica).toContain('Controllo il file scaricato…')
    expect(verifica).toContain('role="progressbar"')
    expect(verifica).not.toContain('aria-valuenow')
    const installa = html({
      tipo: 'installa',
      versione: '0.1.1',
      stato: { fase: 'installa', scaricati: 80, totale: 80, messaggio: '' },
    })
    expect(installa).toContain('Installo la nuova versione…')
    expect(installa).not.toContain('aria-valuenow')
  })

  it('riavvio: «Bardloop si riavvia…» nella stessa finestra', () => {
    const markup = html({ tipo: 'riavvio', versione: '0.1.1' })
    expect(markup).toContain('role="dialog"')
    expect(markup).toContain('Bardloop si riavvia…')
  })

  it('errore: messaggio, link alla pagina e Chiudi, come avviso', () => {
    const vista: Vista = {
      tipo: 'errore',
      versione: '0.1.1',
      messaggio: 'Impronta del file diversa da quella attesa',
      url: PAGINA,
    }
    const markup = html(vista)
    expect(markup).toContain('role="alert"')
    expect(markup).toContain('Impronta del file diversa da quella attesa')
    expect(markup).toContain(`href="${PAGINA}"`)
    expect(markup).toContain('>Chiudi</button>')
    expect(markup).not.toContain('role="dialog"')
    const a = azioni()
    premi(vista, 'Chiudi', a)
    expect(a.chiudi).toHaveBeenCalledTimes(1)
  })
})
