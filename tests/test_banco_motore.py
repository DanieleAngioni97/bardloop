"""Il banco del motore: parti pure (senza Pd né PipeWire) e una prova breve con Pd `-nosound`."""

from __future__ import annotations

import asyncio
import json
import sys
import wave
from pathlib import Path

import pytest

from lettore.engine import process
from scripts import banco_motore as bench

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="banco di misura: solo Linux (/proc, PipeWire, resource)"
)

PD = Path("/usr/bin/pd")
PATCH = Path("/work/engine/motore.pd")

STATUS = """\
Name:\tpd
VmPeak:\t  900000 kB
VmHWM:\t  123456 kB
VmRSS:\t  100000 kB
VmData:\t  500000 kB
Threads:\t3
"""

MEMINFO = """\
MemTotal:       16000000 kB
MemFree:          500000 kB
MemAvailable:    3000000 kB
Buffers:           10000 kB
"""

# `pw-link -l`: ogni collegamento compare due volte, una per capo
LINKS_ONLY_SINK = """\
bardloop_muto:playback_FL
  |<- ALSA plug-in [pd]:out_FL
bardloop_muto:playback_FR
  |<- ALSA plug-in [pd]:out_FR
bluez_output.EC_46_54_AC_5A_1B.1:playback_FL
  |<- Google Chrome:output_FL
Google Chrome:output_FL
  |-> bluez_output.EC_46_54_AC_5A_1B.1:playback_FL
ALSA plug-in [pd]:out_FL
  |-> bardloop_muto:playback_FL
ALSA plug-in [pd]:out_FR
  |-> bardloop_muto:playback_FR
"""

LINKS_ALSO_HEADPHONES = (
    LINKS_ONLY_SINK
    + """\
bluez_output.EC_46_54_AC_5A_1B.1:playback_FR
  |<- ALSA plug-in [pd]:out_FR
"""
)

LINKS_PD_UNLINKED = """\
bardloop_muto:playback_FL
  |<- Google Chrome:output_FL
Google Chrome:output_FL
  |-> bardloop_muto:playback_FL
ALSA plug-in [pd]:out_FL
ALSA plug-in [pd]:out_FR
"""


def pw_dump(pid: int) -> str:
    return json.dumps(
        [
            {"id": 1, "type": "PipeWire:Interface:Core", "info": {}},
            {
                "id": 50,
                "type": "PipeWire:Interface:Node",
                "info": {
                    "props": {
                        "node.name": "ALSA plug-in [pd]",
                        "application.process.id": pid,
                    }
                },
            },
            {
                "id": 51,
                "type": "PipeWire:Interface:Node",
                "info": {"props": {"node.name": "Google Chrome", "application.process.id": 77}},
            },
            {"id": 52, "type": "PipeWire:Interface:Port", "info": {"props": {}}},
        ]
    )


def pw_dump_alsa_plugin(pid: int) -> str:
    """Com'è davvero il plugin ALSA di PipeWire 1.6: il pid sta sul Client, il Node ha solo
    `client.id` (visto con `pw-dump` e Pd 0.57 il 2026-12-07)."""
    return json.dumps(
        [
            {
                "id": 94,
                "type": "PipeWire:Interface:Client",
                "info": {
                    "props": {
                        "application.process.id": pid,
                        "node.name": "alsa_playback.pd",
                    }
                },
            },
            {
                "id": 95,
                "type": "PipeWire:Interface:Node",
                "info": {
                    "props": {
                        "client.id": 94,
                        "node.name": "alsa_playback.pd",
                        "node.description": "ALSA Playback [pd]",
                    }
                },
            },
            {
                "id": 30,
                "type": "PipeWire:Interface:Client",
                "info": {"props": {"application.process.id": 77}},
            },
            {
                "id": 31,
                "type": "PipeWire:Interface:Node",
                "info": {"props": {"client.id": 30, "node.name": "Google Chrome"}},
            },
        ]
    )


def test_pd_node_names_follows_the_client_of_the_process() -> None:
    dump = pw_dump_alsa_plugin(4321)
    assert bench.pd_node_names(dump, 4321) == {"alsa_playback.pd", "ALSA Playback [pd]"}
    assert bench.pd_node_names(dump, 9999) == set()


def test_parse_proc_status_reads_rss_and_hwm_in_kb() -> None:
    memory = bench.parse_proc_status(STATUS)

    assert memory == bench.ProcMemory(rss_kb=100000, hwm_kb=123456)
    assert memory.rss_mb == pytest.approx(97.66, abs=0.01)


def test_parse_proc_status_without_vm_fields_raises() -> None:
    with pytest.raises(ValueError, match="VmRSS"):
        bench.parse_proc_status("Name:\tpd\nState:\tZ (zombie)\n")


