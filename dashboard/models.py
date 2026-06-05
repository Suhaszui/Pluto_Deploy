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