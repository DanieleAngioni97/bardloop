/**
 * Preferenze dell'interfaccia (altezza dell'onda, formato del tempo). Il server le conserva:
 * l'app installata cambia porta a ogni avvio, e con lei il localStorage del browser. Il
 * localStorage resta come copia per leggerle subito, senza aspettare una richiesta.
 */

type Archivio = Pick<Storage, 'getItem' | 'setItem'>
type Fetch = (url: string, init?: RequestInit) => Promise<Response>

/** Una raffica di scritture (trascinare la maniglia dell'onda) diventa una sola richiesta. */
const ATTESA_MS = 300

export function creaPreferenze(archivio: Archivio, richiesta: Fetch) {
  const timer = new Map<string, ReturnType<typeof setTimeout>>()
  const invia = (chiave: string, valore: string, init: RequestInit = {}) =>
    richiesta(`/api/preferenze/${encodeURIComponent(chiave)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ valore }),
      ...init,
    }).catch(() => {
      // resta nel browser: la prossima scrittura riprova
    })
  return {
    /** Prima di disegnare l'app: copia nel browser quelle del server; senza server tiene le sue. */
    async carica(): Promise<void> {
      try {
        const risposta = await richiesta('/api/preferenze')
        if (!risposta.ok) return
        const dati = (await risposta.json()) as Record<string, string>
        for (const [k, v] of Object.entries(dati)) archivio.setItem(k, v)
      } catch {
        // server non raggiungibile: l'app parte con le preferenze rimaste nel browser
      }
    },
    leggi: (chiave: string): string | null => archivio.getItem(chiave),
    scrivi(chiave: string, valore: string): void {
      archivio.setItem(chiave, valore)
      clearTimeout(timer.get(chiave))
      timer.set(
        chiave,
        setTimeout(() => {
          timer.delete(chiave)
          void invia(chiave, valore)
        }, ATTESA_MS),
      )
    },
    /** Alla chiusura della pagina: manda subito le scritture in attesa, che altrimenti si
     * perderebbero, e al prossimo avvio la copia vecchia del server le sovrascriverebbe. */
    svuota(): void {
      for (const [chiave, t] of timer) {
        clearTimeout(t)
        const valore = archivio.getItem(chiave)
        if (valore !== null) void invia(chiave, valore, { keepalive: true })
      }
      timer.clear()
    },
  }
}

export const preferenze = creaPreferenze(localStorage, (url, init) => fetch(url, init))

window.addEventListener('pagehide', () => preferenze.svuota())
