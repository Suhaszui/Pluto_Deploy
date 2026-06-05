from django.shortcuts import render, redirect

from .models import (
    FirmwareUpload,
    DeploymentLog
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