import { useRef, useState } from 'react'

type Props = { iniziale: string; onFine: (nome: string | null) => void; className?: string }

/** Campo del nuovo nome: Invio o clic fuori conferma, Esc annulla. */
export function CampoNome({ iniziale, onFine, className }: Props) {
  const [nome, setNome] = useState(iniziale)
  // Invio e poi il blur dello smontaggio non devono confermare due volte
  const finito = useRef(false)
  const fine = (valore: string | null) => {
    if (finito.current) return
    finito.current = true
    onFine(valore)
  }
  return (
    <form
      className={className}
      onSubmit={(e) => {
        e.preventDefault()
        fine(nome)
      }}
    >
      <input
        autoFocus
        aria-label="Nuovo nome della playlist"
        value={nome}
        onFocus={(e) => e.target.select()}
        onChange={(e) => setNome(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') fine(null)
        }}
        onBlur={() => fine(nome)}
      />
    </form>
  )
}
