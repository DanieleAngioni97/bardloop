import { useEffect, useState, type ReactNode } from 'react'
import { api, type Cartelle, type Modifica } from '../api'
import type { StatoLento } from '../lib/player-store'
import { useComandi } from '../comandi'
import { AudioPd } from './AudioPd'
import { CampoNumero } from './CampoNumero'
import { DiagnosticaMotore } from './DiagnosticaMotore'
import { FreesoundImpostazioni } from './FreesoundImpostazioni'
import { TemiImpostazioni } from './TemiImpostazioni'
import { EtichettaStato, RigaImpostazione } from './RigaImpostazione'
import { apiDesktop, scegliCartella, type ImpostazioneCartella } from '../lib/desktop'
import { riassuntoRegistro, SEZIONI_IMPOSTAZIONI, uscitaAudio } from '../lib/impostazioni'
import { predefiniti, type Predefiniti } from '../lib/predefiniti'
import { ScorciatoieImpostazioni } from './ScorciatoieImpostazioni'
import { useDiagnostica } from '../useDiagnostica'

type Props = {
  stato: StatoLento
  /** Il gruppo di scorciatoie da portare in alto, se si arriva dall'icona dell'editor */
  gruppoScorciatoie?: string
}

const STATO_MOTORE = {
  attivo: { nome: 'attivo', tono: 'ok' },
  avvio: { nome: 'in avvio', tono: 'attesa' },
  spento: { nome: 'spento', tono: 'attesa' },
  errore: { nome: 'non funziona', tono: 'errore' },
} as const

const USCITA_AUDIO = uscitaAudio(navigator.userAgent)

const VOCI_CARTELLE: { chiave: ImpostazioneCartella; nome: string }[] = [
  { chiave: 'libreria', nome: 'Musica' },
  { chiave: 'cartella_dati', nome: 'Schede e playlist' },
]

type IdSezione = (typeof SEZIONI_IMPOSTAZIONI)[number]['id']

function Sezione({ id, children }: { id: IdSezione; children: ReactNode }) {
  const nome = SEZIONI_IMPOSTAZIONI.find((s) => s.id === id)!.nome
  return (
    <section id={id} className="imp-sezione" aria-labelledby={`${id}-titolo`}>
      <h2 id={`${id}-titolo`}>{nome}</h2>
      {children}
    </section>
  )
}

/** Quanto a lungo si segue la sezione scelta se il contenuto sopra cambia altezza. */
const SEGUI_MS = 1500

/** Porta la sezione in alto; scorre dolcemente solo se il sistema non chiede meno movimento.
 *  Lo scorrimento dolce fissa il traguardo al clic: se nel frattempo le sezioni sopra crescono
 *  (cartelle e predefiniti arrivano dal server) lo si ricalcola, altrimenti si fermerebbe corto. */
function vaiA(id: string) {
  const sezione = document.getElementById(id)
  if (!sezione) return
  const fermo = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const vai = () => sezione.scrollIntoView({ behavior: fermo ? 'auto' : 'smooth', block: 'start' })
  vai()
  const contenitore = sezione.parentElement
  if (!contenitore || typeof ResizeObserver === 'undefined') return
  const osservatore = new ResizeObserver(vai)
  osservatore.observe(contenitore)
  window.setTimeout(() => osservatore.disconnect(), SEGUI_MS)
}

