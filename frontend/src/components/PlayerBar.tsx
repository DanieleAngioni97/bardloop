import { useState } from 'react'
import type { Sezione } from '../api'
import { useComandi } from '../comandi'
import { useLibreria } from '../libreria-contesto'
import { DissolvenzaAlVolo } from './DissolvenzaAlVolo'
import { Copertina } from './libreria/Copertina'
import { MenuBrano } from './libreria/MenuBrano'
import type { Apertura } from './MenuAzioni'
import { Onda } from './Onda'
import { PulsanteCasuale } from './PulsanteCasuale'
import { PulsanteRipeti } from './PulsanteRipeti'
import { attesaDaMostrare, contoBattute, quandoDalClic, secondiAlCambio } from '../lib/attesa'
import { formatBattute, formatMinutiSecondi } from '../lib/tempo'
import { StrisciaSoundboard } from './soundboard/StrisciaSoundboard'
import { preferenze } from '../lib/preferenze'
import { sistemaCorrente, tastiDi, titoloConTasto } from '../lib/scorciatoie'
import type { StatoLento } from '../lib/player-store'
import { useDallaPosizione, usePosizione } from '../usePlayer'

type Props = {
  stato: StatoLento
  azione: (nome: string, corpo?: unknown) => void
}

/**
 * Copertina, titolo, artista, cuore e menu del brano in corso; clic sul titolo apre l'album,
 * doppio clic sulla copertina apre la scheda, tasto destro apre il menu del brano.
 */
function BranoCorrente({ stato }: { stato: StatoLento }) {
  const { vai, apriScheda } = useComandi()
  const { perId, alternaPreferito, preferiti } = useLibreria()
  const [menu, setMenu] = useState<Apertura>(null)
  if (!stato.brano) return <div className="artista">Nessun brano</div>
  const id = stato.brano.id
  const brano = perId.get(id)
  const preferito = preferiti.includes(id)
  return (
    <div
      className="brano-corrente-testi"
      onContextMenu={(e) => {
        if (!brano) return
        e.preventDefault()
        setMenu({ x: e.clientX, y: e.clientY })
      }}
    >
      <div
        className="copertina-scheda"
        title={brano?.ha_scheda ? 'Doppio clic: apri la scheda' : 'Doppio clic: crea la scheda'}
        onDoubleClick={() => apriScheda(id)}
      >
        <Copertina id={id} titolo={stato.brano.album || stato.brano.titolo} className="piccola" />
      </div>
      <div className="testi">
        {brano?.album_id ? (
          <button className="link titolo" onClick={() => vai({ tipo: 'album-dettaglio', id: brano.album_id })}>
            {stato.brano.titolo}
          </button>
        ) : (
          <div className="titolo">{stato.brano.titolo}</div>
        )}
        {stato.brano.artista ? (
          <button className="link artista" onClick={() => vai({ tipo: 'artista', nome: stato.brano!.artista })}>
            {stato.brano.artista}
          </button>
        ) : null}
      </div>
      <button
        className={`icona cuore ${preferito ? 'attivo' : ''}`}
        aria-pressed={preferito}
        aria-label={preferito ? 'Togli dai preferiti' : 'Aggiungi ai preferiti'}
        onClick={() => alternaPreferito(id)}
      >
        {preferito ? '♥' : '♡'}
      </button>
      {brano && <MenuBrano brano={brano} apertura={menu} onApertura={setMenu} />}
    </div>
  )
}

const MODALITA = [
  { valore: 'plain', nome: 'Plain', aiuto: 'Il brano suona dritto' },
  { valore: 'adaptive', nome: 'Adaptive', aiuto: 'Sezioni e loop' },
] as const

/** Due opzioni affiancate: quella evidenziata è la modalità in cui sei, l'altra si sceglie. */
function SelettoreModalita({ stato, azione }: Props) {
  const senzaScheda = stato.brano !== null && !stato.brano.ha_scheda
  return (
    <div className="modalita" role="radiogroup" aria-label="Modalità">
      {MODALITA.map((m) => {
        const attiva = stato.modalita === m.valore
        return (
          <button
            key={m.valore}
            role="radio"
            aria-checked={attiva}
            className={attiva ? 'attiva' : ''}
            disabled={m.valore === 'adaptive' && senzaScheda}
            title={
              m.valore === 'adaptive' && senzaScheda
                ? 'Questo brano non ha una scheda: si ascolta solo in plain'
                : m.aiuto
            }
            onClick={() => !attiva && azione('modalita', { modalita: m.valore })}
          >
            {m.nome}
          </button>
        )
      })}
    </div>
  )
}

