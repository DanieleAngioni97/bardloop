import { annunciaTema, anteprimaDaCss, scriviTema, statoTema, type ScelteTema } from './lib/temi'

// Ogni file di src/temi/ si carica da solo; ma un tema compare tra le scelte solo se ha anche la sua
// voce in TEMI (lib/temi.ts): serve `<id>.css` e quella voce.
const fogli = import.meta.glob('./temi/*.css', { eager: true })
// lo stesso testo, letto solo quando serve (la pagina Temi), per i colori dei pallini
const testi = import.meta.glob('./temi/*.css', { query: '?raw', import: 'default' }) as Record<
  string,
  () => Promise<string>
>

const idDa = (percorso: string) => percorso.replace(/^.*\/([^/]+)\.css$/, '$1')

/** Gli id dei temi che hanno il loro file in `src/temi/`. */
export const TEMI_CON_FILE: ReadonlySet<string> = new Set(Object.keys(fogli).map(idDa))

const ID_STILE_PERSONALE = 'tema-personale'

/**
 * Scrive il tema sul documento: `data-tema` e `data-decorazioni` su `<html>` e, per il tema
 * personale, il suo CSS in un `<style>`. Restituisce gli avvisi sui colori scelti.
 */
export function applicaTema(scelte: ScelteTema, radice: HTMLElement = document.documentElement): string[] {
  const stato = statoTema(scelte, TEMI_CON_FILE)
  let stile = document.getElementById(ID_STILE_PERSONALE)
  if (!stile) {
    stile = document.createElement('style')
    stile.id = ID_STILE_PERSONALE
    document.head.append(stile)
  }
  scriviTema(radice, stile, stato)
  annunciaTema()
  return stato.avvisi
}

/** I tre colori di anteprima dichiarati dai file dei temi (quelli che li dichiarano in esadecimale). */
export async function anteprimeDaiFile(): Promise<Record<string, [string, string, string]>> {
  const trovate: Record<string, [string, string, string]> = {}
  await Promise.all(
    Object.entries(testi).map(async ([percorso, carica]) => {
      const id = idDa(percorso)
      const colori = anteprimaDaCss(await carica(), id)
      if (colori) trovate[id] = colori
    }),
  )
  return trovate
}
