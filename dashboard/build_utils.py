import subprocess
import os
import time
import shutil

from django.conf import settings

REPO_DIR = settings.PLUTO_REPO

def repo_exists():

    return os.path.isdir(
        REPO_DIR
    )

def update_repo():

    subprocess.run(
        [
            "git",
            "fetch",
            "--tags"
        ],
        cwd=REPO_DIR,
        check=True
    )

    try:

        subprocess.run(
            [
                "git",
                "fetch",
                "--unshallow"
            ],
            cwd=REPO_DIR,
            check=True
        )

    except subprocess.CalledProcessError:

        pass

    subprocess.run(
        [
            "git",
            "submodule",
            "update",
            "--init",
            "--recursive"
        ],
        cwd=REPO_DIR,
        check=True
    )

def get_versions():

    result = subprocess.run(
        [
            "git",
            "tag"
        ],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
        check=True
    )

    versions = result.stdout.splitlines()

    versions.sort(
        reverse=True
    )

    return versions

def checkout_version(
    version
):

    subprocess.run(
        [
            "git",
            "checkout",
            version
        ],
        cwd=REPO_DIR,
        check=True
    )

def build_firmware():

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

    result = subprocess.run(
        command,
        cwd=REPO_DIR,
        shell=True,
        executable="/bin/bash",
        capture_output=True,
        text=True
    )

    end_time = time.time()

    build_time = round(
        end_time - start_time,
        2
    )

    build_log = (
        result.stdout
        +
        "\n"
        +
        result.stderr
    )

    return (
        result.returncode,
        build_log,
        build_time
    )

def verify_build_artifacts():

    build_dir = os.path.join(
        REPO_DIR,
        "build"
    )

    required_files = [

        "pluto.frm",

        "pluto.dfu",

        "pluto.itb",

        "rootfs.cpio.gz",

        "zImage",

        "system_top.bit",

        "system_top.xsa",

        "zynq-pluto-sdr.dtb",

        "uboot-env.bin"

    ]

    generated = []

    missing = []

    for file in required_files:

        path = os.path.join(
            build_dir,
            file
        )

        if os.path.exists(
            path
        ):

            generated.append(
                file
            )

        else:

            missing.append(
                file
            )

    return (
        generated,
        missing
    )

def artifact_count():

    generated, missing = verify_build_artifacts()

    return len(
        generated
    )

def current_tag():

    result = subprocess.run(
        [
            "git",
            "describe",
            "--tags"
        ],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
        check=True
    )

    return result.stdout.strip()

def clean_build():

    subprocess.run(
        [
            "make",
            "clean"
        ],
        cwd=REPO_DIR
    )

def get_build_directory():

    return os.path.join(
        REPO_DIR,
        "build"
    )

def copy_build_directory(
    output_path
):

    source = os.path.join(
        REPO_DIR,
        "build"
    )

    destination = os.path.join(
        output_path,
        "build"
    )

    os.makedirs(
        output_path,
        exist_ok=True
    )

    if os.path.exists(
        destination
    ):

        shutil.rmtree(
            destination
        )

    shutil.copytree(
        source,
        destination
    )

    return destination