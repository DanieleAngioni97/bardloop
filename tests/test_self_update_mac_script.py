"""Lo script d'appoggio del Mac, eseguito davvero con `sh`.

I comandi di sistema (hdiutil, ditto, codesign, xattr, open) sono finti, messi in testa al PATH:
mai un dmg vero montato, mai un'app vera aperta. Il PID aspettato è quello di un processo già
uscito, così lo script non attende.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from lettore import self_update

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="script sh: solo Mac e Linux")

FAKE_COMMANDS = {
    # `hdiutil attach … -mountpoint M dmg` mette il contenuto del dmg finto in M
    "hdiutil": """
echo "hdiutil $*" >> "$FAKE_LOG"
if [ "$1" = attach ]; then
    while [ $# -gt 0 ]; do
        if [ "$1" = -mountpoint ]; then mount="$2"; fi
        shift
    done
    cp -R "$FAKE_DMG_CONTENT/Bardloop.app" "$mount/Bardloop.app"
fi
""",
    "ditto": 'echo "ditto $*" >> "$FAKE_LOG"; cp -R "$1" "$2"',
    "codesign": 'echo "codesign $*" >> "$FAKE_LOG"; [ -z "$FAKE_CODESIGN_FAIL" ]',
    "xattr": 'echo "xattr $*" >> "$FAKE_LOG"',
    # con FAKE_OPEN_FAIL_NEW la nuova versione non si apre; la vecchia sì
    "open": """
echo "open $*" >> "$FAKE_LOG"
if [ -n "$FAKE_OPEN_FAIL_NEW" ] && grep -q new "$1/marker"; then exit 1; fi
""",
}


@dataclass
class Rig:
    root: Path
    app: Path  # il bundle installato (versione «old»)
    dmg: Path
    script: Path
    log: Path  # il racconto dello script
    calls: Path  # i comandi finti chiamati
    env: dict[str, str]

    def run(self, pid: int | None = None, timeout: float = 20) -> subprocess.CompletedProcess[str]:
        if pid is None:
            done = subprocess.Popen(["true"])
            done.wait()
            pid = done.pid
        return subprocess.run(
            ["/bin/sh", str(self.script), str(pid), str(self.dmg), str(self.app), str(self.log)],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    def called(self) -> list[str]:
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def marker(self) -> str:
        return (self.app / "marker").read_text()


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in FAKE_COMMANDS.items():
        fake = bin_dir / name
        fake.write_text(f"#!/bin/sh\n{body}\n")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    apps = tmp_path / "Applications"
    app = apps / "Bardloop.app"
    app.mkdir(parents=True)
    (app / "marker").write_text("old")
    content = tmp_path / "dmg-content" / "Bardloop.app"
    content.mkdir(parents=True)
    (content / "marker").write_text("new")
    work = tmp_path / "work"
    work.mkdir()
    dmg = work / "Bardloop-mac-arm64.dmg"
    dmg.write_bytes(b"dmg finto")
    calls = tmp_path / "chiamate.txt"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "TMPDIR": str(tmp_path),
        "FAKE_LOG": str(calls),
        "FAKE_DMG_CONTENT": str(tmp_path / "dmg-content"),
    }
    return Rig(
        tmp_path,
        app,
        dmg,
        self_update.write_mac_script(work),
        tmp_path / "log" / "aggiornamento.log",
        calls,
        env,
    )


def start_log(rig: Rig) -> None:
    rig.log.parent.mkdir(exist_ok=True)


def test_mac_script_success_replaces_the_bundle_and_reopens_it(rig: Rig) -> None:
    start_log(rig)

    result = rig.run()

    assert result.returncode == 0, rig.log.read_text()
    assert rig.marker() == "new"  # il bundle nuovo è al posto del vecchio
    assert not Path(f"{rig.app}.vecchia").exists()  # riserva cancellata
    assert not Path(f"{rig.app}.nuova").exists()
    assert not rig.dmg.exists()  # il pacchetto scaricato non resta
    calls = rig.called()
    assert f"open {rig.app}" in calls
    assert f"xattr -dr com.apple.quarantine {rig.app}" in calls
    assert f"codesign --verify --deep --strict {rig.app}.nuova" in calls
    assert any(c.startswith("hdiutil attach -nobrowse -readonly -mountpoint ") for c in calls)
    assert any(c.startswith("hdiutil detach") for c in calls)
    # l'ordine: verifica della firma prima della sostituzione, riapertura per ultima
    assert calls.index(f"codesign --verify --deep --strict {rig.app}.nuova") < calls.index(
        f"xattr -dr com.apple.quarantine {rig.app}"
    )
    assert calls[-1] == f"open {rig.app}"
    assert "fatto" in rig.log.read_text()


def test_mac_script_copies_the_new_bundle_next_to_the_old_one_with_ditto(rig: Rig) -> None:
    start_log(rig)

    rig.run()

    ditto = [c for c in rig.called() if c.startswith("ditto ")]
    assert len(ditto) == 1
    assert ditto[0].endswith(f"/Bardloop.app {rig.app}.nuova")


def test_mac_script_bad_signature_keeps_the_old_bundle_and_reopens_it(rig: Rig) -> None:
    start_log(rig)
    rig.env["FAKE_CODESIGN_FAIL"] = "1"

    result = rig.run()

    assert result.returncode == 1
    assert rig.marker() == "old"  # il vecchio è intatto
    assert not Path(f"{rig.app}.nuova").exists()
    assert not Path(f"{rig.app}.vecchia").exists()
    calls = rig.called()
    assert calls[-1] == f"open {rig.app}"  # la vecchia app si riapre
    assert not any(c.startswith("xattr") for c in calls)
    assert any(c.startswith("hdiutil detach") for c in calls)  # il dmg si smonta anche qui
    assert "ERRORE" in rig.log.read_text()
    assert not rig.dmg.exists()


def test_mac_script_new_app_that_will_not_open_puts_the_old_one_back(rig: Rig) -> None:
    start_log(rig)
    rig.env["FAKE_OPEN_FAIL_NEW"] = "1"

    result = rig.run()

    assert result.returncode == 1
    assert rig.marker() == "old"  # ripristinato dalla riserva
    assert not Path(f"{rig.app}.vecchia").exists()
    assert rig.called().count(f"open {rig.app}") == 2  # la nuova (fallita), poi la vecchia


def test_mac_script_waits_for_the_app_to_exit_before_touching_anything(rig: Rig) -> None:
    start_log(rig)
    running = subprocess.Popen(["sleep", "30"])
    script = subprocess.Popen(
        ["/bin/sh", str(rig.script), str(running.pid), str(rig.dmg), str(rig.app), str(rig.log)],
        env=rig.env,
    )
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            script.wait(timeout=1.0)  # l'app «gira» ancora: lo script aspetta
        assert rig.called() == []
        assert rig.marker() == "old"

        running.kill()
        running.wait()

        assert script.wait(timeout=20) == 0
        assert rig.marker() == "new"
    finally:
        for proc in (running, script):
            if proc.poll() is None:
                proc.kill()
                proc.wait()