def test_read_proc_memory_of_this_process_is_positive() -> None:
    import os

    memory = bench.read_proc_memory(os.getpid())

    assert 0 < memory.rss_kb <= memory.hwm_kb


def test_available_ram_is_read_from_meminfo() -> None:
    assert bench.parse_mem_available_kb(MEMINFO) == 3000000


def test_require_free_ram_refuses_below_the_minimum() -> None:
    bench.require_free_ram(2048, MEMINFO)  # 2929 MB disponibili
    with pytest.raises(bench.NotEnoughRam, match="4096"):
        bench.require_free_ram(4096, MEMINFO)


def test_parse_pw_links_lists_each_link_once() -> None:
    links = bench.parse_pw_links(LINKS_ONLY_SINK)

    assert set(links) == {
        bench.Link("ALSA plug-in [pd]:out_FL", "bardloop_muto:playback_FL"),
        bench.Link("ALSA plug-in [pd]:out_FR", "bardloop_muto:playback_FR"),
        bench.Link("Google Chrome:output_FL", "bluez_output.EC_46_54_AC_5A_1B.1:playback_FL"),
    }
    assert len(links) == 3


def test_parse_pw_links_accepts_ids_of_the_verbose_listing() -> None:
    text = (
        "  81 bluez_output.x:playback_FL\n"
        "  92   |<-   93 Google Chrome:output_FL\n"
        "  93 Google Chrome:output_FL\n"
        "  92   |->   81 bluez_output.x:playback_FL\n"
    )

    assert bench.parse_pw_links(text) == [
        bench.Link("Google Chrome:output_FL", "bluez_output.x:playback_FL")
    ]


def test_pd_node_names_picks_the_nodes_of_that_process() -> None:
    assert bench.pd_node_names(pw_dump(4321), 4321) == {"ALSA plug-in [pd]"}
    assert bench.pd_node_names(pw_dump(4321), 9999) == set()


def test_guard_accepts_pd_linked_only_to_the_null_sink() -> None:
    links = bench.parse_pw_links(LINKS_ONLY_SINK)

    bench.check_guard(links, {"ALSA plug-in [pd]"}, "bardloop_muto")


def test_guard_refuses_pd_linked_also_to_the_headphones() -> None:
    links = bench.parse_pw_links(LINKS_ALSO_HEADPHONES)

    with pytest.raises(bench.GuardViolation, match="bluez_output"):
        bench.check_guard(links, {"ALSA plug-in [pd]"}, "bardloop_muto")


def test_guard_refuses_pd_linked_to_nothing() -> None:
    links = bench.parse_pw_links(LINKS_PD_UNLINKED)

    with pytest.raises(bench.GuardNotReady):
        bench.check_guard(links, {"ALSA plug-in [pd]"}, "bardloop_muto")


def test_guard_refuses_when_pd_has_no_node() -> None:
    links = bench.parse_pw_links(LINKS_ONLY_SINK)

    with pytest.raises(bench.GuardNotReady):
        bench.check_guard(links, set(), "bardloop_muto")


def test_guard_errors_are_all_guard_errors() -> None:
    assert issubclass(bench.GuardViolation, bench.GuardError)
    assert issubclass(bench.GuardNotReady, bench.GuardError)


def test_guard_verify_fails_closed_when_the_tools_do_not_answer() -> None:
    def broken(args: list[str]) -> str:
        raise OSError("pw-link non c'è")

    guard = bench.PipewireGuard(pid=4321, sink="bardloop_muto", run=broken)

    with pytest.raises(bench.GuardError, match="verificare"):
        guard.verify()


def test_guard_verify_passes_with_the_tools_output() -> None:
    def tools(args: list[str]) -> str:
        return LINKS_ONLY_SINK if args[0] == "pw-link" else pw_dump(4321)

    bench.PipewireGuard(pid=4321, sink="bardloop_muto", run=tools).verify()


def test_guard_watch_kills_pd_and_remembers_the_error_when_links_change() -> None:
    state = {"links": LINKS_ONLY_SINK}
    killed: list[int] = []

    def tools(args: list[str]) -> str:
        return state["links"] if args[0] == "pw-link" else pw_dump(4321)

    guard = bench.PipewireGuard(
        pid=4321, sink="bardloop_muto", run=tools, interval=0.01, kill=killed.append
    )
    guard.start_watch()
    state["links"] = LINKS_ALSO_HEADPHONES
    guard.tripped.wait(timeout=5)
    guard.stop_watch()

    assert killed == [4321]
    assert isinstance(guard.error, bench.GuardViolation)
    with pytest.raises(bench.GuardViolation):
        guard.raise_if_tripped()


