"""Forme dei dati scambiati con l'interfaccia (chiavi in italiano)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, model_validator

from lettore.domain import soundboard as sb
from lettore.domain.grid import bar_index_at
from lettore.domain.sections import derive_sections
from lettore.domain.sheet import Grid, Section, Sheet
from lettore.domain.track import Track

if TYPE_CHECKING:
    from lettore.api.service import PlayerService


class TrackView(BaseModel):
    id: str
    percorso: str
    titolo: str
    artista: str
    album: str
    durata_s: float
    ha_scheda: bool
    sezioni: list[str] = Field(default_factory=list)
    preferito: bool = False
    album_id: str = ""


class AlbumView(BaseModel):
    id: str
    titolo: str
    artista: str
    copertina: str  # id del brano da cui prendere l'immagine
    brani: list[str]


class AlbumDetail(AlbumView):
    brani: list[TrackView]  # type: ignore[assignment]


class QueueItem(BaseModel):
    id: str
    titolo: str
    artista: str
    durata_s: float


class SectionView(BaseModel):
    indice: int
    nome: str
    pre_s: float
    inizio_s: float
    fine_s: float
    a_fine: str
    vuota: bool


class PendingView(BaseModel):
    sezione: int
    al_secondo: float | None


class HandoverView(BaseModel):
    """Il passaggio a un altro brano in attesa: caricamento, poi la battuta del brano che suona."""

    brano: str
    sezione: int | None
    caricato: bool
    titolo: str
    nome_sezione: str | None
    al_secondo: float | None  # il confine sul brano che suona, come in `PendingView`


ClickSoundName = Literal["legno", "bip", "hihat"]


class ClickView(BaseModel):
    acceso: bool
    volume: float
    suono: ClickSoundName


class EngineView(BaseModel):
    stato: Literal["attivo", "avvio", "spento", "errore"]
    messaggio: str | None
    frequenza_chiesta: int  # Hz che il backend chiede a Pd (e a cui prepara i WAV)
    frequenza_vera: int | None  # Hz a cui Pd suona davvero; None finché non l'ha detto


class PlayerView(BaseModel):
    trasporto: str
    modalita: str
    adaptive_attivo: bool
    brano: TrackView | None
    posizione_s: float
    battuta: int | None
    griglia: Grid | None  # la mappa del tempo come nella scheda
    sezioni: list[SectionView]
    sezione: int | None
    in_attesa: PendingView | None
    passaggio: HandoverView | None
    coda: list[QueueItem]
    indice_coda: int
    volume: float
    muto: bool
    ripeti: Literal["off", "queue", "track"]
    casuale: bool
    clic: ClickView
    dissolvenza: Literal["brano", "netto", "dissolvenza"]
    motore: EngineView
    libreria_pronta: bool
    errore: str | None
    soundboard: sb.SoundboardView
    # quante volte è stata salvata la scheda di ogni brano da quando l'app è partita: chi ha una
    # scheda aperta vede da qui che qualcun altro l'ha cambiata
    revisioni_schede: dict[str, int]


def track_view(
    track: Track, sheet: Sheet | None, favorite: bool = False, album_id: str = ""
) -> TrackView:
    return TrackView(
        id=track.id,
        percorso=track.path,
        titolo=track.title,
        artista=track.artist,
        album=track.album,
        durata_s=track.duration_s,
        ha_scheda=sheet is not None,
        sezioni=[section.name for section in derive_sections(sheet)] if sheet else [],
        preferito=favorite,
        album_id=album_id,
    )


def handover_view(service: PlayerService) -> HandoverView | None:
    state = service.state
    transition = state.transition
    if transition is None:
        return None
    ref = transition.track
    track = service.tracks.get(ref.id)
    name = None
    if transition.section is not None and ref.sheet is not None:
        name = derive_sections(ref.sheet)[transition.section].name
    boundary = transition.boundary if transition.wait_bar else None
    return HandoverView(
        brano=ref.id,
        sezione=transition.section,
        caricato=transition.loaded,
        titolo=track.title if track else ref.id,
        nome_sezione=name,
        al_secondo=boundary / state.rate if boundary is not None else None,
    )


def player_view(service: PlayerService) -> PlayerView:
    state = service.state
    ref = state.current_track
    track = service.tracks.get(ref.id) if ref else None
    sheet = ref.sheet if ref else None
    grid = sheet.grid if sheet else None
    sections = derive_sections(sheet) if sheet else []
    pending = None
    if state.pending is not None:
        boundary = state.pending_boundary
        pending = PendingView(
            sezione=state.pending,
            al_secondo=boundary / state.rate if boundary is not None else None,
        )
    queue = [
        QueueItem(
            id=r.id,
            titolo=t.title if (t := service.tracks.get(r.id)) else r.id,
            artista=t.artist if t else "",
            durata_s=r.duration_s,
        )
        for r in state.queue
    ]
    return PlayerView(
        trasporto=state.transport.value,
        modalita=state.mode,
        adaptive_attivo=state.adaptive,
        brano=track_view(track, sheet) if track else None,
        posizione_s=state.position_s,
        battuta=bar_index_at(grid, state.position_s) if grid else None,
        griglia=grid,
        sezioni=[
            SectionView(
                indice=s.index,
                nome=s.name,
                pre_s=s.pre_start_s,
                inizio_s=s.start_s,
                fine_s=s.end_s,
                a_fine=s.on_end,
                vuota=s.empty,
            )
            for s in sections
        ],
        sezione=state.section,
        in_attesa=pending,
        passaggio=handover_view(service),
        coda=queue,
        indice_coda=state.queue_index,
        volume=state.volume,
        muto=state.muted,
        ripeti=state.repeat,
        casuale=state.shuffle,
        clic=ClickView(
            acceso=state.click.on,
            volume=state.click.volume,
            suono=state.click.sound,  # type: ignore[arg-type]
        ),
        dissolvenza=state.fade_mode,
        motore=EngineView(
            stato=service.engine_status,  # type: ignore[arg-type]
            messaggio=service.engine_message,
            frequenza_chiesta=state.rate,
            frequenza_vera=service.engine_rate,
        ),
        libreria_pronta=service.library_ready,
        errore=state.error,
        soundboard=sb.view(service.soundboard, service.now_ms()),
        revisioni_schede=dict(service.sheet_revisions),
    )


# --- corpi delle richieste -------------------------------------------------------------


class TrackId(BaseModel):
    id: str


class QueueBody(BaseModel):
    ids: list[str] = Field(min_length=1)
    indice: int = Field(default=0, ge=0)


class QueueIndexBody(BaseModel):
    indice: int = Field(ge=0)


class QueueMoveBody(BaseModel):
    da: int = Field(ge=0)
    a: int = Field(ge=0)


class TrackAtBody(BaseModel):
    id: str
    secondi: float = Field(ge=0)


class SeekBody(BaseModel):
    secondi: float = Field(ge=0)


class SectionBody(BaseModel):
    indice: int = Field(ge=0)
    quando: Literal["giro", "fine", "subito"] = "giro"


class SectionStepBody(BaseModel):
    """Frecce del lettore: `giro` al prossimo giro di battute, `fine` a fine giro del loop,
    `subito` adesso."""

    quando: Literal["giro", "fine", "subito"] = "giro"


class TrackSectionBody(BaseModel):
    id: str
    indice: int = Field(ge=0)
    quando: Literal["giro", "fine", "subito"] = "giro"


class ModeBody(BaseModel):
    modalita: Literal["plain", "adaptive"]


class RepeatBody(BaseModel):
    modo: Literal["off", "queue", "track"]


class ShuffleBody(BaseModel):
    attivo: bool


class VolumeBody(BaseModel):
    volume: float = Field(ge=0, le=1)


class MuteBody(BaseModel):
    muto: bool


class FadeModeBody(BaseModel):
    modalita: Literal["brano", "netto", "dissolvenza"]


class AnalyzeBody(BaseModel):
    """Analisi a partire dalla griglia della bozza (`griglia`), su tutto il brano o sul tratto
    da `da_s` ad `a_s`; i sospetti sulle sezioni guardano `sezioni`, se ci sono."""

    griglia: Grid | None = None
    da_s: float | None = Field(default=None, ge=0)
    a_s: float | None = Field(default=None, ge=0)
    sezioni: tuple[Section, ...] | None = None

    @model_validator(mode="after")
    def _whole_span(self) -> AnalyzeBody:
        if (self.da_s is None) != (self.a_s is None):
            raise ValueError("un tratto ha sia da_s sia a_s")
        if self.da_s is not None and self.a_s is not None and self.da_s >= self.a_s:
            raise ValueError("da_s deve venire prima di a_s")
        return self


class SuspectView(BaseModel):
    inizio_s: float
    fine_s: float
    tipo: str
    nota: str


class AnalysisView(BaseModel):
    """La bozza dell'analisi (si salva solo se l'utente la tiene) e i punti da controllare."""

    scheda: dict[str, Any]
    sospetti: list[SuspectView]


class PreviewGridBody(BaseModel):
    """La griglia della bozza da far seguire al clic; `null` = nessuna griglia."""

    id: str
    griglia: Grid | None


class ClickBody(BaseModel):
    """Solo le scelte che cambiano; le altre restano com'erano."""

    acceso: bool | None = None
    volume: float | None = Field(default=None, ge=0, le=1)
    suono: ClickSoundName | None = None


