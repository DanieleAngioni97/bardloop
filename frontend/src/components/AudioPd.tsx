import { useEffect, useRef, useState } from 'react'
import { api, type StatoLettore } from '../api'
import { useComandi } from '../comandi'
import {
  applicaAudio,
  audioDiFabbrica,
  audioSalvato,
  audioUguale,
  avvisoFrequenza,
  avvisoPesoFrequenza,
  BUFFER_MAX_MS,
  BUFFER_MIN_MS,
  bufferValido,
  cambiaQualita,
  dopoApplicazione,
  type ImpostazioniAudio,
  type OpzioniAudio,
  valoriEffettivi,
} from '../lib/audio-pd'
import { predefiniti } from '../lib/predefiniti'
import type { LetturaDiagnostica } from '../useDiagnostica'
import { CampoNumero } from './CampoNumero'
import { RigaImpostazione } from './RigaImpostazione'

type Props = {
  /** le scelte di questo sistema; null finché il server non le ha date */
  opzioni: OpzioniAudio | null
  /** quello che il server ha salvato e il motore sta usando */
  salvato: ImpostazioniAudio
  /** quello che i controlli mostrano ora, anche se non è ancora applicato */
  bozza: ImpostazioniAudio
  /** il motore sta ripartendo: i controlli aspettano */
  inCorso: boolean
  errore: string | null
  /** il messaggio del motore se non è ripartito */
  erroreMotore: string | null
  /** Pd riporta una frequenza diversa da quella chiesta */
  avvisoFrequenza: string | null
  /** i valori salvati sono stati letti dal server: prima, «Applica» rimanderebbe quelli di fabbrica come se fossero i salvati */
  valoriLetti: boolean
  onCambia: (b: ImpostazioniAudio) => void
  onApplica: () => void
  onRipristina: () => void
}

function descrizioneAttuale(opzioni: OpzioniAudio, audio: ImpostazioniAudio): string {
  const api = opzioni.api.find((a) => a.id === audio.api_audio)?.nome ?? audio.api_audio
  const qualita = opzioni.qualita.find((q) => q.id === audio.qualita)?.nome ?? audio.qualita
  const { frequenza_hz, buffer_ms } = valoriEffettivi(opzioni, audio)
  return `${api}, qualità ${qualita}, ${frequenza_hz} Hz, buffer ${buffer_ms} ms`
}

