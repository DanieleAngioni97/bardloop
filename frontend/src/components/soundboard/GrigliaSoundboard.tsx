/**
 * La griglia della soundboard: un gruppo dopo l'altro, ognuno a cinque colonne fisse. In Suona il clic lancia;
 * in Modifica il riquadro si seleziona, si rinomina sul posto e si sposta (trascinandolo o con la tastiera).
 * Il trascinamento usa i Pointer Events, non il drag and drop HTML5: nelle finestre WebKit (pywebview) il secondo
 * non dà un'anteprima fedele né si può annullare con Esc.
 */
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type DragEvent,
  type PointerEvent as EventoPuntatore,
} from 'react'
import { createPortal } from 'react-dom'
import { suonoVicino, tastiAssegnati, type Direzione } from '../../lib/modifica-soundboard'
import { disponibilita, nuovoId, type Soundboard, type StatoFile, type StatoSoundboard, type Suono } from '../../lib/soundboard'
import {
  applicaRilascio,
  etichettaGesto,
  FRAZIONE_BORDO,
  spostaConFrecce,
  trovaRilascio,
  type Rettangolo,
  type Rilascio,
} from '../../lib/trascina-soundboard'
import { CampoRinomina } from './CampiTesto'
import { Riquadro, type EventoMenu } from './Riquadro'
import {
  posizioni,
  passoDiScorrimento,
  raccogliBersagli,
  rettangoloBase,
  riduceMovimento,
  scivolaDa,
  trovaScorrevole,
} from './trascinamento-dom'

/** Colonne di ogni gruppo: fisse, come le righe dei tasti. */
export const COLONNE_GRIGLIA = 5

/** Quanto si scostano i vicini del punto dove cadrebbe il riquadro, in pixel. */
const SCOSTAMENTO = 20
/** Quanto si deve muovere il puntatore prima che un clic diventi un trascinamento. */
const SOGLIA_TRASCINAMENTO = 5

export type PropsGriglia = {
  board: Soundboard
  modifica: boolean
  /** Il suono scelto in Modifica; null = nessuno */
  selezionato: string | null
  /** Cosa suona ora (null se questa soundboard non è quella attiva) */
  stato: StatoSoundboard | null
  /** Stato di ogni file nel motore */
  file: Record<string, StatoFile>
  onSeleziona: (id: string | null) => void
  /** Ogni cambio della soundboard (sposta, scambia, duplica, rinomina) arriva qui con il nome per Annulla */
  onAggiorna: (board: Soundboard, etichetta: string) => void
  /** File dal disco su una cella o tra due riquadri: nuovi suoni nel gruppo, a quel posto (tra i suoni del gruppo) */
  onAggiungiFile: (files: File[], gruppo: string, indice: number) => void
  /** File dal disco su un riquadro esistente: sono varianti di quel suono (l'avviso con Annulla lo dà la pagina) */
  onVarianteAggiunta: (suono: Suono, files: File[]) => void
  /** Clic su «+ Aggiungi suoni» di un gruppo */
  onAggiungi?: (gruppo: string) => void
  /** Un riquadro trascinato su una scena (le scene stanno fuori dalla griglia: `data-scena` sul loro pulsante) */
  onAggiungiAScena?: (suono: string, scena: string) => void
  onPremi: (id: string) => void
  onVolume: (id: string, volume: number) => void
  /** Clic destro o tasto Menu su un riquadro; in Modifica il riquadro è già selezionato */
  onMenu?: (evento: EventoMenu, id: string) => void
  /** Il nome di un riquadro da scrivere sul posto, chiesto da fuori (Invio con il fuoco altrove, il menu): `n` cambia a ogni richiesta */
  richiestaRinomina?: { id: string; n: number } | null
  /** I gruppi a mano: il nome si scrive sul posto (doppio clic sul titolo), si elimina con la ×, se ne aggiunge uno */
  gruppoInRinomina?: string | null
  onAvviaRinomina?: (gruppo: string) => void
  onFineRinomina?: (gruppo: string, nuovo: string | null) => void
  onEliminaGruppo?: (gruppo: string) => void
  onNuovoGruppo?: () => void
}

