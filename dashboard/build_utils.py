import subprocess
import os
import time
import shutil

from django.conf import settings


# ── Repo existence / cloning ────────────────────────────────────────────────

def repo_exists(repo_path):
    """Check if a given path looks like a valid git repo."""
    return os.path.isdir(repo_path) and os.path.isdir(os.path.join(repo_path, ".git"))


def clone_repo(git_url, dest_path, log_callback=None):
    """
    Clone a fresh repo from git_url into dest_path.
    log_callback(line) is called for each line of output, if provided —
    used to stream progress to the live build log.
    """
    # Normalize: strip trailing slash so dirname/basename behave correctly,
    # and expand ~ in case the user typed a home-relative path.
    dest_path = os.path.expanduser(dest_path.rstrip("/"))

    if not dest_path:
        raise RuntimeError("Clone destination path is empty.")

    parent_dir = os.path.dirname(dest_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    if os.path.exists(dest_path):
        entries = [e for e in os.listdir(dest_path) if e not in (".", "..")]
        if entries:
            raise RuntimeError(
                f"Destination '{dest_path}' already exists and is not empty "
                f"(contains: {', '.join(entries[:5])}{'...' if len(entries) > 5 else ''})."
            )

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new")

    process = subprocess.Popen(
        ["git", "clone", "--progress", git_url, dest_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
        stdin=subprocess.DEVNULL,
    )

    for line in process.stdout:
        line = line.rstrip()
        if log_callback and line:
            log_callback(line)

    process.wait()

    if process.returncode != 0:
        raise RuntimeError(f"git clone failed with exit code {process.returncode}")


# ── Repo update / versions ──────────────────────────────────────────────────

def update_repo(repo_path, log_callback=None):
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15")

    def _run(cmd, timeout=120, **kwargs):
        try:
            result = subprocess.run(
                cmd, cwd=repo_path, capture_output=True, text=True,
                env=env, timeout=timeout, stdin=subprocess.DEVNULL, **kwargs
            )
        except subprocess.TimeoutExpired:
            class _Fake:
                returncode = 1
                stdout = ""
                stderr = f"Command timed out after {timeout}s: {' '.join(cmd)}"
            result = _Fake()

        if log_callback:
            for line in (result.stdout + result.stderr).splitlines():
                if line.strip():
                    log_callback(line)
        return result

    def _run_streaming(cmd, stall_timeout=300, hard_timeout=7200):
        """
        Streams output line-by-line. Unlike before, the timeout is now a
        STALL timeout: it only fires if no output has been produced for
        `stall_timeout` seconds (e.g. truly hung waiting on an SSH prompt
        or unreachable host). A separate, much longer `hard_timeout` acts
        as an absolute backstop for runaway jobs, since large submodules
        (linux, buildroot) can legitimately take a long time on slow links.
        """
        process = subprocess.Popen(
            cmd, cwd=repo_path, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, stdin=subprocess.DEVNULL,
        )

        start = time.time()
        last_output = start
        killed_reason = None

        while True:
            line = process.stdout.readline()
            now = time.time()
            if line:
                line = line.rstrip()
                last_output = now
                if log_callback and line:
                    log_callback(line)
            elif process.poll() is not None:
                break

            if now - last_output > stall_timeout:
                killed_reason = f"no output for {stall_timeout}s (looks hung — possible auth prompt or unreachable host)"
                process.kill()
                break

            if now - start > hard_timeout:
                killed_reason = f"exceeded hard limit of {hard_timeout}s"
                process.kill()
                break

        process.wait()

        if killed_reason:
            if log_callback:
                log_callback(f"⚠ Command killed: {killed_reason} — {' '.join(cmd)}")
            return 1
        return process.returncode

    r = _run(["git", "fetch", "--tags"])
    if r.returncode != 0:
        raise RuntimeError(f"git fetch --tags failed: {r.stderr.strip()}")

    _run(["git", "fetch", "--unshallow"], timeout=60)

    if log_callback:
        log_callback("Initializing submodules — large submodules (buildroot, linux) are fetched shallow to keep this fast ...")
        log_callback("Rewriting any SSH submodule URLs (git@github.com:) to HTTPS for this build only.")

    returncode = _run_streaming(
        [
            "git",
            "-c", "url.https://github.com/.insteadOf=git@github.com:",
            "submodule", "update", "--init", "--recursive", "--progress",
            "--depth", "1",     # shallow: skip full submodule history (huge win for linux/buildroot)
            "--jobs", "4",      # fetch multiple submodules in parallel
        ],
        stall_timeout=300,     # kill only if genuinely stuck (e.g. auth prompt) for 5 min
        hard_timeout=7200,     # absolute backstop: 2 hours
    )
    if returncode != 0:
        raise RuntimeError(
            "git submodule update failed or stalled. Check the log above for the specific "
            "submodule and whether it was a real stall (no output for 5+ minutes — likely "
            "auth/unreachable host) or it hit the 2-hour hard limit (likely just slow bandwidth)."
        )


def get_remote_versions(git_url):
    """
    List tags on a remote repo WITHOUT cloning it, using `git ls-remote --tags`.
    Returns a sorted (newest-first) list of tag names.
    Raises RuntimeError with a readable message on failure (bad URL, no auth, etc).
    """
    result = subprocess.run(
        ["git", "ls-remote", "--tags", "--refs", git_url],
        capture_output=True, text=True, timeout=20
    )

    if result.returncode != 0:
        err = result.stderr.strip() or "Unable to reach repository."
        raise RuntimeError(err)

    tags = []
    for line in result.stdout.splitlines():
        # Each line looks like: "<sha>\trefs/tags/<tagname>"
        parts = line.split("\trefs/tags/")
        if len(parts) == 2:
            tags.append(parts[1].strip())

    tags.sort(reverse=True)
    return tags


def get_versions(repo_path):
    result = subprocess.run(
        ["git", "tag"], cwd=repo_path, capture_output=True, text=True, check=True
    )
    versions = result.stdout.splitlines()
    versions.sort(reverse=True)
    return versions


def checkout_version(repo_path, version, log_callback=None):
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"

    result = subprocess.run(
        ["git", "checkout", version],
        cwd=repo_path, capture_output=True, text=True,
        env=env, timeout=60, stdin=subprocess.DEVNULL,
    )
    if log_callback:
        for line in (result.stdout + result.stderr).splitlines():
            if line.strip():
                log_callback(line)
    if result.returncode != 0:
        raise RuntimeError(f"git checkout {version} failed: {result.stderr.strip()}")


# ── Build ────────────────────────────────────────────────────────────────

def build_firmware(repo_path, log_callback=None):
    """
    Run the firmware build, streaming output line-by-line to log_callback
    as it happens (rather than waiting for the whole process to finish).
    """
    start_time = time.time()

    command = """
source /opt/Xilinx/Vivado/2021.2/settings64.sh

export CROSS_COMPILE=arm-linux-gnueabihf-

export PATH=$PATH:/opt/Xilinx/Vitis/2021.2/gnu/aarch32/lin/gcc-arm-linux-gnueabi/bin

echo "--------------------------------------------"
echo "Pluto SDR Firmware Build"
echo "--------------------------------------------"

echo "Repository : $(pwd)"

echo "Current Tag : $(git describe --tags)"

echo "Cross Compiler : $CROSS_COMPILE"

echo "--------------------------------------------"

make
"""

    process = subprocess.Popen(
        command,
        cwd=repo_path,
        shell=True,
        executable="/bin/bash",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    full_log_lines = []

    for line in process.stdout:
        line = line.rstrip("\n")
        full_log_lines.append(line)
        if log_callback:
            log_callback(line)

    process.wait()

    end_time = time.time()
    build_time = round(end_time - start_time, 2)
    build_log = "\n".join(full_log_lines)

    return process.returncode, build_log, build_time


# ── Artifact verification ───────────────────────────────────────────────

REQUIRED_FILES = [
    "pluto.frm",
    "pluto.dfu",
    "pluto.itb",
    "rootfs.cpio.gz",
    "zImage",
    "system_top.bit",
    "system_top.xsa",
    "zynq-pluto-sdr.dtb",
    "uboot-env.bin",
]


def verify_build_artifacts(repo_path):
    build_dir = os.path.join(repo_path, "build")

    generated = []
    missing = []

    for file in REQUIRED_FILES:
        path = os.path.join(build_dir, file)
        if os.path.exists(path):
            size = os.path.getsize(path)
            generated.append({"name": file, "size": size})
        else:
            missing.append(file)

    return generated, missing


def current_tag(repo_path):
    result = subprocess.run(
        ["git", "describe", "--tags"],
        cwd=repo_path, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def clean_build(repo_path):
    subprocess.run(["make", "clean"], cwd=repo_path)


def get_build_directory(repo_path):
    return os.path.join(repo_path, "build")


def copy_build_directory(repo_path, output_path):
    source = os.path.join(repo_path, "build")
    destination = os.path.join(output_path, "build")

    os.makedirs(output_path, exist_ok=True)

    if os.path.exists(destination):
        shutil.rmtree(destination)

    shutil.copytree(source, destination)

    return destination


def human_size(num_bytes):
    """Convert bytes to a human-readable string (KB/MB/GB)."""
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024:
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{num_bytes} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} TB"