/** La qualità e le scelte con cui Pd apre la scheda audio, ciascuna spiegata, e il pulsante che le applica. */
export function VistaAudioPd({
  opzioni,
  salvato,
  bozza,
  inCorso,
  errore,
  erroreMotore,
  avvisoFrequenza,
  valoriLetti,
  onCambia,
  onApplica,
  onRipristina,
}: Props) {
  const modificato = !audioUguale(bozza, salvato)
  const diFabbrica = opzioni !== null && audioUguale(bozza, audioDiFabbrica(opzioni))
  const unaApi = opzioni !== null && opzioni.api.length < 2
  const manuale = bozza.buffer_ms !== null
  // cosa fissa il livello scelto, senza gli scavalcamenti: è il valore di «Automatico»
  const livello = opzioni && valoriEffettivi(opzioni, cambiaQualita(bozza, bozza.qualita))
  const peso = opzioni && avvisoPesoFrequenza(valoriEffettivi(opzioni, bozza).frequenza_hz)
  const scavalcato = bozza.frequenza_hz !== null || manuale

  return (
    <div className="imp-gruppo audio-pd">
      <h3>Audio di Pd</h3>
      {opzioni === null || livello === null ? (
        !errore && <p className="imp-nota">Leggo le opzioni…</p>
      ) : (
        <>
          <div className="imp-griglia">
            <RigaImpostazione etichetta="Qualità">
              <select
                value={bozza.qualita}
                disabled={inCorso}
                aria-label="Qualità"
                onChange={(e) => onCambia(cambiaQualita(bozza, e.target.value as ImpostazioniAudio['qualita']))}
              >
                {opzioni.qualita.map((q) => (
                  <option key={q.id} value={q.id}>
                    {q.nome}
                  </option>
                ))}
              </select>
              <p className="imp-nota">
                Più bassa vuol dire meno memoria e meno lavoro per il computer, ma un suono meno ricco: è la scelta
                giusta per un PC vecchio o con poca memoria. Più alta dà un suono più pieno e pesa di più. Il livello
                sceglie da solo frequenza e buffer; chi vuole può cambiarli sotto, nelle opzioni avanzate.
              </p>
            </RigaImpostazione>

            <RigaImpostazione etichetta="API audio">
              <select
                value={bozza.api_audio}
                disabled={inCorso || unaApi}
                aria-label="API audio"
                onChange={(e) => onCambia({ ...bozza, api_audio: e.target.value as ImpostazioniAudio['api_audio'] })}
              >
                {opzioni.api.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.nome}
                  </option>
                ))}
              </select>
              <p className="imp-nota">
                È il modo in cui Bardloop parla con la scheda audio. «Predefinita» è quella che il sistema usa di
                solito: cambiala solo se non senti niente o senti disturbi.
                {unaApi && ' Su questo sistema c’è una sola API: non c’è niente da scegliere.'}
              </p>
              <p className="imp-nota audio-pd-pd">
                Per chi conosce Pd: «Predefinita» è l&apos;API consigliata per questo sistema; le altre passano{' '}
                <code>-mmio</code> o <code>-portaudio</code>. Con un&apos;API diversa dalla predefinita
                l&apos;uscita la sceglie Pd, non Bardloop.
              </p>
            </RigaImpostazione>
          </div>

          <details className="audio-pd-avanzate" open={scavalcato}>
            <summary>Opzioni avanzate</summary>
            <div className="imp-griglia">
              <RigaImpostazione etichetta="Frequenza">
                <select
                  value={bozza.frequenza_hz ?? 'automatica'}
                  disabled={inCorso}
                  aria-label="Frequenza"
                  onChange={(e) =>
                    onCambia({
                      ...bozza,
                      frequenza_hz: e.target.value === 'automatica' ? null : (Number(e.target.value) as ImpostazioniAudio['frequenza_hz']),
                    })
                  }
                >
                  <option value="automatica">Automatica ({livello.frequenza_hz} Hz)</option>
                  {opzioni.frequenze_hz.map((hz) => (
                    <option key={hz} value={hz}>
                      {hz} Hz
                    </option>
                  ))}
                </select>
                <p className="imp-nota">
                  Quante misure al secondo ha il suono. «Automatica» usa quella della Qualità; scegline un&apos;altra solo
                  se la scheda audio del sistema è impostata così. Più alta non vuol dire meglio: pesa di più sul
                  computer. Alla prima riproduzione a una nuova frequenza i brani vanno preparati, e può volerci un
                  attimo.
                </p>
                <p className="imp-nota audio-pd-pd">
                  Per chi conosce Pd: il flag <code>-r</code>. Pd riporta la frequenza chiesta, non quella del dispositivo:
                  se sono diverse converte il sistema (vedi la diagnostica qui sotto).
                </p>
                {peso && <p className="audio-pd-avviso">{peso}</p>}
                {avvisoFrequenza && (
                  <p className="audio-pd-avviso" role="status">
                    {avvisoFrequenza}
                  </p>
                )}
              </RigaImpostazione>

              <RigaImpostazione etichetta="Buffer">
                <span className="audio-pd-buffer">
                  <select
                    value={manuale ? 'manuale' : 'automatico'}
                    disabled={inCorso}
                    aria-label="Buffer"
                    onChange={(e) => onCambia({ ...bozza, buffer_ms: e.target.value === 'manuale' ? livello.buffer_ms : null })}
                  >
                    <option value="automatico">Automatico ({livello.buffer_ms} ms)</option>
                    <option value="manuale">Lo scelgo io</option>
                  </select>
                  {manuale && (
                    <CampoNumero
                      valore={bozza.buffer_ms ?? livello.buffer_ms}
                      min={BUFFER_MIN_MS}
                      max={BUFFER_MAX_MS}
                      step={5}
                      unita="ms"
                      etichetta="Buffer in millisecondi"
                      disabled={inCorso}
                      onSalva={(n) => {
                        const ms = Math.round(n)
                        if (bufferValido(ms)) onCambia({ ...bozza, buffer_ms: ms })
                      }}
                    />
                  )}
                </span>
                <p className="imp-nota">
                  Quanto suono Pd prepara in anticipo, da {BUFFER_MIN_MS} a {BUFFER_MAX_MS} ms. Più è alto, meno scatti
                  e disturbi, ma il suono arriva più in ritardo quando premi un tasto. «Automatico» usa il valore della
                  Qualità scelta.
                </p>
                <p className="imp-nota audio-pd-pd">
                  Per chi conosce Pd: il flag <code>-audiobuf</code>, in millisecondi. Se la diagnostica segnala
                  interruzioni, prova ad alzarlo.
                </p>
              </RigaImpostazione>
            </div>
          </details>
        </>
      )}

      <div className="audio-pd-azioni">
        <button className="primario" onClick={onApplica} disabled={inCorso || !modificato || !valoriLetti}>
          {inCorso ? 'Riavvio del motore…' : 'Applica e riavvia il motore'}
        </button>
        <button onClick={onRipristina} disabled={inCorso || opzioni === null || diFabbrica}>
          Rimetti i predefiniti nei campi
        </button>
      </div>
      <p className="imp-nota">
        Applicando, il motore riparte: l&apos;audio si interrompe un attimo e il brano riprende dallo stesso punto.
        {opzioni && ` Ora: ${descrizioneAttuale(opzioni, salvato)}.`}
      </p>
      {inCorso && (
        <p className="audio-pd-stato" role="status">
          Il motore sta ripartendo con le nuove impostazioni…
        </p>
      )}
      {errore && (
        <p className="audio-pd-errore" role="alert">
          {errore}
        </p>
      )}
      {erroreMotore && (
        <p className="audio-pd-errore" role="alert">
          {`Il motore non è ripartito: ${erroreMotore}`}
        </p>
      )}
    </div>
  )
}

