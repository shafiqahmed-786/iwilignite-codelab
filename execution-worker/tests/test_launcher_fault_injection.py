"""R2 P4: every mandatory launcher control fails closed."""
import os
import subprocess
import sys

import pytest

LAUNCHER = os.path.join(os.path.dirname(__file__), "..", "app", "launcher.py")


@pytest.mark.parametrize("op", ["prctl", "rlimit", "uid", "gid", "groups",
                                "netns", "capdrop", "fdclose"])
def test_injected_failure_stops_execution(op, tmp_path):
    marker = tmp_path / "ran.txt"
    result = subprocess.run(
        [sys.executable, LAUNCHER, "--netns", "required",
         "--simulate-failure", op, "--uid", "10002", "--gid", "10002",
         "--", sys.executable, "-c",
         f"open({str(marker)!r},'w').write('ran'); print('CANDIDATE RAN')"],
        capture_output=True, text=True, timeout=30)
    assert result.returncode != 0, (op, result.stdout, result.stderr)
    assert "CANDIDATE RAN" not in result.stdout
    assert not marker.exists()
    assert "launcher:" in result.stderr


def test_normal_launch_applies_controls():
    script = (
        "import os, resource;"
        "print('UID', os.getuid());"
        "print('GROUPS', os.getgroups());"
        "print('NOFILE', resource.getrlimit(resource.RLIMIT_NOFILE)[0]);"
        "print('CORE', resource.getrlimit(resource.RLIMIT_CORE)[0]);"
        "print('CAPBND', open('/proc/self/status').read()"
        ".split('CapBnd:')[1].split()[0]);"
        "print('NONEWPRIVS', open('/proc/self/status').read()"
        ".split('NoNewPrivs:')[1].split()[0])"
    )
    result = subprocess.run(
        [sys.executable, LAUNCHER, "--netns", "required",
         "--uid", "10002", "--gid", "10002",
         "--", sys.executable, "-c", script],
        capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "UID 10002" in result.stdout
    assert "GROUPS []" in result.stdout
    assert "NOFILE 256" in result.stdout
    assert "CORE 0" in result.stdout
    assert "CAPBND 0000000000000000" in result.stdout
    assert "NONEWPRIVS 1" in result.stdout


@pytest.mark.parametrize("op", ["rlimit-cpu", "rlimit-as", "rlimit-fsize",
                                "rlimit-nofile", "rlimit-nproc",
                                "rlimit-core"])
def test_each_rlimit_independently_fails_closed(op, tmp_path):
    """--netns off fixture: namespace setup cannot mask the limit op;
    stderr must name the exact op reached."""
    marker = tmp_path / "ran.txt"
    result = subprocess.run(
        [sys.executable, LAUNCHER, "--netns", "off",
         "--simulate-failure", op, "--uid", "10002", "--gid", "10002",
         "--rlimit-cpu", "5", "--rlimit-as", str(512 * 1024 * 1024),
         "--", sys.executable, "-c",
         f"open({str(marker)!r},'w').write('ran'); print('CANDIDATE RAN')"],
        capture_output=True, text=True, timeout=30)
    assert result.returncode != 0
    assert f"op={op}" in result.stderr, result.stderr
    assert "started=false" in result.stderr
    assert "CANDIDATE RAN" not in result.stdout
    assert not marker.exists()


def test_rlimit_nproc_verified_as_root_and_job_uid():
    script = ("import resource, os;"
              "print('NPROC', resource.getrlimit(resource.RLIMIT_NPROC));"
              "print('UID', os.getuid())")
    result = subprocess.run(
        [sys.executable, LAUNCHER, "--netns", "off",
         "--uid", "10002", "--gid", "10002", "--rlimit-nproc", "32",
         "--", sys.executable, "-c", script],
        capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "NPROC (32, 32)" in result.stdout
    assert "UID 10002" in result.stdout


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() != 0,
    reason="root RLIMIT_NPROC path requires euid 0; "
           "job-UID path is covered separately")
def test_rlimit_nproc_applied_as_root_without_uid_drop():
    """Explicit root path: launcher invoked WITHOUT --uid, so identity
    stays root (uid/euid 0) and RLIMIT_NPROC must still be applied and
    read back as the intended value (no root silent-ignore)."""
    assert os.geteuid() == 0
    script = ("import resource, os;"
              "print('NPROC', resource.getrlimit(resource.RLIMIT_NPROC));"
              "print('UID', os.getuid());"
              "print('EUID', os.geteuid())")
    result = subprocess.run(
        [sys.executable, LAUNCHER, "--netns", "off",
         "--rlimit-nproc", "32",
         "--", sys.executable, "-c", script],
        capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "NPROC (32, 32)" in result.stdout
    assert "UID 0" in result.stdout
    assert "EUID 0" in result.stdout


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() != 0,
    reason="root RLIMIT_NPROC fault injection requires euid 0; "
           "job-UID path is covered separately")
def test_rlimit_nproc_failure_as_root_fails_closed(tmp_path):
    """Root-path fault injection: an RLIMIT_NPROC failure while running
    as root (no --uid drop) must be detected, named in stderr, and stop
    execution before candidate code runs."""
    assert os.geteuid() == 0
    marker = tmp_path / "ran.txt"
    result = subprocess.run(
        [sys.executable, LAUNCHER, "--netns", "off",
         "--simulate-failure", "rlimit-nproc", "--rlimit-nproc", "32",
         "--", sys.executable, "-c",
         f"open({str(marker)!r},'w').write('ran'); print('CANDIDATE RAN')"],
        capture_output=True, text=True, timeout=30)
    assert result.returncode != 0, (result.stdout, result.stderr)
    assert "op=rlimit-nproc" in result.stderr, result.stderr
    assert "started=false" in result.stderr
    assert "CANDIDATE RAN" not in result.stdout
    assert not marker.exists()


def test_no_fork_or_preexec_in_production_source():
    app_dir = os.path.join(os.path.dirname(__file__), "..", "app")
    for name in os.listdir(app_dir):
        if name.endswith(".py"):
            src = open(os.path.join(app_dir, name)).read()
            assert "os.fork(" not in src, name
            assert "preexec_fn=" not in src, name
            assert "preexec_fn =" not in src, name
