from django.shortcuts import render, redirect
from django.utils import timezone

from .models import (
    FirmwareUpload,
    DeploymentLog,
    BuildJob
)

from .forms import FirmwareUploadForm

from .pluto_utils import is_pluto_connected

from .deployment_utils import deploy_firmware

from .verification_utils import wait_for_pluto

from .device_info_utils import (
    get_linux_version,
    get_memory,
    get_filesystem,
    get_uptime
)

from .build_utils import (
    repo_exists,
    update_repo,
    get_versions,
    checkout_version,
    build_firmware,
    verify_build_artifacts,
    artifact_count,
    copy_build_directory,
    current_tag,
    )

def dashboard(request):

    total_firmware = FirmwareUpload.objects.count()

    total_deployments = DeploymentLog.objects.count()

    successful_deployments = (
        DeploymentLog.objects.filter(
            status="SUCCESS"
        ).count()
    )

    context = {
        "connected": is_pluto_connected(),
        "total_firmware": total_firmware,
        "total_deployments": total_deployments,
        "successful_deployments": successful_deployments
    }
    linux_version = ""

    memory = ""

    filesystem = ""

    uptime = ""

    if is_pluto_connected():

     linux_version = get_linux_version()

     memory = get_memory()

     filesystem = get_filesystem()

     uptime = get_uptime()
     
    return render(
        request,
        "dashboard/dashboard.html",
        context
    )
    

def upload_firmware(request):

    if request.method == "POST":

        form = FirmwareUploadForm(
            request.POST,
            request.FILES
        )

        if form.is_valid():

            form.save()

            return redirect("/")

    else:

        form = FirmwareUploadForm()

    return render(
        request,
        "dashboard/upload.html",
        {
            "form": form
        }
    )


def firmware_repository(request):

    firmwares = FirmwareUpload.objects.all().order_by(
        "-uploaded_at"
    )

    return render(
        request,
        "dashboard/firmware_repository.html",
        {
            "firmwares": firmwares
        }
    )


def deploy_selected_firmware(
    request,
    firmware_id
):

    firmware = FirmwareUpload.objects.get(
        id=firmware_id
    )

    success = deploy_firmware(
        firmware.firmware.path
    )

    if success:

        online = wait_for_pluto()

        if online:

            DeploymentLog.objects.create(
                firmware_name=firmware.firmware.name,
                status="SUCCESS",
                message="Firmware deployed and Pluto online"
            )

        else:

            DeploymentLog.objects.create(
                firmware_name=firmware.firmware.name,
                status="WARNING",
                message="Firmware copied but Pluto not detected"
            )

    else:

        DeploymentLog.objects.create(
            firmware_name=firmware.firmware.name,
            status="FAILED",
            message="Deployment failed"
        )

    return redirect(
        "/firmwares/"
    )


def deployment_logs(request):

    logs = DeploymentLog.objects.all().order_by(
        "-timestamp"
    )

    return render(
        request,
        "dashboard/deployment_logs.html",
        {
            "logs": logs
        }
    )

def build_page(request):

    versions = get_versions()

    if request.method == "POST":

        version = request.POST.get(
            "version"
        )

        output_path = request.POST.get(
            "repo_path"
        )

        build_job = BuildJob.objects.create(

            version=version,

            status="BUILDING"

        )

        try:

            update_repo()

            checkout_version(
                version
            )

            tag = current_tag()

            code, log, build_time = build_firmware()

            generated, missing = verify_build_artifacts()

            build_job.current_tag = tag

            build_job.build_log = log

            build_job.build_time = build_time

            build_job.artifact_count = len(
                generated
            )

            build_job.completed_at = timezone.now()

            if code == 0 and len(
                missing
            ) == 0:

                copy_build_directory(
                    output_path
                )

                build_job.status = "SUCCESS"

                message = (
                    "Build Successful"
                )

            else:

                build_job.status = "FAILED"

                message = (
                    "Build Failed"
                )

            build_job.save()

            return render(

                request,

                "dashboard/build.html",

                {

                    "versions": versions,

                    "message": message,

                    "version": version,

                    "tag": tag,

                    "build_time": build_time,

                    "generated": generated,

                    "missing": missing,

                    "status": build_job.status,

                    "repo_path": output_path

                }

            )

        except Exception as e:

            build_job.status = "FAILED"

            build_job.build_log = str(
                e
            )

            build_job.completed_at = timezone.now()

            build_job.save()

            return render(

                request,

                "dashboard/build.html",

                {

                    "versions": versions,

                    "message": str(
                        e
                    )

                }

            )

    return render(

        request,

        "dashboard/build.html",

        {

            "versions": versions

        }

    )
