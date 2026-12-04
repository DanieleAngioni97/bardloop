import { useId } from 'react'
import { AspettoSuono } from './AspettoSuono'
import { INTERVALLO_SPARSO, NOME_TIPO, type Suono, type TipoSuono } from '../../lib/soundboard'

const SPIEGA_TIPO: Record<TipoSuono, string> = {
  loop: 'Suona di continuo finché non lo spegni.',
  colpo: 'Suona una volta a ogni pressione; più pressioni si sovrappongono.',
  sparso: 'Acceso, torna da solo a intervalli casuali, come uccelli o tuoni.',
}

type Props = {
  suono: Suono
  gruppi: string[]
  onCambia: (suono: Suono) => void
  onAggiungiFile: (file: File[]) => void
  /** Un'immagine scelta per il riquadro: va copiata sul server prima di usarla */
  onImmagine: (file: File) => void
  onElimina: () => void
  onChiudi: () => void
}

const durata = (s: number) => (s < 60 ? `${s.toFixed(1).replace('.', ',')} s` : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`)

/** Le impostazioni di un suono; ogni modifica vale subito. */
export function Ispettore({ suono, gruppi, onCambia, onAggiungiFile, onImmagine, onElimina, onChiudi }: Props) {
  const id = useId()
  const cambia = (parziale: Partial<Suono>) => onCambia({ ...suono, ...parziale })
  const [min, max] = suono.intervallo_s ?? INTERVALLO_SPARSO

  return (
    <aside className="ispettore" aria-label={`Impostazioni di ${suono.nome}`}>
      <div className="ispettore-testa">
        <h2>Suono</h2>
        <button className="icona" onClick={onChiudi} aria-label="Chiudi le impostazioni" title="Chiudi">
          ×
        </button>
      </div>

      <label className="ispettore-campo">
        Nome
        <input type="text" value={suono.nome} onChange={(e) => cambia({ nome: e.target.value })} />
      </label>

      <AspettoSuono suono={suono} cambia={cambia} onImmagine={onImmagine} />

      <fieldset className="ispettore-campo">
        <legend>Tipo</legend>
        <div className="segmenti" role="radiogroup">
          {(['loop', 'colpo', 'sparso'] as TipoSuono[]).map((t) => (
            <label key={t} className={suono.tipo === t ? 'scelto' : ''}>
              <input
                type="radio"
                name={`${id}-tipo`}
                checked={suono.tipo === t}
                onChange={() => cambia({ tipo: t, ...(t === 'sparso' && !suono.intervallo_s ? { intervallo_s: INTERVALLO_SPARSO } : {}) })}
              />
              {NOME_TIPO[t]}
            </label>
          ))}
        </div>
        <p className="aiuto">{SPIEGA_TIPO[suono.tipo]}</p>
      </fieldset>

      {suono.tipo === 'sparso' && (
        <fieldset className="ispettore-campo">
          <legend>Torna ogni</legend>
          <div className="intervallo">
            <input
              type="number"
              min={1}
              value={min}
              aria-label="Attesa minima in secondi"
              onChange={(e) => cambia({ intervallo_s: [Number(e.target.value), Math.max(max, Number(e.target.value))] })}
            />
            –
            <input
              type="number"
              min={1}
              value={max}
              aria-label="Attesa massima in secondi"
              onChange={(e) => cambia({ intervallo_s: [Math.min(min, Number(e.target.value)), Number(e.target.value)] })}
            />
            secondi
          </div>
        </fieldset>
      )}

      <label className="ispettore-campo">
        Gruppo
        <select value={suono.gruppo} onChange={(e) => cambia({ gruppo: e.target.value })}>
          {gruppi.map((g) => (
            <option key={g}>{g}</option>
          ))}
        </select>
      </label>

      <label className="ispettore-campo">
        Volume <span className="valore">{Math.round(suono.volume * 100)}%</span>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={suono.volume}
          onChange={(e) => cambia({ volume: Number(e.target.value) })}
        />
      </label>

      {suono.tipo !== 'colpo' && (
        <label className="ispettore-campo">
          Dissolvenza in entrata e in uscita <span className="valore">{(suono.dissolvenza_ms / 1000).toFixed(1).replace('.', ',')} s</span>
          <input
            type="range"
            min={0}
            max={8000}
            step={250}
            value={suono.dissolvenza_ms}
            onChange={(e) => cambia({ dissolvenza_ms: Number(e.target.value) })}
          />
        </label>
      )}

      <fieldset className="ispettore-campo">
        <legend>
          {suono.varianti.length === 1 ? 'File' : `${suono.varianti.length} varianti, una a caso a ogni volta`}
        </legend>
        <ul className="varianti">
          {suono.varianti.map((v, i) => (
            <li key={`${v.file}-${i}`}>
              <span className="variante-file" title={v.file}>
                {v.file}
              </span>
              <span className="variante-durata">{durata(v.durata_s)}</span>
              {suono.varianti.length > 1 && (
                <button
                  className="icona"
                  aria-label={`Togli ${v.file}`}
                  title="Togli questa variante"
                  onClick={() => cambia({ varianti: suono.varianti.filter((_, j) => j !== i) })}
                >
                  ×
                </button>
              )}
            </li>
          ))}
        </ul>
        <label className="pulsante-file">
          Aggiungi varianti…
          <input
            type="file"
            accept="audio/*"
            multiple
            onChange={(e) => {
              onAggiungiFile([...(e.target.files ?? [])])
              e.target.value = ''
            }}
          />
        </label>
        <p className="aiuto">Oppure trascina i file sul riquadro.</p>
      </fieldset>

      <button className="elimina" onClick={onElimina}>
        Elimina il suono
      </button>
    </aside>
  )
}
