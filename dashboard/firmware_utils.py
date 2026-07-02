import os
import re
import glob
import time
import shutil
import subprocess


# ── Device / mount detection ────────────────────────────────────────────────

def find_pluto_mount():
    """
    Look for a mounted PlutoSDR mass-storage volume.
    Checks the usual locations: /media/<user>/PlutoSDR and /run/media/<user>/PlutoSDR.
    Returns the mount path, or None if not found.
    """
    candidates = []
    candidates += glob.glob("/media/*/PlutoSDR")
    candidates += glob.glob("/run/media/*/PlutoSDR")
    # Some distros mount it without the trailing label exactly matching case
    candidates += glob.glob("/media/*/[Pp]luto*")
    candidates += glob.glob("/run/media/*/[Pp]luto*")

    for path in candidates:
        if os.path.isdir(path):
            return path
    return None


def wait_for_pluto_mount(log_callback=None, attempts=6, delay=2):
    """
    Retry find_pluto_mount() a few times with a short delay between tries.
    USB mass-storage enumeration + udisks auto-mount can take a couple of
    seconds after the device is plugged in (or after a prior unmount), so a
    single immediate check can false-negative. This gives it a fair chance
    before the job is marked FAILED.
    """
    for attempt in range(1, attempts + 1):
        mount_path = find_pluto_mount()
        if mount_path:
            return mount_path
        if log_callback:
            log_callback(
                f"Device not found yet (attempt {attempt}/{attempts}) — "
                f"retrying in {delay}s ..."
            )
        time.sleep(delay)
    return None


def get_device_for_mount(mount_path, log_callback=None):
    """
    Resolve the underlying block device (e.g. /dev/sdb1) for a given mount
    point, using findmnt. This is the exact equivalent of the manual step:
        mount | grep PlutoSDR | awk '{print $1}'
    """
    result = subprocess.run(
        ["findmnt", "-n", "-o", "SOURCE", "--target", mount_path],
        capture_output=True, text=True,
    )
    dev = result.stdout.strip()
    if not dev:
        raise RuntimeError(
            f"Could not resolve block device for mount point {mount_path} "
            f"(findmnt returned nothing). Is it still mounted?"
        )
    if log_callback:
        log_callback(f"Resolved {mount_path} -> {dev}")
    return dev


def get_base_device(device):
    """
    Strip the partition number off a block device path to get the base
    device `eject` expects, e.g.:
        /dev/sda1        -> /dev/sda
        /dev/sdb1        -> /dev/sdb
        /dev/nvme0n1p1   -> /dev/nvme0n1
    Equivalent of the manual step: "remove the partition number".
    If the pattern isn't recognized, returns the input unchanged (assumes
    it's already a base device).
    """
    m = re.match(r'^(/dev/(?:sd|vd)[a-z]+)\d+$', device)
    if m:
        return m.group(1)
    m = re.match(r'^(/dev/nvme\d+n\d+)p\d+$', device)
    if m:
        return m.group(1)
    return device


# ── Copy / sync / eject ─────────────────────────────────────────────────────

def copy_firmware(frm_path, mount_path, log_callback=None):
    if not os.path.isfile(frm_path):
        raise RuntimeError(f"Firmware file not found: {frm_path}")
    if not os.path.isdir(mount_path):
        raise RuntimeError(f"Mount path not found: {mount_path}")

    dest = os.path.join(mount_path, os.path.basename(frm_path))
    if log_callback:
        log_callback(f"Copying {frm_path} -> {dest}")
    shutil.copy2(frm_path, dest)
    if log_callback:
        log_callback("Copy complete.")
    return dest


def _run_eject(base_device, sudo_password=None, timeout=30):
    """
    Runs `sudo eject <base_device>`, either passwordlessly (-n) or, if a
    sudo password is supplied (explicitly or via the
    PLUTODEPLOY_SUDO_PASSWORD env var), by piping it in via -S.

    Returns the completed subprocess.CompletedProcess.
    """
    if sudo_password:
        return subprocess.run(
            ["sudo", "-S", "eject", base_device],
            input=sudo_password + "\n",
            capture_output=True, text=True, timeout=timeout,
        )
    return subprocess.run(
        ["sudo", "-n", "eject", base_device],
        capture_output=True, text=True, timeout=timeout,
    )


