import { battitiDi, battutaIn, inizioBattuta, type Griglia } from './tempo'

export type InAttesa = { sezione: number; al_secondo: number | null }

/** Secondi mancanti al cambio di sezione in attesa della battuta (R4.4). */
export function secondiAlCambio(attesa: InAttesa | null, posizione: number): number | null {
  if (!attesa || attesa.al_secondo === null) return null
  return Math.max(0, attesa.al_secondo - posizione)
}

/** Il conto alla rovescia in battute: quante ne mancano e quanti battiti della battuta corrente sono passati. */
export type ContoBattute = { battute: number; battiti: number; accesi: number }

export function contoBattute(
  attesa: InAttesa | null,
  griglia: Griglia | null,
  posizione: number,
): ContoBattute | null {
  if (!attesa || attesa.al_secondo === null || !griglia) return null
  const n = battutaIn(griglia, posizione)
  const battiti = battitiDi(griglia, n)
  const battute = Math.max(0, battutaIn(griglia, attesa.al_secondo) - n)
  // arrivati al confine (o oltre) la battuta è finita: tutti i battiti restano accesi
  if (battute === 0) return { battute, battiti, accesi: battiti }
  const inizio = inizioBattuta(griglia, n)
  const durataBattito = (inizioBattuta(griglia, n + 1) - inizio) / battiti
  const passati = Math.floor((posizione - inizio) / durataBattito) + 1
  return { battute, battiti, accesi: Math.min(battiti, Math.max(1, passati)) }
}

/** Quando scatta il cambio di sezione: lo dice il corpo della richiesta al lettore. */
export type Quando = 'fine' | 'giro' | 'subito'

/** Il clic su una sezione: alla fine della sezione, Maiusc al prossimo giro, Maiusc+Mod subito. */
export function quandoDalClic(e: { shiftKey: boolean; metaKey: boolean; ctrlKey: boolean }): Quando {
  if (!e.shiftKey) return 'fine'
  return e.metaKey || e.ctrlKey ? 'subito' : 'giro'
}

type PassaggioInAttesa = {
  sezione: number | null
  titolo: string
  nome_sezione: string | null
  al_secondo: number | null
}

/**
 * Il cambio da contare alla rovescia: un salto nel brano che suona o il passaggio a una sezione di un
 * altro brano, che aspetta lo stesso confine. Un passaggio senza confine (subito) non si conta.
 */
export function attesaDaMostrare(stato: {
  in_attesa: InAttesa | null
  passaggio: PassaggioInAttesa | null
  sezioni: { nome: string }[]
}): { attesa: InAttesa; nome: string } | null {
  const { in_attesa, passaggio } = stato
  if (in_attesa) {
    const sezione = stato.sezioni[in_attesa.sezione]
    return sezione ? { attesa: in_attesa, nome: sezione.nome } : null
  }
  if (!passaggio || passaggio.sezione === null || passaggio.al_secondo === null) return null
  return {
    attesa: { sezione: passaggio.sezione, al_secondo: passaggio.al_secondo },
    nome: `${passaggio.nome_sezione} di ${passaggio.titolo}`,
  }
}
