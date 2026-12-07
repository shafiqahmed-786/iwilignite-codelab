#!/usr/bin/env python3
"""Dedicated single-threaded job launcher (fail-closed).

Supervisor is multithreaded; preexec_fn unsafe. This launcher performs
privileged setup then execve()s the job:
  1. unshare(CLONE_NEWNET) while root — mandatory unless --netns off
     (explicit test-only mode). 'auto' is treated as 'required':
     there is NO fallback to the shared worker network namespace.
  2. umask + rlimits, verified after applying.
  3. prctl(PR_SET_NO_NEW_PRIVS), return value + errno checked.
  4. Capability bounding-set drop (PR_CAPBSET_DROP loop) while root,
     so the exec'd job can never regain SYS_ADMIN etc.
  5. setgroups([])/setgid/setuid drop, verified via getuid/getgid.
  6. Close every fd except stdio + --allow-fd; verified.
  7. chdir + execve.
ANY mandatory failure exits nonzero (125) before exec; candidate code
never runs with a silently weakened control.
--simulate-failure <op> is a supervisor-only test hook.
"""
from __future__ import annotations

import argparse
import ctypes
import errno
import os
import resource
import subprocess
import sys

NETNS_EXIT = 126
SETUP_EXIT = 125
PR_SET_NO_NEW_PRIVS = 38
PR_CAPBSET_DROP = 24
CAP_LAST_CAP = 40


def _fail(op: str, detail: str = "", err_no: int = 0) -> None:
    os.write(2, (f"launcher: op={op} errno={err_no} started=false "
                 f"detail={detail}\n").encode())
    os._exit(SETUP_EXIT)


def _parse_args(argv):
    if "--" not in argv:
        raise SystemExit("launcher: missing -- separator")
    sep = argv.index("--")
    p = argparse.ArgumentParser(prog="launcher")
    p.add_argument("--uid", type=int, default=None)
    p.add_argument("--gid", type=int, default=None)
    p.add_argument("--netns", choices=("auto", "required", "off"),
                   default="required")
    p.add_argument("--cwd", default=None)
    p.add_argument("--umask", type=lambda s: int(s, 8), default=0o077)
    p.add_argument("--rlimit-cpu", type=int, default=None)
    p.add_argument("--rlimit-as", type=int, default=None)
    p.add_argument("--rlimit-fsize", type=int, default=10 * 1024 * 1024)
    p.add_argument("--rlimit-nofile", type=int, default=256)
    p.add_argument("--rlimit-nproc", type=int, default=64)
    p.add_argument("--status-fd", type=int, default=None)
    p.add_argument("--allow-fd", type=int, action="append", default=[])
    p.add_argument("--simulate-netns-failure", action="store_true")
    p.add_argument("--simulate-failure",
                   choices=("prctl", "rlimit", "rlimit-cpu", "rlimit-as",
                            "rlimit-fsize", "rlimit-nofile", "rlimit-nproc",
                            "rlimit-core", "uid", "gid", "groups",
                            "netns", "capdrop", "fdclose"), default=None,
                   help="test hook, supervisor-only")
    p.add_argument("--probe-netns", action="store_true")
    p.add_argument("--userns-child", action="store_true",
                   help="internal: re-exec'd namespace child")
    p.add_argument("--userns-ready-fd", type=int, default=None)
    p.add_argument("--userns-go-fd", type=int, default=None)
    return p.parse_args(argv[:sep]), argv[sep + 1:]


def _set_rlimit(res, value, op, sim):
    """Apply + read back + compare. Any failure (incl. root NPROC)
    fails closed. NPROC is per-real-uid on Linux, so it is applied
    after the identity drop, under the job uid where it is meaningful."""
    if sim:
        _fail(op, f"res={res} simulated failure", errno.EPERM)
    if value is None:
        return
    try:
        _soft, hard = resource.getrlimit(res)
        new_hard = value if hard == resource.RLIM_INFINITY else min(hard, value)
        intended = (min(value, new_hard), new_hard)
        resource.setrlimit(res, intended)
        after = resource.getrlimit(res)
    except (ValueError, OSError) as exc:
        _fail(op, f"res={res}: {exc}", getattr(exc, "errno", 0) or 0)
    if after[0] > intended[0] or after[1] > intended[1]:
        _fail(op, f"res={res} readback={after} intended={intended}")