class PlaylistBody(BaseModel):
    nome: str = Field(min_length=1)
    brani: list[str] = []


class BoardSummary(BaseModel):
    id: str
    nome: str
    suoni: int
    ambientazione: str | None


class NewBoardBody(BaseModel):
    nome: str = Field(default="Nuova soundboard", min_length=1)
    ambientazione: str | None = None


class StopBody(BaseModel):
    subito: bool = False


class ImportedSound(BaseModel):
    file: str
    durata_s: float


class ImportedImage(BaseModel):
    file: str


class FreesoundCredentials(BaseModel):
    client_id: str = Field(min_length=1)
    chiave: str = Field(min_length=1)


class FreesoundCode(BaseModel):
    codice: str = Field(min_length=1)


class FreesoundResult(BaseModel):
    id: int
    nome: str
    durata_s: float
    autore: str
    tag: list[str]
    anteprima: str
    pagina: str
    forma_onda: str | None = None
    peso_b: int | None = None  # peso dell'originale
    licenza: str | None = None  # nome leggibile, es. «CC0»
    tipo_file: str | None = None  # formato dell'originale: wav, flac, mp3…
    descrizione: str | None = None
    voto_medio: float | None = None  # da 0 a 5
    num_voti: int | None = None
    download: int | None = None
    creato: str | None = None  # data e ora di Freesound, ISO 8601
    frequenza_hz: int | None = None
    canali: int | None = None
    forma_onda_l: str | None = None  # forma d'onda grande
    spettrogramma_l: str | None = None  # spettrogramma grande


