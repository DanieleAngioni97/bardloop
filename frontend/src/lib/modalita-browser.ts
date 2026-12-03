// Su Linux l'app si apre in una scheda del browser: senza finestra da chiudere, l'uscita è esplicita
// (pulsante «Esci») e la pagina batte ogni pochi secondi, così il server sa che c'è ancora qualcuno.

type Richiesta = (url: string, init?: RequestInit) => Promise<Pick<Response, 'ok' | 'json'>>
type Archivio = Pick<Storage, 'getItem' | 'setItem'>

export const INTERVALLO_BATTITO_MS = 5000
const CHIAVE_TOKEN = 'bardloop-token'
const INTESTAZIONE_TOKEN = 'X-Bardloop-Token'

/** Vero se il server dice che l'interfaccia sta in una scheda del browser (solo Linux). */
export async function sonoNelBrowser(richiesta: Richiesta): Promise<boolean> {
  try {
    const risposta = await richiesta('/api/app')
    if (!risposta.ok) return false
    return ((await risposta.json()) as { browser?: boolean }).browser === true
  } catch {
    return false
  }
}

/**
 * Il token sta nell'indirizzo di avvio (`/?t=…`): lo ricorda la scheda e lo toglie dall'indirizzo,
 * così non finisce nella cronologia né in un segnalibro. Dopo un ricaricamento lo rilegge dalla scheda.
 */
export function leggiToken(search: string, archivio: Archivio, pulisciIndirizzo: () => void): string | null {
  const nellIndirizzo = new URLSearchParams(search).get('t')
  if (nellIndirizzo) {
    archivio.setItem(CHIAVE_TOKEN, nellIndirizzo)
    pulisciIndirizzo()
    return nellIndirizzo
  }
  return archivio.getItem(CHIAVE_TOKEN)
}

export function creaSessioneBrowser(richiesta: Richiesta, token: string | null) {
  const chiama = async (percorso: string) => {
    const risposta = await richiesta(percorso, {
      method: 'POST',
      headers: { [INTESTAZIONE_TOKEN]: token ?? '' },
      keepalive: true,
    })
    return risposta
  }
  return {
    battito: async () => {
      await chiama('/api/app/battito')
    },
    /** Chiude server e motore audio. Il server risponde prima di fermarsi. */
    esci: async () => {
      const risposta = await chiama('/api/app/esci')
      if (!risposta.ok) {
        throw new Error("Non riesco a chiudere l'app da questa scheda: riapri Bardloop dal menu delle applicazioni e riprova")
      }
    },
  }
}

/** «Esci»: con una scheda da salvare chiede conferma, come la finestra dell'app desktop. */
export async function esciDallApp(
  sessione: { esci: () => Promise<void> },
  { sporco, conferma }: { sporco: boolean; conferma: (domanda: string) => boolean },
): Promise<'chiusa' | 'annullata'> {
  if (sporco && !conferma('La scheda ha modifiche non salvate. Uscire senza salvarle?')) return 'annullata'
  await sessione.esci()
  return 'chiusa'
}

/** Batte subito e poi ogni 5 s. Un battito perso (server lento) non ferma gli altri. Restituisce lo stop. */
export function avviaBattito(batti: () => unknown, ogniMs: number = INTERVALLO_BATTITO_MS): () => void {
  const colpo = () => {
    try {
      void Promise.resolve(batti()).catch(() => {})
    } catch {
      // il prossimo battito riprova
    }
  }
  colpo()
  const timer = setInterval(colpo, ogniMs)
  return () => clearInterval(timer)
}
