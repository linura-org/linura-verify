"""Linux x86-64 proof workers. Set restrictions before exec, never retry unrestricted."""

import ctypes as c
import errno
import os
from pathlib import Path
import resource
import sys
import socket


def checked(value):
    if value < 0:
        code = c.get_errno() if value == -1 else -value
        raise OSError(code, os.strerror(code))
    return value


MODULES = {f"{name}.lean": f"compiled/{name}.olean" for name in ("ArithmeticProofs", "A1Proofs", "A2Proofs", "ProofWriter")}
OUTPUTS = {
    **{name: () for name in MODULES},
    "A2Export.lean": ("proofs.json",),
    "A3Replay.lean": ("checked.json", "inventory.json"),
    "RelayReplay.lean": ("checked.json", "inventory.json"),
    "A6Replay.lean": ("checked.json", "inventory.json"),
    "GraphReplay.lean": ("checked.json", "inventory.json"),
    "A4Replay.lean": ("checked.json", "inventory.json"),
    "A5SourceReplay.lean": ("checked.json", "inventory.json"),
    "A5Replay.lean": ("checked.json", "inventory.json"),
    "DispositionReplay.lean": ("checked.json", "inventory.json"),
    "D3Replay.lean": ("checked.json", "inventory.json"),
    "D4Replay.lean": ("checked.json", "inventory.json"),
    "D2Replay.lean": ("checked.json", "inventory.json"),
    "D1Replay.lean": ("checked.json", "inventory.json"),
    "I6Replay.lean": ("checked.json", "inventory.json"),
    "I7Replay.lean": ("checked.json", "inventory.json"),
    "I4Replay.lean": ("checked.json", "inventory.json"),
    "A2Replay.lean": ("checked.json", "inventory.json"),
    "A1Export.lean": ("proofs.json",),
    "A1Replay.lean": ("checked.json", "inventory.json"),
    "F1Replay.lean": ("checked.json", "inventory.json"),
    "F4Replay.lean": ("checked.json", "inventory.json"),
    "F5Replay.lean": ("checked.json", "inventory.json"),
    "F6Replay.lean": ("checked.json", "inventory.json"),
    "F9Replay.lean": ("checked.json", "inventory.json"),
    "ProofExport.lean": ("proofs.json",),
    "H1Export.lean": ("proofs.json",),
    "H2Export.lean": ("proofs.json",),
    "H2Replay.lean": ("checked.json", "inventory.json"),
    "H3Export.lean": ("proofs.json",),
    "H3Replay.lean": ("checked.json", "inventory.json"),
    "M0Tests.lean": (),
    "TrustRangeReplay.lean": ("checked.json", "inventory.json"),
    "CheckPacket.lean": ("checked.json", "inventory.json"),
    "ProofNodesReplay.lean": ("checked.json", "inventory.json"),
    "LaunchReplay.lean": ("answers.json",),
    "MeterTargetReplay.lean": ("checked.json", "inventory.json"),
    "MeterReplay.lean": ("checked.json", "inventory.json"),
    "MeterMonitorReplay.lean": ("checked.json", "inventory.json"),
    "SourceReplay.lean": ("checked.json", "inventory.json"),
}