export function AudioPd({ motore, diagnostica }: { motore: StatoLettore['motore']; diagnostica: LetturaDiagnostica }) {
  const { avviso } = useComandi()
  const [opzioni, setOpzioni] = useState<OpzioniAudio | null>(null)
  const [salvato, setSalvato] = useState(() => audioSalvato(predefiniti.valori()))
  // quello che si sta scegliendo; null finché non si tocca niente, così segue il salvato
  const [scelto, setScelto] = useState<ImpostazioniAudio | null>(null)
  const [inCorso, setInCorso] = useState(false)
  const [errore, setErrore] = useState<string | null>(null)
  const [applicato, setApplicato] = useState(false)
  // finché i valori salvati non sono letti, quelli mostrati sono di fabbrica e «Applica» resta fermo
  const [valoriLetti, setValoriLetti] = useState(false)
  // lo stato più recente del motore, per giudicarlo dopo l'attesa e non com'era al clic; e se la vista c'è ancora
  const motoreUltimo = useRef(motore)
  const montata = useRef(true)
  useEffect(() => {
    motoreUltimo.current = motore
  })
  useEffect(() => {
    montata.current = true
    return () => {
      montata.current = false
    }
  }, [])

  useEffect(() => {
    // le risposte che arrivano dopo lo smontaggio non toccano più lo stato
    let vivo = true
    api
      .opzioniAudio()
      .then((o) => vivo && setOpzioni(o))
      .catch((e: Error) => vivo && setErrore(e.message))
    // di nuovo dal server: l'ultima volta potrebbero essere stati cambiati da un'altra finestra
    void predefiniti.carica().then((letti) => {
      if (!vivo) return
      if (letti) {
        setSalvato(audioSalvato(predefiniti.valori()))
        setValoriLetti(true)
      } else {
        setErrore('Non riesco a leggere le impostazioni salvate: quelle che vedi potrebbero non essere quelle in uso. Riapri le Impostazioni quando il server risponde.')
      }
    })
    return () => {
      vivo = false
    }
  }, [])

  const applica = async () => {
    setInCorso(true)
    setErrore(null)
    try {
      setSalvato(await applicaAudio(predefiniti, scelto ?? salvato))
      setScelto(null)
      setApplicato(true)
      // l'avviso di successo e la seconda lettura (con la frequenza che Pd riporta) vengono dopo il riavvio
      await dopoApplicazione({
        motore: () => motoreUltimo.current,
        aggiorna: diagnostica.aggiorna,
        avviso,
        attendi: (ms) => new Promise((ok) => setTimeout(ok, ms)),
        vivo: () => montata.current,
      })
    } catch (e) {
      if (montata.current) setErrore((e as Error).message)
    } finally {
      if (montata.current) setInCorso(false)
    }
  }

  const lettura = diagnostica.dati
  return (
    <VistaAudioPd
      opzioni={opzioni}
      salvato={salvato}
      bozza={scelto ?? salvato}
      inCorso={inCorso}
      errore={errore}
      erroreMotore={applicato && motore.stato === 'errore' ? (motore.messaggio ?? 'senza dettagli') : null}
      avvisoFrequenza={!inCorso && !diagnostica.inCorso && lettura ? avvisoFrequenza(lettura) : null}
      valoriLetti={valoriLetti}
      onCambia={setScelto}
      onApplica={() => void applica()}
      onRipristina={() => opzioni && setScelto(audioDiFabbrica(opzioni))}
    />
  )
}
