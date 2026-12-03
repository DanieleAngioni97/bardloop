/**
 * Valori predefiniti scelti nelle Impostazioni (dissolvenza tra brani, musica sotto i colpi, soglia
 * colpo/loop, volume della soundboard, salto delle schede nuove). Il server li conserva e applica
 * i suoi; l'interfaccia li legge al momento dell'uso (soglia all'import, salto nell'editor).
 */

export type Predefiniti = {
  dissolvenza_brani_ms: number
  /** guadagno della musica sotto un colpo, da 0 a 1 */
  musica_sotto_colpi: number
  soglia_colpo_s: number
  volume_soundboard: number
  salto_schede_nuove_ms: number
}

export const PREDEFINITI_DI_FABBRICA: Predefiniti = {
  dissolvenza_brani_ms: 3000,
  musica_sotto_colpi: 0.5,
  soglia_colpo_s: 10,
  volume_soundboard: 1,
  salto_schede_nuove_ms: 1000,
}

type Fetch = (url: string, init?: RequestInit) => Promise<Response>

export function creaPredefiniti(richiesta: Fetch) {
  let correnti = PREDEFINITI_DI_FABBRICA
  return {
    /** Prima di disegnare l'app; senza server restano quelli di fabbrica. */
    async carica(): Promise<void> {
      try {
        const risposta = await richiesta('/api/predefiniti')
        if (risposta.ok) correnti = (await risposta.json()) as Predefiniti
      } catch {
        // server non raggiungibile: valgono quelli di fabbrica
      }
    },
    valori: (): Predefiniti => correnti,
    /** Li manda tutti al server; un valore rifiutato lascia quelli di prima e diventa un errore. */
    async salva(nuovi: Predefiniti): Promise<Predefiniti> {
      const risposta = await richiesta('/api/predefiniti', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(nuovi),
      })
      if (!risposta.ok) throw new Error(`valore non accettato (${risposta.status})`)
      correnti = (await risposta.json()) as Predefiniti
      return correnti
    },
  }
}

export const predefiniti = creaPredefiniti((url, init) => fetch(url, init))