def test_memory_command_line_has_nosound_and_no_audio_device() -> None:
    line = bench.pd_command("memoria", PD, 3010, PATCH, rate=48000)

    assert "-nosound" in line
    assert "-noaudio" not in line
    assert "-audiooutdev" not in line
    assert "-alsa" not in line
    assert line[-3:] == ["-send", "motore-porta 3010", str(PATCH)]
    assert line[line.index("-r") + 1] == "48000"


def test_audio_command_line_targets_the_pipewire_alsa_device_by_number() -> None:
    line = bench.pd_command("audio", PD, 3010, PATCH, rate=48000, audiobuf_ms=80, output=5)

    assert "-nosound" not in line and "-noaudio" not in line
    assert line[line.index("-alsaadd") + 1] == "pipewire"
    assert line[line.index("-audiooutdev") + 1] == "5"
    assert line[line.index("-audiobuf") + 1] == "80"
    assert "-noprefs" in line
    assert "-noadc" in line


def test_audio_command_line_refuses_a_missing_output() -> None:
    with pytest.raises(ValueError, match="uscita"):
        bench.pd_command("audio", PD, 3010, PATCH, rate=48000, audiobuf_ms=25, output=None)


def test_pipewire_environment_points_the_stream_at_the_null_sink() -> None:
    env = bench.pipewire_target_env("bardloop_muto")

    assert env["PIPEWIRE_NODE"] == "bardloop_muto"
    assert "node.dont-reconnect=true" in env["PIPEWIRE_PROPS"]


def test_plan_durations_parses_sorts_and_removes_duplicates() -> None:
    assert bench.plan_durations("12, 3,6,3,0.5") == [0.5, 3.0, 6.0, 12.0]


@pytest.mark.parametrize("text", ["", " , ", "3,x", "0", "-2", "nan", "inf"])
def test_plan_durations_rejects_bad_input(text: str) -> None:
    with pytest.raises(ValueError):
        bench.plan_durations(text)


def test_plan_wavs_has_each_length_once_with_long_and_short_tracks() -> None:
    specs = bench.plan_wavs([3.0, 12.0], long_minutes=12.0, short_seconds=20, rate=48000)

    assert [s.seconds for s in specs] == [20, 180, 720]
    assert specs[2].frames == 720 * 48000
    assert specs[2].minutes == 12.0
    assert specs[0].name == "tono-48000-20s.wav"


def test_ensure_wav_writes_a_16_bit_stereo_file_of_the_right_length(tmp_path: Path) -> None:
    spec = bench.WavSpec(seconds=3, rate=48000)

    path = bench.ensure_wav(spec, tmp_path)

    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (2, 2, 48000)
        assert w.getnframes() == 3 * 48000
    assert not list(tmp_path.glob("*.part"))


def test_ensure_wav_keeps_a_good_file_and_rewrites_a_truncated_one(tmp_path: Path) -> None:
    spec = bench.WavSpec(seconds=2, rate=48000)
    path = bench.ensure_wav(spec, tmp_path)
    stamp = path.stat().st_mtime_ns

    assert bench.ensure_wav(spec, tmp_path) == path
    assert path.stat().st_mtime_ns == stamp

    path.write_bytes(path.read_bytes()[:1000])
    bench.ensure_wav(spec, tmp_path)
    with wave.open(str(path)) as w:
        assert w.getnframes() == 2 * 48000


def test_default_wav_dir_is_in_the_home_cache_never_in_tmp() -> None:
    assert Path.home() / ".cache" / "bardloop-bench" / "wav" == bench.WAV_DIR
    assert not str(bench.WAV_DIR).startswith("/tmp")


class FakeRunner:
    """`pactl` finto: tiene i moduli caricati e il sink predefinito."""

    def __init__(self, default: str | None, steals_default: bool, existing: str = "") -> None:
        self.default = default
        self.steals_default = steals_default
        self.calls: list[list[str]] = []
        self.sinks = existing

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if args[1] == "get-default-sink":
            return f"{self.default}\n" if self.default else "\n"
        if args[1] == "load-module":
            self.sinks += "7\tbardloop_muto\tPipeWire\n"
            if self.steals_default:
                self.default = "bardloop_muto"
            return "42\n"
        if args[1] == "list":
            return self.sinks
        if args[1] == "set-default-sink":
            self.default = args[2]
        if args[1] == "unload-module":
            self.sinks = ""
        return ""


def test_null_sink_is_created_and_removed_and_default_untouched() -> None:
    runner = FakeRunner("cuffie", steals_default=False)

    with bench.NullSink(runner) as sink:
        assert sink.name == "bardloop_muto"
        assert ["pactl", "unload-module", "42"] not in runner.calls

    assert ["pactl", "unload-module", "42"] in runner.calls
    assert not any(call[1] == "set-default-sink" for call in runner.calls)
    load = next(call for call in runner.calls if call[1] == "load-module")
    assert load[:3] == ["pactl", "load-module", "module-null-sink"]
    assert "sink_name=bardloop_muto" in load