type Trascinamento = {
  id: string
  /** posizione del puntatore e distanza dall'angolo del riquadro dove l'ha preso */
  x: number
  y: number
  dx: number
  dy: number
  larghezza: number
  altezza: number
  alt: boolean
  rilascio: Rilascio | null
  /** la linea verticale dell'inserimento */
  segno?: { x: number; top: number; altezza: number }
  /** lo scambio: il rettangolo del riquadro di arrivo e di quanto deve scivolare per andare al posto lasciato libero */
  scambio?: { rett: Rettangolo; verso: { dx: number; dy: number }; id: string }
  /** i vicini che fanno posto, con lo spostamento in pixel */
  scosta: Record<string, number>
  /** la cella vuota colpita */
  cella?: string
}

/** Cosa succede ai file che si stanno portando sopra la griglia. */
type SopraFile =
  | { azione: 'variante'; id: string }
  | { azione: 'posizione'; gruppo: string; indice: number; segno: { x: number; top: number; altezza: number } }
  | { azione: 'fine'; gruppo: string; cella?: string; testa?: boolean }

const DIREZIONI: Record<string, Direzione> = {
  ArrowLeft: 'sinistra',
  ArrowRight: 'destra',
  ArrowUp: 'su',
  ArrowDown: 'giu',
}

const numeroCelleVuote = (suoni: number, modifica: boolean) =>
  modifica ? (COLONNE_GRIGLIA - (suoni % COLONNE_GRIGLIA)) % COLONNE_GRIGLIA || 1 : 0

const conta = (n: number) => `${n} ${n === 1 ? 'suono' : 'suoni'}`

