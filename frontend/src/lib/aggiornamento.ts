import type { InfoAggiornamento, StatoAggiornamento } from '../api'
import { testoAvanzamento } from './freesound'

export type Servizio = {
  leggi: () => Promise<InfoAggiornamento>
  installa: () => Promise<StatoAggiornamento>
  stato: () => Promise<StatoAggiornamento>
}

export type Opzioni = {
  tentativi?: number
  attesaMs?: number
  ogniMs?: number
}

export type Vista =
  | { tipo: 'nessuna' }
  | { tipo: 'disponibile'; versione: string }
  | { tipo: 'manuale'; versione: string; motivo: string; url: string | null }
  | { tipo: 'conferma'; versione: string; messaggio: string }
  | { tipo: 'installa'; versione: string; stato: StatoAggiornamento }
  | { tipo: 'riavvio'; versione: string }
  | { tipo: 'errore'; versione: string; messaggio: string; url: string | null }
  /** l'aggiornamento di prima non è riuscito (l'app è ancora la vecchia): si installa a mano */
  | { tipo: 'fallito'; versione: string; messaggio: string; url: string | null }

export type Controllo = {
  vista: () => Vista
  iscriviti: (avvisa: () => void) => () => void
  /** Controlla se c'è un aggiornamento; ritorna la funzione che ferma tutto. */
  avvia: () => () => void
  /** Clic su «Aggiorna»; `sporco` dice se la scheda aperta ha modifiche non salvate: prima si salva. */
  aggiorna: (sporco: boolean) => Promise<void>
  /** Salva la scheda aperta (`salva` è falso se non ci riesce) e, salvata, installa. */
  salvaEAggiorna: (salva: () => Promise<boolean>) => Promise<void>
  annulla: () => void
  piuTardi: () => void
  chiudi: () => void
}

const TENTATIVI = 6
const ATTESA_MS = 3000
const OGNI_MS = 500

/**
 * La macchina a stati dell'avviso, senza React: l'interfaccia la legge con `vista()`.
 * All'avvio il server controlla in background, quindi `avvia` riprova qualche volta; dopo
 * «Aggiorna» legge lo stato dell'installazione ogni `ogniMs` finché non arriva `riavvio` o `errore`.
 */
export function creaControllo(servizio: Servizio, opzioni: Opzioni = {}): Controllo {
  const { tentativi = TENTATIVI, attesaMs = ATTESA_MS, ogniMs = OGNI_MS } = opzioni
  let vista: Vista = { tipo: 'nessuna' }
  let versione = ''
  let url: string | null = null
  // ogni `avvia` vive finché non lo ferma il suo `ferma`: così un doppio montaggio non lascia due cicli
  let giro = 0
  let occupato = false
  let sveglia: (() => void) | null = null
  const ascoltatori = new Set<() => void>()

  const imposta = (nuova: Vista) => {
    vista = nuova
    ascoltatori.forEach((avvisa) => avvisa())
  }

  const attendi = (ms: number) =>
    new Promise<void>((fine) => {
      const timer = setTimeout(fine, ms)
      sveglia = () => {
        clearTimeout(timer)
        fine()
      }
    })

  const errore = (messaggio: string) => imposta({ tipo: 'errore', versione, messaggio, url })

  /** Mostra lo stato letto; ritorna vero se l'installazione è finita e non c'è altro da leggere. */
  const mostra = (stato: StatoAggiornamento): boolean => {
    if (stato.fase === 'riavvio') {
      imposta({ tipo: 'riavvio', versione })
      return true
    }
    if (stato.fase === 'errore') {
      errore(stato.messaggio || "L'aggiornamento non è riuscito")
      return true
    }
    imposta({ tipo: 'installa', versione, stato })
    return false
  }

  const segui = async () => {
    const mio = giro
    for (;;) {
      await attendi(ogniMs)
      if (mio !== giro) return
      const stato = await servizio.stato().catch(() => null)
      if (mio !== giro) return
      if (stato && mostra(stato)) return
    }
  }

  const installa = async () => {
    const mio = giro
    imposta({ tipo: 'installa', versione, stato: { fase: 'fermo', scaricati: 0, totale: 0, messaggio: '' } })
    try {
      const stato = await servizio.installa()
      if (mio !== giro || mostra(stato)) return
    } catch (e) {
      errore((e as Error).message)
      return
    }
    void segui()
  }

  const controlla = async () => {
    const mio = giro
    for (let i = 0; i < tentativi; i++) {
      if (i > 0) await attendi(attesaMs)
      if (mio !== giro) return
      const info = await servizio.leggi().catch((): InfoAggiornamento => ({ controllato: false }))
      if (mio !== giro) return
      if (!info.controllato) continue
      if (info.non_riuscito && info.versione) {
        versione = info.versione
        url = info.url_pagina || null
        imposta({ tipo: 'fallito', versione, messaggio: info.motivo ?? '', url })
        return
      }
      if (info.disponibile && info.versione) {
        versione = info.versione
        url = info.url_pagina || null
        imposta(
          info.installabile === true
            ? { tipo: 'disponibile', versione }
            : { tipo: 'manuale', versione, motivo: info.motivo ?? '', url },
        )
      }
      return
    }
  }

  return {
    vista: () => vista,
    iscriviti: (avvisa) => {
      ascoltatori.add(avvisa)
      return () => ascoltatori.delete(avvisa)
    },
    avvia: () => {
      void controlla()
      return () => {
        giro++
        sveglia?.()
      }
    },
    aggiorna: async (sporco) => {
      if (vista.tipo !== 'disponibile') return
      if (sporco) imposta({ tipo: 'conferma', versione, messaggio: '' })
      else await installa()
    },
    salvaEAggiorna: async (salva) => {
      if (vista.tipo !== 'conferma' || occupato) return
      occupato = true
      try {
        if (await salva().catch(() => false)) await installa()
        else imposta({ tipo: 'conferma', versione, messaggio: "Scheda non salvata: l'aggiornamento non è partito." })
      } finally {
        occupato = false
      }
    },
    annulla: () => {
      if (vista.tipo === 'conferma') imposta({ tipo: 'disponibile', versione })
    },
    piuTardi: () => imposta({ tipo: 'nessuna' }),
    chiudi: () => imposta({ tipo: 'nessuna' }),
  }
}

/** Cosa sta facendo l'installazione, in una frase per chi guarda. */
export function testoFase(stato: StatoAggiornamento): string {
  switch (stato.fase) {
    case 'scarica':
      return "Scarico l'aggiornamento…"
    case 'verifica':
      return 'Controllo il file scaricato…'
    case 'installa':
      return 'Installo la nuova versione…'
    default:
      return "Preparo l'aggiornamento…"
  }
}

const conTotale = (stato: StatoAggiornamento) => stato.fase === 'scarica' && stato.totale > 0

/** Quanto è scaricato da 0 a 100; null se non si può dire (altre fasi, totale ignoto): barra senza misura. */
export function percentuale(stato: StatoAggiornamento): number | null {
  return conTotale(stato) ? Math.min(100, Math.round((stato.scaricati / stato.totale) * 100)) : null
}

/** «12 MB di 85 MB» mentre scarica e il totale è noto. */
export function pesoScaricato(stato: StatoAggiornamento): string | null {
  return conTotale(stato) ? testoAvanzamento({ arrivati_b: stato.scaricati, attesi_b: stato.totale }) : null
}
