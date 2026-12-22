/**
 * Il trascinamento delle righe di un elenco di brani: per riordinare una playlist, o per aggiungere il brano a una
 * playlist della barra laterale (le sue voci portano `data-playlist-id`). Come per i riquadri della soundboard usa i
 * Pointer Events, non il drag and drop HTML5: nelle finestre WebKit (pywebview) il secondo è inaffidabile.
 * Il gesto parte dalla maniglia (con ogni puntatore) o da un punto qualunque della riga (solo col mouse, perché col
 * dito la riga serve a scorrere la pagina), e si decide al rilascio.
 */
import { useEffect, useRef, useState, type PointerEvent as EventoPuntatore, type RefObject } from 'react'
import { indiceFinale, postoDiRilascio } from '../../lib/riordina-playlist'
import { passoDiScorrimento, trovaScorrevole } from '../soundboard/trascinamento-dom'

/** Sotto questa distanza (px) un movimento è ancora un clic. */
const SOGLIA_TRASCINAMENTO = 5
/** Quello che sulla riga ha un suo comportamento: premerci sopra non avvia il trascinamento. */
export const INTERATTIVI = 'button, a, input, [role="menu"]'
const RIGHE = '.riga:not(.testa)'
/** Le voci della barra che accettano un brano; mentre il puntatore è sopra una, porta `data-bersaglio="si"`. */
const PLAYLIST = '[data-playlist-id]'

export type Trascinamento = {
  /** La riga presa. */
  da: number
  /** Il posto di rilascio: 0 = in cima, n = in fondo (vedi `postoDiRilascio`). */
  posto: number
  /** La playlist della barra sotto il puntatore, se c'è: il rilascio aggiunge lì il brano invece di spostare la riga. */
  bersaglio: string | null
  /** Dove si trovava il puntatore all'inizio: il fantasma poi lo segue senza passare da React. */
  x: number
  y: number
}

type Presa = {
  da: number
  x: number
  y: number
  px: number
  py: number
  posto: number
  /** La voce della barra segnata come bersaglio. */
  voce: HTMLElement | null
  attiva: boolean
  scorrevole: Element | null
  fotogramma: number
}

type Opzioni = {
  /** Lasciare la riga nell'elenco la sposta (una playlist senza ordinamento attivo). */
  riordina: boolean
  onSposta: (da: number, a: number, posto: number) => void
  /** La riga `da` fa parte di un gruppo selezionato: lasciarla dov'è può comunque spostare il gruppo. */
  inGruppo?: (da: number) => boolean
  /** La riga `da` è stata lasciata su una playlist della barra. */
  onSuPlaylist: (da: number, idPlaylist: string) => void
  /** La playlist che l'elenco mostra: non è un bersaglio, lì si riordina. */
  escludi?: string
}