def test_null_sink_restores_the_previous_default_when_the_module_takes_it() -> None:
    runner = FakeRunner("cuffie", steals_default=True)

    with bench.NullSink(runner):
        assert runner.default == "cuffie"

    assert runner.default == "cuffie"


def test_null_sink_is_removed_even_when_the_body_fails() -> None:
    runner = FakeRunner("cuffie", steals_default=False)

    with pytest.raises(RuntimeError, match="boom"), bench.NullSink(runner):
        raise RuntimeError("boom")

    assert ["pactl", "unload-module", "42"] in runner.calls


def test_null_sink_is_removed_on_sigterm_style_exit() -> None:
    runner = FakeRunner("cuffie", steals_default=False)

    with pytest.raises(SystemExit), bench.NullSink(runner):
        raise SystemExit(143)

    assert ["pactl", "unload-module", "42"] in runner.calls


def test_null_sink_refuses_when_a_sink_with_that_name_already_exists() -> None:
    runner = FakeRunner("cuffie", steals_default=False, existing="3\tbardloop_muto\tPipeWire\n")

    with pytest.raises(bench.SinkError, match="bardloop_muto"), bench.NullSink(runner):
        pytest.fail("il corpo non deve partire")

    assert not any(call[1] == "load-module" for call in runner.calls)


def test_null_sink_removes_the_module_if_the_sink_does_not_show_up_by_that_name() -> None:
    class Renamed(FakeRunner):
        def __call__(self, args: list[str]) -> str:
            out = super().__call__(args)
            if args[1] == "load-module":
                self.sinks = "7\tbardloop_muto.1\tPipeWire\n"  # il server l'ha rinominato
            return out

    runner = Renamed("cuffie", steals_default=False)

    with pytest.raises(bench.SinkError), bench.NullSink(runner):
        pytest.fail("il corpo non deve partire")

    assert ["pactl", "unload-module", "42"] in runner.calls


def test_exit_on_signals_turns_sigterm_into_system_exit() -> None:
    import os
    import signal

    with pytest.raises(SystemExit) as caught, bench.exit_on_signals():
        os.kill(os.getpid(), signal.SIGTERM)
    assert caught.value.code == 128 + signal.SIGTERM


def test_format_memory_table_has_a_row_per_measure() -> None:
    row = bench.MemoryRow("singolo", 0, 12.0, 720, 5000, 10000, 12000, 300000, 310000)

    text = bench.format_memory_table([row])

    assert text.splitlines()[0].startswith("| scenario")
    assert "singolo" in text.splitlines()[-1]
    assert "12" in text.splitlines()[-1]


def test_write_csv_has_the_fields_of_the_rows_it_gets(tmp_path: Path) -> None:
    memory = bench.MemoryRow("singolo", 0, 1.0, 2880000, 61.0, 10, 11, 12, 13)
    audio = bench.AudioRow(48000, 25, 0, 5.0, 0, 0, 0, 0.0, 0, "")

    bench.write_csv([memory], tmp_path / "memoria.csv")
    bench.write_csv([audio], tmp_path / "audio.csv")

    memory_lines = (tmp_path / "memoria.csv").read_text().splitlines()
    assert memory_lines[0].split(",")[:3] == ["scenario", "deck", "minutes"]
    assert memory_lines[1].startswith("singolo,0,1.0,2880000")
    assert (tmp_path / "audio.csv").read_text().splitlines()[0].startswith("rate,buffer_ms,load")


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="usa /proc")
def test_run_memory_with_a_short_wav_loads_on_both_decks_with_pd_nosound(tmp_path: Path) -> None:
    pd = process.find_pd()
    if pd is None:
        pytest.skip("Pd vanilla non installato")
    plan = bench.MemoryPlan(durations_min=[0.05], long_minutes=0.05, short_seconds=1)

    rows = asyncio.run(
        bench.run_memory(pd, tmp_path, plan, rate=48000, timeout=60.0, patch=process.DEFAULT_PATCH)
    )

    assert [(r.scenario, r.deck) for r in rows] == [
        ("singolo", 0),
        ("dopo-corto", 0),
        ("due-deck", 0),
        ("due-deck", 1),
    ]
    assert all(r.load_ms > 0 and r.hwm_after_kb >= r.rss_after_kb > 0 for r in rows)
    assert rows[0].frames == 3 * 48000
    assert rows[1].frames == 48000


def test_plan_chunk_sizes_sorts_descending_without_duplicates() -> None:
    assert bench.plan_chunk_sizes("24000, 96000,48000,96000") == [96000, 48000, 24000]


@pytest.mark.parametrize("text", ["", " , ", "0", "-5", "x", "1.5"])
def test_plan_chunk_sizes_rejects_empty_non_positive_or_non_integer(text: str) -> None:
    with pytest.raises(ValueError):
        bench.plan_chunk_sizes(text)


