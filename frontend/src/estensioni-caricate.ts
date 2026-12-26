// Ogni file `src/privato/*.tsx` si carica da solo e registra le sue estensioni (lib/estensioni.ts).
// La cartella è facoltativa: senza (la vetrina pubblica, un'app senza gli strumenti di sviluppo) l'elenco
// è vuoto e l'editor resta com'è. I test dei moduli stanno accanto a loro, e non si caricano.
// Con BARDLOOP_SENZA_PRIVATO=1 (il pacchetto per gli amici, `make release`) il ramo è morto a build:
// gli import pigri spariscono e il bundle non contiene i moduli, anche se la cartella c'è.
const moduli: Record<string, () => Promise<unknown>> =
  import.meta.env.BARDLOOP_SENZA_PRIVATO === '1'
    ? {}
    : import.meta.glob(['./privato/*.tsx', '!./privato/*.test.tsx'])

export function caricaEstensioni(): Promise<unknown[]> {
  return Promise.all(Object.values(moduli).map((carica) => carica()))
}
