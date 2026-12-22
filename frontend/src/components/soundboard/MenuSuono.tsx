import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { latoSottomenu, spostamentoSottomenu, vociMenuSuono, type IdSottomenuSuono, type IdVoceMenuSuono, type VoceMenuSuono } from '../../lib/menu-suono'
import { voceDopoTasto, type Punto } from '../../lib/menu'
import { sistemaCorrente, type Sistema } from '../../lib/scorciatoie'
import type { Scena, Suono, TipoSuono } from '../../lib/soundboard'
import { MenuAzioni, type Apertura } from '../MenuAzioni'
import './MenuSuono.css'

/** Che cosa fa il menu di un suono: ogni voce chiama il suo callback e il menu si chiude. */
export type AzioniMenuSuono = {
  /** In Suona: apre l'Ispettore sul suono senza cambiare momento */
  onModifica: () => void
  /** In Modifica rinomina sul posto; in Suona porta il campo Nome dell'Ispettore a fuoco */
  onRinomina: () => void
  onDuplica: () => void
  /** Mette il tasto in ascolto: il prossimo tasto premuto è quello del suono */
  onCambiaTasto: () => void
  onSostituisciFile: () => void
  onMostraNellIspettore: () => void
  onElimina: () => void
  /** Solo dal menu in Suona */
  onPassaAModifica: () => void
  onCambiaTipo: (tipo: TipoSuono) => void
  /** Il nome del gruppo di destinazione */
  onSpostaIn: (gruppo: string) => void
  onAggiungiAScena: (scena: string) => void
}

const AZIONE_VOCE: Record<IdVoceMenuSuono, (a: AzioniMenuSuono) => void> = {
  modifica: (a) => a.onModifica(),
  rinomina: (a) => a.onRinomina(),
  duplica: (a) => a.onDuplica(),
  'cambia-tasto': (a) => a.onCambiaTasto(),
  'sostituisci-file': (a) => a.onSostituisciFile(),
  'mostra-ispettore': (a) => a.onMostraNellIspettore(),
  elimina: (a) => a.onElimina(),
  'passa-a-modifica': (a) => a.onPassaAModifica(),
}

const AZIONE_SCELTA: Record<IdSottomenuSuono, (a: AzioniMenuSuono, scelta: string) => void> = {
  tipo: (a, scelta) => a.onCambiaTipo(scelta as TipoSuono),
  'sposta-in': (a, scelta) => a.onSpostaIn(scelta),
  'aggiungi-a-scena': (a, scelta) => a.onAggiungiAScena(scelta),
}

type Props = {
  suono: Suono
  momento: 'suona' | 'modifica'
  /** Dove si apre (il punto del clic destro), o null se è chiuso */
  apertura: Punto | null
  onApertura: (apertura: Punto | null) => void
  /** I nomi dei gruppi della soundboard, per «Sposta in» */
  gruppi: string[]
  scene: Scena[]
  azioni: AzioniMenuSuono
  sistema?: Sistema
  /** Aperto dal tasto Menu o da Maiusc+F10: niente animazione */
  daTastiera?: boolean
}

const Freccia = () => (
  <svg className="freccia" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
    <path d="m6 3.5 4.5 4.5L6 12.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
)

type Sottomenu = Extract<VoceMenuSuono, { tipo: 'sotto' }>