def sync_and_unmount(mount_path, log_callback=None, sudo_password=None):
    """
    Flush buffers and eject the Pluto volume.

    Uses `sudo eject <base_device>` — this matches the manual flow that's
    known to reliably kick off the on-device flash (plain `udisksctl
    unmount` left the device mounted-but-idle without starting the update
    in practice). `eject` wants the base device (e.g. /dev/sdb), not the
    partition (/dev/sdb1), so we resolve the partition via findmnt and
    then strip the partition number.

    Password handling:
      - If `sudo_password` is passed in (or the PLUTODEPLOY_SUDO_PASSWORD
        env var is set), it's piped to `sudo -S eject ...` via stdin.
      - Otherwise we try `sudo -n eject ...` (non-interactive). If that
        fails because a password is required, we raise a clear error
        telling you how to fix it — either add a NOPASSWD sudoers rule,
        or set PLUTODEPLOY_SUDO_PASSWORD.
      - This all matters because this function runs in a background
        thread with no TTY, so a bare `sudo eject` prompting for a
        password on stdin/tty would hang forever.
    """
    if log_callback:
        log_callback("Flushing filesystem buffers (sync) ...")
    subprocess.run(["sync"], check=True)

    partition = get_device_for_mount(mount_path, log_callback=log_callback)
    base_device = get_base_device(partition)

    if log_callback:
        if base_device != partition:
            log_callback(f"Base device for eject: {partition} -> {base_device}")
        log_callback(f"Ejecting {base_device} ({mount_path}) ...")

    if not shutil.which("eject"):
        raise RuntimeError(
            "`eject` not found on this system. Install it "
            "(sudo apt install util-linux) or eject manually and retry."
        )
    if not shutil.which("sudo"):
        raise RuntimeError("`sudo` not found on this system.")

    sudo_password = sudo_password or os.environ.get("PLUTODEPLOY_SUDO_PASSWORD")

    try:
        result = _run_eject(base_device, sudo_password=sudo_password)
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"Eject of {base_device} timed out after 30s. The device may be busy "
            "(close any file manager windows or terminals with it open) — then retry."
        )

    if log_callback:
        for line in (result.stdout + result.stderr).splitlines():
            if line.strip():
                log_callback(line)

    if result.returncode != 0:
        stderr = (result.stderr or "").strip().lower()
        needs_password = "password is required" in stderr or "sudo:" in stderr and "password" in stderr

        if needs_password and not sudo_password:
            raise RuntimeError(
                "`sudo eject` requires a password, but this job runs in a background "
                "thread with no interactive terminal. Fix it one of two ways: "
                "(1) recommended — add a passwordless sudoers rule, e.g. create "
                "/etc/sudoers.d/plutodeploy with: "
                "'<user> ALL=(ALL) NOPASSWD: /usr/bin/eject'; or "
                "(2) set the PLUTODEPLOY_SUDO_PASSWORD environment variable for the "
                "server process so it can supply the password automatically."
            )
        if needs_password and sudo_password:
            raise RuntimeError(
                "sudo rejected the password supplied via PLUTODEPLOY_SUDO_PASSWORD. "
                "Double-check it's correct for the user running this server process."
            )
        raise RuntimeError(f"eject failed: {result.stderr.strip() or 'unknown error'}")

    if log_callback:
        log_callback("Device ejected. Firmware update has started on the device.")
        log_callback("This typically takes about 4 minutes. Do not unplug the device.")


def is_still_mounted(mount_path):
    result = subprocess.run(["mount"], capture_output=True, text=True)
    return mount_path in result.stdout


# ── Network verification ────────────────────────────────────────────────────

def ping_host(ip, log_callback=None, count=3, timeout=2):
    """Ping the device. Returns True if reachable."""
    if log_callback:
        log_callback(f"Pinging {ip} ...")
    result = subprocess.run(
        ["ping", "-c", str(count), "-W", str(timeout), ip],
        capture_output=True, text=True,
    )
    if log_callback:
        for line in result.stdout.splitlines():
            if line.strip():
                log_callback(line)
    return result.returncode == 0


