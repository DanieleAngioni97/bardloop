// Funzioni che esistono solo nell'app desktop: pywebview le espone in window.pywebview.api.

export type ImpostazioneCartella = 'libreria' | 'cartella_dati'

export type ApiDesktop = {
  scegli_cartella: (chiave: ImpostazioneCartella) => Promise<string | null>
  segna_modifiche?: (sporco: boolean) => Promise<void>
}

type Finestra = { pywebview?: { api?: ApiDesktop } }

export function apiDesktop(finestra: Finestra = window as Finestra): ApiDesktop | null {
  return finestra.pywebview?.api ?? null
}

/** L'app desktop chiede conferma alla chiusura della finestra se la scheda ha modifiche non salvate. */
export function segnaModifiche(sporco: boolean, finestra: Finestra = window as Finestra): void {
  void apiDesktop(finestra)?.segna_modifiche?.(sporco)
}

export async function scegliCartella(
  api: ApiDesktop,
  chiave: ImpostazioneCartella,
): Promise<{ cartella: string; avviso: string } | null> {
  const cartella = await api.scegli_cartella(chiave)
  if (cartella === null) return null
  return { cartella, avviso: "Cartella salvata: vale dalla prossima apertura dell'app" }
}
