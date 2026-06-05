import subprocess
import time


PLUTO_IP = "192.168.2.1"


def wait_for_pluto(timeout=300):

    start_time = time.time()

    while time.time() - start_time < timeout:

        result = subprocess.run(
            [
                "ping",
                "-c",
                "1",
                PLUTO_IP
            ],
            capture_output=True
        )

        if result.returncode == 0:

            return True

        time.sleep(5)

    return False