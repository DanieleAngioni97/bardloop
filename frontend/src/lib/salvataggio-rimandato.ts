/**
 * Un salvataggio rimandato: i cambi si raccolgono e partono insieme dopo una pausa (colori
 * scelti trascinando il selettore). Chi fa un altro salvataggio prima della pausa li prende con
 * `unisci`, così il rimandato non scrive più dopo e non sovrascrive la scelta nuova.
 */
export type Rimandato<T> = {
  /** aggiunge il cambio a quelli in attesa e riavvia la pausa; `esegui` li manderà */
  programma: (cambio: Partial<T>, esegui: (cambi: Partial<T>) => void) => void
  /** ferma la pausa e restituisce i cambi in attesa uniti al nuovo: vincono quelli nuovi */
  unisci: (cambio: Partial<T>) => Partial<T>
  /** manda subito i cambi in attesa, se ce ne sono */
  svuota: () => void
}

export function creaRimandato<T>(attesaMs: number): Rimandato<T> {
  let attesa: Partial<T> | null = null
  let esegui: ((cambi: Partial<T>) => void) | null = null
  let timer: ReturnType<typeof setTimeout> | null = null
  const ferma = () => {
    if (timer) clearTimeout(timer)
    timer = null
  }
  const svuota = () => {
    ferma()
    const cambi = attesa
    attesa = null
    if (cambi) esegui?.(cambi)
  }
  return {
    programma: (cambio, nuovo) => {
      esegui = nuovo
      attesa = { ...attesa, ...cambio }
      ferma()
      timer = setTimeout(svuota, attesaMs)
    },
    unisci: (cambio) => {
      ferma()
      const unito = { ...attesa, ...cambio }
      attesa = null
      return unito
    },
    svuota,
  }
}