def test_piece_slots_is_the_number_of_whole_pieces_in_the_file() -> None:
    assert bench.piece_slots(1_440_000, 96000) == 15
    assert bench.piece_slots(1_440_000, 24000) == 60
    with pytest.raises(ValueError, match="pezzo"):
        bench.piece_slots(1000, 96000)


def test_piece_stats_uses_the_nearest_rank_percentile() -> None:
    stats = bench.piece_stats([float(n) for n in range(1, 101)])

    assert stats == bench.PieceStats(count=100, median_ms=50.5, p95_ms=95.0, max_ms=100.0)


def test_piece_stats_of_one_value_is_that_value_and_of_none_raises() -> None:
    assert bench.piece_stats([2.5]) == bench.PieceStats(1, 2.5, 2.5, 2.5)
    with pytest.raises(ValueError, match="nessun"):
        bench.piece_stats([])


PIECE_LOG = """\
Pd-0.57.0 ("")
pezzo: 9.5 0
audio I/O stopped
pezzo: 4.25 1
pezzo: 3.5 2
pezzo: 3.75 3
soundfiler: ignored
"""


def test_parse_piece_times_drops_the_warmup_pieces_and_keeps_the_order() -> None:
    assert bench.parse_piece_times(PIECE_LOG, warmup=1) == [4.25, 3.5, 3.75]
    assert bench.parse_piece_times(PIECE_LOG, warmup=3) == [3.75]
    assert bench.parse_piece_times("niente\n", warmup=0) == []


def test_piece_patch_repeats_the_piece_schema_with_the_given_sizes() -> None:
    wav = Path("/home/x/.cache/bardloop-bench/wav/tono-48000-30s.wav")

    text = bench.piece_patch(wav, k=24000, slots=60, total=110)

    assert "table tL 24000;" in text and "table tR 24000;" in text
    assert "table L 1440000;" in text and "table R 1440000;" in text
    assert "mod 60;" in text and "* 24000;" in text and "moses 110;" in text
    assert f"read -skip \\$1 {wav} tL tR;" in text
    assert "realtime;" in text and "array get tL 0;" in text and "array set R;" in text


@pytest.mark.parametrize("name", ["con spazio.wav", "a;b.wav", "a,b.wav", "a$b.wav"])
def test_piece_patch_refuses_paths_a_pd_message_would_break(name: str) -> None:
    with pytest.raises(ValueError, match="percorso"):
        bench.piece_patch(Path("/x") / name, k=1000, slots=2, total=3)


def test_piece_command_runs_pd_without_audio_and_without_prefs() -> None:
    line = bench.piece_command(PD, Path("/work/p.pd"), 48000)

    assert line[0] == str(PD)
    assert "-nosound" in line and "-nogui" in line and "-noprefs" in line
    assert "-noaudio" not in line and "-batch" not in line  # tempo reale, non logico
    assert "-nrt" in line  # un thread SCHED_FIFO sfugge a CPUQuota: la prova non misurerebbe nulla
    assert line[-1] == "/work/p.pd"
    assert line[line.index("-r") + 1] == "48000"


def test_format_piece_table_has_a_row_per_chunk_size() -> None:
    rows = [
        bench.PieceRow("cpu25", 96000, 50, 4.0, 5.5, 7.25),
        bench.PieceRow("cpu25", 24000, 50, 1.0, 1.5, 2.0),
    ]

    lines = bench.format_piece_table(rows).splitlines()

    assert lines[0].startswith("| quota | K")
    assert "| cpu25 | 96000 | 50 | 4.00 | 5.50 | 7.25 |" in lines[2]
    assert "24000" in lines[3]


def test_write_csv_accepts_piece_rows(tmp_path: Path) -> None:
    bench.write_csv([bench.PieceRow("cpu25", 96000, 50, 4.0, 5.5, 7.25)], tmp_path / "pezzo.csv")

    lines = (tmp_path / "pezzo.csv").read_text().splitlines()
    assert lines[0] == "label,k,pieces,median_ms,p95_ms,max_ms"
    assert lines[1] == "cpu25,96000,50,4.0,5.5,7.25"


def test_parse_args_pezzo_has_the_three_chunk_sizes_and_fifty_pieces() -> None:
    args = bench.parse_args(["pezzo"])

    assert args.mode == "pezzo"
    assert args.pezzi_k == [96000, 48000, 24000]
    assert args.pezzi == 50
    assert args.riscaldamento is None


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="usa /proc")
def test_run_pieces_with_a_short_wav_measures_each_piece_in_real_time(tmp_path: Path) -> None:
    pd = process.find_pd()
    if pd is None:
        pytest.skip("Pd vanilla non installato")
    wav = bench.ensure_wav(bench.WavSpec(1, 48000), tmp_path)

    times = bench.run_pieces(pd, wav, tmp_path, k=4800, pieces=3, warmup=2, rate=48000)

    assert len(times) == 3
    assert all(0 < ms < 1000 for ms in times)