/** Il sottomenu di una voce: si apre di lato, a destra se c'è posto; le sue voci sono scelte, una segnata. */
function Scelte({
  voce,
  daTastiera,
  onScelta,
  onChiudi,
}: {
  voce: Sottomenu
  daTastiera: boolean
  onScelta: (id: string) => void
  onChiudi: () => void
}) {
  const radice = useRef<HTMLDivElement>(null)
  const [posto, setPosto] = useState<{ lato: 'destra' | 'sinistra'; dy: number } | null>(null)

  // misura il sottomenu prima di mostrarlo: di lato alla voce, dentro la finestra
  useLayoutEffect(() => {
    const sotto = radice.current
    const riga = sotto?.parentElement?.getBoundingClientRect()
    if (!sotto || !riga) return
    const { width, height } = sotto.getBoundingClientRect()
    setPosto({
      lato: latoSottomenu({ destra: riga.right, sinistra: riga.left }, width, window.innerWidth),
      dy: spostamentoSottomenu(riga.top - 4, height, window.innerHeight),
    })
  }, [])

  // da tastiera, il fuoco va alla scelta in uso (o alla prima): quando è misurato e visibile, prima non lo prende
  const misurato = posto !== null
  useEffect(() => {
    if (!daTastiera || !misurato) return
    const scelte = Array.from(radice.current?.querySelectorAll<HTMLElement>('[role="menuitemradio"]') ?? [])
    ;(scelte.find((s) => s.getAttribute('aria-checked') === 'true') ?? scelte[0])?.focus()
  }, [daTastiera, misurato])

  const naviga = (e: KeyboardEvent) => {
    if (e.key === 'ArrowLeft') {
      e.preventDefault()
      e.stopPropagation()
      // il fuoco torna sulla voce che l'ha aperto
      radice.current?.parentElement?.querySelector<HTMLElement>('[aria-haspopup]')?.focus()
      onChiudi()
      return
    }
    const scelte = Array.from(radice.current?.querySelectorAll<HTMLElement>('[role="menuitemradio"]') ?? [])
    const prossima = voceDopoTasto(
      e.key,
      scelte.indexOf(document.activeElement as HTMLElement),
      scelte.map(() => true),
    )
    if (prossima === null) return
    // le frecce su e giù, Home e Fine muovono il fuoco qui, non nel menu che sta sotto
    e.preventDefault()
    e.stopPropagation()
    scelte[prossima].focus()
  }

  return (
    <div
      ref={radice}
      className={`menu menu-sotto a-${posto?.lato ?? 'destra'}`}
      role="menu"
      aria-label={voce.etichetta}
      style={{ visibility: posto ? undefined : 'hidden', transform: posto?.dy ? `translateY(${posto.dy}px)` : undefined }}
      onKeyDown={naviga}
    >
      {voce.scelte.map((s) => (
        <button key={s.id} role="menuitemradio" aria-checked={s.scelta} onClick={() => onScelta(s.id)}>
          {s.etichetta}
        </button>
      ))}
    </div>
  )
}

/**
 * Il menu del tasto destro su un suono della soundboard. In Suona poche voci rapide («Modifica…» apre
 * l'Ispettore senza cambiare momento); in Modifica tutte le azioni, con il tasto di ognuna. Le voci
 * vengono da `vociMenuSuono` (lib/menu-suono.ts); il resto, frecce, Esc e fuoco, da MenuAzioni.
 * Tipo, Sposta in e Aggiungi alla scena si aprono di lato: con il mouse al passaggio, da tastiera con →.
 */
export function MenuSuono({ suono, momento, apertura, onApertura, gruppi, scene, azioni, sistema, daTastiera = false }: Props) {
  const [sotto, setSotto] = useState<{ id: IdSottomenuSuono; daTastiera: boolean } | null>(null)
  const sistemaUsato = sistema ?? sistemaCorrente()
  const chiudi = useCallback(
    (a: Apertura) => {
      setSotto(null)
      onApertura(a === 'pulsante' ? null : a)
    },
    [onApertura],
  )
  const voci = vociMenuSuono({ momento, suono, gruppi, scene, sistema: sistemaUsato })

  return (
    <MenuAzioni
      etichetta={`Azioni di «${suono.nome}»`}
      apertura={apertura}
      onApertura={chiudi}
      senzaPulsante
      classe={`menu-suono${daTastiera ? ' da-tastiera' : ''}`}
    >
      <div className="titolo-menu" aria-hidden="true">
        {suono.nome}
      </div>
      {voci.map((v, i) => {
        if (v.tipo === 'linea') return <hr key={`linea-${i}`} />
        if (v.tipo === 'voce') {
          return (
            <button
              key={v.id}
              role="menuitem"
              className={v.pericolo ? 'pericolo' : undefined}
              onMouseEnter={() => setSotto(null)}
              onClick={() => AZIONE_VOCE[v.id](azioni)}
            >
              <span>{v.etichetta}</span>
              {v.tasto && <span className="scorciatoia">{v.tasto}</span>}
            </button>
          )
        }
        const aperto = sotto?.id === v.id
        return (
          <div key={v.id} className="voce-con-sotto">
            <button
              role="menuitem"
              aria-haspopup="menu"
              aria-expanded={aperto}
              disabled={v.disabilitata}
              onMouseEnter={() => setSotto({ id: v.id, daTastiera: false })}
              // il clic apre il sottomenu e lascia aperto il menu (MenuAzioni chiuderebbe dopo ogni voce)
              onClick={(e) => {
                e.stopPropagation()
                setSotto({ id: v.id, daTastiera: false })
              }}
              onKeyDown={(e) => {
                if (e.key === 'ArrowRight' && !v.disabilitata) {
                  e.preventDefault()
                  e.stopPropagation()
                  setSotto({ id: v.id, daTastiera: true })
                }
              }}
            >
              <span>{v.etichetta}</span>
              <Freccia />
            </button>
            {aperto && (
              <Scelte
                voce={v}
                daTastiera={sotto.daTastiera}
                onScelta={(scelta) => {
                  AZIONE_SCELTA[v.id](azioni, scelta)
                  chiudi(null)
                }}
                onChiudi={() => setSotto(null)}
              />
            )}
          </div>
        )
      })}
    </MenuAzioni>
  )
}