/** Altoparlante a tratto, come le altre icone: con le onde se suona, con la croce se muto. */
function IconaVolume({ muto }: { muto: boolean }) {
  return (
    <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
      <path d="M3 7.5h3l4-3.5v12l-4-3.5H3z" fill="currentColor" />
      {muto ? (
        <path d="M13 7.5l5 5M18 7.5l-5 5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      ) : (
        <path
          d="M13 7.2a4 4 0 0 1 0 5.6M15.4 5a7.2 7.2 0 0 1 0 10"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
      )}
    </svg>
  )
}

type FormatoTempo = 'tempo' | 'battute'

const CHIAVE_FORMATO = 'lettore.formatoTempo'

/** Mappa del brano: ogni sezione larga quanto dura, la pre-sezione tratteggiata all'inizio. */
/** La testina dentro la sezione che suona; solo lei segue la posizione, a 20 aggiornamenti al secondo. */
function TestinaSezione({ sezione, durata }: { sezione: Sezione; durata: number }) {
  const percento = useDallaPosizione((p) =>
    durata > 0 && p >= sezione.pre_s && p < sezione.fine_s ? ((p - sezione.pre_s) / durata) * 100 : null,
  )
  if (percento === null) return null
  return <span className="testina" style={{ left: `${percento}%` }} aria-hidden="true" />
}

/**
 * Il conto alla rovescia del cambio di sezione in attesa, nel brano o verso un altro brano: battute
 * che mancano e battiti passati della battuta corrente. Cambia a ogni battito; senza griglia mostra
 * i secondi, senza confine nulla.
 */
function TestoAttesa({ stato }: { stato: StatoLento }) {
  const daMostrare = attesaDaMostrare(stato)
  const attesa = daMostrare?.attesa ?? null
  const griglia = stato.griglia
  // una stringa, non un oggetto: così il componente si ridisegna solo quando il conto cambia
  const conto = useDallaPosizione((p) => {
    if (griglia) {
      const c = contoBattute(attesa, griglia, p)
      if (c) return `b:${c.battute}:${c.accesi}:${c.battiti}`
    }
    const s = secondiAlCambio(attesa, p)
    return s === null ? '' : `s:${s.toFixed(1).replace('.', ',')}`
  })
  if (!daMostrare) return <p className="stato-attesa" aria-live="polite" />
  if (conto.startsWith('b:')) {
    const [, battute, accesi, battiti] = conto.split(':').map(Number)
    return (
      <p className="stato-attesa" aria-live="polite">
        <span>{daMostrare.nome}</span>
        <span className="conto-attesa" aria-hidden="true" title={`${battute} battute al cambio, alla prossima battuta`}>
          <span className="battute-attesa">{battute}</span>
          <span className="battiti-attesa">
            {Array.from({ length: battiti }, (_, i) => (
              <i key={i} className={i < accesi ? 'acceso' : undefined} />
            ))}
          </span>
        </span>
      </p>
    )
  }
  return (
    <p className="stato-attesa" aria-live="polite">
      {`${daMostrare.nome} ${conto.startsWith('s:') ? `tra ${conto.slice(2)} s, ` : ''}alla prossima battuta`}
    </p>
  )
}

function SezioniBar({ stato, azione }: Props) {
  const totale = stato.brano?.durata_s || 1
  return (
    <div className="sezioni">
      <div className="striscia" role="group" aria-label="Sezioni del brano">
        {stato.sezioni.map((s) => {
          const durata = Math.max(0, s.fine_s - s.pre_s)
          const pre = durata > 0 ? ((s.inizio_s - s.pre_s) / durata) * 100 : 0
          const classi = ['sezione']
          if (s.indice === stato.sezione) classi.push('corrente')
          if (s.indice === stato.in_attesa?.sezione) classi.push('in-attesa')
          if (s.vuota) classi.push('vuota')
          return (
            <button
              key={s.indice}
              className={classi.join(' ')}
              style={{ flexGrow: Math.max(durata, totale * 0.04), ['--pre' as string]: `${pre}%` }}
              // come → e Maiusc+→: il clic aspetta la fine della sezione, Maiusc+clic il prossimo giro;
              // Maiusc+Mod+clic e il doppio clic saltano subito
              onClick={(e) => azione('sezione', { indice: s.indice, quando: quandoDalClic(e) })}
              onDoubleClick={() => azione('sezione', { indice: s.indice, quando: 'subito' })}
              aria-pressed={s.indice === stato.sezione}
              title={
                s.vuota
                  ? 'Corpo vuoto: la pre-sezione dopo copre tutta la sezione, non va in loop'
                  : s.a_fine === 'loop'
                    ? 'Si ripete finché non scegli un\'altra sezione'
                    : 'Alla fine prosegue nella sezione dopo'
              }
            >
              <span className="nome">{s.nome}</span>
              <span className="tipo" aria-hidden="true">
                {s.vuota ? '!' : s.a_fine === 'loop' ? '⟳' : '↦'}
              </span>
              <TestinaSezione sezione={s} durata={durata} />
            </button>
          )
        })}
      </div>
      <TestoAttesa stato={stato} />
    </div>
  )
}

