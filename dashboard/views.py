import os
import threading

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from .models import BuildJob, FirmwareUpdateJob
from . import build_utils as bu
from . import firmware_utils as fu
from . import device_info_utils as pluto

from django.shortcuts import render
from django.utils import timezone
from . import device_info_utils as pluto



from django.shortcuts import render
from . import device_info_utils as pluto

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
def _run_build_job(job_id):
    """
    Executed in a background thread. Updates the BuildJob row as it goes
    so the polling endpoint can report live progress.
    """
    job = BuildJob.objects.get(id=job_id)
 
    def log(line):
        job.append_log(line)
 
    try:
        # ── Step 1: get the repo in place ──────────────────────────────
        if job.mode == "CLONE":
            job.status = "CLONING"
            job.save(update_fields=["status"])
            log(f"Cloning {job.git_url} into {job.repo_path} ...")
            bu.clone_repo(job.git_url, job.repo_path, log_callback=log)
            log("Clone complete.")
 
        job.status = "UPDATING"
        job.save(update_fields=["status"])
        log("Fetching tags and updating submodules ...")
        bu.update_repo(job.repo_path, log_callback=log)
 
        log(f"Checking out version {job.version} ...")
        bu.checkout_version(job.repo_path, job.version, log_callback=log)
 
        tag = bu.current_tag(job.repo_path)
        job.current_tag = tag
        job.save(update_fields=["current_tag"])
        log(f"Resolved tag: {tag}")
 
        # ── Step 2: build ───────────────────────────────────────────────
        job.status = "BUILDING"
        job.save(update_fields=["status"])
        log("Starting firmware build ...")
 
        code, _full_log, build_time = bu.build_firmware(job.repo_path, log_callback=log)
 
        job.build_time = build_time
        job.save(update_fields=["build_time"])
 
        generated, missing = bu.verify_build_artifacts(job.repo_path)
        job.artifact_count = len(generated)
        job.missing_count = len(missing)
        job.completed_at = timezone.now()
 
        if code == 0 and not missing:
            log("Copying build output to destination ...")
            bu.copy_build_directory(job.repo_path, job.output_path)
            job.status = "SUCCESS"
            log(f"Build SUCCESS in {build_time}s — output copied to {job.output_path}")
        else:
            job.status = "FAILED"
            job.error_message = f"Build exited with code {code}, {len(missing)} artifact(s) missing."
            log(job.error_message)
 
        job.save()
 
    except Exception as e:
        job.status = "FAILED"
        job.error_message = str(e)
        job.completed_at = timezone.now()
        log(f"ERROR: {e}")
        job.save()
 
 
# ── Views ────────────────────────────────────────────────────────────────
 
def build_page(request):
    """
    GET  → show the build form (+ history list)
    POST → create a BuildJob, kick off background thread, redirect to
           the job-specific page where polling takes over.
    """
    history = BuildJob.objects.all()[:15]
 
    if request.method == "POST":
        mode = request.POST.get("mode", "EXISTING")
        repo_path = request.POST.get("repo_path", "").strip()
        git_url = request.POST.get("git_url", "").strip()
        output_path = request.POST.get("output_path", "").strip()
        version = request.POST.get("version", "").strip()
 
        errors = []
        if mode == "CLONE":
            if not git_url:
                errors.append("Git URL is required when cloning fresh.")
            if not repo_path:
                errors.append("Clone destination path is required.")
        else:
            if not repo_path:
                errors.append("Repository path is required.")
            elif not bu.repo_exists(repo_path):
                errors.append(f"No git repository found at '{repo_path}'.")
 
        if not output_path:
            errors.append("Build output path is required.")
 
        # Version is now selected up front for BOTH modes — for CLONE mode
        # the user fetches remote tags via /build/remote-versions/ before
        # this form section is even revealed, so it should always be present.
        if not version:
            errors.append("Please select a version to build.")
 
        if errors:
            versions = bu.get_versions(repo_path) if (mode == "EXISTING" and bu.repo_exists(repo_path)) else []
            return render(request, "dashboard/build.html", {
                "errors": errors,
                "mode": mode,
                "history": history,
                "versions": versions,
            })
 
        job = BuildJob.objects.create(
            mode=mode,
            git_url=git_url,
            repo_path=repo_path,
            output_path=output_path,
            version=version,
            status="PENDING",
        )
 
        thread = threading.Thread(target=_run_build_job, args=(job.id,), daemon=True)
        thread.start()
 
        return redirect("build_job_status_page", job_id=job.id)
 
    return render(request, "dashboard/build.html", {
        "history": history,
    })
 
 