class FreesoundPage(BaseModel):
    totale: int
    altri: bool
    risultati: list[FreesoundResult]


class FreesoundProgress(BaseModel):
    """Quanto è arrivato di un originale che si sta scaricando."""

    arrivati_b: int
    attesi_b: int | None


class FreesoundSound(BaseModel):
    """Un suono scaricato nella cartella dei suoni, pronto per diventare una variante."""

    file: str
    durata_s: float
    fonte: dict[str, str]
    anteprima: bool


class PreferenceBody(BaseModel):
    valore: str = Field(max_length=2000)


class UpdateAssetView(BaseModel):
    """Un file della release: lo zip del Mac o il Setup di Windows."""

    nome: str
    url: str
    dimensione: int


class AudioProblemView(BaseModel):
    """Una riga di Pd che indica un problema audio."""

    tipo: str  # interruzione, apertura, blocco o frequenza
    riga: str
    frequenza_chiesta_hz: int | None = None  # solo per `frequenza`: quella chiesta a Pd
    frequenza_usata_hz: int | None = None  # solo per `frequenza`: quella che Pd ha usato


class DiagnosticsView(BaseModel):
    """Cosa sta facendo Pd, da copiare e mandare a chi aiuta a capire un audio che non va."""

    app: str
    sistema: str
    stato_motore: str
    messaggio_motore: str | None
    percorso_pd: str | None
    versione_pd: str | None  # None: l'installazione di Pd non la dichiara
    riga_di_comando: str | None  # None: Pd non è mai partito
    frequenza_hz: int
    buffer_ms: int
    dispositivi: str  # `pd -listdev`, chiesto a Pd a ogni richiesta
    stderr: list[str]  # le ultime righe che Pd ha scritto
    dispositivo_uscita: str | None  # l'uscita che Pd ha aperto (o la predefinita), se nota
    frequenza_dispositivo_hz: int | None  # letta dal sistema; None: vedi la nota
    frequenza_dispositivo_nota: str | None  # perché non si legge
    frequenza_vera_hz: int | None  # quella che Pd riporta; None finché non l'ha detta
    problemi_audio: list[AudioProblemView]  # le righe di `stderr` che indicano un problema audio


class AudioApiView(BaseModel):
    id: str
    nome: str


class AudioQualityView(BaseModel):
    """Un livello di Qualità con ciò che fissa su questo sistema (Windows: buffer da 80 ms)."""

    id: str
    nome: str
    frequenza_hz: int
    buffer_ms: int


class AudioDefaultsView(BaseModel):
    """Le impostazioni audio di fabbrica: il livello predefinito e ciò che fissa."""

    api_audio: str
    qualita: str
    frequenza_hz: int
    buffer_ms: int


class AudioOptionsView(BaseModel):
    """Cosa si può scegliere in Impostazioni → Ascolto su questo sistema."""

    api: list[AudioApiView]
    frequenze_hz: list[int]
    qualita: list[AudioQualityView]
    predefiniti: AudioDefaultsView


class UpdateView(BaseModel):
    """Esito del controllo degli aggiornamenti, fatto in background all'avvio."""

    controllato: bool = True
    disponibile: bool
    versione: str
    url_pagina: str
    asset: list[UpdateAssetView]
    installabile: bool = False  # l'app può scaricare e installare da sola
    motivo: str = ""  # se non può, perché (in italiano); vuoto se può
    # l'aggiornamento di prima è partito e non è riuscito: `motivo` dice cosa fare, `versione` è
    # quella attesa, `url_pagina` la pagina da cui installare a mano
    non_riuscito: bool = False


class UpdateStatusView(BaseModel):
    """Dove sta l'installazione dell'aggiornamento (byte, non percentuali)."""

    fase: str  # fermo, scarica, verifica, installa, riavvio, errore
    scaricati: int
    totale: int
    messaggio: str  # in italiano, pieno solo con `errore`
