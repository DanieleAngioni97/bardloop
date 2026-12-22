import type { Diagnostica } from './diagnostica'
import type { Predefiniti } from './predefiniti'

/** Le API e le frequenze di questo sistema: la risposta di GET /api/audio/opzioni. */
export type OpzioniAudio = {
  api: { id: Predefiniti['api_audio']; nome: string }[]
  frequenze_hz: number[]
  /** i livelli di qualità con ciò che fissano su questo sistema (buffer minimo di Windows compreso) */
  qualita: { id: Predefiniti['qualita']; nome: string; frequenza_hz: number; buffer_ms: number }[]
  predefiniti: {
    api_audio: Predefiniti['api_audio']
    qualita: Predefiniti['qualita']
    frequenza_hz: number
    buffer_ms: number
  }
}

/** I valori che il pulsante «Applica» manda al server. */
export type ImpostazioniAudio = Pick<Predefiniti, 'api_audio' | 'qualita' | 'frequenza_hz' | 'buffer_ms'>

export const BUFFER_MIN_MS = 10
export const BUFFER_MAX_MS = 500

export function audioSalvato(p: Predefiniti): ImpostazioniAudio {
  return { api_audio: p.api_audio, qualita: p.qualita, frequenza_hz: p.frequenza_hz, buffer_ms: p.buffer_ms }
}

/** Quello che «Rimetti i predefiniti nei campi» rimette (senza applicarlo): l'API predefinita, il livello predefinito, nessuno scavalcamento. */
export function audioDiFabbrica(o: OpzioniAudio): ImpostazioniAudio {
  return { api_audio: o.predefiniti.api_audio, qualita: o.predefiniti.qualita, frequenza_hz: null, buffer_ms: null }
}

export function audioUguale(a: ImpostazioniAudio, b: ImpostazioniAudio): boolean {
  return (
    a.api_audio === b.api_audio &&
    a.qualita === b.qualita &&
    a.frequenza_hz === b.frequenza_hz &&
    a.buffer_ms === b.buffer_ms
  )
}

/** Sceglie un livello di qualità: decide lui frequenza e buffer, quindi gli scavalcamenti avanzati si tolgono. */
export function cambiaQualita(bozza: ImpostazioniAudio, qualita: ImpostazioniAudio['qualita']): ImpostazioniAudio {
  return { ...bozza, qualita, frequenza_hz: null, buffer_ms: null }
}

/** Frequenza e buffer che Pd riceverà con queste scelte: il livello, salvo gli scavalcamenti. */
export function valoriEffettivi(o: OpzioniAudio, audio: ImpostazioniAudio): { frequenza_hz: number; buffer_ms: number } {
  const livello = o.qualita.find((q) => q.id === audio.qualita) ?? o.predefiniti
  return { frequenza_hz: audio.frequenza_hz ?? livello.frequenza_hz, buffer_ms: audio.buffer_ms ?? livello.buffer_ms }
}

export function bufferValido(ms: number): boolean {
  return Number.isInteger(ms) && ms >= BUFFER_MIN_MS && ms <= BUFFER_MAX_MS
}

/**
 * Pd riporta la frequenza che gli è stata chiesta; se ne riporta un'altra l'audio non è quello
 * scelto. Tace finché Pd non l'ha detta.
 */
export function avvisoFrequenza(d: Diagnostica): string | null {
  if (d.frequenza_vera_hz === null || d.frequenza_vera_hz === d.frequenza_hz) return null
  return `Hai chiesto ${d.frequenza_hz} Hz, ma Pd riporta ${d.frequenza_vera_hz} Hz: l'audio non gira alla frequenza scelta.`
}

/** Frequenza da cui in su l'avviso sul peso compare. */
export const FREQUENZA_PESANTE_HZ = 88200

/** Memoria di Pd per la frequenza: 2 deck x 300 s x frequenza x 2 canali x 8 byte, in MB. */
export function memoriaPdMb(hz: number): number {
  return (2 * 300 * hz * 2 * 8) / 1_000_000
}

/** Quanto pesa su disco la cache dei brani convertiti rispetto a 48000 Hz (4 byte x frequenza al secondo, stereo a 16 bit). */
function pesoDisco(hz: number): string {
  const volte = hz / 48000
  if (volte < 1.95) return 'quasi il doppio'
  if (volte < 2.05) return 'il doppio'
  if (Math.abs(volte - 4) < 0.05) return 'il quadruplo'
  return `circa ${Math.round(volte)} volte quanto a 48000 Hz`
}

/** Alle frequenze alte Pd pesa su memoria e disco: lo dice, con i numeri calcolati. Tace a 44100 e 48000. */
export function avvisoPesoFrequenza(hz: number): string | null {
  if (hz < FREQUENZA_PESANTE_HZ) return null
  const mb = Math.round(memoriaPdMb(hz) / 50) * 50
  return `A ${hz} Hz Pd usa circa ${mb} MB di memoria e i brani convertiti occupano ${pesoDisco(hz)} su disco. Su un PC lento meglio 44100 o 48000.`
}

/** Salva i valori (il server riavvia il motore se sono cambiati) e dice cosa ha tenuto. */
export async function applicaAudio(
  predefiniti: { modifica(cambio: Partial<Predefiniti>): Promise<Predefiniti> },
  bozza: ImpostazioniAudio,
): Promise<ImpostazioniAudio> {
  return audioSalvato(await predefiniti.modifica(bozza))
}

/** Quanto aspettare dopo il riavvio prima della seconda lettura: Pd deve aver detto la frequenza vera, e lo stato del motore deve essere arrivato. */
export const ATTESA_DOPO_RIAVVIO_MS = 1500

/** Il motore parte in background: finché è «avvio» si riguarda a questo passo, al massimo tante volte. */
export const ATTESA_AVVIO_MS = 1000
export const MAX_ATTESE_AVVIO = 15

export type StatoMotore = { stato: 'attivo' | 'avvio' | 'spento' | 'errore'; messaggio: string | null }

/**
 * Dopo «Applica»: legge la diagnostica subito, aspetta che il motore sia ripartito (su un PC lento
 * resta «avvio» per qualche secondo), e solo se non è in errore né ancora in avvio dice che l'audio
 * è applicato; poi legge la diagnostica una seconda volta, perché la prima non ha ancora la
 * frequenza che Pd riporta dopo il riavvio.
 */
export async function dopoApplicazione(o: {
  motore: () => StatoMotore
  aggiorna: () => Promise<void>
  avviso: (testo: string) => void
  attendi: (ms: number) => Promise<void>
  /** false dopo lo smontaggio: non si fa più niente */
  vivo: () => boolean
}): Promise<void> {
  await o.aggiorna()
  await o.attendi(ATTESA_DOPO_RIAVVIO_MS)
  for (let i = 0; i < MAX_ATTESE_AVVIO && o.motore().stato === 'avvio'; i++) {
    if (!o.vivo()) return
    await o.attendi(ATTESA_AVVIO_MS)
  }
  if (!o.vivo()) return
  const stato = o.motore().stato
  if (stato !== 'errore' && stato !== 'avvio') o.avviso('Audio di Pd applicato')
  await o.aggiorna()
}