# ---------------------------------------------------------------- scenari di controllo


def test_plan_scenarios_defaults_keep_the_order_and_drop_duplicates() -> None:
    assert bench.plan_scenarios("carica") == ["carica"]
    assert bench.plan_scenarios("tono, suona,tono,carica") == ["tono", "suona", "carica"]


@pytest.mark.parametrize("text", ["", "carica,vola", "TONO"])
def test_plan_scenarios_rejects_empty_and_unknown_names(text: str) -> None:
    with pytest.raises(ValueError, match="scenari"):
        bench.plan_scenarios(text)


def test_audio_command_line_has_no_nrt_unless_asked() -> None:
    plain = bench.pd_command("audio", PD, 3010, PATCH, rate=48000, audiobuf_ms=25, output=5)
    nrt = bench.pd_command("audio", PD, 3010, PATCH, rate=48000, audiobuf_ms=25, output=5, nrt=True)

    assert "-nrt" not in plain
    assert "-nrt" in nrt
    assert [arg for arg in nrt if arg != "-nrt"] == plain


def test_bench_config_passes_nrt_to_the_audio_command_line() -> None:
    config = bench.BenchConfig(pd_path=PD, no_audio=False, patch=PATCH, nrt=True)

    assert "-nrt" in config.command_line(PD, 3010, output=5)
    assert "-nrt" not in bench.BenchConfig(pd_path=PD, patch=PATCH).command_line(PD, 3010, output=5)


def test_generator_command_plays_raw_stereo_from_stdin_only_to_the_named_sink() -> None:
    line = bench.generator_command("bardloop_muto", 48000, 25)

    assert line[0] == "pw-cat" and "-p" in line
    assert line[line.index("--target") + 1] == "bardloop_muto"
    assert "--raw" in line and line[-1] == "-"
    assert line[line.index("--latency") + 1] == "25ms"
    assert line[line.index("--rate") + 1] == "48000"
    assert line[line.index("--channels") + 1] == "2"
    props = line[line.index("-P") + 1]
    assert "node.dont-fallback=true" in props and "node.dont-reconnect=true" in props


def test_tone_block_is_whole_periods_of_the_bench_sine_and_analyses_clean() -> None:
    import numpy as np

    from tests.engine.glitches import analyse

    raw = bench.tone_block(48000, 5)
    samples = np.frombuffer(raw, dtype="<i2").reshape(-1, 2)

    assert len(raw) == 5 * 48000 * 4
    assert (samples[:, 0] == samples[:, 1]).all()
    assert abs(int(samples[:, 0].max()) - round(bench.AMPLITUDE * 32767)) <= 1
    result = analyse(samples[:, 0].astype(np.float64) / 32768, 48000)
    assert result.events == 0


class FakeStdin:
    def __init__(self) -> None:
        self.writes: list[bytes] = []
        self.closed = False

    def write(self, data: bytes) -> int:
        assert not self.closed
        self.writes.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class FakeGenerator:
    """Un `pw-cat` finto: il pid e lo stdin dove si vede cosa gli arriva."""

    pid = 5150

    def __init__(self, line: list[str], **kwargs: object) -> None:
        self.line = line
        self.stdin = FakeStdin()
        self.signals: list[int] = []

    def poll(self) -> int | None:
        return None

    def send_signal(self, number: int) -> None:
        self.signals.append(number)

    def wait(self, timeout: float | None = None) -> int:
        return 0

    def kill(self) -> None:
        self.signals.append(9)


def generator_tools(links: str) -> object:
    dump = pw_dump(FakeGenerator.pid).replace("ALSA plug-in [pd]", "bardloop_tono")

    def run(args: list[str]) -> str:
        return links if args[0] == "pw-link" else dump

    return run


LINKS_GENERATOR_ONLY_SINK = LINKS_ONLY_SINK.replace("ALSA plug-in [pd]", "bardloop_tono")
LINKS_GENERATOR_ALSO_HEADPHONES = LINKS_ALSO_HEADPHONES.replace(
    "ALSA plug-in [pd]", "bardloop_tono"
)


def make_generator(
    links: str, killed: list[int]
) -> tuple[bench.ToneGenerator, list[FakeGenerator]]:
    made: list[FakeGenerator] = []

    def popen(line: list[str], **kwargs: object) -> FakeGenerator:
        made.append(FakeGenerator(line, **kwargs))
        return made[-1]

    clock = {"now": 0.0}

    def sleep(seconds: float) -> None:
        clock["now"] += seconds

    generator = bench.ToneGenerator(
        "bardloop_muto",
        48000,
        25,
        popen=popen,
        run=generator_tools(links),
        kill=killed.append,
        clock=lambda: clock["now"],
        sleep=sleep,
        interval=3600,
    )
    return generator, made


