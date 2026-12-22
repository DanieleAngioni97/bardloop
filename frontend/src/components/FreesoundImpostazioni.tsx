import { useEffect, useState } from 'react'
import { api, type StatoFreesound } from '../api'
import { useComandi } from '../comandi'
import { EtichettaStato, RigaImpostazione } from './RigaImpostazione'

const LIVELLO = {
  nessuno: { nome: 'non collegato', tono: 'attesa' },
  chiavi: { nome: 'solo ricerca', tono: 'attesa' },
  collegato: { nome: 'collegato', tono: 'ok' },
} as const

/** Chiavi e accesso a Freesound: da qui il pannello Cerca suoni della soundboard può scaricare. */
export function FreesoundImpostazioni() {
  const { avviso } = useComandi()
  const [stato, setStato] = useState<StatoFreesound | null>(null)
  const [cambiaChiavi, setCambiaChiavi] = useState(false)
  const [clientId, setClientId] = useState('')
  const [chiave, setChiave] = useState('')
  const [attendeCodice, setAttendeCodice] = useState(false)
  const [codice, setCodice] = useState('')

  useEffect(() => {
    api.freesound().then(setStato).catch((e: Error) => avviso(e.message))
  }, [avviso])

  const esegui = async (azione: () => Promise<StatoFreesound | void>, fatto?: string) => {
    try {
      const nuovo = await azione()
      if (nuovo) setStato(nuovo)
      if (fatto) avviso(fatto)
    } catch (e) {
      avviso((e as Error).message)
    }
  }

  const livello = !stato?.configurato ? 'nessuno' : stato.collegato ? 'collegato' : 'chiavi'
  // senza chiavi il modulo è già aperto: non c'è altro da fare qui
  const moduloChiavi = stato !== null && (!stato.configurato || cambiaChiavi)

  return (
    <div className="imp-gruppo freesound">
      <h3>
        Freesound
        {stato && <EtichettaStato tono={LIVELLO[livello].tono}>{LIVELLO[livello].nome}</EtichettaStato>}
      </h3>
      <div className="imp-griglia">
        <RigaImpostazione
          etichetta="Chiavi"
          azione={
            stato?.configurato && (
              <button aria-expanded={cambiaChiavi} onClick={() => setCambiaChiavi((c) => !c)}>
                {cambiaChiavi ? 'Annulla' : 'Cambia le chiavi'}
              </button>
            )
          }
        >
          {stato?.configurato ? 'Salvate su questo computer, leggibili solo da te' : 'Mancano: servono per cercare'}
          {moduloChiavi && (
            <form
              className="campi-freesound"
              onSubmit={(e) => {
                e.preventDefault()
                void esegui(async () => {
                  const nuovo = await api.credenzialiFreesound(clientId, chiave)
                  setClientId('')
                  setChiave('')
                  setCambiaChiavi(false)
                  setAttendeCodice(false)
                  return nuovo
                }, 'Chiavi di Freesound salvate')
              }}
            >
              <label>
                Client id
                <input value={clientId} onChange={(e) => setClientId(e.target.value)} autoComplete="off" />
              </label>
              <label>
                Chiave API
                <input type="password" value={chiave} onChange={(e) => setChiave(e.target.value)} autoComplete="off" />
              </label>
              <button type="submit" disabled={!clientId.trim() || !chiave.trim()}>
                Salva le chiavi
              </button>
            </form>
          )}
          {moduloChiavi && (
            <p className="imp-nota">Si chiedono una volta su freesound.org/apiv2/apply, con il tuo account.</p>
          )}
        </RigaImpostazione>
        {stato?.configurato && (
          <RigaImpostazione
            etichetta="Accesso"
            azione={
              <button
                onClick={() =>
                  void esegui(async () => {
                    await api.accediFreesound()
                    setAttendeCodice(true)
                  })
                }
              >
                {stato.collegato ? 'Accedi di nuovo' : 'Accedi a Freesound'}
              </button>
            }
          >
            {stato.collegato ? 'Puoi cercare, ascoltare e scaricare' : 'Per scaricare serve l\'accesso'}
            {attendeCodice && (
              <form
                className="campi-freesound"
                onSubmit={(e) => {
                  e.preventDefault()
                  void esegui(async () => {
                    const nuovo = await api.codiceFreesound(codice)
                    setAttendeCodice(false)
                    setCodice('')
                    return nuovo
                  }, 'Collegato a Freesound')
                }}
              >
                <label>
                  Codice mostrato da Freesound
                  <input value={codice} onChange={(e) => setCodice(e.target.value)} autoComplete="off" />
                </label>
                <button type="submit" className="primario" disabled={!codice.trim()}>
                  Conferma
                </button>
              </form>
            )}
            <p className="imp-nota">
              «Accedi» apre Freesound nel browser: premi Authorize, copia il codice che compare e incollalo qui.
            </p>
          </RigaImpostazione>
        )}
      </div>
    </div>
  )
}
