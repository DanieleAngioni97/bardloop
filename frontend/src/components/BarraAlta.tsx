import type { Ref } from 'react'

type Props = {
  indietro: (() => void) | null
  avanti: (() => void) | null
  ricerca: string
  cerca: (testo: string) => void
  /** La casella di ricerca, per portarci il cursore da tastiera */
  campo?: Ref<HTMLInputElement>
}

/** Indietro, avanti e la casella di ricerca, sempre in cima al contenuto. */
export function BarraAlta({ indietro, avanti, ricerca, cerca, campo }: Props) {
  return (
    <div className="barra-alta">
      <button className="icona tonda" onClick={indietro ?? undefined} disabled={!indietro} aria-label="Indietro" title="Indietro">
        ‹
      </button>
      <button className="icona tonda" onClick={avanti ?? undefined} disabled={!avanti} aria-label="Avanti" title="Avanti">
        ›
      </button>
      <input
        ref={campo}
        type="search"
        className="ricerca"
        placeholder="Cerca brani, artisti, album"
        aria-label="Cerca nella libreria"
        value={ricerca}
        onChange={(e) => cerca(e.target.value)}
        onFocus={() => cerca(ricerca)}
      />
    </div>
  )
}
