import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { Sospetto } from '../api'
import type { Scheda } from '../lib/editor'
import { battutaPresa, gestoBattuta, gestoOnda, marcatoreAl, sogliaDiTrascinamento, tastoSceglieMarcatore } from '../lib/gesti-battuta'
import { inizioBattuta, segniRighello, type Griglia } from '../lib/tempo'
import { ALTEZZA_ONDA, altezzaOnda, scorrimentoPerSeguire } from '../lib/vista'
import { preferenze } from '../lib/preferenze'
import { alCambioTema, versioneTema } from '../lib/temi'

type Props = {
  picchi: number[]
  puntiAlSecondo: number
  scheda: Scheda
  pixelAlSecondo: number
  cursore: number
  testina: number | null
  selezionata: number | 'fine' | null
  /** La sezione dove sta la testina del lettore */
  suona: number | 'fine' | null
  /** Porta la vista a questo istante (cambia `n` per ripetere lo stesso salto). */
  vaiA: { t: number; n: number } | null
  onCursore: (t: number, libero: boolean) => void
  /** Doppio clic su un punto vuoto: come Reaper, cursore e testina vanno lì */
  onDoppioClic: (t: number, libero: boolean) => void
  onSeleziona: (i: number | 'fine') => void
  /** `libero`: Maiuscolo premuto, niente aggancio alle battute */
  onSposta: (i: number | 'fine', t: number, libero: boolean) => void
  onPre: (i: number, t: number, libero: boolean) => void
  /** Inizia il trascinamento della striscia delle battute: la griglia di adesso è la partenza */
  onPrendiGriglia: () => void
  /** Durante il trascinamento: di quanti secondi spostare la griglia rispetto alla partenza */
  onSpostaGriglia: (delta_s: number) => void
  /** Trascinando una battuta: `sola` (Alt) sposta solo lei, altrimenti anche le successive */
  onSpostaBattuta: (n: number, t: number, sola: boolean) => void
  /** Doppio clic o Alt+clic sul rombo di un marcatore di tempo: lo toglie. */
  onTogliMarcatore: (n: number) => void
  /** Il tratto selezionato, evidenziato sull'onda */
  tratto: { da: number; a: number } | null
  /** Trascinando su un punto vuoto si seleziona un tratto; un clic lo toglie (null) */
  onTratto: (tratto: { da: number; a: number } | null, libero: boolean) => void
  /** Maiuscolo+clic su un punto vuoto: il tratto va dal cursore a quel punto */
  onEstendiTratto: (t: number) => void
  /** I punti da controllare: un segno in alto sull'onda */
  sospetti: Sospetto[]
  onSospetto: (sospetto: Sospetto) => void
  /** Il marcatore che mostra il pannello, evidenziato sulla striscia */
  marcatoreScelto: number | null
  /** Il marcatore scelto con un clic: quello che Canc toglie, con un'evidenziazione più forte */
  marcatoreSelezionato: number | null
  /** Clic su un rombo senza trascinare: il pannello mostra quel marcatore; clic su una linea senza marcatore (null): nessuno */
  onScegliMarcatore: (n: number | null) => void
  /** La sezione con il nome in modifica sull'onda (Invio o doppio clic sul nome) */
  rinominando: number | null
  onAvviaRinomina: (i: number) => void
  onRinomina: (i: number, nome: string) => void
  onFineRinomina: () => void
}

const CHIAVE_ALTEZZA = 'lettore.altezzaOnda'

/** Colori presi dal tema, così il disegno su canvas resta coerente con il CSS. */
function colore(nome: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(nome).trim()
}

