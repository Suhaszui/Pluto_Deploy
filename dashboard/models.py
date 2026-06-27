from django.db import models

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