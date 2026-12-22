/**
 * Valori predefiniti scelti nelle Impostazioni (dissolvenza tra brani, musica sotto i colpi, soglia
 * colpo/loop, volume della soundboard, salto delle schede nuove, tema, colori personali e audio di
 * Pd). Il server li conserva e applica i suoi; l'interfaccia li legge al momento dell'uso (soglia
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
  /** come Pd parla con la scheda audio; cambiarli riavvia il motore (vedi lib/audio-pd.ts) */
  api_audio: 'predefinita' | 'portaudio' | 'mmio'
  /** il livello decide frequenza e buffer; i due campi sotto, se non sono null, lo scavalcano */
  qualita: 'alta' | 'normale' | 'bassa'
  /** null: la frequenza del livello */
  frequenza_hz: 22050 | 32000 | 44100 | 48000 | 88200 | 96000 | null
  /** null: il buffer del livello (o, se non ne ha, quello del sistema) */
  buffer_ms: number | null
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
  api_audio: 'predefinita',
  qualita: 'bassa',
  frequenza_hz: null,
  buffer_ms: null,
}

type Fetch = (url: string, init?: RequestInit) => Promise<Response>

export function creaPredefiniti(richiesta: Fetch) {
  let correnti = PREDEFINITI_DI_FABBRICA
  // ultimo cambio in corso: il successivo parte quando ha finito, così si fonde sui valori già confermati
  let coda: Promise<unknown> = Promise.resolve()
  async function carica(): Promise<boolean> {
    try {
      const risposta = await richiesta('/api/predefiniti')
      if (!risposta.ok) return false
      correnti = (await risposta.json()) as Predefiniti
      return true
    } catch {
      // server non raggiungibile: valgono quelli di fabbrica
      return false
    }
  }
  async function salva(nuovi: Predefiniti): Promise<Predefiniti> {
    try {
      const risposta = await richiesta('/api/predefiniti', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(nuovi),
      })
      if (!risposta.ok) throw new Error(`valore non accettato (${risposta.status})`)
      correnti = (await risposta.json()) as Predefiniti
      return correnti
    } catch (errore) {
      // il server può aver applicato qualcosa, o un'altra finestra aver cambiato i valori: si rilegge,
      // così il prossimo salvataggio parte da ciò che il server ha davvero
      await carica()
      throw errore
    }
  }
  return {
    /** Prima di disegnare l'app; senza server restano quelli di fabbrica. Dice se i valori del server sono stati letti. */
    carica,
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
