import type { ReactNode } from 'react'

type Props = {
  etichetta: ReactNode
  /** il tasto o il link a destra, se la riga ne ha uno */
  azione?: ReactNode
  children: ReactNode
}

/** Una riga della griglia delle Impostazioni: etichetta, valore, azione, sempre nelle stesse colonne. */
export function RigaImpostazione({ etichetta, azione, children }: Props) {
  return (
    <div className="imp-riga">
      <div className="imp-etichetta">{etichetta}</div>
      <div className="imp-valore">{children}</div>
      <div className="imp-azione">{azione}</div>
    </div>
  )
}

/** Uno stato breve accanto a un titolo o in un valore: «collegato», «attivo», «non funziona». */
export function EtichettaStato({ tono, children }: { tono: 'ok' | 'attesa' | 'errore'; children: ReactNode }) {
  return <span className={`etichetta-stato ${tono}`}>{children}</span>
}
