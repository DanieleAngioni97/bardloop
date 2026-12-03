export type InAttesa = { sezione: number; al_secondo: number | null }

/** Secondi mancanti al cambio di sezione in attesa della battuta (R4.4). */
export function secondiAlCambio(attesa: InAttesa | null, posizione: number): number | null {
  if (!attesa || attesa.al_secondo === null) return null
  return Math.max(0, attesa.al_secondo - posizione)
}