export function SettingsView({ stato, gruppoScorciatoie }: Props) {
  const { avviso } = useComandi()
  const [registro, setRegistro] = useState<Modifica[]>([])
  const [registroAperto, setRegistroAperto] = useState(false)
  const [riavvio, setRiavvio] = useState(false)
  const [cartelle, setCartelle] = useState<Cartelle | null>(null)
  const [nuove, setNuove] = useState<Partial<Cartelle>>({})
  const [valori, setValori] = useState(predefiniti.valori())
  const diagnostica = useDiagnostica()
  const desktop = apiDesktop()
  const motore = STATO_MOTORE[stato.motore.stato]

  useEffect(() => {
    api.registro().then(setRegistro).catch((e: Error) => avviso(e.message))
    api.cartelle().then(setCartelle).catch((e: Error) => avviso(e.message))
    // di nuovo dal server: il volume della soundboard può essere cambiato dall'avvio
    predefiniti.carica().then(() => setValori(predefiniti.valori()))
  }, [avviso])

  const salva = (cambio: Partial<Predefiniti>) =>
    predefiniti
      .modifica(cambio)
      .then(setValori)
      .catch((e: Error) => avviso(e.message))

  const scegli = async (chiave: ImpostazioneCartella) => {
    if (!desktop) return
    try {
      const esito = await scegliCartella(desktop, chiave)
      if (esito) {
        setNuove((prima) => ({ ...prima, [chiave]: esito.cartella }))
        avviso(esito.avviso)
      }
    } catch (e) {
      avviso((e as Error).message)
    }
  }

  const riavvia = async () => {
    setRiavvio(true)
    try {
      await api.riavviaMotore()
      avviso('Motore riavviato')
    } catch (e) {
      avviso((e as Error).message)
    } finally {
      setRiavvio(false)
    }
  }

  return (
    <section className="vista">
      <header className="vista-testa">
        <h1>Impostazioni</h1>
      </header>
      <div className="impostazioni">
        <nav className="imp-indice" aria-label="Sezioni delle impostazioni">
          <ul>
            {SEZIONI_IMPOSTAZIONI.map((s) => (
              <li key={s.id}>
                <a
                  href={`#${s.id}`}
                  onClick={(e) => {
                    e.preventDefault()
                    vaiA(s.id)
                  }}
                >
                  {s.nome}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="imp-sezioni">
          <Sezione id="imp-ascolto">
            <div className="imp-griglia">
              <RigaImpostazione etichetta="Uscita audio">
                {USCITA_AUDIO.valore}
                <p className="imp-nota">{USCITA_AUDIO.nota}</p>
              </RigaImpostazione>
              <RigaImpostazione etichetta="Dissolvenza tra brani">
                <CampoNumero
                  valore={valori.dissolvenza_brani_ms / 1000}
                  min={0}
                  max={10}
                  step={0.5}
                  unita="s"
                  etichetta="Dissolvenza tra brani in secondi"
                  onSalva={(s) => salva({ dissolvenza_brani_ms: Math.round(s * 1000) })}
                />
                <p className="imp-nota">Quando un brano lascia il posto al successivo o a un altro scelto da te.</p>
              </RigaImpostazione>
              <RigaImpostazione etichetta="Musica sotto i colpi">
                <CampoNumero
                  valore={Math.round(valori.musica_sotto_colpi * 100)}
                  min={0}
                  max={100}
                  step={5}
                  unita="%"
                  etichetta="Musica sotto i colpi in percentuale"
                  onSalva={(n) => salva({ musica_sotto_colpi: n / 100 })}
                />
                <p className="imp-nota">
                  Quanto resta della musica mentre suona un colpo, nelle soundboard con «Abbassa la musica sotto i
                  colpi».
                </p>
              </RigaImpostazione>
            </div>
          </Sezione>

          <Sezione id="imp-libreria">
            <div className="imp-griglia">
              {VOCI_CARTELLE.map(({ chiave, nome }) => (
                <RigaImpostazione
                  key={chiave}
                  etichetta={nome}
                  azione={desktop && <button onClick={() => scegli(chiave)}>Scegli…</button>}
                >
                  <span className="percorso">{cartelle?.[chiave] ?? '…'}</span>
                  {nuove[chiave] && <p className="imp-nota">Dalla prossima apertura: {nuove[chiave]}</p>}
                </RigaImpostazione>
              ))}
              <RigaImpostazione etichetta="Salto nelle schede nuove">
                <CampoNumero
                  valore={valori.salto_schede_nuove_ms}
                  min={10}
                  max={10000}
                  step={50}
                  unita="ms"
                  etichetta="Dissolvenza dei salti nelle schede nuove in millisecondi"
                  onSalva={(ms) => salva({ salto_schede_nuove_ms: Math.round(ms) })}
                />
                <p className="imp-nota">
                  La dissolvenza tra due sezioni di una scheda appena creata; poi ogni scheda tiene la sua.
                </p>
              </RigaImpostazione>
              <RigaImpostazione
                etichetta="Registro"
                azione={
                  registro.length > 0 && (
                    <button aria-expanded={registroAperto} onClick={() => setRegistroAperto((a) => !a)}>
                      {registroAperto ? 'Nascondi il registro' : 'Mostra il registro'}
                    </button>
                  )
                }
              >
                {riassuntoRegistro(registro)}
                {registroAperto && (
                  <ul className="registro">
                    {registro.map((m, i) => (
                      <li key={`${m.quando}-${i}`}>
                        <time dateTime={m.quando}>{new Date(m.quando).toLocaleString('it-IT')}</time>
                        <span>{m.dopo.titolo}</span>
                        <span className="artista">{m.prima ? 'modificata' : 'creata'}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </RigaImpostazione>
            </div>
            <p className="imp-nota">
              Se schede e playlist stanno nella cartella del progetto, git ne conserva la storia.
              {!desktop && " Nell'app desktop le cartelle si cambiano da qui."}
            </p>
          </Sezione>

          <Sezione id="imp-soundboard">
            <div className="imp-griglia">
              <RigaImpostazione etichetta="Colpo o loop">
                <CampoNumero
                  valore={valori.soglia_colpo_s}
                  min={0.5}
                  max={120}
                  step={0.5}
                  unita="s"
                  etichetta="Soglia tra colpo e loop in secondi"
                  onSalva={(s) => salva({ soglia_colpo_s: s })}
                />
                <p className="imp-nota">
                  Un suono aggiunto più corto di così diventa un colpo, uno più lungo un loop. Si cambia poi suono per
                  suono.
                </p>
              </RigaImpostazione>
              <RigaImpostazione etichetta="Volume all'avvio">
                {Math.round(valori.volume_soundboard * 100)} %
                <p className="imp-nota">L'ultimo usato: si cambia dal cursore della soundboard.</p>
              </RigaImpostazione>
            </div>
            <FreesoundImpostazioni />
          </Sezione>

          <Sezione id="imp-temi">
            <TemiImpostazioni valori={valori} salva={salva} />
          </Sezione>

          <Sezione id="imp-scorciatoie">
            <ScorciatoieImpostazioni gruppo={gruppoScorciatoie} />
          </Sezione>

          <Sezione id="imp-avanzate">
            <div className="imp-griglia">
              <RigaImpostazione
                etichetta="Motore audio"
                azione={
                  <button onClick={riavvia} disabled={riavvio}>
                    {riavvio ? 'Riavvio…' : 'Riavvia motore'}
                  </button>
                }
              >
                <EtichettaStato tono={motore.tono}>{motore.nome}</EtichettaStato>
                {stato.motore.messaggio && <p className="imp-nota">{stato.motore.messaggio}</p>}
                <p className="imp-nota">Riavvialo solo se qualcosa non suona.</p>
              </RigaImpostazione>
            </div>
            <AudioPd motore={stato.motore} diagnostica={diagnostica} />
          </Sezione>

          <Sezione id="imp-diagnostica">
            <DiagnosticaMotore lettura={diagnostica} />
          </Sezione>
        </div>
      </div>
    </section>
  )
}
