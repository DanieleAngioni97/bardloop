/** Cosa sta facendo Pd: la risposta di GET /api/diagnostica. */
export type Diagnostica = {
  app: string
  sistema: string
  stato_motore: string
  messaggio_motore: string | null
  percorso_pd: string | null
  /** null: l'installazione di Pd non la dichiara */
  versione_pd: string | null
  /** null: Pd non è mai partito */
  riga_di_comando: string | null
  frequenza_hz: number
  buffer_ms: number
  /** l'elenco di `pd -listdev`, chiesto a Pd a ogni richiesta; vuoto se Pd non risponde */
  dispositivi: string
  stderr: string[]
  /** l'uscita che Pd ha aperto (o la predefinita del sistema); null se non nota */
  dispositivo_uscita: string | null
  /** la frequenza dell'uscita, letta dal sistema; null: vedi `frequenza_dispositivo_nota` */
  frequenza_dispositivo_hz: number | null
  /** perché la frequenza dell'uscita non si legge (in italiano) */
  frequenza_dispositivo_nota: string | null
  /** la frequenza che Pd riporta; null finché non l'ha detta. Pd riporta quella chiesta, non quella del dispositivo */
  frequenza_vera_hz: number | null
  /** le righe di `stderr` che indicano un problema audio */
  problemi_audio: ProblemaAudio[]
}

export type ProblemaAudio = {
  tipo: 'interruzione' | 'apertura' | 'blocco' | 'frequenza'
  riga: string
  /** solo per `frequenza`: la frequenza chiesta a Pd */
  frequenza_chiesta_hz?: number | null
  /** solo per `frequenza`: quella che Pd ha usato davvero */
  frequenza_usata_hz?: number | null
}

const CONSIGLIO_FREQUENZA = 'Scegli la stessa frequenza nelle impostazioni avanzate o nel pannello audio di Windows.'

export type Riepilogo = {
  /** le frequenze, una riga ciascuna */
  frequenze: string[]
  /** cosa non va, in italiano semplice; vuoto se non c'è niente da segnalare */
  avvisi: string[]
}

/** Le frequenze messe una accanto all'altra e gli avvisi: quello che serve a capire un audio disturbato. */
export function riepilogoDiagnostica(d: Diagnostica): Riepilogo {
  const pd = d.frequenza_vera_hz ?? d.frequenza_hz
  const dispositivo = d.frequenza_dispositivo_hz
  const frequenze = [
    dispositivo !== null
      ? `Uscita audio${d.dispositivo_uscita ? ` (${d.dispositivo_uscita})` : ''}: ${dispositivo} Hz`
      : `Uscita audio: frequenza non letta. ${d.frequenza_dispositivo_nota ?? ''}`.trim(),
    `Chiesta a Pd: ${d.frequenza_hz} Hz`,
    d.frequenza_vera_hz !== null ? `Riportata da Pd: ${d.frequenza_vera_hz} Hz` : 'Riportata da Pd: non ancora',
  ]
  const avvisi: string[] = []
  if (dispositivo !== null && dispositivo !== pd) {
    avvisi.push(
      `Il sistema converte da ${pd} a ${dispositivo} Hz: di solito va bene, ma se senti disturbi prova a impostare l'uscita a ${pd} Hz.`,
    )
  }
  const quanti = (tipo: ProblemaAudio['tipo']) => d.problemi_audio.filter((p) => p.tipo === tipo).length
  const interruzioni = quanti('interruzione')
  if (interruzioni > 0) {
    const numero = interruzioni === 1 ? '1 interruzione' : `${interruzioni} interruzioni`
    avvisi.push(`Pd ha segnalato ${numero}: prova un buffer più grande.`)
  }
  if (quanti('apertura') > 0) {
    avvisi.push("Pd non è riuscito ad aprire o usare l'uscita audio: controlla che sia collegata e libera.")
  }
  if (quanti('blocco') > 0) {
    avvisi.push("L'uscita audio ha smesso di rispondere: controlla che sia collegata, poi riavvia il motore.")
  }
  const frequenza = d.problemi_audio.findLast((p) => p.tipo === 'frequenza')
  if (frequenza) {
    const { frequenza_chiesta_hz: chiesta, frequenza_usata_hz: usata } = frequenza
    avvisi.push(
      chiesta != null && usata != null
        ? `L'uscita audio non usa la frequenza chiesta a Pd (${chiesta} Hz): Pd ne ha usata un'altra (${usata} Hz). ${CONSIGLIO_FREQUENZA}`
        : `La frequenza dell'uscita audio è diversa da quella chiesta a Pd. ${CONSIGLIO_FREQUENZA}`,
    )
  }
  return { frequenze, avvisi }
}

/** Tutto in testo semplice, da incollare in un messaggio: a chi aiuta non serve altro. */
export function testoDiagnostica(d: Diagnostica): string {
  const frequenzaNonRetta = d.problemi_audio
    .filter((p) => p.tipo === 'frequenza')
    .map((p) =>
      p.frequenza_chiesta_hz != null && p.frequenza_usata_hz != null
        ? `Frequenza non retta dall'uscita: chiesti ${p.frequenza_chiesta_hz} Hz, Pd ne ha usati ${p.frequenza_usata_hz} Hz. ${CONSIGLIO_FREQUENZA}`
        : `Frequenza non retta dall'uscita: la frequenza dell'uscita è diversa da quella chiesta a Pd. ${CONSIGLIO_FREQUENZA}`,
    )
  const motore = d.messaggio_motore ? `${d.stato_motore} (${d.messaggio_motore})` : d.stato_motore
  return [
    `Diagnostica del motore - Bardloop ${d.app}`,
    `Sistema: ${d.sistema}`,
    `Motore: ${motore}`,
    `Percorso di Pd: ${d.percorso_pd ?? 'non trovato'}`,
    `Versione di Pd: ${d.versione_pd ?? 'non nota'}`,
    `Frequenza chiesta: ${d.frequenza_hz} Hz`,
    `Frequenza riportata da Pd: ${d.frequenza_vera_hz === null ? 'non ancora' : `${d.frequenza_vera_hz} Hz`}`,
    `Frequenza dell'uscita audio: ${
      d.frequenza_dispositivo_hz === null
        ? `non letta (${d.frequenza_dispositivo_nota ?? 'motivo non noto'})`
        : `${d.frequenza_dispositivo_hz} Hz`
    }`,
    `Uscita audio: ${d.dispositivo_uscita ?? 'non nota'}`,
    `Buffer chiesto: ${d.buffer_ms} ms`,
    `Problemi audio visti nelle righe di Pd: ${d.problemi_audio.length}`,
    ...frequenzaNonRetta,
    '',
    'Riga di comando di Pd:',
    d.riga_di_comando ?? 'Pd non è partito',
    '',
    'Dispositivi audio come li numera Pd:',
    d.dispositivi.trim() || 'Pd non ha risposto',
    '',
    `Ultime righe scritte da Pd (${d.stderr.length}):`,
    d.stderr.length > 0 ? d.stderr.join('\n') : 'Pd non ha scritto niente',
  ].join('\n')
}

/** Mette il testo negli appunti; false se il sistema non lo permette (il chiamante lo dice). */
export async function copiaTesto(testo: string, appunti: Pick<Clipboard, 'writeText'> | undefined): Promise<boolean> {
  if (!appunti) return false
  try {
    await appunti.writeText(testo)
    return true
  } catch {
    return false
  }
}
