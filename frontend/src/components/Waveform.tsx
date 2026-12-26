import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode, type RefObject } from 'react'
import type { Sospetto } from '../api'
import type { Scheda } from '../lib/editor'
import { battutaPresa, eClicSinistro, gestoBattuta, gestoOnda, gestoStriscia, marcatoreAl, seguiTrascinamento, tastoSceglieMarcatore } from '../lib/gesti-battuta'
import { inizioBattuta, segniRighello, type Griglia } from '../lib/tempo'
import {
  ALTEZZA_ONDA,
  altezzaOnda,
  intervalloTessere,
  passiDaRotella,
  scorrimentoDopoZoom,
  scorrimentoPerSeguire,
} from '../lib/vista'
import { TesseraOnda } from './TesseraOnda'
import { preferenze } from '../lib/preferenze'
import { alCambioTema, versioneTema } from '../lib/temi'
import { etichettaTasto, sistemaCorrente, tastiDi } from '../lib/scorciatoie'
import { usePosizione } from '../usePlayer'

type Props = {
  picchi: number[]
  puntiAlSecondo: number
  scheda: Scheda
  pixelAlSecondo: number
  /**
   * Ctrl/Cmd+rotella o pinch: di quanti livelli avvicinare (positivo) o allontanare; la vista tiene fermo l'istante sotto il puntatore.
   * Torna `false` se il livello non cambia (già al limite): allora non c'è niente da tenere fermo.
   */
  onZoom: (passi: number) => boolean | void
  cursore: number
  /** Il brano dell'editor è quello del lettore: si mostra la testina, che segue la posizione per conto suo */
  testina: boolean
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
  /** Trascinando il rombo di un marcatore: stira il tratto dal marcatore prima fino a lui */
  onStiraBattuta: (n: number, t: number) => void
  /** Doppio clic o Alt+clic sul rombo di un marcatore di tempo: lo toglie. */
  onTogliMarcatore: (n: number) => void
  /** Il tratto selezionato, evidenziato sull'onda */
  tratto: { da: number; a: number } | null
  /** Trascinando su un punto vuoto si seleziona un tratto; un clic lo toglie (null) */
  onTratto: (tratto: { da: number; a: number } | null, libero: boolean) => void
  /** Maiuscolo+clic su un punto vuoto: il tratto va dal cursore a quel punto */
  onEstendiTratto: (t: number) => void
  /** Clic su un punto vuoto della striscia delle battute: il tratto tra i due rombi attorno a `t` */
  onTrattoTraMarcatori: (t: number) => void
  /** Tasto destro: il menu delle azioni rapide va in (`x`, `y`) dello schermo; `rombo` è la battuta del marcatore di tempo sotto il puntatore, `sezione` la sezione di cui il puntatore sta sul segnaposto */
  onMenu: (punto: { x: number; y: number; t: number; rombo: number | null; sezione: number | null }) => void
  /** Segni in più sull'onda, disegnati da chi li porta (le estensioni dell'editor), in posizione assoluta dentro l'onda */
  strati?: ReactNode
  /** I punti da controllare: un segno in alto sull'onda */
  sospetti: Sospetto[]
  onSospetto: (sospetto: Sospetto) => void
  /** Il marcatore che mostra il pannello, evidenziato sulla striscia */
  marcatoreScelto: number | null
  /** Il marcatore scelto con un clic: quello che Canc toglie, con un'evidenziazione più forte */
  marcatoreSelezionato: number | null
  /** Clic su un rombo senza trascinare: il pannello mostra quel marcatore; clic su una linea senza marcatore (null): nessuno */
  onScegliMarcatore: (n: number | null) => void
  /** La sezione con il nome in modifica sull'onda (Invio o «Rinomina» nel menu del tasto destro) */
  rinominando: number | null
  onRinomina: (i: number, nome: string) => void
  onFineRinomina: () => void
}

const CHIAVE_ALTEZZA = 'lettore.altezzaOnda'
/** Prima di misurare la vista: una finestra larga, così le prime tessere ci sono già al primo disegno */
const LARGHEZZA_VISTA_INIZIALE = 1600

/** La testina del lettore: la posizione arriva 20 volte al secondo, e si ridisegna solo lei. */
function Testina({ pixelAlSecondo }: { pixelAlSecondo: number }) {
  const posizione = usePosizione()
  return (
    <div
      className="testina-onda"
      style={{ left: `${posizione * pixelAlSecondo}px` }}
      aria-label="Testina: qui sta suonando"
    />
  )
}

