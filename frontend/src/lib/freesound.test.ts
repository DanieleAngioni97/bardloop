import { afterEach, describe, expect, it, vi } from 'vitest'
import type { RisultatoFreesound } from '../api'
import type { Variante } from './soundboard'
import {
  conAvanzamento,
  DURATE,
  FILTRI_VUOTI,
  formatData,
  formatDurataSuono,
  formatFile,
  formatPeso,
  formatVoto,
  ORDINI,
  parametriRicerca,
  pesoTotale,
  riassunto,
  scaricaSelezione,
  spostaSelezione,
  testoAvanzamento,
  testoDescrizione,
  tipoPrevisto,
  voceSelezione,
  type Avanzamento,
} from './freesound'

const leggi = (query: string) => Object.fromEntries(new URLSearchParams(query))

describe('parametriRicerca', () => {
  it('senza filtri manda solo testo e pagina', () => {
    expect(leggi(parametriRicerca('rain', 1, FILTRI_VUOTI))).toEqual({ q: 'rain', pagina: '1' })
  })

  it('manda tipo, durata e ordine scelti', () => {
    const filtri = { tipo: 'loop' as const, durata: 'media', ordine: 'downloads_desc' as const }
    expect(leggi(parametriRicerca('taverna & co', 2, filtri))).toEqual({
      q: 'taverna & co',
      pagina: '2',
      tipo: 'loop',
      min_s: '10',
      max_s: '60',
      ordine: 'downloads_desc',
    })
  })

  it('una durata aperta manda un solo estremo', () => {
    expect(leggi(parametriRicerca('x', 1, { ...FILTRI_VUOTI, durata: 'corta' }))).toMatchObject({ max_s: '2' })
    expect(leggi(parametriRicerca('x', 1, { ...FILTRI_VUOTI, durata: 'lunga' }))).not.toHaveProperty('max_s')
  })

  it('le durate si susseguono senza buchi', () => {
    const limiti = DURATE.filter((d) => d.id !== 'tutte')
    for (let i = 1; i < limiti.length; i++) expect(limiti[i].min_s).toBe(limiti[i - 1].max_s)
  })

  it('il primo ordine è la pertinenza', () => {
    expect(ORDINI[0].id).toBe('score')
  })
})

const risultato = (id: number, nome: string, durata_s: number): RisultatoFreesound => ({
  id,
  nome,
  durata_s,
  autore: 'qualcuno',
  tag: [],
  anteprima: `https://cdn/${id}.mp3`,
  pagina: `https://freesound.org/s/${id}/`,
  forma_onda: null,
  peso_b: null,
  licenza: 'CC0',
  tipo_file: 'wav',
  descrizione: null,
  voto_medio: null,
  num_voti: null,
  download: null,
  creato: null,
  frequenza_hz: null,
  canali: null,
  forma_onda_l: null,
  spettrogramma_l: null,
})

describe('voceSelezione', () => {
  it('pulisce il nome e prende il tipo dalla durata', () => {
    expect(voceSelezione(risultato(1, 'background_chatter-tavern.wav', 65), null, 'Ambienti')).toEqual({
      risultato: risultato(1, 'background_chatter-tavern.wav', 65),
      nome: 'Background chatter tavern',
      tipo: 'loop',
      gruppo: 'Ambienti',
    })
    expect(voceSelezione(risultato(2, 'sword.wav', 1.2), null, 'Armi').tipo).toBe('colpo')
  })

  it('con un tipo nel filtro usa quello', () => {
    expect(voceSelezione(risultato(3, 'owl.wav', 4), 'sparso', 'Creature').tipo).toBe('sparso')
  })
})

describe('scaricaSelezione', () => {
  const voci = [1, 2, 3].map((i) => voceSelezione(risultato(i, `s${i}.wav`, 30), null, 'G'))

  it('scarica una voce alla volta, aggiunge le riuscite e tiene le fallite con il motivo', async () => {
    let inCorso = 0
    const passi: [number, number][] = []
    const aggiunte: string[] = []
    const scarica = async (id: number): Promise<Variante> => {
      inCorso++
      expect(inCorso).toBe(1)
      await Promise.resolve()
      inCorso--
      if (id === 2) throw new Error('Freesound ha risposto 500')
      return { file: `s${id}.wav`, durata_s: 30 }
    }

    const restano = await scaricaSelezione(voci, scarica, (v, voce) => aggiunte.push(`${voce.nome}:${v.file}`), (n, di) =>
      passi.push([n, di]),
    )

    expect(aggiunte).toEqual(['S1:s1.wav', 'S3:s3.wav'])
    expect(passi).toEqual([[1, 3], [2, 3], [3, 3]])
    expect(restano).toEqual([{ ...voci[1], errore: 'Freesound ha risposto 500' }])
  })
})