def build_job_page(request, job_id):
    """Render the page for a specific (possibly still-running) build job."""
    job = get_object_or_404(BuildJob, id=job_id)
    history = BuildJob.objects.exclude(id=job.id)[:15]
 
    generated, missing = ([], [])
    if job.status in ("SUCCESS", "FAILED") and bu.repo_exists(job.repo_path):
        try:
            generated, missing = bu.verify_build_artifacts(job.repo_path)
        except Exception:
            pass
 
    return render(request, "dashboard/build.html", {
        "job": job,
        "history": history,
        "generated": generated,
        "missing": [m for m in missing] if missing else [],
    })
 
 
def build_job_status(request, job_id):
    """
    JSON polling endpoint. Frontend polls this every ~1.5s while a build
    is running to update the live log and status without a page reload.
    """
    job = get_object_or_404(BuildJob, id=job_id)
 
    generated_count = job.artifact_count
    missing_count = job.missing_count
 
    return JsonResponse({
        "status": job.status,
        "status_display": job.get_status_display(),
        "is_running": job.is_running,
        "log": job.build_log,
        "build_time": job.build_time,
        "current_tag": job.current_tag,
        "artifact_count": generated_count,
        "missing_count": missing_count,
        "error_message": job.error_message,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    })
 
 
def get_remote_versions_ajax(request):
    """
    For CLONE mode: given a git_url, list remote tags WITHOUT cloning.
    Lets the user see available versions before committing to a clone.
    """
    git_url = request.GET.get("git_url", "").strip()
    if not git_url:
        return JsonResponse({"versions": [], "error": "No repository URL provided."})
    try:
        versions = bu.get_remote_versions(git_url)
        if not versions:
            return JsonResponse({"versions": [], "error": "Repository reached, but no tags were found."})
        return JsonResponse({"versions": versions})
    except Exception as e:
        return JsonResponse({"versions": [], "error": str(e)})
 
 
def get_versions_ajax(request):
    """
    Small helper endpoint: given a repo_path, return available git tags.
    Used by the form to populate the version dropdown once a valid
    existing-repo path is entered.
    """
    repo_path = request.GET.get("repo_path", "").strip()
    if not repo_path or not bu.repo_exists(repo_path):
        return JsonResponse({"versions": [], "error": "Repo not found at that path."})
    try:
        versions = bu.get_versions(repo_path)
        return JsonResponse({"versions": versions})
    except Exception as e:
        return JsonResponse({"versions": [], "error": str(e)})


def _run_firmware_detect_and_copy(job_id, sudo_password=None):
    """
    Background thread: detect the mounted Pluto device, copy the .frm,
    sync, and eject. Stops at FLASHING — the next stage (LED-stabilized
    confirmation) is a manual step the user confirms in the UI, since the
    server has no way to observe the device's LEDs.
 
    sudo_password, if supplied from the initial form, is passed straight
    through to fu.sync_and_unmount() for the eject step. It is never
    saved on the job model and never logged.
    """
    job = FirmwareUpdateJob.objects.get(id=job_id)
 
    def log(line):
        job.append_log(line)
 
    try:
        job.status = "DETECTING"
        job.save(update_fields=["status"])
        log("Looking for a mounted PlutoSDR mass-storage volume ...")
 
        mount_path = fu.wait_for_pluto_mount(log_callback=log)
        if not mount_path:
            raise RuntimeError(
                "No PlutoSDR volume found under /media or /run/media. "
                "Make sure the device is plugged in via USB and mounted, then retry."
            )
        job.mount_path = mount_path
        job.save(update_fields=["mount_path"])
        log(f"Found device mounted at {mount_path}")
 
        job.status = "COPYING"
        job.save(update_fields=["status"])
        fu.copy_firmware(job.frm_path, mount_path, log_callback=log)
 
        job.status = "SYNCING"
        job.save(update_fields=["status"])
        fu.sync_and_unmount(mount_path, log_callback=log, sudo_password=sudo_password)
 
        job.ejected = True
        job.status = "FLASHING"
        job.save(update_fields=["ejected", "status"])
        log("Device ejected successfully. Firmware update has started on the Pluto.")
        log("Watch the device LEDs — they will blink while FLASH programming occurs.")
        log("This typically takes about 4 minutes. Do not unplug the device.")
        log("Confirm on this page once LED activity has stabilized and the device has rebooted.")
 
    except Exception as e:
        job.status = "FAILED"
        job.error_message = str(e)
        job.completed_at = timezone.now()
        log(f"ERROR: {e}")
        job.save()
 
 
