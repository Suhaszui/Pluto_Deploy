import subprocess

PLUTO_IP = "192.168.2.1"

# Set to True to bypass connection check during layout testing
DEBUG_FORCE_CONNECTED = False

# Password is set at runtime by the dashboard view after the user submits it.
# Never hardcode it here.
_pluto_password = None

def set_password(password: str):
    global _pluto_password
    _pluto_password = password

def get_password() -> str:
    return _pluto_password or ""


# ── Low-level runners ──────────────────────────────────────────────────────

def run_command(command):
    """Run any local subprocess command (list form)."""
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=10
        )
        return result.stdout.strip()
    except Exception as e:
        return str(e)


def _clear_host_key():
    """Remove the stored host key for PLUTO_IP from known_hosts."""
    subprocess.run(
        ["ssh-keygen", "-R", PLUTO_IP],
        capture_output=True, text=True
    )


import shutil
import os
import tempfile
import stat

def _sshpass_available():
    return shutil.which("sshpass") is not None


def _base_ssh_flags():
    """
    Use the real known_hosts file so SSH doesn't warn on every call.
    StrictHostKeyChecking=accept-new accepts new hosts silently but
    rejects changed keys (safe default).
    """
    return [
        "-o", "ConnectTimeout=5",
        "-o", "StrictHostKeyChecking=accept-new",
    ]


def _make_askpass_script(password: str) -> str:
    """Temp script that echoes the password for SSH_ASKPASS."""
    fd, path = tempfile.mkstemp(suffix=".sh", prefix="pluto_askpass_")
    with os.fdopen(fd, "w") as f:
        f.write(f'#!/bin/sh\necho {shutil.quote(password)}\n')
    os.chmod(path, stat.S_IRWXU)
    return path


def _run_raw(remote_command, timeout=30):
    """
    Execute a single SSH connection to Pluto.
    Uses sshpass if available, otherwise SSH_ASKPASS script.
    Returns the subprocess result.
    """
    password = get_password()
    askpass_script = None

    try:
        base_cmd = ["ssh"] + _base_ssh_flags() + [f"root@{PLUTO_IP}", remote_command]
        env = None

        if password:
            if _sshpass_available():
                cmd = ["sshpass", "-p", password] + base_cmd
            else:
                askpass_script = _make_askpass_script(password)
                env = os.environ.copy()
                env["SSH_ASKPASS"] = askpass_script
                env["SSH_ASKPASS_REQUIRE"] = "force"
                env.pop("DISPLAY", None)
                cmd = base_cmd
        else:
            cmd = base_cmd

        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, env=env
        )
    finally:
        if askpass_script and os.path.exists(askpass_script):
            os.unlink(askpass_script)


def run_ssh(command):
    """
    Run one SSH command on Pluto. Retries once on host key mismatch.
    """
    try:
        result = _run_raw(command)

        if "REMOTE HOST IDENTIFICATION HAS CHANGED" in result.stderr:
            _clear_host_key()
            result = _run_raw(command)

        output = result.stdout.strip()
        if result.returncode != 0 and not output:
            return result.stderr.strip() or "Unavailable"
        return output

    except subprocess.TimeoutExpired:
        return "Timeout"
    except Exception as e:
        return f"Error: {e}"


# ── Connection check ───────────────────────────────────────────────────────

def is_pluto_connected():
    if DEBUG_FORCE_CONNECTED:
        return True

    # Method 1: mount table
    try:
        r = subprocess.run(
            ["bash", "-c", "mount | grep -i pluto"],
            capture_output=True, text=True
        )
        if r.returncode == 0 and r.stdout.strip():
            return True
    except Exception:
        pass

    # Method 2: ping
    try:
        r = subprocess.run(
            ["ping", "-c", "1", "-W", "2", PLUTO_IP],
            capture_output=True, text=True
        )
        if r.returncode == 0:
            return True
    except Exception:
        pass

    # Method 3: SSH echo (reuses run_ssh which handles password automatically)
    try:
        result = run_ssh("echo ok")
        if result.strip() == "ok":
            return True
    except Exception:
        pass

    return False


