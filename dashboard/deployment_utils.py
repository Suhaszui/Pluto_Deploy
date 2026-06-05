import os
import shutil
import subprocess


PLUTO_MOUNT = "/media/researcher/PlutoSDR"


def deploy_firmware(firmware_path):

    try:

        destination = os.path.join(
            PLUTO_MOUNT,
            "pluto.frm"
        )

        shutil.copy2(
            firmware_path,
            destination
        )

        subprocess.run(
            ["sync"],
            check=True
        )

        subprocess.run(
            [
                "sudo",
                "umount",
                PLUTO_MOUNT
            ],
            check=True
        )

        return True

    except Exception as e:

        print("Deployment Error:", e)

        return False