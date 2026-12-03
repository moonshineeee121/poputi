import uuid
from django import forms


class BookingForm(forms.Form):
    quantity_error = "Укажите целое положительное количество мест."
    seats = forms.IntegerField(
        label="Количество участников",
        min_value=1,
        initial=1,
        error_messages={
            "required": quantity_error,
            "invalid": quantity_error,
            "min_value": quantity_error,
        },
        widget=forms.NumberInput(attrs={"inputmode": "numeric", "data-seats": ""}),
    )
    request_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)
