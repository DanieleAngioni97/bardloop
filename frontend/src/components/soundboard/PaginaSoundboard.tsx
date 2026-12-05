import { useEffect, useRef, useState } from 'react'
import { useComandi } from '../../comandi'
import {
  assegnaTasto,
  duplica,
  elimina,
  nomePulito,
  riordinaTastiComeGriglia,
  separaFileGiaImportati,
  sposta,
  tastiAssegnati,
  type Importazione,
} from '../../lib/modifica-soundboard'
import {
  aggiungiAScena,
  aggiungiConTasti,
  aggiungiGruppo,
  azioneDellaPagina,
  conTipo,
  eliminaGruppo,
  eliminaScena,
  rinominaGruppo,
  rinominaScena,
  scenaDaAccesi,
  tastoConMod,
  type AzionePagina,
} from '../../lib/pagina-soundboard'
import type { Punto } from '../../lib/menu'
import { ambientazioniUsate } from '../../lib/raccolta-soundboard'
import { etichettaTasto, sistemaCorrente } from '../../lib/scorciatoie'
import { staScrivendo } from '../../lib/shortcuts'
import { nomeDaFile, suonoDaVariante, type Soundboard, type Suono, type TipoSuono, type Variante } from '../../lib/soundboard'
import { predefiniti } from '../../lib/predefiniti'
import { useSoundboard } from '../../soundboard-contesto'
import { MAX_IMMAGINE_B } from './AspettoSuono'
import { AvvisoAnnulla, type AvvisoPagina } from './AvvisoAnnulla'
import { CampoRinomina } from './CampiTesto'
import { CercaSuoni } from './CercaSuoni'
import { GrigliaSoundboard } from './GrigliaSoundboard'
import { Ispettore, type ConflittoTasto } from './Ispettore'
import { IspettoreSoundboard } from './IspettoreSoundboard'
import { MenuSuono } from './MenuSuono'
import { PannelloTasti } from './PannelloTasti'
import { useCronologiaBoard } from './useCronologiaBoard'

const soloAudio = (file: File[]) =>
  file.filter((f) => f.type.startsWith('audio/') || /\.(wav|aiff?|mp3|m4a|aac|flac|caf)$/i.test(f.name))

type FileRegistrato = { file: File; variante: Variante }

/**
 * Ogni file va al server, che lo copia tra i suoni e ne misura la durata. Un file rifiutato non
 * ferma gli altri: si tengono quelli riusciti e si dice quali no.
 */
async function registraFile(
  file: File[],
  registra: (f: File) => Promise<Variante>,
  avviso: (testo: string) => void,
): Promise<FileRegistrato[]> {
  const audio = soloAudio(file)
  const esiti = await Promise.allSettled(audio.map(registra))
  const rifiutati = audio.filter((_, i) => esiti[i].status === 'rejected').map((f) => f.name)
  if (rifiutati.length) avviso(`Non importati: ${rifiutati.join(', ')}`)
  return esiti.flatMap((e, i) => (e.status === 'fulfilled' ? [{ file: audio[i], variante: e.value }] : []))
}

const IconaAnnulla = () => (
  <svg className="ic" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M5.5 3 2.5 6l3 3" />
    <path d="M2.5 6h7a4 4 0 0 1 0 8H7" />
  </svg>
)
const IconaRipristina = () => (
  <svg className="ic" viewBox="0 0 16 16" aria-hidden="true">
    <path d="m10.5 3 3 3-3 3" />
    <path d="M13.5 6h-7a4 4 0 0 0 0 8H9" />
  </svg>
)
const IconaCerca = () => (
  <svg className="ic" viewBox="0 0 16 16" aria-hidden="true">
    <circle cx="7" cy="7" r="4.5" />
    <path d="m10.5 10.5 3.5 3.5" />
  </svg>
)
const IconaFile = () => (
  <svg className="ic" viewBox="0 0 24 24" aria-hidden="true">
    <path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z" />
    <path d="M14 3v5h5M12 11v6M9 14l3 3 3-3" />
  </svg>
)
const IconaPiu = () => (
  <svg className="ic" viewBox="0 0 24 24" aria-hidden="true">
    <rect x="3.5" y="3.5" width="17" height="17" rx="2" />
    <path d="M12 8v8M8 12h8" />
  </svg>
)
const IconaCerca24 = () => (
  <svg className="ic" viewBox="0 0 24 24" aria-hidden="true">
    <circle cx="10.5" cy="10.5" r="6.5" />
    <path d="m15.5 15.5 5 5" />
  </svg>
)