export function GrigliaSoundboard(props: PropsGriglia) {
  const { board, modifica, selezionato, stato, file, onSeleziona } = props
  // il tasto è del suono: spostare o scambiare non lo cambia (mai la posizione nella griglia)
  const tasti = tastiAssegnati(board)

  const radice = useRef<HTMLDivElement>(null)
  const fantasma = useRef<HTMLDivElement>(null)
  // le funzioni che reagiscono a eventi sulla finestra leggono sempre le proprietà di adesso
  const ultime = useRef(props)
  const trascinamento = useRef<Trascinamento | null>(null)
  const presa = useRef<{
    id: string
    x: number
    y: number
    attiva: boolean
    alt: boolean
    px: number
    py: number
    dx: number
    dy: number
    scorrevole: Element | null
    fotogramma: number
  } | null>(null)
  const pulisciPresa = useRef<() => void>(() => {})
  const dopoTrascinamento = useRef(false)
  const daAttivare = useRef<string | null>(null)
  const prima = useRef<Map<string, DOMRect> | null>(null)

  const [drag, setDrag] = useState<Trascinamento | null>(null)
  const [rinomina, setRinomina] = useState<string | null>(null)
  // una richiesta nuova da fuori accende il campo del nome (si legge nel render: niente effetto che imposta lo stato)
  const [richiestaVista, setRichiestaVista] = useState(0)
  const richiesta = props.richiestaRinomina
  if (richiesta && richiesta.n !== richiestaVista) {
    setRichiestaVista(richiesta.n)
    if (modifica) setRinomina(richiesta.id)
  }
  const [sopra, setSopra] = useState<SopraFile | null>(null)
  const [annuncio, setAnnuncio] = useState('')

  useEffect(() => {
    ultime.current = props
  })

  // dopo un cambio: il riquadro spostato scivola al posto nuovo, e la tastiera resta dov'era
  useLayoutEffect(() => {
    if (prima.current && radice.current) scivolaDa(radice.current, prima.current)
    prima.current = null
  }, [board])
  useEffect(() => {
    const id = daAttivare.current
    if (!id || !radice.current) return
    daAttivare.current = null
    radice.current.querySelector<HTMLElement>(`[data-id="${CSS.escape(id)}"] .riquadro-tocco`)?.focus({ preventScroll: false })
  })

  // ---- tastiera: Alt+frecce sposta la selezione, Alt+Maiusc+frecce sposta il suono ----
  useEffect(() => {
    if (!modifica) return
    const alPremere = (e: KeyboardEvent) => {
      const direzione = DIREZIONI[e.key]
      if (!e.altKey || !direzione || e.ctrlKey || e.metaKey) return
      const bersaglio = e.target instanceof HTMLElement ? e.target : null
      if (bersaglio?.closest('input, textarea, select, [contenteditable="true"]')) return
      e.preventDefault()
      const { board: tavola, selezionato: scelto, onSeleziona: seleziona, onAggiorna: aggiorna } = ultime.current
      if (!e.shiftKey) {
        const vicino = suonoVicino(tavola, scelto, direzione, COLONNE_GRIGLIA)
        if (vicino && vicino !== scelto) {
          seleziona(vicino)
          daAttivare.current = vicino
        }
        return
      }
      if (!scelto) return
      const esito = spostaConFrecce(tavola, scelto, direzione, COLONNE_GRIGLIA)
      if (!esito) return
      if (radice.current) prima.current = posizioni(radice.current)
      aggiorna(esito.tavola, esito.etichetta)
      daAttivare.current = esito.id
      const nelGruppo = esito.tavola.suoni.filter((s) => s.gruppo === esito.tavola.suoni.find((x) => x.id === esito.id)?.gruppo)
      setAnnuncio(`${esito.etichetta}: posto ${nelGruppo.findIndex((s) => s.id === esito.id) + 1} di ${nelGruppo.length}`)
    }
    document.addEventListener('keydown', alPremere)
    return () => document.removeEventListener('keydown', alPremere)
  }, [modifica])

  // ---- trascinamento con il puntatore ----
  const valuta = (x: number, y: number, alt: boolean) => {
    const p = presa.current
    const dove = radice.current
    if (!p || !dove) return
    const { board: tavola, onAggiungiAScena } = ultime.current
    const bersagli = raccogliBersagli(dove, p.id, Boolean(onAggiungiAScena))
    const rilascio = trovaRilascio(x, y, bersagli, alt)
    const base: Trascinamento = {
      id: p.id,
      x,
      y,
      dx: p.dx,
      dy: p.dy,
      larghezza: trascinamento.current?.larghezza ?? 0,
      altezza: trascinamento.current?.altezza ?? 0,
      alt,
      rilascio,
      scosta: {},
    }
    const elementoDi = (id: string) => dove.querySelector<HTMLElement>(`[data-id="${CSS.escape(id)}"]`)
    if (rilascio?.tipo === 'scambia') {
      const arrivo = elementoDi(rilascio.con)
      const origine = elementoDi(p.id)
      if (arrivo && origine) {
        const a = rettangoloBase(arrivo)
        const o = rettangoloBase(origine)
        base.scambio = { rett: a, verso: { dx: o.left - a.left, dy: o.top - a.top }, id: rilascio.con }
      }
    } else if (rilascio?.tipo === 'inserisci') {
      const riferimento = tavola.suoni.find((s) => s.id === rilascio.riferimento)
      const arrivo = elementoDi(rilascio.riferimento)
      if (riferimento && arrivo) {
        const r = rettangoloBase(arrivo)
        base.segno = { x: (rilascio.prima ? r.left - 5 : r.right + 5) - 1.5, top: r.top, altezza: r.bottom - r.top }
        const ids = tavola.suoni.filter((s) => s.gruppo === riferimento.gruppo).map((s) => s.id)
        const i = ids.indexOf(riferimento.id)
        // i due che stanno ai lati del punto, se sono sulla stessa riga
        const sin = rilascio.prima ? (i % COLONNE_GRIGLIA ? ids[i - 1] : undefined) : ids[i]
        const des = rilascio.prima ? ids[i] : (i + 1) % COLONNE_GRIGLIA ? ids[i + 1] : undefined
        if (sin && sin !== p.id) base.scosta[sin] = -SCOSTAMENTO
        if (des && des !== p.id) base.scosta[des] = SCOSTAMENTO
      }
    } else if (rilascio?.tipo === 'in-fondo' && rilascio.da === 'vuota') {
      const m = 5
      const cella = [...dove.querySelectorAll<HTMLElement>('[data-vuota]')].find((el) => {
        const r = rettangoloBase(el)
        return x >= r.left - m && x <= r.right + m && y >= r.top - m && y <= r.bottom + m
      })
      base.cella = cella?.dataset.cella
    }
    trascinamento.current = base
    setDrag(base)
  }

  const finisciPresa = () => {
    pulisciPresa.current()
    document.body.classList.remove('trascina')
    const p = presa.current
    presa.current = null
    const d = trascinamento.current
    trascinamento.current = null
    setDrag(null)
    if (!p?.attiva || !d) return
    dopoTrascinamento.current = true
    setTimeout(() => (dopoTrascinamento.current = false))
    return d
  }

  const rilascia = () => {
    const rettFantasma = fantasma.current?.getBoundingClientRect()
    const d = finisciPresa()
    if (!d?.rilascio) return
    const { board: tavola, onAggiungiAScena, onSeleziona: seleziona, onAggiorna: aggiorna } = ultime.current
    if (d.rilascio.tipo === 'scena') {
      onAggiungiAScena?.(d.id, d.rilascio.scena)
      return
    }
    const esito = applicaRilascio(tavola, d.id, d.rilascio, d.alt, nuovoId('suono'))
    seleziona(esito?.id ?? d.id)
    if (!esito || esito.tavola === tavola || !radice.current) return
    // il riquadro posato parte da dove stava il fantasma, non dal posto che aveva lasciato
    const posizioniPrima = posizioni(radice.current)
    if (rettFantasma) posizioniPrima.set(esito.id, rettFantasma)
    prima.current = posizioniPrima
    aggiorna(esito.tavola, esito.etichetta)
    daAttivare.current = esito.id
  }

  const annullaPresa = () => {
    finisciPresa()
  }

  const alPuntatoreGiu = (e: EventoPuntatore<HTMLDivElement>) => {
    if (!modifica || e.button !== 0 || !e.isPrimary) return
    const bersaglio = e.target as Element
    const tile = bersaglio.closest<HTMLElement>('[data-id]')
    if (!tile?.dataset.id || bersaglio.closest('input')) return
    const r = tile.getBoundingClientRect()
    presa.current = {
      id: tile.dataset.id,
      x: e.clientX,
      y: e.clientY,
      attiva: false,
      alt: e.altKey,
      px: e.clientX,
      py: e.clientY,
      dx: e.clientX - r.left,
      dy: e.clientY - r.top,
      scorrevole: null,
      fotogramma: 0,
    }
    const alMuovere = (ev: PointerEvent) => {
      const p = presa.current
      if (!p) return
      p.px = ev.clientX
      p.py = ev.clientY
      p.alt = ev.altKey
      if (!p.attiva) {
        if (Math.hypot(ev.clientX - p.x, ev.clientY - p.y) < SOGLIA_TRASCINAMENTO) return
        p.attiva = true
        const origine = radice.current?.querySelector<HTMLElement>(`[data-id="${CSS.escape(p.id)}"]`)
        const misure = origine?.getBoundingClientRect()
        trascinamento.current = {
          id: p.id,
          x: ev.clientX,
          y: ev.clientY,
          dx: p.dx,
          dy: p.dy,
          larghezza: misure?.width ?? 0,
          altezza: misure?.height ?? 0,
          alt: p.alt,
          rilascio: null,
          scosta: {},
        }
        ultime.current.onSeleziona(p.id)
        document.body.classList.add('trascina')
        p.scorrevole = radice.current ? trovaScorrevole(radice.current) : null
        scorri()
      }
      valuta(ev.clientX, ev.clientY, p.alt)
    }
    const alAlt = (ev: KeyboardEvent) => {
      const p = presa.current
      if (ev.key === 'Escape' && p?.attiva) {
        ev.preventDefault()
        ev.stopPropagation()
        annullaPresa()
      } else if (ev.key === 'Alt' && p?.attiva) {
        p.alt = ev.type === 'keydown'
        valuta(p.px, p.py, p.alt)
      }
    }
    const alRilascio = () => rilascia()
    const alAnnullamento = () => annullaPresa()
    window.addEventListener('pointermove', alMuovere)
    window.addEventListener('pointerup', alRilascio, { once: true })
    window.addEventListener('pointercancel', alAnnullamento, { once: true })
    window.addEventListener('keydown', alAlt, true)
    window.addEventListener('keyup', alAlt)
    pulisciPresa.current = () => {
      window.removeEventListener('pointermove', alMuovere)
      window.removeEventListener('pointerup', alRilascio)
      window.removeEventListener('pointercancel', alAnnullamento)
      window.removeEventListener('keydown', alAlt, true)
      window.removeEventListener('keyup', alAlt)
      const p = presa.current
      if (p) cancelAnimationFrame(p.fotogramma)
    }
  }

  /** Vicino al bordo della finestra la pagina scorre da sola, così si arriva ai gruppi lontani. */
  function scorri() {
    const p = presa.current
    if (!p?.attiva) return
    if (p.scorrevole) {
      const il = p.scorrevole === document.scrollingElement || p.scorrevole === document.documentElement
      const alto = il ? 0 : p.scorrevole.getBoundingClientRect().top
      const basso = il ? innerHeight : p.scorrevole.getBoundingClientRect().bottom
      const passo = passoDiScorrimento(p.py, alto, basso)
      if (passo) {
        p.scorrevole.scrollTop += passo
        valuta(p.px, p.py, p.alt)
      }
    }
    p.fotogramma = requestAnimationFrame(scorri)
  }

  // si chiude tutto se la griglia sparisce a metà trascinamento
  useEffect(
    () => () => {
      pulisciPresa.current()
      document.body.classList.remove('trascina')
    },
    [],
  )
  // e se si esce da Modifica: niente trascinamento né rinomina in sospeso
  if (!modifica && (drag || rinomina)) {
    setDrag(null)
    setRinomina(null)
  }
  useEffect(() => {
    if (modifica) return
    pulisciPresa.current()
    presa.current = null
    trascinamento.current = null
    document.body.classList.remove('trascina')
  }, [modifica])

  // ---- file dal disco ----
  const sopraDi = (e: DragEvent<HTMLElement>): SopraFile | null => {
    if (!e.dataTransfer.types.includes('Files')) return null
    const bersaglio = e.target as Element
    const tile = bersaglio.closest<HTMLElement>('[data-id]')
    const gruppo = bersaglio.closest<HTMLElement>('[data-gruppo]')?.dataset.gruppo
    if (gruppo === undefined) return null
    if (tile?.dataset.id) {
      const r = rettangoloBase(tile)
      const fx = (e.clientX - r.left) / (r.right - r.left)
      const ids = ultime.current.board.suoni.filter((s) => s.gruppo === gruppo).map((s) => s.id)
      const i = ids.indexOf(tile.dataset.id)
      if (!modifica) return { azione: 'fine', gruppo }
      if (fx >= FRAZIONE_BORDO && fx <= 1 - FRAZIONE_BORDO) return { azione: 'variante', id: tile.dataset.id }
      const prima = fx < FRAZIONE_BORDO
      return {
        azione: 'posizione',
        gruppo,
        indice: i + (prima ? 0 : 1),
        segno: { x: (prima ? r.left - 5 : r.right + 5) - 1.5, top: r.top, altezza: r.bottom - r.top },
      }
    }
    const cella = bersaglio.closest<HTMLElement>('[data-vuota]')
    return { azione: 'fine', gruppo, cella: cella?.dataset.cella, testa: Boolean(bersaglio.closest('[data-testa]')) }
  }
  const stessoSopra = (a: SopraFile | null, b: SopraFile | null) => JSON.stringify(a) === JSON.stringify(b)

  const suoniDi = (g: string) => board.suoni.filter((s) => s.gruppo === g)

  const concludiRinomina = (id: string, nome: string | null) => {
    setRinomina(null)
    daAttivare.current = id
    const { board: tavola, onAggiorna: aggiorna } = ultime.current
    const suono = tavola.suoni.find((s) => s.id === id)
    const nuovo = nome?.trim()
    if (!suono || !nuovo || nuovo === suono.nome) return
    aggiorna({ ...tavola, suoni: tavola.suoni.map((s) => (s.id === id ? { ...s, nome: nuovo } : s)) }, `Rinomina «${suono.nome}»`)
  }

  const suonoTrascinato = drag ? board.suoni.find((s) => s.id === drag.id) : undefined
  const rilascioAttuale = drag?.rilascio ?? null
  const segno = drag?.segno ?? (sopra?.azione === 'posizione' ? sopra.segno : undefined)

  const riquadro = (s: Suono, extra: { classe?: string; stile?: CSSProperties; fantasma?: boolean } = {}) => (
    <Riquadro
      key={s.id}
      suono={s}
      tasto={tasti.get(s.id)}
      acceso={stato?.accesi.includes(s.id) ?? false}
      colpi={stato?.colpi.filter((c) => c.suono === s.id) ?? []}
      volume={stato?.volumi[s.id] ?? s.volume}
      modifica={modifica}
      selezionato={selezionato === s.id && modifica}
      disponibile={disponibilita(s, file)}
      onPremi={() => {
        if (dopoTrascinamento.current) return
        if (modifica) onSeleziona(s.id)
        else props.onPremi(s.id)
      }}
      onInvio={modifica ? () => (selezionato === s.id ? setRinomina(s.id) : onSeleziona(s.id)) : undefined}
      onDoppioClic={
        modifica
          ? () => {
              onSeleziona(s.id)
              setRinomina(s.id)
            }
          : undefined
      }
      onVolume={(v) => props.onVolume(s.id, v)}
      onMenu={
        props.onMenu
          ? (evento, id) => {
              if (modifica) onSeleziona(id)
              props.onMenu?.(evento, id)
            }
          : undefined
      }
      rinomina={rinomina === s.id && modifica}
      onRinomina={(nome) => concludiRinomina(s.id, nome)}
      {...extra}
    />
  )

  return (
    <div
      ref={radice}
      className={`soundboard-griglia ${modifica ? 'in-modifica' : 'in-suona'} ${drag ? 'trascinando' : ''}`}
      onPointerDown={alPuntatoreGiu}
      onClick={(e) => {
        const bersaglio = e.target as Element
        if (!modifica || dopoTrascinamento.current || bersaglio.closest('[data-id], button, input, [data-testa]')) return
        onSeleziona(null)
      }}
      onDragOver={(e) => {
        const nuovo = sopraDi(e)
        if (!nuovo) return
        e.preventDefault()
        if (!stessoSopra(nuovo, sopra)) setSopra(nuovo)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setSopra(null)
      }}
      onDrop={(e) => {
        const dove = sopraDi(e)
        if (!dove) return
        e.preventDefault()
        setSopra(null)
        const files = [...e.dataTransfer.files]
        if (dove.azione === 'variante') {
          const suono = board.suoni.find((s) => s.id === dove.id)
          if (suono) props.onVarianteAggiunta(suono, files)
        } else if (dove.azione === 'posizione') props.onAggiungiFile(files, dove.gruppo, dove.indice)
        else props.onAggiungiFile(files, dove.gruppo, suoniDi(dove.gruppo).length)
      }}
    >
      {board.gruppi.map((g) => {
        const suoni = suoniDi(g)
        if (!suoni.length && !modifica) return null
        const nelleCelle = numeroCelleVuote(suoni.length, modifica)
        const testaColpita =
          (rilascioAttuale?.tipo === 'in-fondo' && rilascioAttuale.da === 'testa' && rilascioAttuale.gruppo === g) ||
          (sopra?.azione === 'fine' && sopra.testa && sopra.gruppo === g)
        const arrivo =
          rilascioAttuale?.tipo === 'in-fondo' && rilascioAttuale.da === 'testa' && rilascioAttuale.gruppo === g
            ? etichettaGesto(rilascioAttuale, drag?.alt ?? false)
            : `Aggiungi in «${g}»`
        return (
          <section key={g} className="gruppo-soundboard" data-gruppo={g}>
            <div className={`gruppo-testa ${testaColpita ? 'bersaglio' : ''}`} data-testa={g}>
              {props.gruppoInRinomina === g && props.onFineRinomina ? (
                <CampoRinomina valore={g} etichetta="Nome del gruppo" onFine={(nuovo) => props.onFineRinomina?.(g, nuovo)} />
              ) : (
                <h2
                  title={modifica && props.onAvviaRinomina ? 'Doppio clic per rinominare' : undefined}
                  onDoubleClick={modifica && props.onAvviaRinomina ? () => props.onAvviaRinomina?.(g) : undefined}
                >
                  {g}
                </h2>
              )}
              <small>{conta(suoni.length)}</small>
              <span className="arrivo">{arrivo}</span>
              {modifica && props.onEliminaGruppo && board.gruppi.length > 1 && (
                <button
                  type="button"
                  className="icona togli-gruppo"
                  aria-label={`Elimina il gruppo ${g}`}
                  title="Elimina il gruppo"
                  onClick={() => props.onEliminaGruppo?.(g)}
                >
                  ×
                </button>
              )}
            </div>
            <div className="griglia-suoni">
              {suoni.map((s) => {
                const scostamento = drag?.scosta[s.id]
                const classi = [
                  drag?.id === s.id ? 'buco' : '',
                  drag?.id === s.id && drag.alt ? 'copia' : '',
                  drag?.id === s.id && drag.scambio ? 'coperto' : '',
                  drag?.scambio?.id === s.id ? 'bersaglio-scambio' : '',
                  scostamento ? 'scosta' : '',
                  sopra?.azione === 'variante' && sopra.id === s.id ? 'sopra-file' : '',
                ]
                  .filter(Boolean)
                  .join(' ')
                return riquadro(s, {
                  classe: classi,
                  stile: scostamento ? { transform: `translateX(${scostamento}px)` } : undefined,
                })
              })}
              {Array.from({ length: nelleCelle }, (_, k) => {
                const chiave = `${g}:${k}`
                const colpita =
                  drag?.cella === chiave || (sopra?.azione === 'fine' && sopra.cella === chiave && sopra.gruppo === g)
                const classi = ['cella-vuota', k === 0 ? 'aggiungi' : '', colpita ? 'bersaglio' : ''].filter(Boolean).join(' ')
                return k === 0 ? (
                  <button
                    key={chiave}
                    type="button"
                    className={classi}
                    data-vuota={g}
                    data-cella={chiave}
                    onClick={() => props.onAggiungi?.(g)}
                  >
                    <span>
                      <b>+ Aggiungi suoni</b>o trascina qui i file
                    </span>
                  </button>
                ) : (
                  <div key={chiave} className={classi} data-vuota={g} data-cella={chiave} />
                )
              })}
            </div>
          </section>
        )
      })}
      {modifica && props.onNuovoGruppo && (
        <button type="button" className="nuovo-gruppo" onClick={props.onNuovoGruppo}>
          + Nuovo gruppo
        </button>
      )}
      <div className="solo-lettori" role="status" aria-live="polite">
        {annuncio}
      </div>
      {drag &&
        suonoTrascinato &&
        createPortal(
          <>
            <Riquadro
              ref={fantasma}
              fantasma
              suono={suonoTrascinato}
              tasto={tasti.get(suonoTrascinato.id)}
              acceso={false}
              colpi={[]}
              volume={suonoTrascinato.volume}
              modifica
              selezionato={false}
              disponibile={disponibilita(suonoTrascinato, file)}
              onPremi={() => {}}
              onVolume={() => {}}
              classe={drag.alt ? 'copia' : ''}
              stile={{
                width: drag.larghezza,
                height: drag.altezza,
                left: 0,
                top: 0,
                transform: `translate(${drag.x - drag.dx}px, ${drag.y - drag.dy}px) scale(0.94)`,
              }}
            />
            <EtichettaGesto x={drag.x - drag.dx} y={drag.y - drag.dy} larghezza={drag.larghezza} altezza={drag.altezza}>
              {etichettaGesto(drag.rilascio, drag.alt)}
            </EtichettaGesto>
            {drag.scambio &&
              board.suoni
                .filter((s) => s.id === drag.scambio?.id)
                .map((s) => (
                  <AnteprimaScambio
                    key={`${s.id}`}
                    suono={s}
                    tasto={tasti.get(s.id)}
                    disponibile={disponibilita(s, file)}
                    rett={drag.scambio!.rett}
                    verso={drag.scambio!.verso}
                  />
                ))}
          </>,
          document.body,
        )}
      {segno && createPortal(<div className="segno-inserisci" style={{ left: segno.x, top: segno.top, height: segno.altezza }} />, document.body)}
    </div>
  )
}

