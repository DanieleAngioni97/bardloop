import { Fragment } from 'react'
import { ricetteTempo } from '../lib/guida-tempo'
import type { Sistema } from '../lib/scorciatoie'

/** La guida rapida al tempo: una ricetta per riga, il titolo a sinistra e cosa fare a destra. */
export function GuidaTempo({ sistema }: { sistema: Sistema }) {
  return (
    <div className="guida-tempo" role="region" aria-label="Guida al tempo">
      <h2>Guida al tempo</h2>
      <ul>
        {ricetteTempo(sistema).map((r) => (
          <li key={r.id}>
            <strong>{r.titolo}</strong>
            <span>
              {r.parti.map((p, i) =>
                typeof p === 'string' ? <Fragment key={i}>{p}</Fragment> : <kbd key={i}>{p.tasto}</kbd>,
              )}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}
