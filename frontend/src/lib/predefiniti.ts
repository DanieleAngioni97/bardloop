/**
 * Valori predefiniti scelti nelle Impostazioni (dissolvenza tra brani, musica sotto i colpi, soglia
 * colpo/loop, volume della soundboard, salto delle schede nuove, tema e colori personali). Il
 * server li conserva e applica i suoi; l'interfaccia li legge al momento dell'uso (soglia
 * all'import, salto nell'editor, tema all'avvio).
 */

import type { ColoriPersonali } from './colori'

export type Predefiniti = {
  dissolvenza_brani_ms: number
  /** guadagno della musica sotto un colpo, da 0 a 1 */
  musica_sotto_colpi: number
  soglia_colpo_s: number
  volume_soundboard: number
  salto_schede_nuove_ms: number
  /** l'id del tema scelto (lib/temi.ts); uno sconosciuto vale «base» */
  tema: string
  /** false: i colori del tema restano, gli ornamenti no */
  decorazioni: boolean
  /** i tre colori del tema «Personale» */
  colori_personali: ColoriPersonali
}

export const PREDEFINITI_DI_FABBRICA: Predefiniti = {
  dissolvenza_brani_ms: 3000,
  musica_sotto_colpi: 0.5,
  soglia_colpo_s: 10,
  volume_soundboard: 1,
  salto_schede_nuove_ms: 1000,
  tema: 'base',
  decorazioni: true,
  colori_personali: { fondo: '#12131f', primario: '#4fe3d6', secondario: '#f2b33d' },
}

type Fetch = (url: string, init?: RequestInit) => Promise<Response>

export function creaPredefiniti(richiesta: Fetch) {
  let correnti = PREDEFINITI_DI_FABBRICA
  // ultimo cambio in corso: il successivo parte quando ha finito, così si fonde sui valori già confermati
  let coda: Promise<unknown> = Promise.resolve()
  async function salva(nuovi: Predefiniti): Promise<Predefiniti> {
    const risposta = await richiesta('/api/predefiniti', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(nuovi),
    })
    if (!risposta.ok) throw new Error(`valore non accettato (${risposta.status})`)
    correnti = (await risposta.json()) as Predefiniti
    return correnti
  }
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
    salva,
    /** Cambia solo alcuni valori; due cambi ravvicinati si mettono in fila. */
    modifica(cambio: Partial<Predefiniti>): Promise<Predefiniti> {
      const esito = coda.then(() => salva({ ...correnti, ...cambio }))
      coda = esito.catch(() => {})
      return esito
    },
  }
}

export const predefiniti = creaPredefiniti((url, init) => fetch(url, init))