describe('formatPeso', () => {
  it('scrive kB sotto il mega, MB con un decimale sotto i 10, interi sopra', () => {
    expect(formatPeso(300)).toBe('1 kB')
    expect(formatPeso(850_000)).toBe('850 kB')
    expect(formatPeso(2_400_000)).toBe('2,4 MB')
    expect(formatPeso(11_534_336)).toBe('12 MB')
  })
})

describe('testoAvanzamento', () => {
  it('dice quanto è arrivato su quanto si aspetta', () => {
    expect(testoAvanzamento({ arrivati_b: 1_200_000, attesi_b: 11_000_000 })).toBe('1,2 MB di 11 MB')
  })

  it('senza il peso atteso dice solo quanto è arrivato', () => {
    expect(testoAvanzamento({ arrivati_b: 1_200_000, attesi_b: null })).toBe('1,2 MB')
  })
})

describe('pesoTotale', () => {
  it('somma i pesi noti e dice se ne manca qualcuno', () => {
    const conPeso = (id: number, peso_b: number | null) => voceSelezione({ ...risultato(id, 'a.wav', 3), peso_b }, null, 'G')
    expect(pesoTotale([conPeso(1, 1_000_000), conPeso(2, 2_500_000)])).toEqual({ byte: 3_500_000, tutti: true })
    expect(pesoTotale([conPeso(1, 1_000_000), conPeso(2, null)])).toEqual({ byte: 1_000_000, tutti: false })
  })
})

describe('conAvanzamento', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('legge l\'avanzamento mentre scarica e smette quando ha finito', async () => {
    vi.useFakeTimers()
    let finisci: (v: Variante) => void = () => {}
    const scarica = (_id: number) => new Promise<Variante>((r) => (finisci = r))
    const letture: Avanzamento[] = [
      { arrivati_b: 0, attesi_b: 10 },
      { arrivati_b: 6, attesi_b: 10 },
    ]
    const leggi = vi.fn(async (_id: number) => letture.shift() ?? null)
    const visti: [number, Avanzamento | null][] = []

    const risposta = conAvanzamento(scarica, leggi, (id, a) => visti.push([id, a]), 300)(7)
    await vi.advanceTimersByTimeAsync(300)
    await vi.advanceTimersByTimeAsync(300)
    finisci({ file: 'a.wav', durata_s: 1 })
    expect(await risposta).toEqual({ file: 'a.wav', durata_s: 1 })
    const chiamate = leggi.mock.calls.length
    await vi.advanceTimersByTimeAsync(3000)

    expect(visti).toEqual([
      [7, { arrivati_b: 0, attesi_b: 10 }],
      [7, { arrivati_b: 6, attesi_b: 10 }],
      [7, null],
    ])
    expect(leggi.mock.calls.length).toBe(chiamate)
  })

  it('uno scaricamento fallito azzera l\'avanzamento e passa l\'errore', async () => {
    // timer finti: il ciclo di lettura parte comunque e non deve restare un timer vero dopo il test
    vi.useFakeTimers()
    const visti: (Avanzamento | null)[] = []
    const scarica = async (_id: number): Promise<Variante> => {
      throw new Error('Freesound ha risposto 500')
    }

    await expect(conAvanzamento(scarica, async () => null, (_id, a) => visti.push(a))(1)).rejects.toThrow('500')
    expect(visti).toEqual([null])
  })
})

describe('formatData', () => {
  it('scrive giorno, mese breve e anno', () => {
    expect(formatData('2019-03-12T10:20:30.123')).toBe('12 mar 2019')
  })

  it('senza data o con una data illeggibile non scrive nulla', () => {
    expect(formatData(null)).toBeNull()
    expect(formatData('ieri')).toBeNull()
  })
})

describe('formatFile', () => {
  it('mette formato, frequenza, canali e peso', () => {
    const r = { ...risultato(1, 'a', 4), tipo_file: 'wav', frequenza_hz: 44100, canali: 2, peso_b: 712_000 }
    expect(formatFile(r)).toBe('WAV, 44,1 kHz, stereo, 712 kB')
  })

  it('una frequenza tonda non ha decimali e un canale solo è mono', () => {
    const r = { ...risultato(1, 'a', 4), tipo_file: 'flac', frequenza_hz: 48000, canali: 1, peso_b: 9_800_000 }
    expect(formatFile(r)).toBe('FLAC, 48 kHz, mono, 9,8 MB')
  })

  it('salta ciò che Freesound non dice', () => {
    expect(formatFile({ ...risultato(1, 'a', 4), tipo_file: null, peso_b: 2_400_000 })).toBe('2,4 MB')
    expect(formatFile({ ...risultato(1, 'a', 4), tipo_file: null })).toBeNull()
  })
})