/**
 * `nuova`: appena creata, si apre in Modifica (è vuota: si costruisce).
 * `cerca`: con la ricerca dei suoni già aperta ("Crea e cerca suoni").
 */
export function PaginaSoundboard({ id, nuova = false, cerca = false }: { id: string; nuova?: boolean; cerca?: boolean }) {
  const sb = useSoundboard()
  const tavola = sb.tavole.find((t) => t.id === id)
  if (!tavola) return <p className="vuoto">Questa soundboard non c'è più.</p>
  return <PaginaAperta tavola={tavola} nuova={nuova} cercaAperta={cerca} />
}

type Rinomina = { tipo: 'gruppo' | 'scena'; id: string }

function PaginaAperta({ tavola, nuova, cercaAperta }: { tavola: Soundboard; nuova: boolean; cercaAperta: boolean }) {
  const sb = useSoundboard()
  const { vai } = useComandi()
  const sistema = sistemaCorrente()
  const [modifica, setModifica] = useState(nuova)
  const [scelto, setScelto] = useState<string | null>(null)
  // la ricerca dei suoni: aperta o no, e in quale gruppo portare i suoni (se scelto da «+ Aggiungi suoni»)
  const [cerca, setCerca] = useState<{ gruppo?: string } | null>(cercaAperta ? {} : null)
  const [pannelloTasti, setPannelloTasti] = useState<{ daTastiera: boolean } | null>(null)
  const [menu, setMenu] = useState<{ id: string; punto: Punto; daTastiera: boolean } | null>(null)
  const [richiestaRinomina, setRichiestaRinomina] = useState<{ id: string; n: number } | null>(null)
  const [richiestaNome, setRichiestaNome] = useState(0)
  const [sopra, setSopra] = useState(false)
  const [ascolto, setAscolto] = useState(false)
  const [conflitto, setConflitto] = useState<ConflittoTasto | null>(null)
  const [rinomina, setRinomina] = useState<Rinomina | null>(null)
  const [avviso, setAvviso] = useState<AvvisoPagina | null>(null)
  const [salvato, setSalvato] = useState(false)
  const numeroAvviso = useRef(0)
  const timerSalvato = useRef<number | undefined>(undefined)
  // file già portati in questa sessione (nome e peso → file registrato), per non importarli due volte
  const importati = useRef<Importazione[]>([])
  // il suono di cui si sta scegliendo il file nuovo (voce «Sostituisci file…» del menu)
  const daSostituire = useRef<string | null>(null)
  const sceltaFile = useRef<HTMLInputElement>(null)

  const storia = useCronologiaBoard(tavola, sb.salva)
  // le funzioni dei gesti e dell'avviso devono vedere sempre lo stato di adesso, non quello del render in cui sono nate
  const ultima = useRef({ storia, tavola })
  useEffect(() => {
    ultima.current = { storia, tavola }
  })

  const stato = sb.attiva === tavola.id ? sb.stato : null
  const suonoScelto = tavola.suoni.find((s) => s.id === scelto)
  const menuSuono = menu ? tavola.suoni.find((s) => s.id === menu.id) : undefined
  const vuota = tavola.suoni.length === 0
  const tasti = tastiAssegnati(tavola)
  const tastoAnnulla = tastoConMod('Z', sistema)

  const avvisa = (testo: string, conAnnulla = false) => {
    numeroAvviso.current += 1
    setAvviso({
      id: numeroAvviso.current,
      testo,
      annulla: conAnnulla ? () => annullaOra() : undefined,
    })
  }

  /** Ogni gesto che cambia la soundboard: un passo di cronologia, il salvataggio e il segno «Salvato». */
  const modificaBoard = (nuovaTavola: Soundboard, etichetta: string) => {
    ultima.current.storia.modifica(nuovaTavola, etichetta)
    setAvviso(null)
    setSalvato(true)
    window.clearTimeout(timerSalvato.current)
    timerSalvato.current = window.setTimeout(() => setSalvato(false), 1600)
  }

  const dopoCronologia = () => {
    setAscolto(false)
    setConflitto(null)
    setRinomina(null)
    setAvviso(null)
  }
  const annullaOra = () => {
    ultima.current.storia.annulla()
    dopoCronologia()
  }
  const ripristinaOra = () => {
    ultima.current.storia.ripristina()
    dopoCronologia()
  }

  /** Cambia la soundboard com'è in questo istante, non com'era al render: serve a chi arriva dopo un'attesa (file, download) */
  const applica = (cambia: (t: Soundboard) => Soundboard, etichetta: string) =>
    modificaBoard(cambia(ultima.current.storia.ora()), etichetta)

  const cambiaSuono = (s: Suono, etichetta: string) =>
    modificaBoard({ ...tavola, suoni: tavola.suoni.map((x) => (x.id === s.id ? s : x)) }, etichetta)

  const cambiaMomento = (m: boolean) => {
    if (m === modifica) return
    setModifica(m)
    setAscolto(false)
    setConflitto(null)
    setRinomina(null)
    // lasciando Modifica la scelta finisce; i suoni accesi restano accesi, in un verso e nell'altro
    if (!m) setScelto(null)
  }

  const seleziona = (nuovoId: string | null) => {
    setScelto(nuovoId)
    setAscolto(false)
    setConflitto(null)
    if (nuovoId) setCerca(null)
    setMenu(null)
  }

  // ---- azioni su un suono ----

  const duplicaSuono = (id: string) => {
    const suono = tavola.suoni.find((x) => x.id === id)
    if (!suono) return
    const { tavola: nuovaTavola, id: copia } = duplica(tavola, id)
    modificaBoard(nuovaTavola, `Duplicato «${suono.nome}»`)
    if (copia) setScelto(copia)
  }

  const eliminaSuono = (id: string) => {
    const suono = tavola.suoni.find((x) => x.id === id)
    if (!suono) return
    modificaBoard(elimina(tavola, id), `Eliminato «${suono.nome}»`)
    setScelto(null)
    avvisa(`Eliminato «${suono.nome}»`, true)
  }

  const spostaSuono = (id: string, gruppo: string) => {
    const suono = tavola.suoni.find((x) => x.id === id)
    if (!suono || gruppo === suono.gruppo) return
    modificaBoard(sposta(tavola, id, gruppo, Infinity), `«${suono.nome}» passa in «${gruppo}»`)
  }

  const suAScena = (id: string, scena: string) => {
    const suono = tavola.suoni.find((x) => x.id === id)
    const sc = tavola.scene.find((x) => x.id === scena)
    if (!suono || !sc) return
    const nuova = aggiungiAScena(tavola, id, scena)
    if (nuova === tavola) return avvisa(`«${suono.nome}» è già nella scena «${sc.nome}»`)
    modificaBoard(nuova, `«${suono.nome}» entra nella scena «${sc.nome}»`)
    avvisa(`«${suono.nome}» entra nella scena «${sc.nome}»`, true)
  }

  /** Il nome sul posto: in Modifica nel riquadro, in Suona nel campo Nome dell'Ispettore */
  const rinominaSuono = (id: string) => {
    if (modifica) setRichiestaRinomina((r) => ({ id, n: (r?.n ?? 0) + 1 }))
    else {
      setScelto(id)
      setRichiestaNome((n) => n + 1)
    }
  }

  const apriRicerca = (gruppo?: string) => {
    setCerca({ gruppo })
    setScelto(null)
    setMenu(null)
  }

  const riordinaTasti = () => {
    modificaBoard(riordinaTastiComeGriglia(tavola), 'Tasti in ordine, come la griglia')
    avvisa('Tasti in ordine, come la griglia', true)
  }

  const applicaTasto = (tasto: string) => {
    if (!suonoScelto) return
    setAscolto(false)
    const base = tavola
    const esito = assegnaTasto(base, suonoScelto.id, tasto)
    if (esito.esito === 'assegnato') {
      if (esito.tavola !== base) modificaBoard(esito.tavola, `Tasto di «${suonoScelto.nome}»: ${tasto.toUpperCase()}`)
    } else if (esito.esito === 'occupato') setConflitto({ tasto, con: esito.da })
    else if (esito.esito === 'non-valido')
      avvisa(`${tasto.toUpperCase()} non si può usare: scegli una cifra o una lettera, tranne S, N e M`)
  }

  const scambiaTasti = () => {
    if (!suonoScelto || !conflitto) return
    const esito = assegnaTasto(tavola, suonoScelto.id, conflitto.tasto)
    setConflitto(null)
    if (esito.esito !== 'occupato') return
    modificaBoard(esito.scambio, `Tasti scambiati con «${esito.da.nome}»`)
    const altroOra = esito.scambio.suoni.find((s) => s.id === esito.da.id)?.tasto
    avvisa(
      `Tasti scambiati: «${suonoScelto.nome}» ora è ${conflitto.tasto.toUpperCase()}, «${esito.da.nome}» è ${altroOra ? altroOra.toUpperCase() : 'senza tasto'}`,
      true,
    )
  }

  // ---- gruppi e scene ----

  const nuovoGruppo = () => {
    const { tavola: nuovaTavola, nome } = aggiungiGruppo(tavola)
    modificaBoard(nuovaTavola, `Nuovo gruppo «${nome}»`)
    setRinomina({ tipo: 'gruppo', id: nome })
  }

  const fineRinominaGruppo = (gruppo: string, nuovo: string | null) => {
    setRinomina(null)
    if (nuovo === null) return
    const esito = rinominaGruppo(tavola, gruppo, nuovo)
    if (esito.esito === 'ok') modificaBoard(esito.tavola, `Gruppo «${gruppo}» diventa «${nuovo.trim()}»`)
    else if (esito.esito === 'esiste') avvisa(`Esiste già un gruppo «${nuovo.trim()}»: il nome resta «${gruppo}»`)
  }

  const togliGruppo = (gruppo: string) => {
    const e = eliminaGruppo(tavola, gruppo)
    if (!e) return
    modificaBoard(e.tavola, `Eliminato il gruppo «${gruppo}»`)
    avvisa(
      e.spostati
        ? `Eliminato il gruppo «${gruppo}»: ${e.spostati} ${e.spostati === 1 ? 'suono passa' : 'suoni passano'} in «${e.verso}»`
        : `Eliminato il gruppo «${gruppo}»`,
      true,
    )
  }

  const salvaScena = () => {
    if (!stato || stato.accesi.length === 0) return
    const { tavola: nuovaTavola, id: scena } = scenaDaAccesi(tavola, stato.accesi, stato.volumi)
    modificaBoard(nuovaTavola, 'Scena salvata')
    setRinomina({ tipo: 'scena', id: scena })
  }

  const fineRinominaScena = (scena: string, nuovo: string | null) => {
    setRinomina(null)
    if (nuovo !== null) modificaBoard(rinominaScena(tavola, scena, nuovo), 'Scena rinominata')
  }

  const togliScena = (scena: string) => {
    const nome = tavola.scene.find((s) => s.id === scena)?.nome
    if (nome === undefined) return
    modificaBoard(eliminaScena(tavola, scena), `Eliminata la scena «${nome}»`)
    avvisa(`Eliminata la scena «${nome}»`, true)
  }

  // ---- file ----

  // un file per suono; il tipo si indovina dalla durata. Il file già portato non si importa di nuovo.
  const aggiungiSuoni = async (file: File[], gruppo: string, indice?: number) => {
    const audio = soloAudio(file)
    const { nuovi, gia } = separaFileGiaImportati(audio, importati.current, tavola)
    const dentro = gia.filter((g) => g.suono).map((g) => `«${g.suono!.nome}»`)
    if (dentro.length) avvisa(`Già nella soundboard: ${dentro.join(', ')}`)
    const registrati = await registraFile(nuovi, sb.registraFile, sb.avviso)
    if (!registrati.length) return
    importati.current.push(...registrati.map((r) => ({ nome: r.file.name, peso: r.file.size, file: r.variante.file })))
    const suoni = registrati.map((r) => ({ ...suonoDaVariante(r.variante, gruppo), nome: nomePulito(r.file.name) }))
    // l'import dura qualche secondo: si aggiunge alla soundboard com'è adesso, non com'era prima
    const quanti = suoni.length === 1 ? `«${suoni[0].nome}»` : `${suoni.length} suoni`
    applica((t) => aggiungiConTasti(t, suoni, indice), `Aggiunti ${quanti}`)
    avvisa(suoni.length === 1 ? `Aggiunto ${quanti} in «${gruppo}»` : `Aggiunti ${quanti} in «${gruppo}»`, true)
    setModifica(true)
  }

  const aggiungiVarianti = async (suono: Suono, file: File[]) => {
    const registrati = await registraFile(file, sb.registraFile, sb.avviso)
    if (!registrati.length) return
    importati.current.push(...registrati.map((r) => ({ nome: r.file.name, peso: r.file.size, file: r.variante.file })))
    const nuove = registrati.map((r) => r.variante)
    applica(
      (t) => ({ ...t, suoni: t.suoni.map((x) => (x.id === suono.id ? { ...x, varianti: [...x.varianti, ...nuove] } : x)) }),
      `Varianti aggiunte a «${suono.nome}»`,
    )
  }

  // «Sostituisci file…»: i file scelti prendono il posto delle varianti del suono, che tiene nome, tasto e il resto
  const sostituisciFile = async (id: string, file: File[]) => {
    const registrati = await registraFile(file, sb.registraFile, sb.avviso)
    const suono = ultima.current.tavola.suoni.find((x) => x.id === id)
    if (!registrati.length || !suono) return
    importati.current.push(...registrati.map((r) => ({ nome: r.file.name, peso: r.file.size, file: r.variante.file })))
    const varianti = registrati.map((r) => r.variante)
    applica((t) => ({ ...t, suoni: t.suoni.map((x) => (x.id === id ? { ...x, varianti } : x)) }), `File di «${suono.nome}» sostituito`)
    avvisa(`File di «${suono.nome}» sostituito`, true)
  }

  // l'immagine va prima sul server, che la copia tra i suoni; il riquadro la usa dal suo nuovo nome
  const aggiungiImmagine = async (suono: Suono, file: File) => {
    if (file.size > MAX_IMMAGINE_B) return sb.avviso(`${file.name} supera i 2 MB: scegline una più leggera.`)
    try {
      const immagine = await sb.registraImmagine(file)
      applica((t) => ({ ...t, suoni: t.suoni.map((x) => (x.id === suono.id ? { ...x, immagine } : x)) }), `Immagine di «${suono.nome}»`)
    } catch (e) {
      sb.avviso(`Immagine non importata: ${e instanceof Error ? e.message : file.name}`)
    }
  }

  // ---- tasti della pagina: li prende prima il provider (Mod+E, Annulla, Canc…) ----

  const eseguiTasto = (a: AzionePagina): boolean => {
    switch (a.tipo) {
      case 'soundboard':
        switch (a.azione) {
          case 'passa-momento':
            cambiaMomento(!modifica)
            return true
          case 'apri-tasti':
            setPannelloTasti((p) => (p ? null : { daTastiera: true }))
            return true
          case 'annulla-modifica':
            annullaOra()
            return true
          case 'ripristina-modifica':
            ripristinaOra()
            return true
          case 'duplica-suono':
            if (a.suono) duplicaSuono(a.suono)
            return true
          case 'elimina-suono':
            if (a.suono) eliminaSuono(a.suono)
            return true
          case 'rinomina-suono':
            if (a.suono) rinominaSuono(a.suono)
            return true
          // le frecce con Alt le legge la griglia: selezionare e spostare un riquadro è cosa sua
          case 'seleziona-suono':
          case 'sposta-suono':
            return false
        }
        return false
      case 'tasto':
        applicaTasto(a.tasto)
        return true
      case 'tasto-esci':
        setAscolto(false)
        return true
      case 'chiudi-ritocco':
        setScelto(null)
        return true
      case 'ignora':
        return true
    }
  }

  const gestoreTasti = useRef<(e: KeyboardEvent) => boolean>(() => false)
  useEffect(() => {
    gestoreTasti.current = (e) => {
      const b = e.target as HTMLElement
      // un dialogo aperto ha i suoi tasti (App.tsx li lascia a lui; qui vale anche se il fuoco è altrove)
      if (b.closest?.('dialog, [role="dialog"], [aria-modal="true"]')) return false
      const campo = staScrivendo({ tag: b.tagName, type: (b as HTMLInputElement).type ?? '', editable: b.isContentEditable })
      const azione = azioneDellaPagina(
        {
          key: e.key,
          ctrlKey: e.ctrlKey,
          metaKey: e.metaKey,
          altKey: e.altKey,
          shiftKey: e.shiftKey,
          inCampo: campo || b.tagName === 'SELECT',
          inInput: ['INPUT', 'TEXTAREA', 'SELECT'].includes(b.tagName),
          // anche un riquadro è un pulsante: il suo Invio lo gestisce lui (seleziona, poi rinomina)
          suAltroPulsante: Boolean(b.closest?.('button, a, summary, [role="menuitem"], [role="button"]')),
        },
        {
          modifica,
          ascolto,
          scelto: suonoScelto?.id ?? null,
          ritocco: !modifica && suonoScelto !== undefined,
          stratoAperto: cerca !== null || pannelloTasti !== null || menu !== null,
        },
      )
      return azione ? eseguiTasto(azione) : false
    }
  })
  const { registraPagina } = sb
  useEffect(
    () =>
      registraPagina({
        modifica,
        tasto: (e) => gestoreTasti.current(e),
      }),
    [registraPagina, modifica],
  )

  // «Rinomina» dal menu in Suona: l'Ispettore si apre sul suono e il campo Nome prende il fuoco
  useEffect(() => {
    if (richiestaNome === 0) return
    const campo = document.querySelector<HTMLInputElement>('.ispettore input[name="nome"]')
    campo?.focus()
    campo?.select()
  }, [richiestaNome, scelto])

  const ambientazioni = ambientazioniUsate(sb.tavole)
  const mostraIspettore = modifica || suonoScelto !== undefined
  const conta = tavola.suoni.length
  const tastoE = tastoConMod('E', sistema)
  const soglia = predefiniti.valori().soglia_colpo_s
  const nomeRinomina = rinomina?.tipo === 'scena' ? rinomina.id : null

  return (
    <div className={`pagina-soundboard ${mostraIspettore ? 'con-ispettore' : ''} ${modifica ? 'in-modifica' : 'in-suona'}`}>
      <div className="soundboard-alto">
        <div className="testa-soundboard">
          <div className="testa-titolo">
            <h1>{tavola.nome}</h1>
            <div className="sotto">
              {tavola.ambientazione && (
                <>
                  <button className="link-ambientazione" onClick={() => vai({ tipo: 'soundboard-tutte' })}>
                    {tavola.ambientazione}
                  </button>
                  ,{' '}
                </>
              )}
              {vuota ? 'Ancora nessun suono' : `${conta} ${conta === 1 ? 'suono' : 'suoni'}`}
            </div>
          </div>
          <span className="spazio" />
          {!vuota && (
            <>
              <label className="interruttore" title="Mentre suona un colpo, la musica scende e poi risale da sola">
                <input type="checkbox" checked={tavola.ducking} onChange={(e) => modificaBoard({ ...tavola, ducking: e.target.checked }, 'Cambiato l’abbassamento della musica')} />
                <span className="testo-musica">Abbassa la musica sotto i colpi</span>
              </label>
              <button
                className="con-icona"
                aria-pressed={cerca !== null}
                onClick={() => (cerca ? setCerca(null) : apriRicerca())}
              >
                <IconaCerca />
                Cerca suoni
              </button>
            </>
          )}
          <button
            className="icona-btn"
            aria-label="Tasti della soundboard"
            aria-haspopup="dialog"
            aria-expanded={pannelloTasti !== null}
            title="Tutti i tasti della soundboard"
            onClick={() => setPannelloTasti(pannelloTasti ? null : { daTastiera: false })}
          >
            ?
          </button>
          <div className="momento" role="group" aria-label="Momento">
            <button
              data-momento="suona"
              aria-label="Suona"
              aria-pressed={!modifica}
              title={`Suona: un clic o un tasto lancia il suono. ${tastoE} per cambiare.`}
              onClick={() => cambiaMomento(false)}
            >
              Suona <kbd>{tastoE}</kbd>
            </button>
            <button
              data-momento="modifica"
              aria-label="Modifica"
              aria-pressed={modifica}
              title={`Modifica: i suoni non partono; sposta, rinomina, duplica. ${tastoE} per cambiare.`}
              onClick={() => cambiaMomento(true)}
            >
              Modifica <kbd>{tastoE}</kbd>
            </button>
          </div>
        </div>

        {modifica && (
          <div className="barra-gesti" role="note">
            <strong>I suoni non partono</strong>
            <span className="gesto">Trascina per spostare o scambiare</span>
            <span className="gesto">
              <kbd>{etichettaTasto('Alt', sistema)}</kbd> + trascina duplica
            </span>
            <span className="gesto facoltativo">Doppio clic rinomina</span>
            <span className="gesto facoltativo">Clic destro per tutte le azioni</span>
            <span className="spazio" />
            <button className="icona-btn" onClick={annullaOra} disabled={!storia.puoAnnullare} aria-label="Annulla" title={`Annulla, ${tastoAnnulla}`}>
              <IconaAnnulla />
            </button>
            <button
              className="icona-btn"
              onClick={ripristinaOra}
              disabled={!storia.puoRipetere}
              aria-label="Ripristina"
              title={`Ripristina, ${tastoConMod('Maiusc+Z', sistema)}`}
            >
              <IconaRipristina />
            </button>
          </div>
        )}

        {(tavola.scene.length > 0 || (stato?.accesi.length ?? 0) > 0) && (
          <section className="scene" aria-label="Scene">
            <span className="etichetta">Scene</span>
            {tavola.scene.map((sc) =>
              nomeRinomina === sc.id ? (
                <span key={sc.id} className="scena-voce">
                  <CampoRinomina valore={sc.nome} etichetta="Nome della scena" onFine={(nuovo) => fineRinominaScena(sc.id, nuovo)} />
                </span>
              ) : (
                <span key={sc.id} className="scena-voce">
                  <button
                    className={`scena ${!modifica && stato?.scena === sc.id ? 'attiva' : ''}`}
                    data-scena={sc.id}
                    aria-pressed={modifica ? undefined : stato?.scena === sc.id}
                    onClick={() => !modifica && sb.scena(tavola.id, sc.id)}
                    onDoubleClick={() => setRinomina({ tipo: 'scena', id: sc.id })}
                    title={
                      modifica
                        ? 'Doppio clic per rinominare'
                        : `Accende: ${Object.keys(sc.suoni)
                            .map((s) => tavola.suoni.find((x) => x.id === s)?.nome)
                            .filter(Boolean)
                            .join(', ')}`
                    }
                  >
                    {sc.nome} <small>{Object.keys(sc.suoni).length}</small>
                  </button>
                  {modifica && (
                    <button className="icona" aria-label={`Elimina la scena ${sc.nome}`} onClick={() => togliScena(sc.id)}>
                      ×
                    </button>
                  )}
                </span>
              ),
            )}
            {(stato?.accesi.length ?? 0) > 0 && (
              <button className="scena salva-scena" onClick={salvaScena} title="Salva i suoni accesi come una scena, per riaccenderli insieme">
                + Salva i suoni accesi come scena
              </button>
            )}
          </section>
        )}

      </div>

      <div className="soundboard-corpo">
        {vuota ? (
          <div
            className={`vuota ${sopra ? 'sopra' : ''}`}
            onDragOver={(e) => {
              e.preventDefault()
              setSopra(true)
            }}
            onDragLeave={() => setSopra(false)}
            onDrop={(e) => {
              e.preventDefault()
              setSopra(false)
              void aggiungiSuoni([...e.dataTransfer.files], tavola.gruppi[0] ?? 'Suoni')
            }}
          >
            <h2>Porta qui i suoni della scena</h2>
            <p>
              Ogni file diventa un riquadro col suo tasto. Sotto i {soglia} secondi è un colpo, sopra un loop: si cambia con un clic.
            </p>
            <div className="strade">
              <div className="strada non-pulsante">
                <IconaFile />
                <b>Trascina i file qui</b>
                <small>Wav, mp3, ogg o flac, anche molti insieme</small>
              </div>
              <label className="strada">
                <IconaPiu />
                <b>Scegli i file…</b>
                <small>Dal disco, con la finestra di sistema</small>
                <input
                  type="file"
                  accept="audio/*"
                  multiple
                  onChange={(e) => {
                    void aggiungiSuoni([...(e.target.files ?? [])], tavola.gruppi[0] ?? 'Suoni')
                    e.target.value = ''
                  }}
                />
              </label>
              <button className="strada" onClick={() => apriRicerca()}>
                <IconaCerca24 />
                <b>Cerca suoni</b>
                <small>Suoni CC0 da Freesound, da ascoltare prima</small>
              </button>
            </div>
          </div>
        ) : (
          <GrigliaSoundboard
            board={tavola}
            modifica={modifica}
            selezionato={scelto}
            stato={stato}
            file={sb.file}
            onSeleziona={seleziona}
            onAggiorna={modificaBoard}
            onAggiungiFile={(file, gruppo, indice) => void aggiungiSuoni(file, gruppo, indice)}
            onVarianteAggiunta={(suono, file) => void aggiungiVarianti(suono, file)}
            onAggiungi={(gruppo) => apriRicerca(gruppo)}
            onAggiungiAScena={suAScena}
            onPremi={(id) => sb.premi(tavola.id, id)}
            onVolume={(id, volume) => sb.volumeSuono(tavola.id, id, volume)}
            onMenu={(evento, id) => {
              evento.preventDefault()
              setMenu({ id, punto: { x: evento.clientX, y: evento.clientY }, daTastiera: Boolean(evento.daTastiera) })
            }}
            richiestaRinomina={richiestaRinomina}
            gruppoInRinomina={rinomina?.tipo === 'gruppo' ? rinomina.id : null}
            onAvviaRinomina={(g) => setRinomina({ tipo: 'gruppo', id: g })}
            onFineRinomina={fineRinominaGruppo}
            onEliminaGruppo={togliGruppo}
            onNuovoGruppo={nuovoGruppo}
          />
        )}
      </div>

      {cerca && (
        <CercaSuoni
          gruppi={tavola.gruppi}
          nomeSoundboard={tavola.nome}
          gruppoIniziale={cerca.gruppo}
          onAggiungi={(v, { gruppo, tipo, nome }) =>
            // lo scaricamento dura qualche secondo: si aggiunge alla soundboard com'è adesso
            applica(
              (t) => aggiungiConTasti(t, [{ ...suonoDaVariante(v, gruppo, tipo), nome: nome.trim() || nomeDaFile(v.file) }]),
              `Aggiunto «${nome.trim() || nomeDaFile(v.file)}»`,
            )
          }
          onChiudi={() => setCerca(null)}
        />
      )}

      {mostraIspettore && suonoScelto && (
        <Ispettore
          key={suonoScelto.id}
          suono={suonoScelto}
          gruppi={tavola.gruppi}
          tasto={tasti.get(suonoScelto.id)}
          ritocco={!modifica}
          salvato={salvato}
          ascolto={ascolto}
          conflitto={conflitto}
          onCambia={cambiaSuono}
          onSposta={(gruppo) => spostaSuono(suonoScelto.id, gruppo)}
          onAggiungiFile={(file) => void aggiungiVarianti(suonoScelto, file)}
          onImmagine={(file) => void aggiungiImmagine(suonoScelto, file)}
          onAscolta={() => {
            setConflitto(null)
            setAscolto(!ascolto)
          }}
          onScambiaTasti={scambiaTasti}
          onLasciaTasti={() => setConflitto(null)}
          onRiordinaTasti={riordinaTasti}
          onDuplica={() => duplicaSuono(suonoScelto.id)}
          onElimina={() => eliminaSuono(suonoScelto.id)}
          onChiudi={() => seleziona(null)}
        />
      )}
      {mostraIspettore && !suonoScelto && (
        <IspettoreSoundboard
          tavola={tavola}
          ambientazioni={ambientazioni}
          salvato={salvato}
          onCambia={modificaBoard}
          onRiordinaTasti={riordinaTasti}
          onElimina={() => {
            sb.elimina(tavola.id)
            vai({ tipo: 'album' })
          }}
        />
      )}

      {menuSuono && (
        <MenuSuono
          suono={menuSuono}
          momento={modifica ? 'modifica' : 'suona'}
          apertura={menu?.punto ?? null}
          onApertura={(apertura) => setMenu(apertura && typeof apertura === 'object' && menu ? { ...menu, punto: apertura } : null)}
          daTastiera={menu?.daTastiera}
          gruppi={tavola.gruppi}
          scene={tavola.scene}
          azioni={{
            onModifica: () => seleziona(menuSuono.id),
            onRinomina: () => rinominaSuono(menuSuono.id),
            onDuplica: () => duplicaSuono(menuSuono.id),
            onCambiaTasto: () => {
              setScelto(menuSuono.id)
              setConflitto(null)
              setAscolto(true)
            },
            onSostituisciFile: () => {
              daSostituire.current = menuSuono.id
              sceltaFile.current?.click()
            },
            onMostraNellIspettore: () => seleziona(menuSuono.id),
            onElimina: () => eliminaSuono(menuSuono.id),
            onPassaAModifica: () => {
              setModifica(true)
              setScelto(menuSuono.id)
            },
            onCambiaTipo: (tipo: TipoSuono) =>
              modificaBoard(conTipo(tavola, menuSuono.id, tipo), `«${menuSuono.nome}» diventa ${tipo}`),
            onSpostaIn: (gruppo) => spostaSuono(menuSuono.id, gruppo),
            onAggiungiAScena: (scena) => suAScena(menuSuono.id, scena),
          }}
        />
      )}
      <input
        ref={sceltaFile}
        type="file"
        accept="audio/*"
        multiple
        hidden
        aria-hidden="true"
        tabIndex={-1}
        onChange={(e) => {
          const id = daSostituire.current
          const file = [...(e.target.files ?? [])]
          e.target.value = ''
          daSostituire.current = null
          if (id && file.length) void sostituisciFile(id, file)
        }}
      />
      {pannelloTasti && <PannelloTasti daTastiera={pannelloTasti.daTastiera} onChiudi={() => setPannelloTasti(null)} />}
      <AvvisoAnnulla avviso={avviso} tastoAnnulla={tastoAnnulla} onChiudi={() => setAvviso(null)} />
    </div>
  )
}