/** Tempo trascorso e cursore del brano: l'unico pezzo della barra che segue la posizione. */
function BarraPosizione({
  stato,
  mostra,
  cambiaFormato,
}: {
  stato: StatoLento
  mostra: (secondi: number) => string
  cambiaFormato: () => void
}) {
  const { azione } = useComandi()
  const [trascina, setTrascina] = useState<number | null>(null)
  const durata = stato.brano?.durata_s ?? 0
  const letta = usePosizione()
  const posizione = trascina ?? letta
  const conferma = () => {
    if (trascina !== null) azione('posizione', { secondi: trascina })
    setTrascina(null)
  }
  return (
    <div className="barra-posizione">
      <button className="tempo" onClick={cambiaFormato} title="Clic: minuti o battute">
        {mostra(posizione)}
      </button>
      <input
        type="range"
        min={0}
        max={durata || 1}
        step={0.01}
        value={Math.min(posizione, durata || 1)}
        disabled={!stato.brano}
        aria-label="Posizione nel brano"
        onChange={(e) => setTrascina(Number(e.target.value))}
        onPointerUp={conferma}
        onKeyUp={conferma}
      />
      <span className="tempo">{mostra(durata)}</span>
    </div>
  )
}

export function PlayerBar({ stato }: { stato: StatoLento }) {
  const { azione } = useComandi()
  const sistema = sistemaCorrente()
  const [formato, setFormato] = useState<FormatoTempo>(
    () => (preferenze.leggi(CHIAVE_FORMATO) as FormatoTempo | null) ?? 'tempo',
  )
  const suona = stato.trasporto === 'suona'
  const cambiaFormato = () => {
    const nuovo = formato === 'tempo' ? 'battute' : 'tempo'
    preferenze.scrivi(CHIAVE_FORMATO, nuovo)
    setFormato(nuovo)
  }
  const mostra = (s: number) =>
    formato === 'battute' ? formatBattute(s, stato.griglia) : formatMinutiSecondi(s)

  return (
    <footer className="player-bar">
      <StrisciaSoundboard />
      {stato.adaptive_attivo && <SezioniBar stato={stato} azione={azione} />}
      <div className="player-riga">
        <div className="brano-corrente">
          <BranoCorrente stato={stato} />
        </div>

        <div className="trasporto">
          <div className="pulsanti">
            <PulsanteCasuale acceso={stato.casuale} azione={azione} tasto={tastiDi('shuffle', sistema)} />
            <button onClick={() => azione('precedente')} title="Brano precedente" aria-label="Brano precedente">
              ⏮
            </button>
            {stato.trasporto === 'caricamento' ? (
              <button className="play in-caricamento" disabled>
                <Onda etichetta="Carico il brano" />
              </button>
            ) : (
              <button
                className="play"
                onClick={() => azione(suona ? 'pausa' : 'play')}
                title={titoloConTasto(suona ? 'Pausa' : 'Play', 'play-pausa', sistema)}
                aria-label={suona ? 'Pausa' : 'Play'}
              >
                {suona ? '❚❚' : '▶'}
              </button>
            )}
            <button onClick={() => azione('successivo')} title={titoloConTasto('Brano successivo', 'brano-successivo', sistema)} aria-label="Brano successivo">
              ⏭
            </button>
            <PulsanteRipeti modo={stato.ripeti} azione={azione} tasto={tastiDi('ripetizione', sistema)} />
          </div>
          <BarraPosizione stato={stato} mostra={mostra} cambiaFormato={cambiaFormato} />
        </div>

        <div className="volume">
          <DissolvenzaAlVolo stato={stato} azione={azione} />
          <SelettoreModalita stato={stato} azione={azione} />
          <button
            onClick={() => azione('muto', { muto: !stato.muto })}
            title={titoloConTasto(stato.muto ? 'Togli muto' : 'Muto', 'muto', sistema)}
            aria-label={stato.muto ? 'Togli muto' : 'Muto'}
            aria-pressed={stato.muto}
            className={`icona muto ${stato.muto ? 'attiva' : ''}`}
          >
            <IconaVolume muto={stato.muto} />
          </button>
          <input
            type="range"
            min={0}
            max={1}
            step={0.01}
            value={stato.volume}
            aria-label="Volume"
            onChange={(e) => azione('volume', { volume: Number(e.target.value) })}
          />
        </div>
      </div>
    </footer>
  )
}
