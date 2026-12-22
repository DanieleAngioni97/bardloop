import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { InfoAggiornamento, StatoAggiornamento } from '../api'
import { creaControllo, percentuale, pesoScaricato, testoFase, type Opzioni, type Servizio } from './aggiornamento'

const PAGINA = 'https://github.com/DanieleAngioni97/bardloop/releases/tag/v0.1.1'

const nuova: InfoAggiornamento = {
  controllato: true,
  disponibile: true,
  versione: '0.1.1',
  url_pagina: PAGINA,
  installabile: true,
  motivo: '',
}

const stato = (s: Partial<StatoAggiornamento>): StatoAggiornamento => ({
  fase: 'fermo',
  scaricati: 0,
  totale: 0,
  messaggio: '',
  ...s,
})

/** Le letture di `/api/aggiornamento`, una per volta; l'ultima si ripete. Un Error è una rete che cade. */
function prepara(
  info: (InfoAggiornamento | Error) | (InfoAggiornamento | Error)[] = nuova,
  opzioni: Opzioni & { sporco?: boolean } = {},
) {
  const letture = Array.isArray(info) ? [...info] : [info]
  const chiamate: string[] = []
  const servizio = {
    leggi: vi.fn(async () => {
      chiamate.push('leggi')
      const lettura = letture.length > 1 ? letture.shift()! : letture[0]
      if (lettura instanceof Error) throw lettura
      return lettura
    }),
    installa: vi.fn(async () => {
      chiamate.push('installa')
      return stato({ fase: 'scarica', totale: 1000 })
    }),
    stato: vi.fn(async () => stato({ fase: 'scarica', scaricati: 500, totale: 1000 })),
  } satisfies Servizio
  const salva = vi.fn(async () => {
    chiamate.push('salva')
    return true
  })
  const { sporco = false, ...resto } = opzioni
  const reale = creaControllo(servizio, resto)
  // i clic arrivano con lo stato della scheda e il suo salvataggio, come dall'interfaccia
  const controllo = {
    ...reale,
    aggiorna: () => reale.aggiorna(sporco),
    salvaEAggiorna: () => reale.salvaEAggiorna(salva),
  }
  const ferma = reale.avvia()
  return { controllo, servizio, salva, chiamate, ferma }
}

/** Lascia girare le promesse e i timer finti. */
const passa = (ms = 0) => vi.advanceTimersByTimeAsync(ms)

beforeEach(() => {
  vi.useFakeTimers()
})
afterEach(() => {
  vi.useRealTimers()
})

describe('controllo all’avvio', () => {
  it('senza aggiornamento non mostra niente', async () => {
    const { controllo } = prepara({ controllato: true, disponibile: false, versione: '0.1.0' })
    await passa()
    expect(controllo.vista()).toEqual({ tipo: 'nessuna' })
  })

  it('con un aggiornamento installabile propone Aggiorna', async () => {
    const { controllo } = prepara()
    await passa()
    expect(controllo.vista()).toEqual({ tipo: 'disponibile', versione: '0.1.1' })
  })

  it('se non è installabile dà il motivo e la pagina, senza Aggiorna', async () => {
    const motivo = "Aggiornamento automatico solo dall'app installata"
    const { controllo } = prepara({ ...nuova, installabile: false, motivo })
    await passa()
    expect(controllo.vista()).toEqual({ tipo: 'manuale', versione: '0.1.1', motivo, url: PAGINA })
  })

  it('se l’aggiornamento di prima non è riuscito lo dice, con la pagina, senza Aggiorna', async () => {
    const messaggio =
      "L'aggiornamento a 0.1.1 non è riuscito: chiudi Bardloop e installa a mano dalla pagina della release."
    const { controllo } = prepara({
      ...nuova,
      disponibile: false,
      installabile: false,
      motivo: messaggio,
      non_riuscito: true,
    })
    await passa()
    expect(controllo.vista()).toEqual({ tipo: 'fallito', versione: '0.1.1', messaggio, url: PAGINA })
    await controllo.aggiorna()
    expect(controllo.vista().tipo).toBe('fallito')
    controllo.chiudi()
    expect(controllo.vista()).toEqual({ tipo: 'nessuna' })
  })

  it('«Più tardi» nasconde l’avviso', async () => {
    const { controllo } = prepara()
    await passa()
    controllo.piuTardi()
    expect(controllo.vista()).toEqual({ tipo: 'nessuna' })
  })

  it('se il controllo non è finito riprova dopo qualche secondo', async () => {
    const { controllo, servizio } = prepara([{ controllato: false }, nuova], { attesaMs: 3000 })
    await passa()
    expect(servizio.leggi).toHaveBeenCalledTimes(1)
    expect(controllo.vista()).toEqual({ tipo: 'nessuna' })
    await passa(2999)
    expect(servizio.leggi).toHaveBeenCalledTimes(1)
    await passa(1)
    expect(servizio.leggi).toHaveBeenCalledTimes(2)
    expect(controllo.vista()).toEqual({ tipo: 'disponibile', versione: '0.1.1' })
  })

  it('smette di riprovare dopo i tentativi concessi', async () => {
    const { controllo, servizio } = prepara({ controllato: false }, { tentativi: 4, attesaMs: 1000 })
    await passa(60_000)
    expect(servizio.leggi).toHaveBeenCalledTimes(4)
    expect(controllo.vista()).toEqual({ tipo: 'nessuna' })
  })

  it('un errore di rete vale «non ancora controllato» e si riprova', async () => {
    const { controllo, servizio } = prepara([new Error('rete'), nuova], { attesaMs: 1000 })
    await passa()
    expect(controllo.vista()).toEqual({ tipo: 'nessuna' })
    await passa(1000)
    expect(servizio.leggi).toHaveBeenCalledTimes(2)
    expect(controllo.vista()).toEqual({ tipo: 'disponibile', versione: '0.1.1' })
  })

  it('fermato, non legge più', async () => {
    const { servizio, ferma } = prepara({ controllato: false }, { attesaMs: 1000 })
    await passa()
    ferma()
    await passa(10_000)
    expect(servizio.leggi).toHaveBeenCalledTimes(1)
  })

  it('un doppio avvio (montaggio doppio di React) non lascia due cicli di controllo', async () => {
    const { controllo, servizio, ferma } = prepara({ controllato: false }, { tentativi: 3, attesaMs: 1000 })
    await passa()
    ferma()
    controllo.avvia()
    await passa(10_000)
    expect(servizio.leggi).toHaveBeenCalledTimes(1 + 3) // la prima lettura, poi i 3 tentativi del secondo avvio
  })

  it('avvisa chi è iscritto a ogni cambio, e non più dopo la disiscrizione', async () => {
    const { controllo } = prepara()
    const avvisa = vi.fn()
    const disiscrivi = controllo.iscriviti(avvisa)
    await passa()
    expect(avvisa).toHaveBeenCalledTimes(1)
    disiscrivi()
    controllo.piuTardi()
    expect(avvisa).toHaveBeenCalledTimes(1)
  })
})