/** Come Reaper: durante la riproduzione la vista segue la testina. */
function SeguiTestina({
  vista,
  trascinando,
  pixelAlSecondo,
}: {
  vista: RefObject<HTMLDivElement | null>
  trascinando: RefObject<boolean>
  pixelAlSecondo: number
}) {
  const posizione = usePosizione()
  useEffect(() => {
    const scorrevole = vista.current
    if (!scorrevole || trascinando.current) return
    const prossimo = scorrimentoPerSeguire(posizione * pixelAlSecondo, scorrevole.scrollLeft, scorrevole.clientWidth)
    if (prossimo !== null) scorrevole.scrollTo({ left: prossimo })
  }, [vista, trascinando, posizione, pixelAlSecondo])
  return null
}

export function Waveform(props: Props) {
  const { picchi, puntiAlSecondo, scheda, pixelAlSecondo } = props
  const sistema = sistemaCorrente()
  const alt = etichettaTasto('Alt', sistema)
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

  // il righello si calcola una volta per l'onda intera; ogni tessera prende la sua fetta
  const segni = useMemo(
    () => (scheda.griglia ? segniRighello(scheda.griglia, scheda.durata_s, pixelAlSecondo) : []),
    [scheda.griglia, scheda.durata_s, pixelAlSecondo],
  )

  // si disegnano solo le tessere in vista (più un margine): così nessun canvas supera il limite del browser
  const [intervallo, setIntervallo] = useState(() => intervalloTessere(larghezza, 0, LARGHEZZA_VISTA_INIZIALE, LARGHEZZA_VISTA_INIZIALE))
  const pixelPrima = useRef(pixelAlSecondo)
  const scorrimentoPrima = useRef(0)
  // il punto da tenere fermo nello zoom; vale solo per il giro di render che segue il gesto
  const ancora = useRef<{ t: number; x: number; quando: number } | null>(null)
  const aggiornaIntervallo = () => {
    const vista = scorri.current
    if (!vista) return
    const prossimo = intervalloTessere(larghezza, vista.scrollLeft, vista.clientWidth, vista.clientWidth)
    setIntervallo((adesso) => (adesso.da === prossimo.da && adesso.a === prossimo.a ? adesso : prossimo))
  }
  const aggiornaIntervalloUltimo = useRef(aggiornaIntervallo)
  useLayoutEffect(() => {
    aggiornaIntervalloUltimo.current = aggiornaIntervallo
  })
  useEffect(() => {
    const vista = scorri.current
    if (!vista) return
    const aggiorna = () => {
      scorrimentoPrima.current = vista.scrollLeft
      aggiornaIntervalloUltimo.current()
    }
    vista.addEventListener('scroll', aggiorna, { passive: true })
    const osservatore = new ResizeObserver(aggiorna)
    osservatore.observe(vista)
    return () => {
      vista.removeEventListener('scroll', aggiorna)
      osservatore.disconnect()
    }
  }, [])
  // con la larghezza dell'onda (zoom, altro brano) l'intervallo giusto cambia anche se la vista sta ferma
  useLayoutEffect(() => {
    aggiornaIntervalloUltimo.current()
  }, [larghezza])

  // zoom: l'istante sotto il puntatore (o, coi pulsanti, al centro della vista) resta dov'era
  useLayoutEffect(() => {
    const vista = scorri.current
    const prima = pixelPrima.current
    pixelPrima.current = pixelAlSecondo
    if (!vista || prima === pixelAlSecondo) return
    const richiesta = ancora.current && performance.now() - ancora.current.quando < 500 ? ancora.current : null
    const punto = richiesta ?? { t: (scorrimentoPrima.current + vista.clientWidth / 2) / prima, x: vista.clientWidth / 2 }
    ancora.current = null
    vista.scrollLeft = scorrimentoDopoZoom(punto.t, punto.x, pixelAlSecondo)
    scorrimentoPrima.current = vista.scrollLeft
    aggiornaIntervalloUltimo.current()
  }, [pixelAlSecondo])

  // Ctrl/Cmd+rotella (e il pinch del trackpad, che il browser manda come rotella con Ctrl) zoomano attorno al puntatore;
  // Safari/WebKit manda invece gli eventi `gesture*`
  const zoomUltimo = useRef(props.onZoom)
  useEffect(() => {
    zoomUltimo.current = props.onZoom
  })
  useEffect(() => {
    const vista = scorri.current
    if (!vista) return
    const zoomaAttornoA = (clientX: number, passi: number) => {
      const rect = vista.getBoundingClientRect()
      const x = clientX - rect.left
      ancora.current = { t: (vista.scrollLeft + x) / pixelPrima.current, x, quando: performance.now() }
      // senza cambio di livello l'àncora non verrebbe usata e resterebbe lì per il prossimo zoom dai pulsanti
      if (zoomUltimo.current(passi) === false) ancora.current = null
    }
    let resto = 0
    const rotella = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return
      e.preventDefault()
      const unita = e.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1
      const r = passiDaRotella(resto, e.deltaY * unita)
      resto = r.resto
      if (r.passi !== 0) zoomaAttornoA(e.clientX, r.passi)
    }
    let scalaBase = 1
    const inizioGesto = (e: Event) => {
      e.preventDefault()
      scalaBase = 1
    }
    const gesto = (e: Event) => {
      e.preventDefault()
      const { scale, clientX } = e as Event & { scale: number; clientX: number }
      if (scale / scalaBase > 1.3) {
        scalaBase = scale
        zoomaAttornoA(clientX, 1)
      } else if (scale / scalaBase < 1 / 1.3) {
        scalaBase = scale
        zoomaAttornoA(clientX, -1)
      }
    }
    vista.addEventListener('wheel', rotella, { passive: false })
    vista.addEventListener('gesturestart', inizioGesto)
    vista.addEventListener('gesturechange', gesto)
    return () => {
      vista.removeEventListener('wheel', rotella)
      vista.removeEventListener('gesturestart', inizioGesto)
      vista.removeEventListener('gesturechange', gesto)
    }
  }, [])

  useEffect(() => {
    const vista = scorri.current
    if (!vista || !props.vaiA) return
    vista.scrollLeft = Math.max(0, props.vaiA.t * pixelPrima.current - vista.clientWidth * 0.1)
  }, [props.vaiA])

  // solo il tasto sinistro avvia un gesto: il destro apre il menu e non deve cambiare niente sull'onda
  const sinistro = (e: React.PointerEvent) => eClicSinistro(e, sistema)

  const tempoDa = (clientX: number) => {
    const rect = piano.current?.getBoundingClientRect()
    return rect ? Math.max(0, (clientX - rect.left) / pixelAlSecondo) : 0
  }

  const trascina = (e: React.PointerEvent, muovi: (t: number, libero: boolean, x: number) => void) => {
    if (!sinistro(e)) return
    e.stopPropagation()
    const elemento = e.currentTarget as HTMLElement
    elemento.setPointerCapture(e.pointerId)
    trascinando.current = true
    const sposta = (ev: PointerEvent) => muovi(tempoDa(ev.clientX), ev.shiftKey, ev.clientX)
    seguiTrascinamento(elemento, sposta, () => {
      trascinando.current = false
    })
  }

  // la pressione su una linea di battuta o sul suo rombo: clic sceglie o (con Alt) toglie il marcatore, trascinare sposta
  const premiBattuta = (e: React.PointerEvent, griglia: Griglia, battuta: number) => {
    if (!sinistro(e)) return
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
      stira: props.onStiraBattuta,
      scegli: props.onScegliMarcatore,
      togli: props.onTogliMarcatore,
      tratto: props.onTrattoTraMarcatori,
    })
    const sposta = (ev: PointerEvent) => gesto.muovi(ev.clientX, ev.altKey)
    seguiTrascinamento(elemento, sposta, () => {
      gesto.rilascia()
      trascinando.current = false
    })
  }

  // la pressione su un punto vuoto della striscia: un clic sceglie il tratto tra i rombi, trascinare sposta la griglia
  const premiStriscia = (e: React.PointerEvent) => {
    if (!sinistro(e)) return
    e.stopPropagation()
    const elemento = e.currentTarget as HTMLElement
    elemento.setPointerCapture(e.pointerId)
    trascinando.current = true
    const gesto = gestoStriscia({
      xPartenza: e.clientX,
      tempoDa,
      spostaGriglia: props.onSpostaGriglia,
      trattoTra: props.onTrattoTraMarcatori,
    })
    const sposta = (ev: PointerEvent) => gesto.muovi(ev.clientX)
    seguiTrascinamento(elemento, sposta, () => {
      gesto.rilascia()
      trascinando.current = false
    })
  }

  const x = (t: number) => `${t * pixelAlSecondo}px`

  // come i pannelli di Reaper: si trascina il bordo in basso per allargare o stringere l'onda
  const trascinaAltezza = (e: React.PointerEvent) => {
    if (!sinistro(e)) return
    const maniglia = e.currentTarget as HTMLElement
    maniglia.setPointerCapture(e.pointerId)
    const partenza = { y: e.clientY, h: altezza }
    const sposta = (ev: PointerEvent) => cambiaAltezza(partenza.h + ev.clientY - partenza.y)
    seguiTrascinamento(maniglia, sposta, () => {})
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
            // il tasto destro (o Ctrl+clic su Mac) non sposta niente: apre il menu, vedi onContextMenu
            if (!sinistro(e)) return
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
            seguiTrascinamento(elemento, sposta, gesto.rilascia)
          }}
          onContextMenu={(e) => {
            // sull'onda il menu del browser non serve: ne compare uno nostro, con le azioni nel punto cliccato
            e.preventDefault()
            const bersaglio = e.target as HTMLElement
            const t = tempoDa(e.clientX)
            const sulRombo = bersaglio.closest<HTMLElement>('[data-rombo]')
            const sullaStriscia = scheda.griglia && bersaglio.closest('.striscia-battute')
            const rombo = sulRombo
              ? Number(sulRombo.dataset.rombo)
              : sullaStriscia && scheda.griglia
                ? (marcatoreAl(scheda.griglia, t, pixelAlSecondo) ?? null)
                : null
            const sulSegnaposto = bersaglio.closest<HTMLElement>('.segnaposto[data-sezione]')
            const sezione = sulSegnaposto ? Number(sulSegnaposto.dataset.sezione) : null
            props.onMenu({ x: e.clientX, y: e.clientY, t, rombo, sezione })
          }}
          onDoubleClick={(e) => {
            // sui segnaposti e sulle maniglie il doppio clic arriva da un trascinamento: niente salto
            if ((e.target as HTMLElement).closest('.segnaposto, .maniglia-pre, .striscia-battute, .ancora, .sospetto')) return
            props.onDoppioClic(tempoDa(e.clientX), e.shiftKey)
          }}
        >
          {Array.from({ length: intervallo.a - intervallo.da + 1 }, (_, k) => (
            <TesseraOnda
              key={intervallo.da + k}
              indice={intervallo.da + k}
              larghezzaTotale={larghezza}
              altezza={altezza}
              picchi={picchi}
              puntiAlSecondo={puntiAlSecondo}
              pixelAlSecondo={pixelAlSecondo}
              segni={segni}
              tema={tema}
            />
          ))}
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
          {props.strati}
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
                    if (!sinistro(e)) return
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
              data-sezione={i}
              role="slider"
              aria-label={`Inizio di ${s.nome}`}
              aria-valuenow={s.inizio_s}
              // il segnaposto cattura il puntatore: il browser manda il doppio clic a lui, non al nome o all'onda.
              // Suona dall'inizio esatto della sezione (libero: senza aggancio, che lo sposterebbe sulla battuta)
              onDoubleClick={() => props.onDoppioClic(s.inizio_s, true)}
              onPointerDown={(e) => {
                if (!sinistro(e)) return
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
                <span className="bandierina" title="Doppio clic: suona da qui. Tasto destro: rinomina">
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
              if (!sinistro(e)) return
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
              title={`Trascina il rombo di un marcatore per stirare il tratto dal marcatore prima, con le battute in mezzo che si muovono insieme e quelle dopo che tengono la durata; una linea senza rombo si sposta con tutte le successive (${alt}: solo lei); lontano dalle linee, un clic sceglie il tratto tra due rombi e trascinando sposti tutta la griglia. Clic su un rombo: lo scegli, ${tastiDi('elimina-sezione', sistema)} lo toglie; ${alt}+clic o doppio clic lo tolgono subito`}
              onPointerDown={(e) => {
                const griglia = scheda.griglia
                if (!griglia || !sinistro(e)) return
                const partenza = tempoDa(e.clientX)
                const vicina = battutaPresa(griglia, partenza, pixelAlSecondo)
                props.onPrendiGriglia()
                if (vicina === undefined) {
                  // lontano dalle linee un clic sceglie il tratto tra i rombi; trascinando (oltre qualche pixel) si sposta tutta la griglia
                  premiStriscia(e)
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
                if (!scheda.griglia || !sinistro(e)) return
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
          {props.testina && (
            <>
              <Testina pixelAlSecondo={pixelAlSecondo} />
              <SeguiTestina vista={scorri} trascinando={trascinando} pixelAlSecondo={pixelAlSecondo} />
            </>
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
