import type { Clic } from '../api'

/** Cosa mandare al motore (azione `clic`) uscendo dall'editor, o `null` se il clic è già spento:
 * il metronomo serve per controllare la griglia, fuori dall'editor non deve suonare. */
export function clicUscendoDallEditor(clic: Clic | null): Partial<Clic> | null {
  return clic?.acceso ? { acceso: false } : null
}

/** Come `clicUscendoDallEditor`, ma per l'editor che resta montato e nascosto (scorciatoie dal «?»):
 * finché l'editor è in vista non si tocca il clic. */
export function clicSeEditorNonAttivo(attivo: boolean, clic: Clic | null): Partial<Clic> | null {
  return attivo ? null : clicUscendoDallEditor(clic)
}