def _prctl(option, arg2, sim=False):
    libc = ctypes.CDLL(None, use_errno=True)
    if sim:
        _fail("prctl", f"option={option}: simulated failure")
    ret = libc.prctl(option, arg2, 0, 0, 0)
    if ret != 0:
        err = ctypes.get_errno()
        _fail("prctl", f"option={option}: errno={err} {os.strerror(err)}")


def _bring_loopback_up() -> None:
    """Fresh netns loopback starts DOWN; raise it (own lo only)."""
    import fcntl
    import socket
    import struct
    SIOCSIFFLAGS = 0x8914
    IFF_UP = 0x1
    IFF_RUNNING = 0x40
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        ifreq = struct.pack("16sh", b"lo", IFF_UP | IFF_RUNNING)
        fcntl.ioctl(sock.fileno(), SIOCSIFFLAGS, ifreq)
    finally:
        sock.close()


def _userns_child_or_exit(args, argv) -> None:
    """No os.fork: re-exec this launcher as a supervised child via
    subprocess.Popen. Child unshares NEWUSER|NEWNET and signals
    readiness; parent writes identity uid/gid maps (root + job uid
    only) + setgroups deny, signals go, waits, propagates exit."""
    ready_r, ready_w = os.pipe()
    go_r, go_w = os.pipe()
    child_argv = [sys.executable, "-I", os.path.abspath(__file__),
                  "--userns-child",
                  "--userns-ready-fd", str(ready_w),
                  "--userns-go-fd", str(go_r)] + list(argv)
    pass_fds = [ready_w, go_r] + list(args.allow_fd)
    if args.status_fd is not None:
        pass_fds.append(args.status_fd)
    proc = subprocess.Popen(child_argv, pass_fds=tuple(pass_fds))
    os.close(ready_w); os.close(go_r)
    if not os.read(ready_r, 1):
        proc.wait()
        _fail("userns", "child exited before namespace ready")
    os.close(ready_r)
    uid = args.uid or 0
    gid = args.gid if args.gid is not None else uid
    try:
        with open(f"/proc/{proc.pid}/setgroups", "w") as fh:
            fh.write("deny")
        with open(f"/proc/{proc.pid}/uid_map", "w") as fh:
            fh.write(f"0 0 1\n{uid} {uid} 1" if uid else "0 0 1")
        with open(f"/proc/{proc.pid}/gid_map", "w") as fh:
            fh.write(f"0 0 1\n{gid} {gid} 1" if gid else "0 0 1")
    except OSError as exc:
        proc.kill(); proc.wait()
        _fail("userns-map", str(exc), exc.errno or 0)
    os.write(go_w, b"x"); os.close(go_w)
    rc = proc.wait()
    os._exit(rc if rc >= 0 else 128 - rc)