def fix_known_hosts(ip, log_callback=None):
    """
    Equivalent of `ssh-keygen -R <ip>` — removes a stale host key, which is
    expected after a fresh firmware flash since the device regenerates its
    SSH host keys.
    """
    if log_callback:
        log_callback(f"Removing any stale SSH host key for {ip} (ssh-keygen -R) ...")
    result = subprocess.run(
        ["ssh-keygen", "-R", ip],
        capture_output=True, text=True,
    )
    if log_callback:
        for line in (result.stdout + result.stderr).splitlines():
            if line.strip():
                log_callback(line)
    # ssh-keygen -R returns 0 even if there was nothing to remove — not fatal either way.


def ssh_verify(ip, log_callback=None, username="root", password="analog", timeout=15):
    """
    Connects over SSH and runs `uname -a` to confirm the device booted the
    new firmware. Requires `sshpass` to be installed on the server
    (apt install sshpass) since Pluto uses a fixed default password.
    Returns (success: bool, uname_output: str).
    """
    ssh_cmd = [
        "ssh",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "BatchMode=no",
        "-o", f"ConnectTimeout={timeout}",
        f"{username}@{ip}",
        "uname -a",
    ]

    if shutil.which("sshpass"):
        cmd = ["sshpass", "-p", password] + ssh_cmd
    else:
        if log_callback:
            log_callback(
                "⚠ sshpass not installed on server — cannot auto-authenticate. "
                "Install it with `sudo apt install sshpass` for automatic verification, "
                "or verify manually: ssh root@" + ip
            )
        return False, ""

    if log_callback:
        log_callback(f"Connecting via SSH to {username}@{ip} ...")

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 5)

    if result.returncode == 0 and result.stdout.strip():
        uname = result.stdout.strip()
        if log_callback:
            log_callback(f"Connected. {uname}")
        return True, uname

    if log_callback:
        err = result.stderr.strip() or "SSH connection failed."
        log_callback(f"SSH verification failed: {err}")
    return False, ""


def open_path_locally(path, log_callback=None):
    """
    Opens a local file path or URL using the desktop's default handler
    via `xdg-open`.

    This only makes sense because the Django server and the browser
    showing this dashboard are running on the SAME machine (this is a
    local researcher's desktop tool, not a remote multi-user server). A
    plain <a href="file://..."> link clicked in the browser gets blocked
    or sandboxed by the browser itself when navigated to from an http://
    page — that's what was producing the 404-looking failure. Running
    `xdg-open` server-side bypasses that entirely: it asks the desktop
    environment to open the path the same way double-clicking it would.

    Returns True if the command was launched successfully, False
    otherwise (e.g. xdg-open isn't installed, or the desktop has no
    handler configured). Non-fatal either way — the caller should treat
    a False return as "user can still open it manually."
    """
    if not shutil.which("xdg-open"):
        if log_callback:
            log_callback(
                "⚠ xdg-open not found — cannot auto-open locally. "
                "Install it (sudo apt install xdg-utils) or open manually: " + path
            )
        return False
    try:
        subprocess.Popen(
            ["xdg-open", path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # detach so it doesn't block/die with this thread
        )
        if log_callback:
            log_callback(f"Opened {path} locally via xdg-open.")
        return True
    except Exception as e:
        if log_callback:
            log_callback(f"Failed to auto-open {path}: {e}")
        return False


def get_device_version(ip, log_callback=None, username="root", password="analog", timeout=15):
    """
    Reads the firmware version string off the device after an update, to
    confirm the new build actually took. PlutoSDR firmware exposes this at
    /etc/version (plain text, e.g. "v0.38"). Falls back to None if it
    can't be read — this is a confirmation nicety, not load-bearing.
    Requires sshpass, same as ssh_verify.
    """
    if not shutil.which("sshpass"):
        return None

    cmd = [
        "sshpass", "-p", password,
        "ssh", "-o", "StrictHostKeyChecking=accept-new",
        "-o", f"ConnectTimeout={timeout}",
        f"{username}@{ip}",
        "cat /etc/version",
    ]

    if log_callback:
        log_callback("Reading /etc/version from device to confirm firmware build ...")

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 5)

    if result.returncode == 0 and result.stdout.strip():
        version = result.stdout.strip()
        if log_callback:
            log_callback(f"Device reports firmware version: {version}")
        return version

    if log_callback:
        log_callback("Could not read /etc/version (non-fatal — device may use a different version file).")
    return None