describe('installazione', () => {
  it('Aggiorna avvia l’installazione e legge lo stato ogni 500 ms', async () => {
    const { controllo, servizio } = prepara(nuova, { ogniMs: 500 })
    await passa()
    await controllo.aggiorna()
    expect(servizio.installa).toHaveBeenCalledTimes(1)
    expect(controllo.vista()).toMatchObject({
      tipo: 'installa',
      versione: '0.1.1',
      stato: { fase: 'scarica', scaricati: 0, totale: 1000 },
    })
    await passa(500)
    expect(servizio.stato).toHaveBeenCalledTimes(1)
    expect(controllo.vista()).toMatchObject({ tipo: 'installa', stato: { scaricati: 500, totale: 1000 } })
    await passa(500)
    expect(servizio.stato).toHaveBeenCalledTimes(2)
  })

  it('passa dalle fasi di verifica e installazione', async () => {
    const { controllo, servizio } = prepara(nuova, { ogniMs: 500 })
    servizio.stato
      .mockResolvedValueOnce(stato({ fase: 'verifica', scaricati: 1000, totale: 1000 }))
      .mockResolvedValueOnce(stato({ fase: 'installa', scaricati: 1000, totale: 1000 }))
    await passa()
    await controllo.aggiorna()
    await passa(500)
    expect(controllo.vista()).toMatchObject({ tipo: 'installa', stato: { fase: 'verifica' } })
    await passa(500)
    expect(controllo.vista()).toMatchObject({ tipo: 'installa', stato: { fase: 'installa' } })
  })

  it('a «riavvio» mostra il riavvio e smette di leggere lo stato', async () => {
    const { controllo, servizio } = prepara(nuova, { ogniMs: 500 })
    servizio.stato.mockResolvedValueOnce(stato({ fase: 'riavvio', scaricati: 1000, totale: 1000 }))
    await passa()
    await controllo.aggiorna()
    await passa(500)
    expect(controllo.vista()).toEqual({ tipo: 'riavvio', versione: '0.1.1' })
    await passa(10_000)
    expect(servizio.stato).toHaveBeenCalledTimes(1)
  })

  it('con un errore dà il messaggio e la pagina; Chiudi toglie l’avviso', async () => {
    const { controllo, servizio } = prepara(nuova, { ogniMs: 500 })
    servizio.stato.mockResolvedValueOnce(stato({ fase: 'errore', messaggio: 'Impronta del file diversa dall’attesa' }))
    await passa()
    await controllo.aggiorna()
    await passa(500)
    expect(controllo.vista()).toEqual({
      tipo: 'errore',
      versione: '0.1.1',
      messaggio: 'Impronta del file diversa dall’attesa',
      url: PAGINA,
    })
    await passa(10_000)
    expect(servizio.stato).toHaveBeenCalledTimes(1)
    controllo.chiudi()
    expect(controllo.vista()).toEqual({ tipo: 'nessuna' })
  })

  it('se il server rifiuta l’avvio (409) mostra il suo messaggio', async () => {
    const { controllo, servizio } = prepara()
    servizio.installa.mockRejectedValueOnce(new Error('Un aggiornamento è già in corso'))
    await passa()
    await controllo.aggiorna()
    expect(controllo.vista()).toEqual({
      tipo: 'errore',
      versione: '0.1.1',
      messaggio: 'Un aggiornamento è già in corso',
      url: PAGINA,
    })
    expect(servizio.stato).not.toHaveBeenCalled()
  })

  it('una lettura dello stato che fallisce non interrompe il seguito', async () => {
    const { controllo, servizio } = prepara(nuova, { ogniMs: 500 })
    servizio.stato.mockRejectedValueOnce(new Error('rete'))
    await passa()
    await controllo.aggiorna()
    await passa(500)
    expect(controllo.vista()).toMatchObject({ tipo: 'installa', stato: { fase: 'scarica', scaricati: 0 } })
    await passa(500)
    expect(controllo.vista()).toMatchObject({ tipo: 'installa', stato: { scaricati: 500 } })
  })

  it('fermato durante l’installazione, non legge più lo stato', async () => {
    const { controllo, servizio, ferma } = prepara(nuova, { ogniMs: 500 })
    await passa()
    await controllo.aggiorna()
    ferma()
    await passa(5000)
    expect(servizio.stato).not.toHaveBeenCalled()
  })
})