def main(argv=None) -> int:
    raw_argv = sys.argv[1:] if argv is None else argv
    args, command = _parse_args(raw_argv)
    sim = args.simulate_failure
    if args.probe_netns:
        try:
            os.unshare(os.CLONE_NEWNET)
            return 0
        except (OSError, AttributeError):
            return 1
    if not command:
        raise SystemExit("launcher: missing command after --")

    # 1. Network namespace (mandatory; auto == required, fail closed).
    isolated = False
    if args.userns_child:
        # Re-exec'd child: create user+net namespace, signal parent to
        # write maps, wait for go, then continue with setup below.
        try:
            os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNET)
        except OSError as exc:
            _fail("userns-unshare", str(exc), exc.errno or 0)
        os.write(args.userns_ready_fd, b"x")
        os.close(args.userns_ready_fd)
        if not os.read(args.userns_go_fd, 1):
            _fail("userns", "parent closed go pipe")
        os.close(args.userns_go_fd)
        try:
            _bring_loopback_up()
        except OSError as exc:
            _fail("loopback-up", str(exc), exc.errno or 0)
        isolated = True
    elif args.netns != "off":
        try:
            if args.simulate_netns_failure or sim == "netns":
                raise OSError("simulated netns failure (test hook)")
            os.unshare(os.CLONE_NEWNET)
            try:
                _bring_loopback_up()
            except OSError:
                # No CAP_NET_ADMIN (sandbox): fall back to a user+net
                # namespace child where we hold caps over our own netns.
                # Parent writes identity maps for root + job uid only,
                # then waits and propagates the child's exit status.
                _userns_child_or_exit(args, raw_argv)
                _bring_loopback_up()
            isolated = True
        except (OSError, AttributeError) as exc:
            if args.status_fd is not None:
                try:
                    os.write(args.status_fd, b"0")
                    os.close(args.status_fd)
                except OSError:
                    pass
            os.write(2, f"launcher: netns failed: {exc}\n".encode())
            os._exit(NETNS_EXIT)
    if args.status_fd is not None:
        try:
            os.write(args.status_fd, b"1" if isolated else b"0")
            os.close(args.status_fd)
        except OSError as exc:
            _fail("status-fd", str(exc))

    os.umask(args.umask)

    # 3. no_new_privs (checked).
    _prctl(PR_SET_NO_NEW_PRIVS, 1, sim == "prctl")

    # 4. Capability bounding-set drop while still root.
    if os.geteuid() == 0:
        if sim == "capdrop":
            _fail("capdrop", "simulated failure")
        libc = ctypes.CDLL(None, use_errno=True)
        for cap in range(CAP_LAST_CAP + 1):
            ret = libc.prctl(PR_CAPBSET_DROP, cap, 0, 0, 0)
            if ret != 0 and ctypes.get_errno() not in (errno.EINVAL,):
                err = ctypes.get_errno()
                _fail("capdrop", f"cap={cap} errno={err}")

    # 5. Identity drop, verified.
    if args.uid is not None and os.geteuid() == 0:
        try:
            if sim == "groups":
                raise OSError("simulated setgroups failure")
            try:
                os.setgroups([])
            except OSError:
                # User-namespace fallback: setgroups was denied to
                # write gid_map; supplementary groups cannot be gained.
                if os.getgroups():
                    raise
            if os.getgroups():
                _fail("groups", "supplementary groups remain")
            if sim == "gid":
                raise OSError("simulated setgid failure")
            target_gid = args.gid if args.gid is not None else args.uid
            os.setgid(target_gid)
            if os.getgid() != target_gid:
                _fail("gid", "gid mismatch after setgid")
            if sim == "uid":
                raise OSError("simulated setuid failure")
            os.setuid(args.uid)
            if os.getuid() != args.uid or os.geteuid() != args.uid:
                _fail("uid", "uid mismatch after setuid")
        except OSError as exc:
            _fail("identity-drop", str(exc))

    # 5. Verified rlimits (after identity drop so RLIMIT_NPROC, which
    # is per-real-uid, applies under the job uid; root path included).
    _set_rlimit(resource.RLIMIT_CPU, args.rlimit_cpu, "rlimit-cpu",
                sim in ("rlimit", "rlimit-cpu"))
    _set_rlimit(resource.RLIMIT_AS, args.rlimit_as, "rlimit-as",
                sim == "rlimit-as")
    _set_rlimit(resource.RLIMIT_FSIZE, args.rlimit_fsize, "rlimit-fsize",
                sim == "rlimit-fsize")
    _set_rlimit(resource.RLIMIT_NOFILE, args.rlimit_nofile, "rlimit-nofile",
                sim == "rlimit-nofile")
    _set_rlimit(resource.RLIMIT_NPROC, args.rlimit_nproc, "rlimit-nproc",
                sim == "rlimit-nproc")
    _set_rlimit(resource.RLIMIT_CORE, 0, "rlimit-core",
                sim == "rlimit-core")

    # 6. fd hygiene, verified.
    allowed = {0, 1, 2} | set(args.allow_fd)
    if sim == "fdclose":
        _fail("fdclose", "simulated failure")
    try:
        fds = [int(n) for n in os.listdir("/proc/self/fd")]
    except OSError:
        fds = list(range(3, 1024))
    for fd in fds:
        if fd not in allowed:
            try:
                os.close(fd)
            except OSError:
                pass
    try:
        remaining = {int(n) for n in os.listdir("/proc/self/fd")}
        # listdir itself opens a transient fd; allow one extra.
        extra = remaining - allowed
        if len(extra) > 1:
            _fail("fdclose", f"unlisted fds remain: {sorted(extra)}")
    except OSError:
        pass
    for fd in args.allow_fd:
        os.set_inheritable(fd, True)

    if args.cwd:
        try:
            os.chdir(args.cwd)
        except OSError as exc:
            _fail("chdir", str(exc))
    os.execve(command[0], command, os.environ)
    return 127


if __name__ == "__main__":
    raise SystemExit(main())
