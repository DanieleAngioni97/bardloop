import { useId } from 'react'
import { INTERVALLO_SPARSO, NOME_TIPO, type Suono, type TipoSuono } from '../../lib/soundboard'
import { tastoConMod } from '../../lib/pagina-soundboard'
import { sistemaCorrente } from '../../lib/scorciatoie'
import { stileColore } from '../../lib/icone-suoni'
import { AspettoSuono } from './AspettoSuono'
import { CampoSalvato } from './CampiTesto'
import { CursoreRilascio } from './CursoreRilascio'

const SPIEGA_TIPO: Record<TipoSuono, string> = {
  loop: 'Si accende e si spegne, gira senza fine.',
  colpo: 'Parte da capo a ogni clic o tasto.',
  sparso: 'Acceso, torna da solo a intervalli casuali, come uccelli o tuoni.',
}

export type ConflittoTasto = { tasto: string; con: Suono }

type Props = {
  suono: Suono
  gruppi: string[]
  /** Il tasto che lo suona adesso, come lo vede la soundboard */
  tasto: string | undefined
  /** In Suona: un ritocco veloce, i suoni accesi continuano */
  ritocco: boolean
  /** Si è appena salvato qualcosa: il segno «Salvato» al posto del tipo */
  salvato: boolean
  /** Aspetta il tasto nuovo */
  ascolto: boolean
  conflitto: ConflittoTasto | null
  /** `etichetta` è il testo del passo nella cronologia */
  onCambia: (suono: Suono, etichetta: string) => void
  onSposta: (gruppo: string) => void
  onAggiungiFile: (file: File[]) => void
  /** Un'immagine scelta per il riquadro: va copiata sul server prima di usarla */
  onImmagine: (file: File) => void
  onAscolta: () => void
  onScambiaTasti: () => void
  onLasciaTasti: () => void
  onRiordinaTasti: () => void
  onDuplica: () => void
  onElimina: () => void
  onChiudi: () => void
}

