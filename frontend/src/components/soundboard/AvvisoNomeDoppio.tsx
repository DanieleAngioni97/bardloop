import { nomeDoppio, nomeLibero } from '../../lib/elenco-soundboard'
import type { Soundboard } from '../../lib/soundboard'

type Props = {
  nome: string
  tavole: Pick<Soundboard, 'id' | 'nome'>[]
  /** La soundboard che si sta rinominando: il suo nome attuale non conta come doppio */
  escludi?: string
  onProponi: (nome: string) => void
}

/** Nota sotto il campo del nome quando esiste già una soundboard così: non blocca, offre «Taverna 2». */
export function AvvisoNomeDoppio({ nome, tavole, escludi, onProponi }: Props) {
  if (!nomeDoppio(nome, tavole, escludi)) return null
  const proposta = nomeLibero(
    nome,
    tavole.filter((t) => t.id !== escludi),
  )
  return (
    <p className="nome-doppio" role="status">
      Esiste già una soundboard con questo nome.{' '}
      {/* il mouse down non toglie il fuoco al campo: uscendone, il nome doppio verrebbe confermato */}
      <button
        type="button"
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => onProponi(proposta)}
      >
        Usa «{proposta}»
      </button>
    </p>
  )
}
