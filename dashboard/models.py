from django.db import models
import uuid

class FirmwareUpload(models.Model):

    firmware = models.FileField(
        upload_to="firmware/"
    )

    uploaded_at = models.DateTimeField(
        auto_now_add=True
    )

    status = models.CharField(
        max_length=50,
        default="Uploaded"
    )

    def __str__(self):
        return self.firmware.name

class DeploymentLog(models.Model):

    firmware_name = models.CharField(
        max_length=255
    )

    status = models.CharField(
        max_length=50
    )

    timestamp = models.DateTimeField(
        auto_now_add=True
    )

    message = models.TextField(
        blank=True
    )

    def __str__(self):
        return self.firmware_name

class BuildJob(models.Model):

    version = models.CharField(
        max_length=30
    )

    status = models.CharField(
        max_length=30
    )

    started_at = models.DateTimeField(
        auto_now_add=True
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    current_tag = models.CharField(
        max_length=50,
        blank=True
    )

    build_log = models.TextField(
        blank=True
    )

    build_time = models.FloatField(
        default=0
    )

    artifact_count = models.IntegerField(
        default=0
    )

    def __str__(self):

        return self.version

class BuildJob(models.Model):
    STATUS_CHOICES = [
        ("PENDING",   "Pending"),
        ("CLONING",   "Cloning Repository"),
        ("UPDATING",  "Updating Repository"),
        ("BUILDING",  "Building"),
        ("SUCCESS",   "Success"),
        ("FAILED",    "Failed"),
    ]
 
    MODE_CHOICES = [
        ("EXISTING", "Use Existing Repo"),
        ("CLONE",    "Clone Fresh"),
    ]
 
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
 
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default="EXISTING")
    git_url = models.CharField(max_length=500, blank=True, default="")
    repo_path = models.CharField(max_length=500)          # where the repo lives / was cloned to
    output_path = models.CharField(max_length=500)        # where build/ is copied after success
 
    version = models.CharField(max_length=100, blank=True, default="")
    current_tag = models.CharField(max_length=100, blank=True, default="")
 
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="PENDING")
 
    # Live + final log. Appended to during the build, read by the polling endpoint.
    build_log = models.TextField(blank=True, default="")
 
    build_time = models.FloatField(null=True, blank=True)
    artifact_count = models.IntegerField(default=0)
    missing_count = models.IntegerField(default=0)
 
    error_message = models.TextField(blank=True, default="")
 
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
 
    class Meta:
        ordering = ["-created_at"]
 
    def __str__(self):
        return f"BuildJob({self.id}) {self.version} [{self.status}]"
 
    def append_log(self, line):
        """Append a line to the live log. Saves only the log field for speed."""
        self.build_log = (self.build_log + "\n" + line) if self.build_log else line
        self.save(update_fields=["build_log"])
 
    @property
    def is_running(self):
        return self.status in ("PENDING", "CLONING", "UPDATING", "BUILDING")
 
class FirmwareUpdateJob(models.Model):
    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("DETECTING", "Detecting Device"),
        ("COPYING", "Copying Firmware"),
        ("SYNCING", "Syncing & Unmounting"),
        ("FLASHING", "Flashing (on-device)"),
        ("VERIFYING", "Verifying Connection"),
        ("SUCCESS", "Success"),
        ("FAILED", "Failed"),
    ]
    device_version = models.CharField(max_length=255, blank=True, default="")
    build_job = models.ForeignKey("BuildJob", null=True, blank=True, on_delete=models.SET_NULL)
    frm_path = models.CharField(max_length=512)          # path to pluto.frm being flashed
    mount_path = models.CharField(max_length=512, blank=True)
    target_ip = models.CharField(max_length=64, default="192.168.2.1")
    ejected = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="PENDING")
    build_log = models.TextField(blank=True, default="")
    error_message = models.CharField(max_length=512, blank=True, default="")
    post_flash_mount_path = models.CharField(max_length=500, blank=True, null=True)
    ssh_verified = models.BooleanField(default=False)
    device_uname = models.CharField(max_length=255, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    def append_log(self, line):
        self.build_log = (self.build_log + line + "\n")
        self.save(update_fields=["build_log"])

    @property
    def is_running(self):
        return self.status not in ("SUCCESS", "FAILED")

    @property
    def awaiting_led_confirm(self):
        return self.status == "FLASHING"

