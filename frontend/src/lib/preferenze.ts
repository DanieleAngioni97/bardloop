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
          richiesta(`/api/preferenze/${encodeURIComponent(chiave)}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ valore }),
          }).catch(() => {
            // resta nel browser: la prossima scrittura riprova
          })
        }, ATTESA_MS),
      )
    },
  }
}

export const preferenze = creaPreferenze(localStorage, (url, init) => fetch(url, init))
