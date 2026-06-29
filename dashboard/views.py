from django.shortcuts import render
from django.utils import timezone
from .models import BuildJob
from .build_utils import (
    update_repo,
    get_versions,
    checkout_version,
    current_tag,
    build_firmware,
    verify_build_artifacts,
    copy_build_directory
)
from django.shortcuts import render
from . import device_info_utils as pluto


def dashboard(request):
    """
    GET  → show connection status; if connected and no password in session,
           show the password prompt overlay.
    POST → receive password, store in session, fetch all data and render.
    """

    # ── Handle password submission ─────────────────────────────────────────
    if request.method == "POST":
        password = request.POST.get("pluto_password", "").strip()
        if password:
            request.session["pluto_password"] = password

    # ── Restore password from session ─────────────────────────────────────
    session_password = request.session.get("pluto_password", "")
    if session_password:
        pluto.set_password(session_password)

    # ── Check connection ───────────────────────────────────────────────────
    connected = pluto.is_pluto_connected()

    # ── Base context ───────────────────────────────────────────────────────
    context = {
        "connected":          connected,
        "needs_password":     connected and not session_password,
        "ip":                 "",
        "hostname":           "",
        "linux_version":      "",
        "kernel":             "",
        "cpu":                "",
        "cpu_info":           "",
        "cpu_info_summary":   "",
        "cpu_usage":          "",
        "temperature":        "",
        "memory":             "",
        "memory_detail":      "",
        "filesystem":         "",
        "mounts":             "",
        "uptime":             "",
        "uptime_pretty":      "",
        "system_time":        "",
        "load":               "",
        "load_detail":        "",
        "network_interfaces": "",
        "active_connections": "",
        "processes":          "",
        "dmesg_errors":       "",
    }

    # ── Fetch data (parallel) only when connected + password present ───────
    if connected and session_password:
        data = pluto.fetch_all_data()
        context.update(data)

    return render(request, "dashboard/dashboard.html", context)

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

            if code == 0 and len(missing) == 0:

                copy_build_directory(
                    output_path
                )

                build_job.status = "SUCCESS"

                message = "Build Successful"

            else:

                build_job.status = "FAILED"

                message = "Build Failed"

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

            build_job.build_log = str(e)

            build_job.completed_at = timezone.now()

            build_job.save()

            return render(

                request,

                "dashboard/build.html",

                {

                    "versions": versions,

                    "message": str(e)

                }

            )

    return render(

        request,

        "dashboard/build.html",

        {

            "versions": versions

        }

    )