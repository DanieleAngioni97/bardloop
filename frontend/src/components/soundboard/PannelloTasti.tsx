import { Fragment, useEffect, useId, useRef, type KeyboardEvent } from 'react'
import { sistemaCorrente, type Sistema } from '../../lib/scorciatoie'
import { etichetteTasto, righePannelloTasti, type Modo } from '../../lib/tasti-soundboard'
import { IconaChiudi } from '../Icone'
import './PannelloTasti.css'

type Props = {
  onChiudi: () => void
  sistema?: Sistema
  /** Aperto con «?»: niente animazione */
  daTastiera?: boolean
}

/** Un modo di fare una cosa: i tasti, poi il gesto in lettere («Alt» + trascina), o l'intervallo (1 … B). */
function ModoDa({ modo }: { modo: Modo }) {
  return (
    <span className="modo">
      {modo.tasti.map((t, i) => (
        <kbd key={i}>{t}</kbd>
      ))}
      {modo.fino && (
        <>
          {' … '}
          <kbd>{modo.fino}</kbd>
        </>
      )}
      {modo.testo && (modo.tasti.length > 0 ? ` + ${modo.testo}` : modo.testo)}
    </span>
  )
}

/**
 * L'elenco dei tasti della soundboard, acceso dal pulsante «?» o dal tasto «?»: un pannello in alto a
 * destra sopra la pagina, con un velo che lo chiude al clic. Le righe vengono dall'elenco unico
 * (`righePannelloTasti`), così non divergono dal codice. Esc lo chiude da solo, senza sfumare i suoni.
 */
export function PannelloTasti({ onChiudi, sistema, daTastiera = false }: Props) {
  const idTitolo = useId()
  const pannello = useRef<HTMLElement>(null)
  const chiudi = useRef<HTMLButtonElement>(null)
  const sistemaUsato = sistema ?? sistemaCorrente()
  const sezioni = righePannelloTasti(sistemaUsato)
  const [mod] = etichetteTasto('Mod', sistemaUsato)

  // il fuoco entra nel pannello e, alla chiusura, torna dov'era
  useEffect(() => {
    const prima = document.activeElement as HTMLElement | null
    pannello.current?.focus()
    return () => prima?.focus?.()
  }, [])

  const tastiera = (e: KeyboardEvent) => {
    if (e.key === 'Escape' || e.key === '?') {
      // chiude il pannello e basta: Esc non deve anche sfumare i suoni
      e.preventDefault()
      e.stopPropagation()
      onChiudi()
    } else if (e.key === 'Tab') {
      // dentro c'è un solo pulsante: il fuoco non esce dal dialogo
      e.preventDefault()
      chiudi.current?.focus()
    }
  }

  const colonna = (ids: string[]) =>
    sezioni
      .filter((s) => ids.includes(s.id))
      .map((s) => (
        <Fragment key={s.id}>
          <h3>
            {s.titolo}
            {s.nota && <small>{s.nota}</small>}
          </h3>
          <dl>
            {s.righe.map((r, i) => (
              <Fragment key={i}>
                <dt>
                  {r.modi.map((m, j) => (
                    <Fragment key={j}>
                      {j > 0 && ', '}
                      <ModoDa modo={m} />
                    </Fragment>
                  ))}
                </dt>
                <dd>{r.descrizione}</dd>
              </Fragment>
            ))}
          </dl>
        </Fragment>
      ))

  return (
    <>
      <div className={`velo-tasti${daTastiera ? ' da-tastiera' : ''}`} onClick={onChiudi} />
      <section
        ref={pannello}
        className={`pannello-tasti${daTastiera ? ' da-tastiera' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={idTitolo}
        tabIndex={-1}
        onKeyDown={tastiera}
      >
        <header>
          <h2 id={idTitolo}>Tasti della soundboard</h2>
          <button ref={chiudi} className="icona" aria-label="Chiudi" onClick={onChiudi}>
            <IconaChiudi />
          </button>
        </header>
        <div className="colonne">
          <div>{colonna(['ovunque', 'suona'])}</div>
          <div>{colonna(['modifica'])}</div>
        </div>
        <p className="piede">
          Le frecce da sole e lo spazio restano al lettore. {mod}+C, {mod}+V e {mod}+A restano al sistema.
        </p>
      </section>
    </>
  )
}