export function Waveform(props: Props) {
  const { picchi, puntiAlSecondo, scheda, pixelAlSecondo } = props
  const tela = useRef<HTMLCanvasElement>(null)
  const piano = useRef<HTMLDivElement>(null)
  const scorri = useRef<HTMLDivElement>(null)
  const trascinando = useRef(false)
  const [altezza, setAltezza] = useState(() => altezzaOnda(preferenze.leggi(CHIAVE_ALTEZZA)))
  const cambiaAltezza = (valore: number) => {
    const nuova = altezzaOnda(String(valore))
    preferenze.scrivi(CHIAVE_ALTEZZA, String(nuova))
    setAltezza(nuova)
  }
  // i colori si leggono dai token al momento di disegnare: se cambia il tema si ridisegna
  const tema = useSyncExternalStore(alCambioTema, versioneTema, () => 0)
  const larghezza = Math.max(1, Math.round(scheda.durata_s * pixelAlSecondo))
  // i marcatori di tempo, dove cadono le loro battute, con il BPM da scrivere accanto al rombo
  const griglia = scheda.griglia
  const marcatori = griglia
    ? griglia.marcatori.map((m, i, tutti) => {
        const dopo = tutti[i + 1]
        const bpm = (x: number) => String(Math.round(x * 10) / 10).replace('.', ',')
        const etichetta = m.graduale && dopo ? `${bpm(m.bpm)}–${bpm(dopo.bpm)}` : bpm(m.bpm)
        const metrica = i > 0 && tutti[i - 1].battiti !== m.battiti ? `, ${m.battiti} battiti` : ''
        return { battuta: m.battuta, s: inizioBattuta(griglia, m.battuta), etichetta: etichetta + metrica }
      })
    : []

  useEffect(() => {
    const canvas = tela.current
    if (!canvas) return
    // oltre circa 32.000 pixel reali il canvas non si disegna più: si rinuncia alla nitidezza Retina
    const dpr = Math.min(window.devicePixelRatio || 1, 32000 / larghezza)
    canvas.width = larghezza * dpr
    canvas.height = altezza * dpr
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.scale(dpr, dpr)
    ctx.clearRect(0, 0, larghezza, altezza)

    // righello come in Reaper: la riga del «uno» piena, i battiti leggeri, il numero in basso
    const segni = scheda.griglia ? segniRighello(scheda.griglia, scheda.durata_s, pixelAlSecondo) : []
    for (const s of segni) {
      ctx.fillStyle = colore(s.tipo === 'battuta' ? '--linea-forte' : '--linea')
      ctx.globalAlpha = s.tipo === 'battuta' ? 1 : 0.6
      ctx.fillRect(Math.round(s.t * pixelAlSecondo), 0, 1, altezza)
    }
    ctx.globalAlpha = 1

    const meta = altezza / 2
    ctx.fillStyle = colore('--onda')
    const passo = pixelAlSecondo / puntiAlSecondo
    if (passo >= 1) {
      picchi.forEach((p, i) => {
        const h = Math.max(1, p * (meta - 6))
        ctx.fillRect(i * passo, meta - h, Math.max(1, passo - 0.5), h * 2)
      })
    } else {
      const perPixel = puntiAlSecondo / pixelAlSecondo
      for (let x = 0; x < larghezza; x++) {
        const fetta = picchi.slice(Math.floor(x * perPixel), Math.floor((x + 1) * perPixel))
        const h = Math.max(1, Math.max(0, ...fetta) * (meta - 6))
        ctx.fillRect(x, meta - h, 1, h * 2)
      }
    }

    ctx.font = `600 10px ${colore('--corpo')}`
    ctx.textBaseline = 'bottom'
    for (const s of segni) {
      if (s.numero === null) continue
      const x = Math.round(s.t * pixelAlSecondo)
      const testo = String(s.numero)
      ctx.fillStyle = colore('--notte')
      ctx.fillRect(x + 1, altezza - 13, ctx.measureText(testo).width + 6, 13)
      ctx.fillStyle = colore('--tenue')
      ctx.fillText(testo, x + 4, altezza - 1)
    }
  }, [picchi, puntiAlSecondo, scheda.griglia, scheda.durata_s, pixelAlSecondo, larghezza, altezza, tema])

  // come Reaper: durante la riproduzione la vista segue la testina
  useEffect(() => {
    const vista = scorri.current
    if (!vista || props.testina === null || trascinando.current) return
    const prossimo = scorrimentoPerSeguire(props.testina * pixelAlSecondo, vista.scrollLeft, vista.clientWidth)
    if (prossimo !== null) vista.scrollLeft = prossimo
  }, [props.testina, pixelAlSecondo])

  useEffect(() => {
    const vista = scorri.current
    if (!vista || !props.vaiA) return
    vista.scrollLeft = Math.max(0, props.vaiA.t * pixelAlSecondo - vista.clientWidth * 0.1)
  }, [props.vaiA, pixelAlSecondo])

  const tempoDa = (clientX: number) => {
    const rect = piano.current?.getBoundingClientRect()
    return rect ? Math.max(0, (clientX - rect.left) / pixelAlSecondo) : 0
  }

  const trascina = (e: React.PointerEvent, muovi: (t: number, libero: boolean, x: number) => void) => {
    e.stopPropagation()
    const elemento = e.currentTarget as HTMLElement
    elemento.setPointerCapture(e.pointerId)
    trascinando.current = true
    const sposta = (ev: PointerEvent) => muovi(tempoDa(ev.clientX), ev.shiftKey, ev.clientX)
    const lascia = () => {
      trascinando.current = false
      elemento.removeEventListener('pointermove', sposta)
      elemento.removeEventListener('pointerup', lascia)
    }
    elemento.addEventListener('pointermove', sposta)
    elemento.addEventListener('pointerup', lascia)
  }

  // la pressione su una linea di battuta o sul suo rombo: clic sceglie o (con Alt) toglie il marcatore, trascinare sposta
  const premiBattuta = (e: React.PointerEvent, griglia: Griglia, battuta: number) => {
    e.stopPropagation()
    const elemento = e.currentTarget as HTMLElement
    elemento.setPointerCapture(e.pointerId)
    trascinando.current = true
    const gesto = gestoBattuta({
      griglia,
      battuta,
      xPartenza: e.clientX,
      alt: e.altKey,
      tempoDa,
      sposta: props.onSpostaBattuta,
      scegli: props.onScegliMarcatore,
      togli: props.onTogliMarcatore,
    })
    const sposta = (ev: PointerEvent) => gesto.muovi(ev.clientX, ev.altKey)
    const lascia = () => {
      gesto.rilascia()
      trascinando.current = false
      elemento.removeEventListener('pointermove', sposta)
      elemento.removeEventListener('pointerup', lascia)
    }
    elemento.addEventListener('pointermove', sposta)
    elemento.addEventListener('pointerup', lascia)
  }

  const x = (t: number) => `${t * pixelAlSecondo}px`

  // come i pannelli di Reaper: si trascina il bordo in basso per allargare o stringere l'onda
  const trascinaAltezza = (e: React.PointerEvent) => {
    const maniglia = e.currentTarget as HTMLElement
    maniglia.setPointerCapture(e.pointerId)
    const partenza = { y: e.clientY, h: altezza }
    const sposta = (ev: PointerEvent) => cambiaAltezza(partenza.h + ev.clientY - partenza.y)
    const lascia = () => {
      maniglia.removeEventListener('pointermove', sposta)
      maniglia.removeEventListener('pointerup', lascia)
    }
    maniglia.addEventListener('pointermove', sposta)
    maniglia.addEventListener('pointerup', lascia)
  }

  return (
    <>
      {/* lo swipe orizzontale qui scorre o ingrandisce l'onda, mai cambia pagina */}
      <div className="onda-scorri" ref={scorri} data-senza-swipe="">
        <div
          className="onda-piano"
          data-aiuto="onda"
          ref={piano}
          style={{ width: larghezza, height: altezza }}
          onPointerDown={(e) => {
            if (e.button !== 0) {
              props.onCursore(tempoDa(e.clientX), e.shiftKey)
              return
            }
            // clic: cursore; Maiuscolo+clic: tratto dal cursore; trascinando: tratto, come in Reaper
            const elemento = e.currentTarget as HTMLElement
            elemento.setPointerCapture(e.pointerId)
            const gesto = gestoOnda({
              estende: e.shiftKey,
              xPartenza: e.clientX,
              tempoDa,
              cursore: props.onCursore,
              tratto: props.onTratto,
              estendi: props.onEstendiTratto,
              senzaTratto: () => props.onTratto(null, false),
            })
            const sposta = (ev: PointerEvent) => gesto.muovi(ev.clientX, ev.shiftKey)
            const lascia = () => {
              gesto.rilascia()
              elemento.removeEventListener('pointermove', sposta)
              elemento.removeEventListener('pointerup', lascia)
            }
            elemento.addEventListener('pointermove', sposta)
            elemento.addEventListener('pointerup', lascia)
          }}
          onDoubleClick={(e) => {
            // sui segnaposti e sulle maniglie il doppio clic arriva da un trascinamento: niente salto
            if ((e.target as HTMLElement).closest('.segnaposto, .maniglia-pre, .striscia-battute, .ancora, .sospetto')) return
            props.onDoppioClic(tempoDa(e.clientX), e.shiftKey)
          }}
        >
          <canvas ref={tela} style={{ width: larghezza, height: altezza }} aria-hidden="true" />
          {props.tratto && (
            <div className="tratto" style={{ left: x(props.tratto.da), width: x(props.tratto.a - props.tratto.da) }} aria-hidden="true" />
          )}
          {props.sospetti.map((s) => (
            <button
              key={`sospetto-${s.tipo}-${s.inizio_s}`}
              className={`sospetto ${s.tipo}`}
              style={{ left: x(s.inizio_s), width: `max(6px, ${x(s.fine_s - s.inizio_s)})` }}
              title={s.nota}
              aria-label={`Da controllare: ${s.nota}`}
              onPointerDown={(e) => e.stopPropagation()}
              onClick={() => props.onSospetto(s)}
            />
          ))}
          {scheda.sezioni.map((s, i) =>
            s.pre_s === null ? null : (
              <div
                key={`pre-${i}`}
                className="fascia-pre"
                style={{ left: x(s.pre_s), width: x(s.inizio_s - s.pre_s) }}
                title={`Pre-sezione di ${s.nome}: si sente solo entrando in ${s.nome} da un'altra sezione`}
              >
                <span
                  className="maniglia-pre"
                  data-aiuto="maniglia-pre"
                  role="slider"
                  aria-label={`Inizio della pre-sezione di ${s.nome}`}
                  aria-valuenow={s.pre_s}
                  onPointerDown={(e) => {
                    props.onSeleziona(i)
                    trascina(e, (t, libero) => props.onPre(i, t, libero))
                  }}
                />
              </div>
            ),
          )}
          {scheda.sezioni.map((s, i) => (
            <div
              key={`seg-${i}`}
              className={`segnaposto ${props.selezionata === i ? 'scelto' : ''} ${props.suona === i ? 'suona' : ''}`}
              style={{ left: x(s.inizio_s) }}
              data-aiuto="segnaposto"
              role="slider"
              aria-label={`Inizio di ${s.nome}`}
              aria-valuenow={s.inizio_s}
              onPointerDown={(e) => {
                props.onSeleziona(i)
                trascina(e, (t, libero) => props.onSposta(i, t, libero))
              }}
            >
              {props.rinominando === i ? (
                <input
                  className="bandierina campo-bandierina"
                  aria-label={`Nuovo nome di ${s.nome}`}
                  value={s.nome}
                  autoFocus
                  onFocus={(e) => e.currentTarget.select()}
                  onPointerDown={(e) => e.stopPropagation()}
                  onChange={(e) => props.onRinomina(i, e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === 'Escape') props.onFineRinomina()
                  }}
                  onBlur={props.onFineRinomina}
                />
              ) : (
                <span
                  className="bandierina"
                  title="Doppio clic per rinominare"
                  onDoubleClick={(e) => {
                    e.stopPropagation()
                    props.onAvviaRinomina(i)
                  }}
                >
                  {s.nome}
                </span>
              )}
            </div>
          ))}
          <div
            className={`segnaposto fine ${props.selezionata === 'fine' ? 'scelto' : ''} ${props.suona === 'fine' ? 'suona' : ''}`}
            style={{ left: x(scheda.fine_s) }}
            data-aiuto="fine"
            role="slider"
            aria-label="END, fine del brano"
            aria-valuenow={scheda.fine_s}
            onPointerDown={(e) => {
              props.onSeleziona('fine')
              trascina(e, (t, libero) => props.onSposta('fine', t, libero))
            }}
          >
            <span className="bandierina">END</span>
          </div>
          {scheda.griglia && (
            <div
              className="striscia-battute"
              data-aiuto="striscia-battute"
              role="slider"
              aria-label="Griglia delle battute: trascina per spostarla"
              aria-valuenow={scheda.griglia.prima_battuta_s}
              title="Trascina una linea di battuta per spostarla con tutte le successive (Alt: solo lei); lontano dalle linee sposti tutta la griglia. Clic su un rombo: lo scegli, Canc lo toglie; Alt+clic o doppio clic lo tolgono subito"
              onPointerDown={(e) => {
                const griglia = scheda.griglia
                if (!griglia) return
                const partenza = tempoDa(e.clientX)
                const vicina = battutaPresa(griglia, partenza, pixelAlSecondo)
                props.onPrendiGriglia()
                if (vicina === undefined) {
                  // lontano dalle linee si sposta tutta la griglia, ma solo dopo qualche pixel: un clic non la tocca
                  const oltre = sogliaDiTrascinamento(e.clientX)
                  trascina(e, (t, _libero, x) => {
                    if (oltre(x)) props.onSpostaGriglia(t - partenza)
                  })
                  return
                }
                premiBattuta(e, griglia, vicina)
              }}
              onDoubleClick={(e) => {
                // sul rombo di un marcatore: il tempo di quello prima continua
                const griglia = scheda.griglia
                const n = griglia ? marcatoreAl(griglia, tempoDa(e.clientX), pixelAlSecondo) : undefined
                if (n !== undefined) props.onTogliMarcatore(n)
              }}
            />
          )}
          {marcatori.map((m) => (
            <span
              key={`marcatore-${m.battuta}`}
              className={`ancora ${props.marcatoreScelto === m.battuta ? 'scelto' : ''} ${props.marcatoreSelezionato === m.battuta ? 'selezionato' : ''}`}
              style={{ left: x(m.s) }}
              role="button"
              tabIndex={0}
              data-rombo={m.battuta}
              aria-pressed={props.marcatoreSelezionato === m.battuta}
              aria-label={`Marcatore di tempo alla battuta ${m.battuta}`}
              onKeyDown={(e) => {
                // da tastiera come un clic: lo sceglie, poi Canc lo toglie
                if (!tastoSceglieMarcatore(e.key)) return
                e.preventDefault()
                props.onScegliMarcatore(m.battuta)
              }}
              onPointerDown={(e) => {
                if (!scheda.griglia) return
                props.onPrendiGriglia()
                premiBattuta(e, scheda.griglia, m.battuta)
              }}
              onDoubleClick={(e) => {
                e.stopPropagation()
                props.onTogliMarcatore(m.battuta)
              }}
            />
          ))}
          {marcatori.map((m, i) => {
            // con il marcatore dopo troppo vicino l'etichetta non ci sta: si legge nel pannello
            const spazio = ((marcatori[i + 1]?.s ?? Infinity) - m.s) * pixelAlSecondo
            if (spazio < (m.etichetta.length + 2) * 7) return null
            return (
              <span key={`bpm-${m.battuta}`} className="ancora-bpm" style={{ left: x(m.s) }} aria-hidden="true">
                {m.etichetta}
              </span>
            )
          })}
          <div className="cursore" style={{ left: x(props.cursore) }} aria-hidden="true" />
          {props.testina !== null && (
            <div className="testina-onda" style={{ left: x(props.testina) }} aria-label="Testina: qui sta suonando" />
          )}
        </div>
      </div>
      <div
        className="maniglia-altezza"
        role="separator"
        aria-orientation="horizontal"
        aria-label="Altezza della forma d'onda"
        aria-valuemin={ALTEZZA_ONDA.minima}
        aria-valuemax={ALTEZZA_ONDA.massima}
        aria-valuenow={altezza}
        tabIndex={0}
        title="Trascina su o giù per stringere o allargare la forma d'onda"
        onPointerDown={trascinaAltezza}
        onKeyDown={(e) => {
          if (e.key === 'ArrowUp') cambiaAltezza(altezza - 10)
          else if (e.key === 'ArrowDown') cambiaAltezza(altezza + 10)
          else return
          e.preventDefault()
        }}
      />
    </>
  )
}
