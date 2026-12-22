import { Fragment, useEffect, useState } from 'react'
import {
  eGesto,
  etichettaTasto,
  filtraScorciatoie,
  GRUPPI_SCORCIATOIE,
  SCORCIATOIE,
  sistemaDa,
  type Sistema,
} from '../lib/scorciatoie'
import './ScorciatoieImpostazioni.css'

/** Un modo di fare la cosa: tasti come kbd, gesti del mouse come testo semplice, uniti da «+». */
function Combinazione({ tasti, sistema }: { tasti: string; sistema: Sistema }) {
  return (
    <span className="sc-modo">
      {tasti.split('+').map((t, i) => (
        <Fragment key={`${t}-${i}`}>
          {i > 0 && (
            <span className="sc-piu" aria-hidden="true">
              +
            </span>
          )}
          {eGesto(t) ? <span className="sc-gesto">{t}</span> : <kbd>{etichettaTasto(t, sistema)}</kbd>}
        </Fragment>
      ))}
    </span>
  )
}

/** I gruppi con le loro scorciatoie, filtrati dal testo cercato. `gruppo` è quello da cui si arriva. */
export function ElencoScorciatoie({ sistema, testo, gruppo }: { sistema: Sistema; testo: string; gruppo?: string }) {
  const trovate = filtraScorciatoie(SCORCIATOIE, testo, sistema)
  if (trovate.length === 0) {
    return <p className="imp-nota">Nessuna scorciatoia corrisponde a «{testo.trim()}».</p>
  }
  return (
    <>
      {GRUPPI_SCORCIATOIE.map((g) => {
        const voci = trovate.filter((v) => v.gruppo === g.id)
        if (voci.length === 0) return null
        return (
          <div
            key={g.id}
            id={`imp-scorciatoie-${g.id}`}
            className="imp-gruppo sc-gruppo"
            data-arrivo={g.id === gruppo ? '' : undefined}
          >
            <h3>{g.titolo}</h3>
            <dl className="sc-elenco">
              {voci.map((v) => (
                <div key={`${v.tasti.join()}-${v.descrizione}`} className="sc-riga">
                  <dt>
                    {v.tasti.map((t, i) => (
                      <span key={t} className="sc-alternativa">
                        {i > 0 && <span className="sc-oppure">oppure</span>}
                        <Combinazione tasti={t} sistema={sistema} />
                      </span>
                    ))}
                  </dt>
                  <dd>{v.descrizione}</dd>
                </div>
              ))}
            </dl>
          </div>
        )
      })}
    </>
  )
}

/** Il corpo della sezione «Scorciatoie»: ricerca e gruppi. Arrivando da un altro punto dell'app
 * (l'icona dell'editor) porta il gruppo indicato in alto. */
export function ScorciatoieImpostazioni({ gruppo }: { gruppo?: string }) {
  const [testo, setTesto] = useState('')

  useEffect(() => {
    if (!gruppo) return
    // dopo la pagina, che parte dall'alto quando cambia
    const frame = requestAnimationFrame(() =>
      document.getElementById(`imp-scorciatoie-${gruppo}`)?.scrollIntoView({ block: 'start' }),
    )
    return () => cancelAnimationFrame(frame)
  }, [gruppo])

  return (
    <>
      <input
        type="search"
        className="sc-ricerca"
        aria-label="Cerca una scorciatoia"
        placeholder="Cerca per azione o per tasto: salva, Canc, rombo…"
        value={testo}
        onChange={(e) => setTesto(e.target.value)}
      />
      <ElencoScorciatoie sistema={sistemaDa(navigator.userAgent)} testo={testo} gruppo={testo.trim() ? undefined : gruppo} />
      <p className="imp-nota">I tasti non funzionano mentre scrivi in un campo di testo.</p>
    </>
  )
}
