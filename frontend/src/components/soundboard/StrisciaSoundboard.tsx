import { useComandi } from '../../comandi'
import { useSoundboard } from '../../soundboard-contesto'
import { sistemaCorrente, tastiDi, titoloConTasto } from '../../lib/scorciatoie'

/** Sopra la barra del lettore, da ogni pagina: cosa suona nella soundboard e come zittirla. */
export function StrisciaSoundboard() {
  const sb = useSoundboard()
  const { vai } = useComandi()
  const sistema = sistemaCorrente()
  const tavola = sb.tavole.find((t) => t.id === sb.attiva)
  if (!tavola) return null

  const nomi = sb.stato.accesi.map((id) => tavola.suoni.find((s) => s.id === id)?.nome).filter(Boolean)
  const inCorso = sb.stato.colpi.length
  const sfuma = sb.sfumaFino > sb.ora_ms
  const qualcosa = nomi.length > 0 || inCorso > 0

  return (
    <div className="striscia-soundboard" role="region" aria-label="Soundboard attiva">
      <button className="striscia-nome" onClick={() => vai({ tipo: 'soundboard', id: tavola.id })} title="Apri la soundboard">
        <span className="segno-griglia" aria-hidden="true" />
        <span className="striscia-titolo">{tavola.nome}</span>
      </button>
      <span className="striscia-accesi" aria-live="polite">
        {sfuma && !qualcosa
          ? 'Sfumo tutto…'
          : nomi.length
            ? nomi.join(', ')
            : inCorso
              ? ''
              : 'Niente acceso'}
        {inCorso > 0 && <span className="striscia-colpi">{inCorso === 1 ? '1 colpo' : `${inCorso} colpi`}</span>}
      </span>
      {sb.musicaAbbassata && <span className="striscia-ducking">Musica abbassata</span>}
      <button
        className="striscia-sfuma"
        onClick={() => sb.fermaTutto()}
        disabled={!qualcosa}
        title={`${titoloConTasto('Sfuma tutto in 2 secondi', 'sfuma-soundboard', sistema)}. Ferma subito: ${tastiDi('ferma-soundboard', sistema)}`}
      >
        Sfuma tutto <kbd>{tastiDi('sfuma-soundboard', sistema)}</kbd>
      </button>
      <label className="striscia-volume">
        <span>Volume soundboard</span>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={sb.volume}
          onChange={(e) => sb.setVolume(Number(e.target.value))}
        />
      </label>
      <button className="icona striscia-chiudi" onClick={sb.chiudi} aria-label="Chiudi la soundboard" title="Sfuma e chiudi la soundboard">
        ×
      </button>
    </div>
  )
}
