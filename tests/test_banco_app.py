"""Banco dell'app: campionamento da /proc con file finti, aggregazione per fase, ambiente."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

from scripts import banco_app as bench

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="banco di misura: solo Linux (/proc, PipeWire, resource)"
)

CLK_TCK = 100


def write_proc(
    root: Path, pid: int, comm: str, ppid: int, ticks: int, rss_kb: int, cmdline: str = ""
) -> None:
    """Un `/proc/<pid>` finto: `stat` col formato del kernel, `status` con VmRSS e VmHWM."""
    folder = root / str(pid)
    folder.mkdir(parents=True)
    # pid (comm) stato ppid pgrp session tty tpgid flags minflt cminflt majflt cmajflt utime stime
    utime, stime = ticks // 2, ticks - ticks // 2
    (folder / "stat").write_text(
        f"{pid} ({comm}) S {ppid} 1 1 0 -1 4194304 10 0 0 0 {utime} {stime} 0 0 20 0 1 0 5 0 0\n"
    )
    (folder / "status").write_text(f"Name:\t{comm}\nVmHWM:\t{rss_kb + 5} kB\nVmRSS:\t{rss_kb} kB\n")
    (folder / "cmdline").write_bytes(cmdline.replace(" ", "\0").encode() + b"\0")


@pytest.fixture
def fake_proc(tmp_path: Path) -> Path:
    root = tmp_path / "proc"
    write_proc(root, 100, "python", 1, ticks=500, rss_kb=200_000)
    write_proc(root, 101, "pd", 100, ticks=300, rss_kb=460_000, cmdline="pd -nogui -noaudio")
    write_proc(root, 102, "ffmpeg", 100, ticks=40, rss_kb=30_000)
    write_proc(root, 103, "helper", 102, ticks=10, rss_kb=5_000)  # nipote: conta tra gli altri
    write_proc(root, 200, "firefox", 1, ticks=9_999, rss_kb=900_000)  # estraneo all'albero
    (root / "self").mkdir()  # voci non numeriche di /proc
    return root


# --- /proc --------------------------------------------------------------------------------


def test_parse_stat_comm_with_spaces_and_parentheses_reads_later_fields():
    text = "42 (Web Content (x)) S 7 1 1 0 -1 0 0 0 0 0 30 12 0 0 20 0 1 0 5 0 0\n"

    stat = bench.parse_stat(text)

    assert (stat.pid, stat.comm, stat.ppid, stat.ticks) == (42, "Web Content (x)", 7, 42)


def test_read_tree_separates_python_pd_and_others(fake_proc: Path):
    tree = bench.read_tree(fake_proc, root_pid=100)

    assert tree["python"] == bench.Usage(rss_kb=200_000, ticks=500, pids=1)
    assert tree["pd"] == bench.Usage(rss_kb=460_000, ticks=300, pids=1)
    assert tree["altri"] == bench.Usage(rss_kb=35_000, ticks=50, pids=2)


def test_read_tree_process_gone_halfway_is_skipped(fake_proc: Path):
    (fake_proc / "102" / "status").unlink()

    tree = bench.read_tree(fake_proc, root_pid=100)

    assert tree["pd"].pids == 1
    assert tree["altri"].pids == 1  # resta il nipote


def test_read_tree_root_gone_returns_zeros(tmp_path: Path):
    tree = bench.read_tree(tmp_path, root_pid=100)

    assert tree["python"] == bench.Usage(0, 0, 0)


def test_cpu_percent_one_core_full_is_100():
    assert bench.cpu_percent(delta_ticks=50, elapsed_s=0.5, clk_tck=CLK_TCK) == pytest.approx(100.0)


def test_cpu_percent_negative_delta_after_a_child_exits_is_zero():
    assert bench.cpu_percent(delta_ticks=-30, elapsed_s=0.5, clk_tck=CLK_TCK) == 0.0


def test_pd_is_silent_requires_noaudio_flag():
    assert bench.pd_is_silent(b"pd\0-nogui\0-noaudio\0motore.pd\0")
    assert not bench.pd_is_silent(b"pd\0-nogui\0-alsa\0motore.pd\0")
    assert not bench.pd_is_silent(b"")


# --- campionatore -----------------------------------------------------------------------


def test_sampler_step_gives_cpu_from_tick_deltas_and_tags_the_phase(fake_proc: Path):
    now = [10.0]
    sampler = bench.Sampler(100, proc_root=fake_proc, clk_tck=CLK_TCK, clock=lambda: now[0])
    sampler.phase = "riposo"
    assert sampler.step() is None  # il primo giro non ha un precedente

    now[0] = 10.5
    write_proc_update = fake_proc / "101" / "stat"
    write_proc_update.write_text("101 (pd) S 100 1 1 0 -1 0 0 0 0 0 175 175 0 0 20 0 1 0 5 0 0\n")
    sample = sampler.step()

    assert sample is not None
    assert sample.phase == "riposo"
    assert sample.t == 10.5
    assert sample.pd_cpu == pytest.approx(100.0)  # 350 - 300 tick in 0,5 s
    assert sample.py_rss_kb == 200_000
    assert sample.pd_rss_kb == 460_000


# --- aggregazione ------------------------------------------------------------------------


def sample(t: float, phase: str, py_mb: float, pd_mb: float, py_cpu: float, pd_cpu: float):
    return bench.Sample(
        t=t,
        phase=phase,
        py_rss_kb=int(py_mb * 1024),
        pd_rss_kb=int(pd_mb * 1024),
        other_rss_kb=0,
        py_cpu=py_cpu,
        pd_cpu=pd_cpu,
        other_cpu=0.0,
    )


def test_summarize_groups_by_phase_in_order_with_peak_mean_and_duration():
    samples = [
        sample(0.0, "avvio", 100, 450, 80, 0),
        sample(0.5, "avvio", 300, 450, 100, 5),
        sample(1.0, "riposo", 250, 460, 2, 1),
        sample(1.5, "riposo", 260, 470, 4, 3),
        sample(2.0, "avvio", 999, 999, 0, 0),  # una fase ripresa dopo: non cambia l'ordine
    ]

    stats = bench.summarize(samples, interval_s=0.5)

    assert [s.phase for s in stats] == ["avvio", "riposo"]
    avvio, riposo = stats
    assert avvio.py_rss_peak_mb == pytest.approx(999)
    assert riposo.py_rss_peak_mb == pytest.approx(260)
    assert riposo.py_rss_mean_mb == pytest.approx(255)
    assert riposo.pd_rss_peak_mb == pytest.approx(470)
    assert riposo.py_cpu_mean == pytest.approx(3.0)
    assert riposo.py_cpu_peak == pytest.approx(4.0)
    assert riposo.pd_cpu_mean == pytest.approx(2.0)
    assert riposo.duration_s == pytest.approx(1.0)  # due campioni da 0,5 s
    assert riposo.samples == 2


def test_summarize_empty_is_empty():
    assert bench.summarize([], interval_s=0.5) == []


def test_phase_windows_and_assign_phase_put_a_conversion_in_its_phase():
    samples = [
        sample(0.0, "avvio", 1, 1, 0, 0),
        sample(1.0, "avvio", 1, 1, 0, 0),
        sample(2.0, "brano-1", 1, 1, 0, 0),
        sample(3.0, "brano-1", 1, 1, 0, 0),
    ]
    windows = bench.phase_windows(samples)

    assert bench.assign_phase(windows, 0.4) == "avvio"
    assert bench.assign_phase(windows, 1.6) == "brano-1"  # tra due fasi: la successiva
    assert bench.assign_phase(windows, 2.5) == "brano-1"
    assert bench.assign_phase(windows, 99.0) == "brano-1"  # dopo l'ultima: l'ultima


def test_write_csv_samples_and_phases_have_header_and_rows(tmp_path: Path):
    samples = [sample(0.0, "avvio", 100, 450, 80, 0)]
    target = tmp_path / "campioni.csv"

    bench.write_samples_csv(samples, target)

    rows = list(csv.DictReader(target.open()))
    assert rows[0]["fase"] == "avvio"
    assert float(rows[0]["py_rss_mb"]) == pytest.approx(100)
    assert float(rows[0]["pd_rss_mb"]) == pytest.approx(450)


def test_format_table_has_one_line_per_phase_plus_header():
    stats = bench.summarize([sample(0.0, "avvio", 100, 450, 80, 0)], interval_s=0.5)

    lines = bench.format_table(stats).splitlines()

    assert len(lines) == 2
    assert "avvio" in lines[1]


# --- log dell'app ------------------------------------------------------------------------


LOG = """\
1000.100 INFO banco: pronto a partire
1001.000 INFO lettore.api.service: libreria: 122 brani
1030.500 INFO lettore.library.cache: convertito Artista 01/Album 01/b.mp3 \
→ abc123.wav in 12.34 s con Av (1 ins.)
1031.000 WARNING lettore.api.service: conversione anticipata fallita: x
"""


def test_parse_log_finds_start_scan_end_and_conversions():
    parsed = bench.parse_log(LOG)

    assert parsed.start_t == 1000.100
    assert parsed.scan_done_t == 1001.000
    assert parsed.scan_tracks == 122
    assert len(parsed.conversions) == 1
    conversion = parsed.conversions[0]
    assert conversion.t == 1030.5
    assert conversion.label == "Artista 01/Album 01/b.mp3"
    assert conversion.seconds == pytest.approx(12.34)


def test_parse_log_without_markers_has_none():
    parsed = bench.parse_log("noise\n")

    assert parsed.start_t is None
    assert parsed.scan_done_t is None
    assert parsed.conversions == []


# --- ambiente e comando ------------------------------------------------------------------


def test_build_env_points_everything_to_the_test_folders(tmp_path: Path):
    library, data = tmp_path / "libreria", tmp_path / "dati"
    base = {
        "HOME": "/home/utente",
        "PATH": "/usr/bin",
        "LETTORE_LIBRERIA": "/home/utente/Musica",
        "LETTORE_DATI": "/home/utente/dati-veri",
        "LETTORE_MOTORE_PORTA": "9000",
        "XDG_CACHE_HOME": "/home/utente/.cache",
        "XDG_CONFIG_HOME": "/home/utente/.config",
    }

    env = bench.build_env(base, library, data)

    assert env["LETTORE_LIBRERIA"] == str(library)
    assert env["LETTORE_DATI"] == str(data)
    assert env["LETTORE_MOTORE_SENZA_AUDIO"] == "1"
    assert env["LETTORE_AGGIORNAMENTI"] == "0"
    assert env["LETTORE_MOTORE_PORTA"] == "0"
    assert Path(env["XDG_CACHE_HOME"]).is_relative_to(data)
    assert Path(env["XDG_CONFIG_HOME"]).is_relative_to(data)
    assert env["PATH"] == "/usr/bin"
    for key in ("LETTORE_LIBRERIA", "LETTORE_DATI", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
        assert "/home/utente" not in env[key]


def test_build_env_limits_threads_but_keeps_a_value_already_set(tmp_path: Path):
    env = bench.build_env({"OMP_NUM_THREADS": "2"}, tmp_path / "l", tmp_path / "d")

    assert env["OMP_NUM_THREADS"] == "2"
    assert env["OPENBLAS_NUM_THREADS"] == "1"


def test_build_env_makes_the_app_use_only_test_folders(tmp_path: Path, monkeypatch):
    """Con questo ambiente `Paths.from_env` e la cache di piattaforma non escono dalla prova."""
    import platformdirs

    from lettore.config import Paths

    library, data = tmp_path / "libreria", tmp_path / "dati"
    env = bench.build_env({"HOME": str(tmp_path / "casa")}, library, data)
    for key in ("XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(key, env[key])

    settings = Path(platformdirs.user_config_dir("Lettore Adattivo", appauthor=False))
    cache = Path(platformdirs.user_cache_dir("Lettore Adattivo", appauthor=False))
    paths = Paths.from_env(env, settings_file=settings / "impostazioni.json", bundled=False)

    assert paths.library == library
    assert paths.sheets == data / "schede"
    assert settings.is_relative_to(data)
    assert cache.is_relative_to(data)


def test_launch_command_runs_the_asgi_app_with_a_factory_on_the_port():
    command = bench.launch_command(8123)

    assert command[0] == bench.sys.executable
    assert "create_app" in command[2]
    assert "factory=True" in command[2]
    assert "--reload" not in command
    assert command[-1] == "8123"


def test_free_port_returns_a_bindable_port():
    port = bench.free_port()

    assert 1024 < port < 65536


# --- scelta dei brani e pulizia ----------------------------------------------------------


def tracks_of(*minutes: float) -> list[dict]:
    return [{"id": f"t{i}", "durata_s": m * 60} for i, m in enumerate(minutes)]


def test_pick_long_tracks_takes_the_longest_under_the_limit():
    tracks = tracks_of(3, 12, 30, 11, 20, 7, 10)

    picked = bench.pick_long_tracks(tracks, count=3, max_minutes=12)

    assert [t["id"] for t in picked] == ["t1", "t3", "t6"]


def test_pick_long_tracks_too_few_raises():
    with pytest.raises(bench.BenchError):
        bench.pick_long_tracks(tracks_of(3, 4), count=3, max_minutes=12)


def test_clear_dir_removes_only_inside_the_bench_root(tmp_path: Path):
    root = tmp_path / "bench"
    inside = root / "dati-app" / "cache"
    inside.mkdir(parents=True)
    (inside / "x.wav").write_text("x")
    outside = tmp_path / "altro"
    outside.mkdir()

    bench.clear_dir(inside, root)

    assert not inside.exists()
    with pytest.raises(bench.BenchError):
        bench.clear_dir(outside, root)
    with pytest.raises(bench.BenchError):
        bench.clear_dir(root, root)  # la radice stessa no
    assert outside.exists()
