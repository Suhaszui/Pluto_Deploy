from django import forms
from .models import FirmwareUpload


class FirmwareUploadForm(forms.ModelForm):

    class Meta:
        model = FirmwareUpload
        fields = ["firmware"]