# ── Single-connection batched fetch ───────────────────────────────────────
#
# PlutoSDR runs dropbear which only allows ONE SSH session at a time.
# Sending 20 parallel connections causes "Connection reset by peer" for
# all but the first. Instead we chain every command in one shell session
# separated by a unique delimiter, then split the output client-side.

_SEP = "PLUTOSEP"

# Ordered list of (context_key, shell_command).
# Commands run sequentially inside a single SSH session.
_BATCH = [
    ("hostname",           "hostname"),
    ("linux_version",      "uname -a"),
    ("kernel",             "uname -r"),
    ("cpu",                "uname -m"),
    ("cpu_info_summary",   "grep -m1 'model name' /proc/cpuinfo | cut -d: -f2- | xargs && echo \"$(nproc) cores\""),
    ("cpu_usage",          "top -bn1 | grep 'Cpu(s)' | awk '{print $2+$4\"% used, \"$8\"% idle\"}'"),
    ("temperature",        "f=/sys/class/thermal/thermal_zone0/temp; [ -f $f ] && awk '{printf \"%.1f°C\",$1/1000}' $f || echo 'N/A'"),
    ("memory_detail",      "free -m | awk 'NR==2{printf \"Used: %s MB / Total: %s MB (Free: %s MB)\",$3,$2,$4}'"),
    ("memory",             "free -m"),
    ("filesystem",         "df -h"),
    ("mounts",             "mount"),
    ("uptime_pretty",      "uptime | awk -F'up ' '{print $2}' | awk -F',' '{print $1}'"),
    ("uptime",             "uptime"),
    ("system_time",        "date"),
    ("load_detail",        "awk '{print \"1 min: \"$1\"  5 min: \"$2\"  15 min: \"$3}' /proc/loadavg"),
    ("load",               "cat /proc/loadavg"),
    ("network_interfaces", "ip -o addr show | awk '!/^[0-9]+: lo/{print $2\": \"$4}'"),
    ("active_connections", "ss -t state established 2>/dev/null | tail -n +2 | wc -l"),
    ("processes",          "ps aux --sort=-%cpu | awk 'NR==1||NR<=9{printf \"%-10s %-6s %-5s %s\\n\",$1,$2,$3,$11}'"),
    ("dmesg_errors",       "dmesg --level=err,warn 2>/dev/null | tail -5 || echo 'No recent errors'"),
    ("cpu_info",           "cat /proc/cpuinfo"),
]


def fetch_all_data() -> dict:
    """
    Fetch every metric in ONE SSH connection.
    Commands are chained with echo-delimiter separators so output can be
    split client-side — no matter how many metrics we collect, Pluto's
    dropbear only sees a single login.
    """
    results = {"ip": PLUTO_IP}

    # Build one big shell string with delimiters between each command
    parts = []
    for _, cmd in _BATCH:
        # Wrap each command so errors go to stdout too (visible in the card)
        parts.append(f'echo "{_SEP}"; ( {cmd} ) 2>&1')
    big_command = "; ".join(parts)

    try:
        result = _run_raw(big_command, timeout=40)

        if "REMOTE HOST IDENTIFICATION HAS CHANGED" in result.stderr:
            _clear_host_key()
            result = _run_raw(big_command, timeout=40)

        # Split on delimiter; first element is empty (before first SEP)
        sections = result.stdout.split(_SEP + "\n")
        # sections[0] is empty, sections[1] is first command output, etc.
        for i, (key, _) in enumerate(_BATCH):
            idx = i + 1
            results[key] = sections[idx].strip() if idx < len(sections) else "Unavailable"

    except subprocess.TimeoutExpired:
        for key, _ in _BATCH:
            results[key] = "Timeout"
    except Exception as e:
        for key, _ in _BATCH:
            results[key] = f"Error: {e}"

    return results