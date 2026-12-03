from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest
import scarica
from scarica import download, extract_zip, sha256_of, verify_sha256


def write_zip(path: Path, members: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return path


def test_sha256_of_matches_hashlib(tmp_path: Path) -> None:
    file = tmp_path / "dati.bin"
    file.write_bytes(b"bardloop")

    assert sha256_of(file) == hashlib.sha256(b"bardloop").hexdigest()


def test_verify_sha256_passes_on_the_right_hash_in_any_case(tmp_path: Path) -> None:
    file = tmp_path / "dati.bin"
    file.write_bytes(b"bardloop")

    verify_sha256(file, hashlib.sha256(b"bardloop").hexdigest().upper())


def test_verify_sha256_reports_both_hashes_on_mismatch(tmp_path: Path) -> None:
    file = tmp_path / "dati.bin"
    file.write_bytes(b"bardloop")

    with pytest.raises(ValueError, match="atteso") as error:
        verify_sha256(file, "0" * 64)

    assert hashlib.sha256(b"bardloop").hexdigest() in str(error.value)


def test_download_from_a_file_url_writes_the_file_and_checks_it(tmp_path: Path) -> None:
    source = tmp_path / "sorgente" / "pacchetto.zip"
    source.parent.mkdir()
    source.write_bytes(b"contenuto")
    destination = tmp_path / "scaricati"

    result = download(source.as_uri(), destination, sha256=hashlib.sha256(b"contenuto").hexdigest())

    assert result == destination / "pacchetto.zip"
    assert result.read_bytes() == b"contenuto"


def test_download_removes_a_file_with_the_wrong_hash(tmp_path: Path) -> None:
    source = tmp_path / "pacchetto.zip"
    source.write_bytes(b"contenuto")
    destination = tmp_path / "scaricati"

    with pytest.raises(ValueError):
        download(source.as_uri(), destination, sha256="0" * 64)

    assert list(destination.iterdir()) == []


def test_download_retries_after_a_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import scarica

    source = tmp_path / "pacchetto.zip"
    source.write_bytes(b"contenuto")
    real_open = scarica.urllib.request.urlopen
    attempts: list[int] = []

    def flaky(url: str, timeout: float):
        attempts.append(1)
        if len(attempts) < 3:
            raise OSError("rete assente")
        return real_open(url, timeout=timeout)

    monkeypatch.setattr(scarica.urllib.request, "urlopen", flaky)
    monkeypatch.setattr(scarica.time, "sleep", lambda _: None)

    result = download(source.as_uri(), tmp_path / "scaricati")

    assert len(attempts) == 3
    assert result.read_bytes() == b"contenuto"


def test_download_gives_up_after_the_last_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import scarica

    def always_down(url: str, timeout: float):
        raise OSError("rete assente")

    monkeypatch.setattr(scarica.urllib.request, "urlopen", always_down)
    monkeypatch.setattr(scarica.time, "sleep", lambda _: None)

    with pytest.raises(OSError, match="rete assente"):
        download("https://esempio.invalid/x.zip", tmp_path / "scaricati", attempts=2)


def test_extract_zip_writes_the_members(tmp_path: Path) -> None:
    archive = write_zip(tmp_path / "pd.zip", {"pd-1/bin/pd.exe": "exe", "pd-1/LICENSE.txt": "l"})

    extract_zip(archive, tmp_path / "fuori")

    assert (tmp_path / "fuori" / "pd-1" / "bin" / "pd.exe").read_text() == "exe"


def test_extract_zip_refuses_members_that_escape_the_folder(tmp_path: Path) -> None:
    archive = write_zip(tmp_path / "cattivo.zip", {"../fuori.txt": "x"})

    with pytest.raises(ValueError, match="fuori"):
        extract_zip(archive, tmp_path / "dentro")

    assert not (tmp_path / "fuori.txt").exists()


def test_download_falls_back_to_curl_when_python_cannot_verify_the_certificate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sul runner Windows Python non completa la catena del certificato di msp.ucsd.edu; curl
    (Schannel) sì. L'impronta fissata resta il controllo che conta."""
    import ssl
    import subprocess
    import urllib.error

    body = b"pd per windows"

    def no_tls(*_: object, **__: object) -> object:
        raise urllib.error.URLError(ssl.SSLCertVerificationError("self-signed certificate"))

    calls: list[list[str]] = []

    def fake_curl(command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(command)
        Path(command[command.index("-o") + 1]).write_bytes(body)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(scarica.urllib.request, "urlopen", no_tls)
    monkeypatch.setattr(scarica.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(scarica.subprocess, "run", fake_curl)

    path = scarica.download(
        "https://example.org/pd.zip", tmp_path / "giu", hashlib.sha256(body).hexdigest()
    )

    assert path.read_bytes() == body
    assert calls and calls[0][0] == "/usr/bin/curl"