/** La scritta che dice cosa succede al rilascio, appesa sotto il riquadro che si trascina. */
function EtichettaGesto({
  x,
  y,
  larghezza,
  altezza,
  children,
}: {
  x: number
  y: number
  larghezza: number
  altezza: number
  children: string
}) {
  if (!children) return null
  return (
    <span className="etichetta-gesto" style={{ left: x + larghezza / 2, top: y + altezza + 4 }} aria-hidden="true">
      {children}
    </span>
  )
}

/** Una copia del riquadro di arrivo che scivola nel posto lasciato libero: si vede lo scambio prima di farlo. */
function AnteprimaScambio({
  suono,
  tasto,
  disponibile,
  rett,
  verso,
}: {
  suono: Suono
  tasto: string | undefined
  disponibile: 'pronto' | 'caricamento' | 'errore'
  rett: Rettangolo
  verso: { dx: number; dy: number }
}) {
  const el = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const animazione = el.current?.animate(
      [
        { transform: 'translate(0, 0)', opacity: 0.4 },
        { transform: `translate(${verso.dx}px, ${verso.dy}px)`, opacity: 0.85 },
      ],
      { duration: riduceMovimento() ? 1 : 220, easing: 'cubic-bezier(0.23, 1, 0.32, 1)', fill: 'forwards' },
    )
    return () => animazione?.cancel()
  }, [verso.dx, verso.dy])
  return (
    <Riquadro
      ref={el}
      fantasma
      classe="anteprima-scambio"
      suono={suono}
      tasto={tasto}
      acceso={false}
      colpi={[]}
      volume={suono.volume}
      modifica
      selezionato={false}
      disponibile={disponibile}
      onPremi={() => {}}
      onVolume={() => {}}
      stile={{ left: rett.left, top: rett.top, width: rett.right - rett.left, height: rett.bottom - rett.top }}
    />
  )
}