export function useRiordinoRighe(radice: RefObject<HTMLElement | null>, opzioni: Opzioni) {
  const [trascinamento, setTrascinamento] = useState<Trascinamento | null>(null)
  const fantasma = useRef<HTMLDivElement>(null)
  const presa = useRef<Presa | null>(null)
  /** Il browser manda un clic a fine gesto se si rilascia sulla riga da cui si è partiti: chi seleziona lo ignora. */
  const appenaTrascinato = useRef(false)
  const pulisci = useRef(() => {})
  const ultime = useRef(opzioni)
  useEffect(() => {
    ultime.current = opzioni
  })

  const fasce = () => Array.from(radice.current?.querySelectorAll(RIGHE) ?? [], (r) => r.getBoundingClientRect())

  /** La voce della barra sotto il puntatore; non la playlist che l'elenco mostra già. */
  function voceSotto(x: number, y: number): HTMLElement | null {
    const voce = document.elementFromPoint?.(x, y)?.closest<HTMLElement>(PLAYLIST) ?? null
    return voce && voce.dataset.playlistId !== ultime.current.escludi ? voce : null
  }

  function segna(p: Presa, voce: HTMLElement | null) {
    if (p.voce === voce) return
    p.voce?.removeAttribute('data-bersaglio')
    voce?.setAttribute('data-bersaglio', 'si')
    p.voce = voce
  }

  function valuta() {
    const p = presa.current
    if (!p?.attiva) return
    p.posto = postoDiRilascio(p.py, fasce())
    segna(p, voceSotto(p.px, p.py))
    const { posto } = p
    const bersaglio = p.voce?.dataset.playlistId ?? null
    setTrascinamento((t) => (t && (t.posto !== posto || t.bersaglio !== bersaglio) ? { ...t, posto, bersaglio } : t))
  }

  function termina(conferma: boolean) {
    const p = presa.current
    const bersaglio = p?.voce?.dataset.playlistId
    pulisci.current()
    presa.current = null
    document.body.classList.remove('trascina')
    setTrascinamento(null)
    if (p?.attiva) appenaTrascinato.current = true
    if (conferma && p?.attiva) {
      if (bersaglio) return ultime.current.onSuPlaylist(p.da, bersaglio)
      const a = indiceFinale(p.da, p.posto)
      if (ultime.current.riordina && (a !== p.da || ultime.current.inGruppo?.(p.da))) ultime.current.onSposta(p.da, a, p.posto)
    }
  }

  /** Vicino al bordo della finestra la pagina scorre da sola, così si arriva alle righe lontane. */
  function scorri() {
    const p = presa.current
    if (!p?.attiva) return
    if (p.scorrevole) {
      const pagina = p.scorrevole === document.scrollingElement || p.scorrevole === document.documentElement
      const alto = pagina ? 0 : p.scorrevole.getBoundingClientRect().top
      const basso = pagina ? innerHeight : p.scorrevole.getBoundingClientRect().bottom
      const passo = passoDiScorrimento(p.py, alto, basso)
      if (passo) {
        p.scorrevole.scrollTop += passo
        valuta()
      }
    }
    p.fotogramma = requestAnimationFrame(scorri)
  }

  const alPuntatoreGiu = (e: EventoPuntatore<HTMLElement>, indice: number) => {
    appenaTrascinato.current = false
    if (e.button !== 0 || e.isPrimary === false) return
    const bersaglio = e.target as Element
    const daManiglia = bersaglio.closest('.maniglia') !== null
    if (!daManiglia && (e.pointerType !== 'mouse' || bersaglio.closest(INTERATTIVI))) return
    pulisci.current()
    const nuova: Presa = {
      da: indice,
      x: e.clientX,
      y: e.clientY,
      px: e.clientX,
      py: e.clientY,
      posto: indice,
      voce: null,
      attiva: false,
      scorrevole: null,
      fotogramma: 0,
    }
    presa.current = nuova
    const alMuovere = (ev: PointerEvent) => {
      nuova.px = ev.clientX
      nuova.py = ev.clientY
      if (!nuova.attiva) {
        if (Math.hypot(ev.clientX - nuova.x, ev.clientY - nuova.y) < SOGLIA_TRASCINAMENTO) return
        nuova.attiva = true
        nuova.posto = postoDiRilascio(ev.clientY, fasce())
        segna(nuova, voceSotto(ev.clientX, ev.clientY))
        document.body.classList.add('trascina')
        nuova.scorrevole = radice.current ? trovaScorrevole(radice.current) : null
        setTrascinamento({
          da: nuova.da,
          posto: nuova.posto,
          bersaglio: nuova.voce?.dataset.playlistId ?? null,
          x: ev.clientX,
          y: ev.clientY,
        })
        scorri()
      } else {
        valuta()
      }
      if (fantasma.current) fantasma.current.style.transform = `translate(${ev.clientX + 14}px, ${ev.clientY + 10}px)`
    }
    const alRilascio = () => termina(true)
    const alAnnullamento = () => termina(false)
    const alTasto = (ev: KeyboardEvent) => {
      if (ev.key !== 'Escape' || !nuova.attiva) return
      ev.preventDefault()
      ev.stopPropagation()
      termina(false)
    }
    window.addEventListener('pointermove', alMuovere)
    window.addEventListener('pointerup', alRilascio, { once: true })
    window.addEventListener('pointercancel', alAnnullamento, { once: true })
    window.addEventListener('keydown', alTasto, true)
    pulisci.current = () => {
      window.removeEventListener('pointermove', alMuovere)
      window.removeEventListener('pointerup', alRilascio)
      window.removeEventListener('pointercancel', alAnnullamento)
      window.removeEventListener('keydown', alTasto, true)
      cancelAnimationFrame(nuova.fotogramma)
      segna(nuova, null)
    }
  }

  // si chiude tutto se l'elenco sparisce a metà trascinamento
  useEffect(
    () => () => {
      pulisci.current()
      document.body.classList.remove('trascina')
    },
    [],
  )

  /** Vero (una volta sola) se il clic che arriva è la coda di un trascinamento appena finito. */
  const eraTrascinamento = () => {
    const era = appenaTrascinato.current
    appenaTrascinato.current = false
    return era
  }

  return { trascinamento, fantasma, alPuntatoreGiu, eraTrascinamento }
}
