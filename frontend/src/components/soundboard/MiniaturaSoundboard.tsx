import { miniatura } from '../../lib/elenco-soundboard'
import { stileColore, urlIcona } from '../../lib/icone-suoni'
import type { Soundboard } from '../../lib/soundboard'
import { MascheraIcona } from './Gettone'

/**
 * La soundboard in piccolo: i primi nove suoni come nella sua griglia, ognuno col suo colore e la
 * sua icona; i posti senza suono restano vuoti. Così due soundboard non si assomigliano mai.
 */
export function MiniaturaSoundboard({ tavola, suona = false }: { tavola: Soundboard; suona?: boolean }) {
  return (
    <span className={`miniatura-sb ${suona ? 'suona' : ''}`} aria-hidden="true">
      {miniatura(tavola).map((cella, i) => {
        const icona = cella ? urlIcona(cella.icona) : undefined
        return (
          <span
            key={i}
            className={`cella ${cella ? (cella.colore ? 'colorata' : 'piena') : 'vuota'}`}
            style={cella ? stileColore(cella.colore) : undefined}
          >
            {icona && <MascheraIcona url={icona} />}
          </span>
        )
      })}
    </span>
  )
}
