import { useId, useMemo, useState } from 'react'
import { api } from '../../api'
import { AUTORI_ICONE } from '../../assets/icone-suoni/elenco'
import { cercaIcone, COLORI_SUONO, iconaPerId, stileColore, suggerisciIcone, urlIcona, type VoceIcona } from '../../lib/icone-suoni'
import type { Suono } from '../../lib/soundboard'
import { MascheraIcona } from './Gettone'

export const MAX_IMMAGINE_B = 2 * 1024 * 1024
const FORMATI_IMMAGINE = 'image/png,image/jpeg,image/webp'

const CREDITO = `Icone di game-icons.net, di ${Object.values(AUTORI_ICONE)
  .map((a) => a.nome)
  .join(', ')}. Licenza CC BY 3.0.`

type Props = {
  suono: Suono
  cambia: (parziale: Partial<Suono>) => void
  onImmagine: (file: File) => void
}

/** Come si riconosce il suono a colpo d'occhio: colore, icona, immagine propria. Chiuso finché non serve. */
export function AspettoSuono({ suono, cambia, onImmagine }: Props) {
  const id = useId()
  const [testo, setTesto] = useState('')
  // l'immagine del suono che non si è caricata: al posto dell'anteprima rotta c'è una riga che lo dice
  const [rotta, setRotta] = useState<string | null>(null)
  const trovate = useMemo(() => cercaIcone(testo), [testo])
  const suggerite = useMemo(() => (testo.trim() ? [] : suggerisciIcone(suono.nome)), [testo, suono.nome])
  const scelta = iconaPerId(suono.icona)

  const casella = (v: VoceIcona, gruppo: string) => (
    <label key={`${gruppo}-${v.id}`} className={`icona-scelta ${suono.icona === v.id ? 'scelta' : ''}`} title={v.nome}>
      <input
        type="radio"
        name={`${id}-${gruppo}`}
        checked={suono.icona === v.id}
        aria-label={v.nome}
        onChange={() => cambia({ icona: v.id })}
      />
      <MascheraIcona url={urlIcona(v.id) ?? ''} />
    </label>
  )

  return (
    <details className="aspetto">
      <summary>
        <span className="freccia-aspetto" aria-hidden="true" />
        Aspetto
        <small>colore, icona, immagine</small>
      </summary>
      <fieldset className="ispettore-campo">
        <legend>Colore</legend>
        <div className="tavolozza" role="radiogroup" aria-label="Colore del riquadro">
          <label className={`campione nessuno ${suono.colore ? '' : 'scelto'}`} title="Nessun colore">
            <input type="radio" name={`${id}-colore`} checked={!suono.colore} aria-label="Nessun colore" onChange={() => cambia({ colore: null })} />
          </label>
          {COLORI_SUONO.map((c) => (
            <label key={c.chiave} className={`campione ${suono.colore === c.chiave ? 'scelto' : ''}`} style={stileColore(c.chiave)} title={c.nome}>
              <input
                type="radio"
                name={`${id}-colore`}
                checked={suono.colore === c.chiave}
                aria-label={c.nome}
                onChange={() => cambia({ colore: c.chiave })}
              />
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className="ispettore-campo">
        <legend className="con-valore">
          Icona {scelta && <span className="valore">{scelta.nome}</span>}
        </legend>
        <input
          type="search"
          className="cerca-icona"
          value={testo}
          placeholder="Cerca: cannone, bosco, pioggia…"
          aria-label="Cerca un'icona"
          onChange={(e) => setTesto(e.target.value)}
        />
        {suggerite.length > 0 && (
          <div className="icone-suggerite" role="radiogroup" aria-label={`Suggerite dal nome «${suono.nome}»`}>
            <span className="aiuto">Dal nome</span>
            <div className="griglia-icone">{suggerite.map((v) => casella(v, 'suggerite'))}</div>
          </div>
        )}
        {trovate.length ? (
          <div className="griglia-icone tutte" role="radiogroup" aria-label="Icone">
            {trovate.map((v) => casella(v, 'tutte'))}
          </div>
        ) : (
          <p className="aiuto">Nessuna icona per «{testo.trim()}». Prova una parola più semplice, come «fuoco» o «porta».</p>
        )}
        {scelta && (
          <button className="togli" onClick={() => cambia({ icona: null })}>
            Togli l'icona
          </button>
        )}
        <p className="aiuto credito">{CREDITO}</p>
      </fieldset>

      <fieldset className="ispettore-campo">
        <legend>Immagine</legend>
        {suono.immagine && (
          <div className="immagine-scelta">
            {suono.immagine === rotta ? (
              <span className="aiuto" role="status">
                L'immagine non si apre: il file manca o non è valido.
              </span>
            ) : (
              <img src={api.fileSoundboard(suono.immagine)} alt="" onError={() => setRotta(suono.immagine ?? null)} />
            )}
            <span className="variante-file" title={suono.immagine}>
              {suono.immagine}
            </span>
          </div>
        )}
        <div className="immagine-azioni">
          <label className="pulsante-file">
            {suono.immagine ? 'Cambia immagine…' : 'Scegli un’immagine…'}
            <input
              type="file"
              accept={FORMATI_IMMAGINE}
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) onImmagine(file)
                e.target.value = ''
              }}
            />
          </label>
          {suono.immagine && (
            <button className="togli" onClick={() => cambia({ immagine: null })}>
              Togli l'immagine
            </button>
          )}
        </div>
        <p className="aiuto">Png, jpg o webp, fino a 2 MB. Sul riquadro prende il posto dell'icona.</p>
      </fieldset>
    </details>
  )
}