def test_guard_works_for_any_pid_and_names_what_it_guards() -> None:
    guard = bench.PipewireGuard(
        pid=FakeGenerator.pid,
        sink="bardloop_muto",
        run=generator_tools(LINKS_GENERATOR_ALSO_HEADPHONES),
        label="il generatore",
    )
    with pytest.raises(bench.GuardViolation, match="il generatore"):
        guard.verify()


def test_generator_emits_only_silence_and_dies_when_the_guard_fails() -> None:
    killed: list[int] = []
    generator, made = make_generator(LINKS_GENERATOR_ALSO_HEADPHONES, killed)

    with pytest.raises(bench.GuardViolation):
        generator.start(ready_timeout=1.0)

    assert killed == [FakeGenerator.pid]
    assert set(b"".join(made[0].stdin.writes)) <= {0}
    with pytest.raises(bench.GuardError):
        generator.play(1.0)
    assert set(b"".join(made[0].stdin.writes)) <= {0}


def test_generator_refuses_to_play_before_start_verified_the_guard() -> None:
    generator, made = make_generator(LINKS_GENERATOR_ONLY_SINK, [])

    with pytest.raises(bench.GuardError, match="guardia"):
        generator.play(1.0)

    assert made == []


def test_generator_plays_the_tone_only_after_a_verified_start_and_then_closes_stdin() -> None:
    generator, made = make_generator(LINKS_GENERATOR_ONLY_SINK, [])

    generator.start(ready_timeout=1.0)
    silence = len(b"".join(made[0].stdin.writes))
    assert set(b"".join(made[0].stdin.writes)) <= {0}
    generator.play(3.0)

    written = b"".join(made[0].stdin.writes)
    assert len(written) - silence == 3 * 48000 * 4
    assert set(written[silence:]) != {0}
    assert made[0].stdin.closed
    generator.stop()


def test_generator_stops_feeding_when_the_guard_trips_in_the_middle() -> None:
    generator, made = make_generator(LINKS_GENERATOR_ONLY_SINK, [])
    generator.start(ready_timeout=1.0)
    assert generator.guard is not None
    generator.guard.error = bench.GuardViolation("collegato anche alle cuffie")
    generator.guard.tripped.set()

    with pytest.raises(bench.GuardViolation):
        generator.play(3.0)

    assert len(b"".join(made[0].stdin.writes)) < 3 * 48000 * 4
    generator.stop()


def test_load_command_is_a_plain_worker_inside_the_scope_and_its_own_scope_outside() -> None:
    inside = bench.load_command(outside=False)
    outside = bench.load_command(outside=True)

    assert inside[0] == sys.executable and inside[1] == "-c"
    assert outside[:3] == ["systemd-run", "--user", "--scope"]
    assert "CPUQuota" not in " ".join(outside)
    assert outside[-3:] == inside


CPU_STAT = """\
usage_usec 1000000
user_usec 900000
system_usec 100000
nr_periods 200
nr_throttled 40
throttled_usec 2500000
nr_bursts 0
burst_usec 0
"""


def test_parse_cpu_stat_reads_the_throttling_counters() -> None:
    stat = bench.parse_cpu_stat(CPU_STAT)

    assert stat.periods == 200
    assert stat.throttled == 40
    assert stat.throttled_ms == 2500.0
    assert bench.parse_cpu_stat("usage_usec 5\n").throttled == 0


def test_cpu_stat_path_follows_the_cgroup_of_the_process() -> None:
    text = "0::/user.slice/user-1000.slice/user@1000.service/app.slice/run-r1.scope\n"

    assert bench.cpu_stat_path(text) == Path(
        "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/run-r1.scope/cpu.stat"
    )
    assert bench.cpu_stat_path("1:name=systemd:/x\n") is None


def test_parse_args_audio_has_the_control_scenarios_and_options() -> None:
    default = bench.parse_args(["audio"])
    args = bench.parse_args(
        ["audio", "--scenari", "suona,tono", "--nrt", "--carico-fuori", "--tieni-registrazioni"]
    )

    assert default.scenari == ["carica"]
    assert not default.nrt and not default.carico_fuori and not default.tieni_registrazioni
    assert args.scenari == ["suona", "tono"]
    assert args.nrt and args.carico_fuori and args.tieni_registrazioni


