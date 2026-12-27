"""Pobieranie silnika odczytu z okna programu (bez internetu: polecenia są podstawione)."""
import os
import time

import pytest

from altextractor.omr import engine_setup as es


@pytest.fixture
def tools(tmp_path, monkeypatch):
    t = tmp_path / "Łukasz" / "tools"
    (t / "uv").mkdir(parents=True)
    (t / "uv" / "uv.exe").write_bytes(b"")
    monkeypatch.setattr(es, "tools_dir", lambda: t)
    return t


def fake_run(tools, fail_at="", lines=()):
    calls = []

    def run(args, env, cancelled, on_line):
        name = "init" if "--init" in args else str(args[1])
        calls.append((name, [str(a) for a in args], env))
        if cancelled():
            raise es.SetupError("Anulowano.")
        if name == "python":
            (tools / "python" / "cpython-3.12.1-windows").mkdir(parents=True, exist_ok=True)
            (tools / "python" / "cpython-3.12.1-windows" / "python.exe").write_bytes(b"")
        if name == "venv":
            (tools / "omr" / "homr" / "Scripts").mkdir(parents=True)
            (tools / "omr" / "homr" / "Scripts" / "python.exe").write_bytes(b"")
        if name == fail_at:
            raise es.SetupError("brak sieci")
        for ln in lines if name == "init" else ():
            on_line(ln)
    return run, calls


def test_install_steps_and_progress(tools, monkeypatch):
    run, calls = fake_run(tools, lines=["Downloading 6 models - this is only required once", "Downloading segnet",
                                        "Downloaded 1 of 51 MB (50%)", "Downloading encoder", "Downloaded 9 of 9 MB (100%)"])
    monkeypatch.setattr(es, "_run", run)
    seen = []
    es.install_homr(lambda p, t: seen.append(p))
    assert [c[0] for c in calls] == ["python", "venv", "pip", "init"]
    assert f"homr[cpu]=={es.HOMR_VERSION}" in calls[2][1]
    assert seen == sorted(seen) and seen[-1] == 100 and 58 in seen and 69 in seen
    assert (tools / "python" / "cpython-3.12.1-windows" / "msvcp140.dll").stat().st_size > 100_000     # czysty Windows jej nie ma
    assert all(str(tools) in calls[0][2][k] for k in ("UV_CACHE_DIR", "UV_PYTHON_INSTALL_DIR"))


def test_trusts_windows_certificates(tools):
    """AVG i Avast podstawiają własny certyfikat, któremu ufa Windows, a lista Pythona go nie zna."""
    import ssl
    site = tools / "site"
    (site / "certifi").mkdir(parents=True)
    (site / "certifi" / "cacert.pem").write_text("# lista czytnika\n", encoding="utf-8")
    p = es._ca_bundle(tools / "_cache", site)
    assert p.read_text(encoding="utf-8").startswith("# lista czytnika")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_verify_locations(p)
    assert set(ssl.create_default_context().get_ca_certs(True)) <= set(ctx.get_ca_certs(True))


def test_retries_models(tools, monkeypatch):
    monkeypatch.setattr(es.time, "sleep", lambda s: None)
    run, calls = fake_run(tools)
    tries = []

    def flaky(args, env, cancelled, on_line):
        run(args, env, cancelled, on_line)
        if "--init" in args:
            assert env["REQUESTS_CA_BUNDLE"].endswith(".pem")
            tries.append(1)
            if len(tries) < 3:
                raise es.SetupError("zerwane połączenie")
    monkeypatch.setattr(es, "_run", flaky)
    es.install_homr()
    assert len(tries) == 3 and (tools / "omr" / "homr").exists()


@pytest.mark.parametrize("step", ["pip", "init"])
def test_failure_leaves_no_half_engine(tools, monkeypatch, step):
    monkeypatch.setattr(es.time, "sleep", lambda s: None)
    monkeypatch.setattr(es, "_run", fake_run(tools, fail_at=step)[0])
    with pytest.raises(es.SetupError):
        es.install_homr()
    assert not (tools / "omr" / "homr").exists()


def test_failed_repair_keeps_existing_engine(tools, monkeypatch):
    old = tools / "omr" / "homr" / "Scripts"
    old.mkdir(parents=True)
    (old / "python.exe").write_bytes(b"x")
    monkeypatch.setattr(es, "_run", fake_run(tools, fail_at="pip")[0])
    with pytest.raises(es.SetupError):
        es.install_homr()
    assert (old / "python.exe").exists()


def test_dialog(tools, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QDialog
    from altextractor.app import engine_dialog as ed
    app = QApplication.instance() or QApplication([])

    def pump(dlg, sec=10):
        t = time.time()
        while dlg.runner.busy() and time.time() - t < sec:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()

    def slow(progress, cancelled, gpu=False):
        for k in range(200):
            progress(k // 2, "Pobieranie silnika odczytu…")
            if cancelled():
                raise es.SetupError("Anulowano.")
            time.sleep(0.01)
    monkeypatch.setattr(ed, "install_homr", slow)
    dlg = ed.EngineDialog()
    dlg.show()
    dlg.start()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)
    dlg.reject()                       # w trakcie: przerywa, ale okno czeka na koniec zadania
    assert dlg.isVisible()
    pump(dlg)
    assert dlg.status.text() == "Przerwano." and dlg.go.isEnabled()
    monkeypatch.setattr(ed, "install_homr", lambda progress, cancelled, gpu=False: progress(100, "ok"))
    dlg.start()
    pump(dlg)
    assert dlg.result() == QDialog.Accepted
    dlg.runner.shutdown()


def test_photo_without_engine_is_explained(monkeypatch):
    from altextractor.omr import pipeline
    monkeypatch.setattr(pipeline, "ENGINES", {n: type("E", (), {"available": lambda self: False})() for n in pipeline.ENGINES})
    with pytest.raises(RuntimeError, match="Ustawienia"):
        pipeline.pick_engine("auto")


def test_blocked_by_installer_is_explained(monkeypatch):
    """Program otwarty z ostatniego okna instalatora 2.1.0 dostawał „os error 448” z radą, żeby sprawdzić internet."""
    import sys
    cmd = [sys.executable, "-c", "print('cause: niezaufany punkt instalacji. (os error 448)'); raise SystemExit(2)"]
    with pytest.raises(es.SetupError) as e:
        es._run(cmd, dict(os.environ), lambda: False, lambda s: None)
    assert str(e.value) == es.BLOCKED
    from altextractor.core.paths import CONFIG_DIR
    assert es.BLOCKED in (CONFIG_DIR / "lang" / "en.json").read_text(encoding="utf-8")


def test_installer_does_not_pass_its_guard():
    iss = (es.Path(__file__).resolve().parent.parent / "scripts" / "installer.iss").read_text(encoding="utf-8-sig")
    assert "\nRedirectionGuard=no\n" in iss.replace("\r\n", "\n")


def test_reader_process_is_not_slowed_down():
    """Bez tego Windows 11 traktuje czytnik bez okna jako pracę w tle i czyta stronę ponad dwa razy dłużej."""
    import inspect
    import subprocess
    import sys
    from altextractor.omr import base
    if sys.platform != "win32" or sys.getwindowsversion().build < 22000:
        pytest.skip("dotyczy Windows 11")
    p = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE, creationflags=base.NO_WINDOW)
    try:
        assert base.full_speed(p)
    finally:
        p.communicate(b"\n", timeout=20)
    assert "full_speed(proc)" in inspect.getsource(base.OMREngine._run)
