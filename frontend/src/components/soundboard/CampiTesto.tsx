import { useEffect, useRef, type KeyboardEvent } from 'react'

/** Invio conferma uscendo dal campo; Esc rimette il valore di prima. */
const tastiDelCampo =
  (valore: string) =>
  (e: KeyboardEvent<HTMLInputElement>) => {
    // il campo tiene i suoi tasti: né il lettore né la soundboard devono sentirli
    e.stopPropagation()
    if (e.key === 'Enter') e.currentTarget.blur()
    if (e.key === 'Escape') {
      e.currentTarget.value = valore
      e.currentTarget.blur()
    }
  }

type CampoSalvatoProps = {
  etichetta: string
  valore: string
  onSalva: (valore: string) => void
  placeholder?: string
  lista?: string
  /** Un nome non può restare vuoto: se lo è, torna quello di prima */
  obbligatorio?: boolean
}

/**
 * Un campo che salva quando si esce, non a ogni lettera: un solo passo di cronologia per nome.
 * Non controllato; cambia `key` quando il valore cambia da fuori (annulla), così si ridisegna.
 */
export function CampoSalvato({ etichetta, valore, onSalva, placeholder, lista, obbligatorio = true }: CampoSalvatoProps) {
  return (
    <label className="ispettore-campo">
      {etichetta}
      <input
        key={valore}
        name={etichetta.toLowerCase()}
        type="text"
        defaultValue={valore}
        placeholder={placeholder}
        list={lista}
        onKeyDown={tastiDelCampo(valore)}
        onBlur={(e) => {
          const v = e.currentTarget.value.trim()
          if (obbligatorio && !v) e.currentTarget.value = valore
          else if (v !== valore) onSalva(v)
        }}
      />
    </label>
  )
}

/**
 * Il nome di un gruppo o di una scena che si scrive sul posto: parte selezionato, Invio e l'uscita dal campo
 * confermano, Esc lascia com'era. `onFine(null)` = annullato.
 */
export function CampoRinomina({
  valore,
  etichetta,
  onFine,
  className,
}: {
  valore: string
  etichetta: string
  onFine: (nuovo: string | null) => void
  className?: string
}) {
  const campo = useRef<HTMLInputElement>(null)
  // Esc e Invio fanno uscire dal campo: la conferma dell'uscita non deve scattare due volte
  const finito = useRef(false)
  useEffect(() => {
    campo.current?.focus()
    campo.current?.select()
  }, [])
  const chiudi = (nuovo: string | null) => {
    if (finito.current) return
    finito.current = true
    onFine(nuovo)
  }
  return (
    <input
      ref={campo}
      className={`campo-rinomina ${className ?? ''}`}
      type="text"
      defaultValue={valore}
      aria-label={etichetta}
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.key === 'Enter') {
          e.preventDefault()
          chiudi(e.currentTarget.value)
        }
        if (e.key === 'Escape') {
          e.preventDefault()
          chiudi(null)
        }
      }}
      onBlur={(e) => chiudi(e.currentTarget.value)}
    />
  )
}