def test_audio_row_has_the_scenario_and_the_controls_in_table_and_csv(tmp_path: Path) -> None:
    row = bench.AudioRow(
        48000, 25, 2, 0.0, 3, 0, 3, 0.0, 0, "", scenario="tono", nrt=True, outside=True
    )

    bench.write_csv([row], tmp_path / "audio.csv")

    header = (tmp_path / "audio.csv").read_text().splitlines()[0].split(",")
    assert header[:3] == ["rate", "buffer_ms", "load"]
    assert {"scenario", "nrt", "outside", "throttled_ms"} <= set(header)
    table = bench.format_audio_table([row]).splitlines()
    assert "scenario" in table[0] and "tono" in table[-1]


class SilentSession:
    """Una sessione finta: ricorda i deck caricati e i comandi mandati."""

    def __init__(self) -> None:
        self.sent: list[object] = []
        self.loaded: list[int] = []
        self.engine = self

    async def send(self, *commands: object) -> None:
        self.sent.extend(commands)

    async def load(self, deck: int, path: Path, timeout: float) -> tuple[float, None]:
        self.loaded.append(deck)
        return 7.0, None


@pytest.fixture
def fast_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_sleep(seconds: float) -> None:
        return None

    monkeypatch.setattr(bench, "TONE_LEAD_S", 0.0)
    monkeypatch.setattr(bench.asyncio, "sleep", no_sleep)


def test_play_scenario_carica_loads_the_long_track_on_deck_one(fast_clock: None) -> None:
    session = SilentSession()
    spec = bench.AudioSpec(48000, 25, 0, 0.01)

    load_ms = asyncio.run(bench.play_scenario(session, spec, Path("t.wav"), Path("l.wav"), 1.0))

    assert session.loaded == [0, 1]
    assert load_ms == 7.0


def test_play_scenario_suona_plays_deck_zero_and_never_loads_deck_one(fast_clock: None) -> None:
    session = SilentSession()
    spec = bench.AudioSpec(48000, 25, 0, 0.01, scenario="suona")

    load_ms = asyncio.run(bench.play_scenario(session, spec, Path("t.wav"), Path("l.wav"), 1.0))

    assert session.loaded == [0]
    assert load_ms == 0.0
    assert any(type(c).__name__ == "Play" for c in session.sent)


def write_recording(path: Path, samples: bytes, rate: int = 48000) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(samples)


def test_analyse_recording_deletes_the_wav_unless_asked_to_keep_it(tmp_path: Path) -> None:
    spec = bench.AudioSpec(48000, 25, 0, 5.0, scenario="tono")
    kept = tmp_path / "tenuta.wav"
    gone = tmp_path / "cancellata.wav"
    for path in (kept, gone):
        write_recording(path, bench.tone_block(48000, 5))

    row = bench.analyse_recording(spec, gone, tmp_path, 0.0, 0)
    bench.analyse_recording(spec, kept, tmp_path, 0.0, 0, keep=True)

    assert (row.scenario, row.events, row.jump_max_pct) == ("tono", 0, None)
    assert not gone.exists()
    assert kept.exists()


def test_analyse_recording_reports_the_strength_of_the_jumps(tmp_path: Path) -> None:
    import numpy as np

    raw = np.frombuffer(bench.tone_block(48000, 5), dtype="<i2").copy().reshape(-1, 2)
    raw[100000:100010] = 0  # un buco di 10 campioni
    raw[150000:] = np.roll(raw[150000:], 7, axis=0)  # un salto di fase
    path = tmp_path / "rotta.wav"
    write_recording(path, raw.tobytes())

    row = bench.analyse_recording(bench.AudioSpec(48000, 25, 0, 5.0), path, tmp_path, 0.0, 0)

    assert row.gaps == 1
    assert row.jumps and row.jumps >= 1
    assert row.jump_max_pct is not None and row.jump_max_pct >= (row.jump_median_pct or 0) > 2


def test_sched_policies_names_the_policy_of_the_threads_of_a_process() -> None:
    import os

    names = bench.sched_policies(os.getpid()).split("+")

    assert "SCHED_OTHER" in names
    assert all(name.startswith("SCHED_") for name in names)  # niente flag grezzi come 1073741824
    assert bench.sched_policies(2**22 + 1) == ""


def test_policy_name_ignores_the_reset_on_fork_flag() -> None:
    import os

    flag = os.SCHED_RESET_ON_FORK

    assert bench.policy_name(os.SCHED_FIFO | flag) == "SCHED_FIFO"
    assert bench.policy_name(os.SCHED_OTHER) == "SCHED_OTHER"
    assert bench.policy_name(99) == "99"


def test_audio_spec_tag_tells_every_control_apart() -> None:
    plain = bench.AudioSpec(48000, 25, 2, 20.0)
    controls = bench.AudioSpec(48000, 25, 2, 20.0, scenario="suona", nrt=True, outside=True)

    assert plain.tag == "carica-48000-25ms-carico2"
    assert controls.tag == "suona-48000-25ms-carico2-nrt-fuori"
