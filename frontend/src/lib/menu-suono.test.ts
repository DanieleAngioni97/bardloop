import { describe, expect, it } from 'vitest'
import { latoSottomenu, spostamentoSottomenu, vociMenuSuono, type VoceMenuSuono } from './menu-suono'
import type { Scena, Suono } from './soundboard'

const suono = (extra: Partial<Suono> = {}): Suono => ({
  id: 's1',
  nome: 'Monete sul banco',
  tipo: 'colpo',
  gruppo: 'Al bancone',
  varianti: [],
  volume: 1,
  dissolvenza_ms: 0,
  ...extra,
})

const gruppi = ['Ambiente', 'Al bancone', 'Combattimento']
const scene: Scena[] = [
  { id: 'c1', nome: 'Sera tranquilla', suoni: { s1: 1 } },
  { id: 'c2', nome: 'Tempesta', suoni: {} },
]

const voci = (momento: 'suona' | 'modifica', extra: Partial<Parameters<typeof vociMenuSuono>[0]> = {}) =>
  vociMenuSuono({ momento, suono: suono(), gruppi, scene, sistema: 'mac', ...extra })

/** Le etichette delle voci, con «-» al posto delle linee di separazione. */
const etichette = (v: VoceMenuSuono[]) => v.map((x) => (x.tipo === 'linea' ? '-' : x.etichetta))

describe('vociMenuSuono in Suona', () => {
  it('Modifica… (apre l\'Ispettore), Rinomina e Passa a Modifica con il suo tasto', () => {
    const v = voci('suona')
    expect(etichette(v)).toEqual(['Modifica…', 'Rinomina', '-', 'Passa a Modifica'])
    expect(v.map((x) => (x.tipo === 'voce' ? x.id : null))).toEqual(['modifica', 'rinomina', null, 'passa-a-modifica'])
    expect(v.find((x) => x.tipo === 'voce' && x.id === 'passa-a-modifica')).toMatchObject({ tasto: '⌘E' })
  })

  it('in Suona Invio non rinomina: la voce Rinomina non ha tasto', () => {
    expect(voci('suona').find((x) => x.tipo === 'voce' && x.id === 'rinomina')).not.toHaveProperty('tasto')
  })

  it('il tasto di Passa a Modifica si scrive per il sistema', () => {
    const v = voci('suona', { sistema: 'altro' }).find((x) => x.tipo === 'voce' && x.id === 'passa-a-modifica')
    expect(v).toMatchObject({ tasto: 'Ctrl+E' })
  })
})

describe('vociMenuSuono in Modifica', () => {
  it('le azioni di un suono, nell\'ordine del mockup: aspetto in fondo, Elimina ultima', () => {
    expect(etichette(voci('modifica'))).toEqual([
      'Rinomina',
      'Duplica',
      'Cambia tasto…',
      'Sostituisci file…',
      '-',
      'Tipo',
      'Sposta in',
      'Aggiungi alla scena',
      '-',
      'Mostra nell\'Ispettore',
      'Elimina',
    ])
  })

  it('Rinomina, Duplica ed Elimina mostrano il loro tasto, dall\'elenco unico', () => {
    const tasto = (id: string) => voci('modifica').find((x) => x.tipo === 'voce' && x.id === id)
    expect(tasto('rinomina')).toMatchObject({ tasto: 'Invio' })
    expect(tasto('duplica')).toMatchObject({ tasto: '⌘D' })
    expect(tasto('elimina')).toMatchObject({ tasto: 'Canc', pericolo: true })
    expect(tasto('cambia-tasto')).not.toHaveProperty('tasto')
    expect(voci('modifica', { sistema: 'altro' }).find((x) => x.tipo === 'voce' && x.id === 'duplica')).toMatchObject({ tasto: 'Ctrl+D' })
  })

  const sotto = (id: string, extra: Partial<Parameters<typeof vociMenuSuono>[0]> = {}) => {
    const v = voci('modifica', extra).find((x) => x.tipo === 'sotto' && x.id === id)
    if (v?.tipo !== 'sotto') throw new Error(`manca il sottomenu ${id}`)
    return v
  }

  it('Tipo: loop, colpo, sparso, con quello del suono segnato', () => {
    expect(sotto('tipo').scelte).toEqual([
      { id: 'loop', etichetta: 'Loop', scelta: false },
      { id: 'colpo', etichetta: 'Colpo', scelta: true },
      { id: 'sparso', etichetta: 'Sparso', scelta: false },
    ])
  })

  it('Sposta in: i gruppi, con quello del suono segnato', () => {
    expect(sotto('sposta-in').scelte).toEqual([
      { id: 'Ambiente', etichetta: 'Ambiente', scelta: false },
      { id: 'Al bancone', etichetta: 'Al bancone', scelta: true },
      { id: 'Combattimento', etichetta: 'Combattimento', scelta: false },
    ])
  })

  it('Aggiungi alla scena: le scene, con quelle che hanno già il suono segnate', () => {
    expect(sotto('aggiungi-a-scena').scelte).toEqual([
      { id: 'c1', etichetta: 'Sera tranquilla', scelta: true },
      { id: 'c2', etichetta: 'Tempesta', scelta: false },
    ])
  })

  it('senza scene la voce c\'è ma è spenta; un solo gruppo resta scelta ma senza altro dove andare', () => {
    expect(sotto('aggiungi-a-scena', { scene: [] })).toMatchObject({ disabilitata: true, scelte: [] })
    expect(sotto('sposta-in', { gruppi: ['Ambiente'], suono: suono({ gruppo: 'Ambiente' }) }).scelte).toHaveLength(1)
  })

  it('un nome di gruppo con caratteri speciali resta com\'è', () => {
    expect(sotto('sposta-in', { gruppi: ['A & B <c>'] }).scelte[0]).toMatchObject({ id: 'A & B <c>', etichetta: 'A & B <c>' })
  })
})

describe('il sottomenu a fianco della voce', () => {
  it('si apre a destra se c\'è posto, altrimenti a sinistra', () => {
    expect(latoSottomenu({ destra: 400, sinistra: 200 }, 240, 1000)).toBe('destra')
    expect(latoSottomenu({ destra: 900, sinistra: 700 }, 240, 1000)).toBe('sinistra')
  })

  it('se non entra da nessuna parte resta a destra, dove si legge meglio', () => {
    expect(latoSottomenu({ destra: 200, sinistra: 50 }, 400, 300)).toBe('destra')
  })

  it('si alza quanto basta per non uscire dal fondo della finestra', () => {
    expect(spostamentoSottomenu(100, 200, 800)).toBe(0)
    expect(spostamentoSottomenu(700, 200, 800)).toBe(-108) // finisce 8 px sopra il bordo
  })

  it('non esce dal bordo in alto, nemmeno se è più alto della finestra', () => {
    expect(spostamentoSottomenu(10, 900, 800)).toBe(-2) // sale fino a 8 px dal bordo
  })
})
