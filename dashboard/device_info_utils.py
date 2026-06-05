import subprocess


PLUTO_IP = "192.168.2.1"


def run_ssh(command):

    try:

        result = subprocess.run(
            [
                "ssh",
                f"root@{PLUTO_IP}",
                command
            ],
            capture_output=True,
            text=True,
            timeout=10
        )

        return result.stdout.strip()

    except Exception:

        return "Unavailable"


def get_linux_version():

    return run_ssh(
        "uname -a"
    )


def get_memory():

    return run_ssh(
        "free -m"
    )


def get_filesystem():

    return run_ssh(
        "df -h"
    )


def get_uptime():

    return run_ssh(
        "uptime"
    )