def _run_firmware_retry_eject(job_id, sudo_password=None):
    """
    Retries the sync-and-eject step for a job that failed BEFORE the
    device was ever successfully ejected (job.ejected == False).
 
    sudo_password, if supplied from the retry form, is used for this one
    attempt only — never saved on the job model, never logged.
    """
    job = FirmwareUpdateJob.objects.get(id=job_id)
 
    def log(line):
        job.append_log(line)
 
    try:
        mount_path = job.mount_path
        if not mount_path or not os.path.isdir(mount_path):
            job.status = "DETECTING"
            job.save(update_fields=["status"])
            log("Mount point not found — re-checking for the PlutoSDR volume ...")
            mount_path = fu.wait_for_pluto_mount(log_callback=log, attempts=4, delay=2)
            if not mount_path:
                raise RuntimeError(
                    "Device is not mounted. If it has already ejected and is flashing "
                    "(LEDs blinking), wait for the LEDs to stabilize and use the "
                    "'LEDs Stabilized' confirmation instead. Otherwise reconnect the "
                    "device via USB and retry."
                )
            job.mount_path = mount_path
            job.save(update_fields=["mount_path"])
 
        job.status = "SYNCING"
        job.error_message = ""
        job.save(update_fields=["status", "error_message"])
        log("Retrying sync & eject ...")
        fu.sync_and_unmount(mount_path, log_callback=log, sudo_password=sudo_password)
 
        job.ejected = True
        job.status = "FLASHING"
        job.save(update_fields=["ejected", "status"])
        log("Device ejected successfully. Firmware update has started on the Pluto.")
        log("Watch the device LEDs — they will blink while FLASH programming occurs.")
        log("This typically takes about 4 minutes. Do not unplug the device.")
        log("Confirm on this page once LED activity has stabilized and the device has rebooted.")
 
    except Exception as e:
        job.status = "FAILED"
        job.error_message = str(e)
        job.completed_at = timezone.now()
        log(f"ERROR: {e}")
        job.save()
 
 
def _resolve_info_html_target(job):
    """
    Single source of truth for 'where is info.html right now' — used by
    both the auto-open-on-success path and the manual re-open button, so
    they never disagree.
    """
    if job.post_flash_mount_path:
        return f"file://{job.post_flash_mount_path}/info.html#firmware"
    return f"http://{job.target_ip}/info.html#firmware"
 
 
def _run_firmware_verify(job_id):
    """
    Ping + SSH verify, then — once SSH confirms the device is back up on
    the new firmware — try to detect the local info.html mass-storage
    volume that reappears after the reboot. If found, that real local
    path is used; otherwise we fall back to the device's own web server.
 
    On success, the resolved target is opened automatically via
    fu.open_path_locally() (xdg-open), server-side — this is what
    actually makes the "open automatically" behavior work, since a
    browser-triggered file:// link from this same page gets blocked.
    """
    job = FirmwareUpdateJob.objects.get(id=job_id)
 
    def log(line):
        job.append_log(line)
 
    try:
        job.status = "VERIFYING"
        job.save(update_fields=["status"])
 
        reachable = fu.ping_host(job.target_ip, log_callback=log)
        if not reachable:
            raise RuntimeError(
                f"{job.target_ip} did not respond to ping. Give the device a few more "
                "seconds to finish rebooting, then retry verification."
            )
 
        fu.fix_known_hosts(job.target_ip, log_callback=log)
        ok, uname = fu.ssh_verify(job.target_ip, log_callback=log)
 
        job.ssh_verified = ok
        job.device_uname = uname
 
        if ok:
            version = fu.get_device_version(job.target_ip, log_callback=log)
            if version:
                job.device_version = version
 
            log("Checking whether the device's local info.html volume has remounted ...")
            post_mount = fu.wait_for_pluto_mount(log_callback=log, attempts=8, delay=2)
            if post_mount:
                job.post_flash_mount_path = post_mount
                log(f"Found local info.html volume at {post_mount}")
            else:
                log("Local info.html volume not found locally — will use the device's own web server instead.")
 
        job.completed_at = timezone.now()
 
        if ok:
            job.status = "SUCCESS"
            log("Firmware update verified — device is back online with new firmware.")
            target = _resolve_info_html_target(job)
            fu.open_path_locally(target, log_callback=log)
        else:
            job.status = "FAILED"
            job.error_message = (
                "Device is reachable via ping but SSH verification failed or was skipped. "
                "Try connecting manually: ssh root@" + job.target_ip
            )
            log(job.error_message)
 
        job.save()
 
    except Exception as e:
        job.status = "FAILED"
        job.error_message = str(e)
        job.completed_at = timezone.now()
        log(f"ERROR: {e}")
        job.save()
 
# ── Views ────────────────────────────────────────────────────────────────
 
