import subprocess

PLUTO_IP = "192.168.2.1"


def run_command(command):
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=10
        )

        return result.stdout.strip()

    except Exception as e:
        return str(e)




def is_pluto_connected():

    try:

        result = subprocess.run(
            [
                "bash",
                "-c",
                "mount | grep PlutoSDR"
            ],
            capture_output=True,
            text=True
        )

        return result.returncode == 0

    except Exception:

        return False


import subprocess
def get_linux_version():
    return run_command([
        "ssh",
        f"root@{PLUTO_IP}",
        "uname -a"
    ])


def get_memory_usage():
    return run_command([
        "ssh",
        f"root@{PLUTO_IP}",
        "free -m"
    ])


def get_filesystem_usage():
    return run_command([
        "ssh",
        f"root@{PLUTO_IP}",
        "df -h"
    ])


def get_uptime():
    return run_command([
        "ssh",
        f"root@{PLUTO_IP}",
        "uptime"
    ])


def get_cpu_info():
    return run_command([
        "ssh",
        f"root@{PLUTO_IP}",
        "cat /proc/cpuinfo"
    ])


def get_mounts():
    return run_command([
        "ssh",
        f"root@{PLUTO_IP}",
        "mount"
    ])