const durata = (s: number) => (s < 60 ? `${s.toFixed(1).replace('.', ',')} s` : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`)

/** Le impostazioni di un suono: le azioni frequenti in alto, l'aspetto in fondo. Ogni modifica vale subito. */
export function Ispettore({
  suono,
  gruppi,
  tasto,
  ritocco,
  salvato,
  ascolto,
  conflitto,
  onCambia,
  onSposta,
  onAggiungiFile,
  onImmagine,
  onAscolta,
  onScambiaTasti,
  onLasciaTasti,
  onRiordinaTasti,
  onDuplica,
  onElimina,
  onChiudi,
}: Props) {
  const id = useId()
  const sistema = sistemaCorrente()
  const cambia = (parziale: Partial<Suono>, etichetta: string) => onCambia({ ...suono, ...parziale }, etichetta)
  const [min, max] = suono.intervallo_s ?? INTERVALLO_SPARSO

  return (
    <aside className="ispettore con-corpo" aria-label={`Impostazioni di ${suono.nome}`}>
      <div className="isp-testa">
        <span className={`isp-colore ${suono.colore ? 'colorato' : ''}`} style={stileColore(suono.colore)}>
          {tasto && <kbd>{tasto.toUpperCase()}</kbd>}
        </span>
        <div className="isp-titolo">
          <h3>{suono.nome}</h3>
          <div className={`stato ${salvato ? 'salvato' : ''}`}>{salvato ? 'Salvato' : `${NOME_TIPO[suono.tipo]} in «${suono.gruppo}»`}</div>
        </div>
        <button className="icona chiudi" onClick={onChiudi} aria-label="Chiudi le impostazioni" title="Chiudi">
          ×
        </button>
      </div>
      {ritocco && <div className="nota-ritocco">Ritocco in Suona: i suoni accesi continuano.</div>}

      <div className="isp-corpo">
        <CampoSalvato etichetta="Nome" valore={suono.nome} onSalva={(nome) => cambia({ nome }, `Rinominato «${suono.nome}»`)} />

        <fieldset className="ispettore-campo">
          <legend>Tipo</legend>
          <div className="segmenti" role="radiogroup">
            {(['loop', 'colpo', 'sparso'] as TipoSuono[]).map((t) => (
              <label key={t} className={suono.tipo === t ? 'scelto' : ''}>
                <input
                  type="radio"
                  name={`${id}-tipo`}
                  checked={suono.tipo === t}
                  onChange={() =>
                    cambia(
                      { tipo: t, ...(t === 'sparso' && !suono.intervallo_s ? { intervallo_s: INTERVALLO_SPARSO } : {}) },
                      `«${suono.nome}» diventa ${NOME_TIPO[t]}`,
                    )
                  }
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
                onChange={(e) => cambia({ intervallo_s: [Number(e.target.value), Math.max(max, Number(e.target.value))] }, 'Cambiato l’intervallo')}
              />
              –
              <input
                type="number"
                min={1}
                value={max}
                aria-label="Attesa massima in secondi"
                onChange={(e) => cambia({ intervallo_s: [Math.min(min, Number(e.target.value)), Number(e.target.value)] }, 'Cambiato l’intervallo')}
              />
              secondi
            </div>
          </fieldset>
        )}

        <CursoreRilascio
          etichetta="Volume"
          valore={suono.volume}
          min={0}
          max={1}
          passo={0.01}
          scrivi={(v) => `${Math.round(v * 100)}%`}
          onCambia={(volume) => cambia({ volume }, `Volume di «${suono.nome}»`)}
        />

        {suono.tipo !== 'colpo' && (
          <CursoreRilascio
            etichetta="Dissolvenza in entrata e in uscita"
            valore={suono.dissolvenza_ms}
            min={0}
            max={8000}
            passo={250}
            scrivi={(v) => `${(v / 1000).toFixed(1).replace('.', ',')} s`}
            onCambia={(dissolvenza_ms) => cambia({ dissolvenza_ms }, `Dissolvenza di «${suono.nome}»`)}
          />
        )}

        <div className="ispettore-campo">
          Tasto
          <button
            className={`tasto-btn ${ascolto ? 'ascolta' : ''}`}
            onClick={onAscolta}
            aria-label={`Tasto ${tasto ? tasto.toUpperCase() : 'nessuno'}: clic per cambiarlo`}
          >
            <kbd>{ascolto ? '…' : tasto ? tasto.toUpperCase() : '–'}</kbd>
            <span>{ascolto ? 'Premi il tasto nuovo, Esc per annullare' : 'Clic, poi premi il tasto nuovo'}</span>
          </button>
          {conflitto && (
            <div className="conflitto" role="alert">
              <kbd>{conflitto.tasto.toUpperCase()}</kbd> è già di «{conflitto.con.nome}».
              <div className="riga">
                <button className="primario" onClick={onScambiaTasti}>
                  Scambia i tasti
                </button>
                <button onClick={onLasciaTasti}>Lascia com'è</button>
              </div>
            </div>
          )}
          <button className="collegamento" onClick={onRiordinaTasti}>
            Riordina tutti i tasti come la griglia
          </button>
        </div>

        <label className="ispettore-campo">
          Gruppo
          <select value={suono.gruppo} onChange={(e) => onSposta(e.target.value)}>
            {gruppi.map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
        </label>

        <fieldset className="ispettore-campo">
          <legend>Varianti e file</legend>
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
                    onClick={() => cambia({ varianti: suono.varianti.filter((_, j) => j !== i) }, `Tolta la variante ${v.file}`)}
                  >
                    ×
                  </button>
                )}
              </li>
            ))}
          </ul>
          <label className="pulsante-file">
            + Aggiungi variante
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
          {suono.varianti.length > 1 && <p className="aiuto">A ogni colpo ne suona una a caso, mai la stessa due volte di fila.</p>}
        </fieldset>

        <AspettoSuono suono={suono} cambia={(p) => cambia(p, `Aspetto di «${suono.nome}»`)} onImmagine={onImmagine} />
      </div>

      <div className="isp-azioni">
        <button onClick={onDuplica} aria-label={`Duplica, ${tastoConMod('D', sistema)}`}>
          Duplica <kbd>{tastoConMod('D', sistema)}</kbd>
        </button>
        <button className="pericolo" onClick={onElimina} aria-label="Elimina, Canc">
          Elimina <kbd>Canc</kbd>
        </button>
      </div>
    </aside>
  )
}