describe('scheda con modifiche non salvate', () => {
  it('Aggiorna chiede prima di salvare e non installa', async () => {
    const { controllo, servizio } = prepara(nuova, { sporco: true })
    await passa()
    await controllo.aggiorna()
    expect(controllo.vista()).toMatchObject({ tipo: 'conferma', versione: '0.1.1' })
    expect(servizio.installa).not.toHaveBeenCalled()
  })

  it('Annulla torna alla proposta', async () => {
    const { controllo } = prepara(nuova, { sporco: true })
    await passa()
    await controllo.aggiorna()
    controllo.annulla()
    expect(controllo.vista()).toEqual({ tipo: 'disponibile', versione: '0.1.1' })
  })

  it('«Salva e aggiorna» salva e solo dopo installa', async () => {
    const { controllo, chiamate } = prepara(nuova, { sporco: true })
    await passa()
    await controllo.aggiorna()
    await controllo.salvaEAggiorna()
    expect(chiamate).toEqual(['leggi', 'salva', 'installa'])
    expect(controllo.vista()).toMatchObject({ tipo: 'installa' })
  })

  it('se il salvataggio non riesce non installa e lo dice', async () => {
    const { controllo, servizio, salva } = prepara(nuova, { sporco: true })
    salva.mockResolvedValueOnce(false)
    await passa()
    await controllo.aggiorna()
    await controllo.salvaEAggiorna()
    expect(servizio.installa).not.toHaveBeenCalled()
    expect(controllo.vista()).toMatchObject({ tipo: 'conferma', messaggio: expect.stringContaining('non salvata') })
  })
})

describe('testi dell’installazione', () => {
  it('dice la fase in italiano', () => {
    expect(testoFase(stato({ fase: 'fermo' }))).toBe("Preparo l'aggiornamento…")
    expect(testoFase(stato({ fase: 'scarica' }))).toBe("Scarico l'aggiornamento…")
    expect(testoFase(stato({ fase: 'verifica' }))).toBe('Controllo il file scaricato…')
    expect(testoFase(stato({ fase: 'installa' }))).toBe('Installo la nuova versione…')
  })

  it("la percentuale c'è solo mentre scarica e il totale è noto", () => {
    expect(percentuale(stato({ fase: 'scarica', scaricati: 250, totale: 1000 }))).toBe(25)
    expect(percentuale(stato({ fase: 'scarica', scaricati: 2000, totale: 1000 }))).toBe(100)
    expect(percentuale(stato({ fase: 'scarica', scaricati: 250, totale: 0 }))).toBeNull()
    expect(percentuale(stato({ fase: 'verifica', scaricati: 1000, totale: 1000 }))).toBeNull()
    expect(percentuale(stato({ fase: 'installa', scaricati: 1000, totale: 1000 }))).toBeNull()
  })

  it('il peso scaricato è «x MB di y MB» mentre scarica', () => {
    expect(pesoScaricato(stato({ fase: 'scarica', scaricati: 12_000_000, totale: 85_000_000 }))).toBe('12 MB di 85 MB')
    expect(pesoScaricato(stato({ fase: 'scarica', scaricati: 5000, totale: 0 }))).toBeNull()
    expect(pesoScaricato(stato({ fase: 'verifica', scaricati: 1000, totale: 1000 }))).toBeNull()
  })
})