def firmware_page(request):
    history = FirmwareUpdateJob.objects.all().order_by("-created_at")[:15]
    recent_builds = BuildJob.objects.filter(status="SUCCESS").order_by("-completed_at")[:8]
 
    preselect_path = request.GET.get("frm_path", "")
 
    if request.method == "POST":
        raw_path = request.POST.get("frm_path", "").strip()
        target_ip = request.POST.get("target_ip", "192.168.2.1").strip() or "192.168.2.1"
        sudo_password = request.POST.get("sudo_password") or None
 
        if not raw_path:
            return render(request, "dashboard/firmware.html", {
                "errors": ["Please enter the path to your pluto.frm or build output folder."],
                "history": history,
                "recent_builds": recent_builds,
            })
 
        candidates = [raw_path]
        if not raw_path.endswith(".frm"):
            candidates.append(os.path.join(raw_path, "pluto.frm"))
            candidates.append(os.path.join(raw_path, "build", "pluto.frm"))
 
        frm_path = next((p for p in candidates if os.path.isfile(p)), None)
 
        if not frm_path:
            return render(request, "dashboard/firmware.html", {
                "errors": [f"Couldn't find pluto.frm at '{raw_path}'. Checked: {', '.join(candidates)}"],
                "history": history,
                "recent_builds": recent_builds,
                "preselect_path": raw_path,
            })
 
        job = FirmwareUpdateJob.objects.create(
            frm_path=frm_path,
            target_ip=target_ip,
            status="PENDING",
        )
 
        thread = threading.Thread(
            target=_run_firmware_detect_and_copy,
            args=(job.id,),
            kwargs={"sudo_password": sudo_password},
            daemon=True,
        )
        thread.start()
 
        return redirect("firmware_job_status_page", job_id=job.id)
 
    return render(request, "dashboard/firmware.html", {
        "history": history,
        "recent_builds": recent_builds,
        "preselect_path": preselect_path,
    })
 
def firmware_job_page(request, job_id):
    job = get_object_or_404(FirmwareUpdateJob, id=job_id)
    history = FirmwareUpdateJob.objects.exclude(id=job.id).order_by("-created_at")[:15]
    successful_builds = BuildJob.objects.filter(status="SUCCESS").order_by("-completed_at")[:20]
 
    return render(request, "dashboard/firmware.html", {
        "job": job,
        "history": history,
        "builds": successful_builds,
    })
 
 
def firmware_job_status(request, job_id):
    """JSON polling endpoint, same pattern as build_job_status."""
    job = get_object_or_404(FirmwareUpdateJob, id=job_id)
 
    info_html_url = _resolve_info_html_target(job) if job.status == "SUCCESS" else None
 
    return JsonResponse({
        "status": job.status,
        "status_display": job.get_status_display(),
        "is_running": job.is_running,
        "awaiting_led_confirm": job.awaiting_led_confirm,
        "log": job.build_log,
        "mount_path": job.mount_path,
        "post_flash_mount_path": job.post_flash_mount_path,
        "info_html_url": info_html_url,
        "target_ip": job.target_ip,
        "ejected": job.ejected,
        "ssh_verified": job.ssh_verified,
        "device_uname": job.device_uname,
        "error_message": job.error_message,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    })
 
 
def firmware_confirm_stabilized(request, job_id):
    job = get_object_or_404(FirmwareUpdateJob, id=job_id)
    if request.method == "POST" and job.status == "FLASHING":
        thread = threading.Thread(target=_run_firmware_verify, args=(job.id,), daemon=True)
        thread.start()
    return JsonResponse({"ok": True})
 
 
def firmware_retry_verify(request, job_id):
    job = get_object_or_404(FirmwareUpdateJob, id=job_id)
    if request.method == "POST" and job.status == "FAILED" and job.ejected:
        job.status = "FLASHING"
        job.error_message = ""
        job.save(update_fields=["status", "error_message"])
        thread = threading.Thread(target=_run_firmware_verify, args=(job.id,), daemon=True)
        thread.start()
    return JsonResponse({"ok": True})
 
 
def firmware_retry_eject(request, job_id):
    job = get_object_or_404(FirmwareUpdateJob, id=job_id)
    if request.method == "POST" and job.status == "FAILED" and not job.ejected:
        sudo_password = request.POST.get("sudo_password") or None
        thread = threading.Thread(
            target=_run_firmware_retry_eject,
            args=(job.id,),
            kwargs={"sudo_password": sudo_password},
            daemon=True,
        )
        thread.start()
    return JsonResponse({"ok": True})
 
 
def firmware_open_info_html(request, job_id):
    """
    Manual re-open, for the 'Open info.html on device' button. Runs the
    exact same server-side xdg-open call as the automatic one — useful
    if the auto-opened tab/window got closed, or auto-open isn't
    installed/configured and the user wants to retry after fixing that.
    """
    job = get_object_or_404(FirmwareUpdateJob, id=job_id)
    if request.method != "POST":
        return JsonResponse({"ok": False})
    target = _resolve_info_html_target(job)
    opened = fu.open_path_locally(target)
    return JsonResponse({"ok": opened, "target": target})
 