describe('formatVoto', () => {
  it('scrive il voto con la virgola e il numero di voti', () => {
    expect(formatVoto({ ...risultato(1, 'a', 4), voto_medio: 4.6, num_voti: 212 })).toEqual({
      voto: '4,6 su 5',
      voti: '212',
    })
  })

  it('un suono senza voti non ha voto', () => {
    expect(formatVoto({ ...risultato(1, 'a', 4), voto_medio: 0, num_voti: 0 })).toBeNull()
    expect(formatVoto(risultato(1, 'a', 4))).toBeNull()
  })
})

describe('testoDescrizione', () => {
  it('toglie i tag HTML e tiene gli a capo e i caratteri veri', () => {
    expect(testoDescrizione('Porta <b>vecchia</b>.<br />Cigolio &amp; colpo &quot;secco&quot;')).toBe(
      'Porta vecchia.\nCigolio & colpo "secco"',
    )
  })

  it('senza descrizione è vuota', () => {
    expect(testoDescrizione(null)).toBe('')
  })
})

describe('riassunto', () => {
  const lungo = 'parola '.repeat(60).trim()

  it('un testo corto resta intero e non ha «altro»', () => {
    expect(riassunto('Due colpi decisi.', false)).toEqual({ testo: 'Due colpi decisi.', tagliato: false })
  })

  it('un testo lungo si taglia su una parola intera e chiede «altro»', () => {
    const r = riassunto(lungo, false, 50)
    expect(r.tagliato).toBe(true)
    expect(r.testo.endsWith('…')).toBe(true)
    expect(r.testo.length).toBeLessThanOrEqual(51)
    expect(r.testo.slice(0, -1).trim().endsWith('parola')).toBe(true)
  })

  it('aperto mostra tutto, ma dice ancora che si può richiudere', () => {
    expect(riassunto(lungo, true, 50)).toEqual({ testo: lungo, tagliato: true })
  })
})

describe('spostaSelezione', () => {
  it('giù e su vanno di un posto e si fermano agli estremi', () => {
    expect(spostaSelezione(1, 5, 'ArrowDown')).toBe(2)
    expect(spostaSelezione(1, 5, 'ArrowUp')).toBe(0)
    expect(spostaSelezione(0, 5, 'ArrowUp')).toBe(0)
    expect(spostaSelezione(4, 5, 'ArrowDown')).toBe(4)
  })

  it("Home e End vanno al primo e all'ultimo", () => {
    expect(spostaSelezione(2, 5, 'Home')).toBe(0)
    expect(spostaSelezione(2, 5, 'End')).toBe(4)
  })

  it('con la lista vuota resta a zero', () => {
    expect(spostaSelezione(0, 0, 'ArrowDown')).toBe(0)
  })
})

describe('tipoPrevisto', () => {
  it('sotto la soglia è un colpo, e lo dice', () => {
    expect(tipoPrevisto(risultato(1, 'a', 3.8), null, 10)).toEqual({ tipo: 'colpo', nota: 'sotto 10 s' })
  })

  it('dalla soglia in su è un loop', () => {
    expect(tipoPrevisto(risultato(1, 'a', 10), null, 10)).toEqual({ tipo: 'loop', nota: 'da 10 s in su' })
  })

  it('il tipo scelto nel filtro vince sulla durata', () => {
    expect(tipoPrevisto(risultato(1, 'a', 64), 'sparso', 10)).toEqual({ tipo: 'sparso', nota: 'scelto nel filtro' })
  })
})

describe('formatDurataSuono', () => {
  it('un colpo breve ha i decimali, così 0,4 s non diventa «0:00»', () => {
    expect(formatDurataSuono(0.42)).toBe('0,4 s')
    expect(formatDurataSuono(3.8)).toBe('3,8 s')
  })

  it('da dieci secondi in su sono minuti e secondi', () => {
    expect(formatDurataSuono(10)).toBe('0:10')
    expect(formatDurataSuono(64.2)).toBe('1:04')
  })

  it('9,97 s non si scrive «10,0 s»', () => {
    expect(formatDurataSuono(9.97)).toBe('0:10')
  })
})
