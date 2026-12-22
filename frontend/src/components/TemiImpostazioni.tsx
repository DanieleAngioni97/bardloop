import { useEffect, useRef, useState } from 'react'
import { derivaTema, type ColoriPersonali } from '../lib/colori'
import { predefiniti, type Predefiniti } from '../lib/predefiniti'
import { creaRimandato } from '../lib/salvataggio-rimandato'
import { statoTema, temiDisponibiliPerFamiglia, type Tema } from '../lib/temi'
import { anteprimeDaiFile, applicaTema, TEMI_CON_FILE } from '../temi-caricati'
import { EtichettaStato, RigaImpostazione } from './RigaImpostazione'

type Props = {
  valori: Predefiniti
  /** manda i valori al server; gli errori li mostra chi la passa */
  salva: (cambio: Partial<Predefiniti>) => Promise<unknown>
}

const ATTESA_SALVATAGGIO_MS = 500
const GRUPPI = temiDisponibiliPerFamiglia(TEMI_CON_FILE)

const CAMPI_COLORE: { chiave: keyof ColoriPersonali; nome: string; nota: string }[] = [
  { chiave: 'fondo', nome: 'Fondo', nota: 'Lo sfondo: scuro o chiaro, decidi tu.' },
  { chiave: 'primario', nome: 'Primario', nota: 'Ciò che suona adesso: brano, sezione, testina.' },
  { chiave: 'secondario', nome: 'Secondario', nota: 'Le sezioni e gli avvisi.' },
]

function Pallini({ colori }: { colori: readonly string[] }) {
  return (
    <span className="tema-pallini" aria-hidden="true">
      {colori.map((c, i) => (
        <span key={i} style={{ background: c }} />
      ))}
    </span>
  )
}

/** Impostazioni → Temi: la scelta del tema, i tre colori del tema Personale e le decorazioni. */
export function TemiImpostazioni({ valori, salva }: Props) {
  const [anteprime, setAnteprime] = useState<Record<string, [string, string, string]>>({})
  const [colori, setColori] = useState(valori.colori_personali)
  // scelte appena fatte, mostrate subito: il server conferma un attimo dopo (o le respinge)
  const [scelto, setScelto] = useState<string | null>(null)
  const [decorazioni, setDecorazioni] = useState(valori.decorazioni)
  const salvaRef = useRef(salva)

  useEffect(() => {
    salvaRef.current = salva
  })

  useEffect(() => {
    void anteprimeDaiFile().then(setAnteprime)
  }, [])

  // il tema applicato è quello che il server ha confermato (o l'ultimo provato): se un salvataggio
  // fallisce si torna a quello che il server conosce
  const riallinea = () => {
    const server = predefiniti.valori()
    applicaTema(server)
    setScelto(null)
    setDecorazioni(server.decorazioni)
  }
  const salvaEPoiRiallinea = (cambio: Partial<Predefiniti>) => salvaRef.current(cambio).then(riallinea)

  // i colori scelti da poco partono dopo una pausa; una scelta fatta nel frattempo li porta con sé
  const [rimandato] = useState(() => creaRimandato<Predefiniti>(ATTESA_SALVATAGGIO_MS))
  // uscendo dalla pagina i colori scelti da poco non si perdono
  useEffect(() => rimandato.svuota, [rimandato])

  // la scelta com'è adesso sullo schermo: il server conferma un attimo dopo
  const adesso = { tema: scelto ?? valori.tema, decorazioni, colori_personali: colori }
  const attivo = statoTema(adesso, TEMI_CON_FILE).tema
  const derivato = derivaTema(colori)

  const scegli = (tema: Tema) => {
    setScelto(tema.id)
    applicaTema({ ...adesso, tema: tema.id })
    void salvaEPoiRiallinea(rimandato.unisci({ tema: tema.id }))
  }

  const cambiaColore = (chiave: keyof ColoriPersonali, valore: string) => {
    const nuovi = { ...colori, [chiave]: valore }
    setColori(nuovi)
    applicaTema({ ...adesso, tema: 'personale', colori_personali: nuovi })
    rimandato.programma({ tema: 'personale', colori_personali: nuovi }, salvaEPoiRiallinea)
  }

  const cambiaDecorazioni = (accese: boolean) => {
    setDecorazioni(accese)
    applicaTema({ ...adesso, decorazioni: accese })
    void salvaEPoiRiallinea(rimandato.unisci({ decorazioni: accese }))
  }

  const pallini = (t: Tema) => (t.id === 'personale' ? [colori.fondo, colori.primario, colori.secondario] : (anteprime[t.id] ?? t.anteprima))
  const ritoccato = (chiave: 'primario' | 'secondario') =>
    derivato.token[chiave === 'primario' ? '--ciano' : '--ambra'] !== colori[chiave]
      ? derivato.token[chiave === 'primario' ? '--ciano' : '--ambra']
      : null

  return (
    <>
      {GRUPPI.map(({ famiglia, temi }) => (
        <div key={famiglia} className="imp-gruppo" role="group" aria-label={famiglia}>
          <h3>{famiglia}</h3>
          <div className="temi-elenco">
            {temi.map((t) => (
              <button
                key={t.id}
                type="button"
                className="tema-scheda"
                aria-pressed={attivo === t.id}
                onClick={() => scegli(t)}
              >
                <span className="tema-nome">
                  <Pallini colori={pallini(t)} />
                  {t.nome}
                  {attivo === t.id && <EtichettaStato tono="ok">in uso</EtichettaStato>}
                </span>
                <span className="tema-descrizione">{t.descrizione}</span>
                {t.chiaro && <span className="tema-descrizione">Fondo chiaro</span>}
              </button>
            ))}
          </div>
          {famiglia === 'Essenziale' && attivo === 'personale' && (
            <div className="imp-griglia tema-colori">
              {CAMPI_COLORE.map(({ chiave, nome, nota }) => {
                const usato = chiave === 'fondo' ? null : ritoccato(chiave)
                return (
                  <RigaImpostazione key={chiave} etichetta={nome}>
                    <input
                      type="color"
                      className="campo-colore"
                      value={colori[chiave]}
                      aria-label={`Colore ${nome.toLowerCase()} del tema Personale`}
                      onChange={(e) => cambiaColore(chiave, e.target.value)}
                    />
                    <p className="imp-nota">{nota}</p>
                    {usato && (
                      <p className="imp-nota">
                        Per leggersi sul fondo diventa <span className="tema-usato" style={{ background: usato }} /> {usato}.
                      </p>
                    )}
                  </RigaImpostazione>
                )
              })}
              {derivato.avvisi.map((avviso) => (
                <p key={avviso} className="imp-nota avviso-colori" role="status">
                  {avviso}
                </p>
              ))}
            </div>
          )}
        </div>
      ))}

      <div className="imp-griglia temi-decorazioni">
        <RigaImpostazione etichetta="Decorazioni del tema">
          <label className="interruttore">
            <input type="checkbox" checked={decorazioni} onChange={(e) => cambiaDecorazioni(e.target.checked)} />
            {decorazioni ? 'Accese' : 'Spente'}
          </label>
          <p className="imp-nota">Filetti, grane e ornamenti di ogni tema. Spenti, restano i colori e i caratteri.</p>
        </RigaImpostazione>
      </div>
    </>
  )
}