def restrict_files(distribution, work, outputs, *, module=None):
    # Linux x86-64 Landlock ABI 3 handles the first 15 filesystem rights,
    # including REFER and TRUNCATE.
    libc = c.CDLL(None, use_errno=True)
    create, add, restrict = 444, 445, 446
    if checked(libc.syscall(create, 0, 0, 1)) < 3:
        raise RuntimeError("Landlock ABI 3 required")
    checked(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
    rights = c.c_uint64((1 << 15) - 1)
    rules = checked(libc.syscall(create, c.byref(rights), c.sizeof(rights), 0))

    class Rule(c.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", c.c_uint64), ("parent_fd", c.c_int)]

    def allow(path, flags):
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        try:
            checked(libc.syscall(add, rules, 1, c.byref(Rule(flags, fd)), 0))
        finally:
            os.close(fd)

    execute, write, read, listing, truncate = 1, 2, 4, 8, 1 << 14
    try:
        for directory in (distribution, work, "/usr/lib", "/lib", "/lib64"):
            allow(directory, read | listing)
        allow(distribution / "bin/lean", read | execute)
        allow("/lib64/ld-linux-x86-64.so.2", read | execute)
        allow("/etc/ld.so.cache", read)
        allow("/dev/urandom", read)
        allow("/dev/null", read | write)
        if module:
            # Lean writes <output>.tmp.<pid>, then renames it in place. Grant
            # data writes only on that inode, never on the whole directory.
            temporary = work / f"{module}.tmp.{os.getpid()}"
            temporary.touch(exist_ok=False)
            allow(temporary, read | write | truncate)
            allow(temporary.parent, (1 << 5) | (1 << 8))  # REMOVE_FILE | MAKE_REG
        for name in outputs:
            allow(work / name, read | write | truncate)
        checked(libc.syscall(restrict, rules, 0))
    finally:
        os.close(rules)


def restrict_syscalls(*, compiling=False):
    """Allow ordinary computation and threads. Deny sockets, process creation and tracing."""
    lib = c.CDLL("libseccomp.so.2", use_errno=True)
    lib.seccomp_init.restype = c.c_void_p
    allow, deny = 0x7fff0000, 0x00050000
    ctx = c.c_void_p(lib.seccomp_init(deny | errno.EPERM))
    if not ctx:
        raise RuntimeError("seccomp initialization failed")

    class Compare(c.Structure):
        _fields_ = [("arg", c.c_uint), ("op", c.c_uint), ("mask", c.c_uint64), ("value", c.c_uint64)]

    def rule(name, action=allow, test=None):
        number = lib.seccomp_syscall_resolve_name(name.encode("ascii"))
        if number < 0:
            raise RuntimeError(f"unknown syscall {name}")
        checked(lib.seccomp_rule_add_array(ctx, action, number, int(test is not None),
                                           c.byref(test) if test is not None else None))

    try:
        for name in """
            access arch_prctl brk chdir clock_getres clock_gettime clock_nanosleep close close_range
            dup dup2 dup3 epoll_create1 epoll_ctl epoll_wait epoll_pwait eventfd2 execve exit exit_group
            faccessat faccessat2 fcntl fdatasync flock fstat fstatfs fsync ftruncate futex getcpu getcwd
            getdents64 getegid geteuid getgid getpid getppid getrandom getrlimit getrusage gettid
            gettimeofday getuid ioctl lseek lstat madvise membarrier mmap mprotect mremap munmap
            nanosleep newfstatat open openat pipe pipe2 poll ppoll prctl pread64 prlimit64 pselect6
            pwrite64 read readlink readlinkat readv restart_syscall rseq rt_sigaction rt_sigprocmask
            rt_sigreturn sched_getaffinity sched_yield select set_robust_list set_tid_address
            sigaltstack stat statfs statx sysinfo time uname write writev
        """.split():
            rule(name)
        if compiling:
            rule("rename")
        # glibc falls back to clone when clone3 is unavailable. Require CLONE_THREAD.
        rule("clone3", deny | errno.ENOSYS)
        rule("clone", test=Compare(0, 7, 0x10000, 0x10000))
        checked(lib.seccomp_load(ctx))
    finally:
        lib.seccomp_release(ctx)


def main():
    compiler = Path(sys.argv[1]).resolve(strict=True)
    entry = sys.argv[2]
    if entry not in OUTPUTS:
        raise ValueError("unknown proof entry point")
    work = Path.cwd()
    for kind, limit in ((resource.RLIMIT_CPU, 90), (resource.RLIMIT_AS, 16 << 30),
                        (resource.RLIMIT_FSIZE, 1 << 20), (resource.RLIMIT_NOFILE, 256),
                        (resource.RLIMIT_NPROC, 1024), (resource.RLIMIT_CORE, 0)):
        _, hard = resource.getrlimit(kind)
        if hard != resource.RLIM_INFINITY:
            limit = min(limit, hard)
        resource.setrlimit(kind, (limit, limit))
    module = MODULES.get(entry)
    restrict_files(compiler.parents[1], work, OUTPUTS[entry], module=module)
    restrict_syscalls(compiling=module is not None)
    for probe in (lambda: os.open(work.parent, os.O_RDONLY),
                  lambda: os.open(entry, os.O_WRONLY),
                  lambda: os.open("new-file", os.O_WRONLY | os.O_CREAT),
                  socket.socket, os.fork):
        try:
            probe()
        except PermissionError:
            continue
        raise RuntimeError("proof isolation probe unexpectedly succeeded")
    if not module:
        protected = "proofs.json" if "checked.json" in OUTPUTS[entry] else "ArithmeticProofs.olean"
        if entry == "LaunchReplay.lean":
            protected = "requests.json"
        if entry == "A2Export.lean":
            protected = "A2Proofs.olean"
        if entry in ("H2Export.lean", "H3Export.lean"):
            protected = "hint.json"
        try:
            os.open(protected, os.O_WRONLY)
        except PermissionError:
            pass
        else:
            raise RuntimeError("proof input is writable")
    args = ["-o", module] if module else []
    os.execv(compiler, [str(compiler), "-j1", "-DwarningAsError=true", *args, entry])


if __name__ == "__main__":
    main()
