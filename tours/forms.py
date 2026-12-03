from decimal import Decimal
from uuid import uuid4

from django import forms
from django.utils.text import slugify

from .models import Departure, Tour


class SearchForm(forms.Form):
    q = forms.CharField(required=False, max_length=120, label="Направление")
    category = forms.ChoiceField(required=False, choices=[("", "Все путешествия"), *Tour.Category.choices])
    date_from = forms.DateField(required=False, label="Дата начала от", widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(required=False, label="Дата начала до", widget=forms.DateInput(attrs={"type": "date"}))
    price_from = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=2, label="Цена от")
    price_to = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=2, label="Цена до")
    guests = forms.IntegerField(required=False, min_value=1, max_value=100, label="Участники")
    sort = forms.ChoiceField(required=False, choices=[("date", "Сначала ближайшие"), ("price", "Сначала дешевле"), ("-price", "Сначала дороже")])

    def clean(self):
        data = super().clean()
        for start, end, label in [("date_from", "date_to", "дат"), ("price_from", "price_to", "цен")]:
            if data.get(start) is not None and data.get(end) is not None and data[start] > data[end]:
                self.add_error(end, f"Проверьте диапазон {label}: начало больше окончания.")
        return data


class TourForm(forms.ModelForm):
    slug = forms.SlugField(required=False, widget=forms.HiddenInput, max_length=50)

    class Meta:
        model = Tour
        fields = ("name", "slug", "direction", "category", "summary", "program")
        widgets = {
            "summary": forms.Textarea(attrs={"rows": 2}),
            "program": forms.Textarea(attrs={"rows": 7}),
        }

    def clean_slug(self):
        if self.instance.pk:
            return self.instance.slug
        return self.cleaned_data["slug"]

    def clean(self):
        cleaned = super().clean()
        if "slug" in cleaned and not cleaned["slug"]:
            stem = slugify(cleaned.get("name", ""))[:36] or "tour"
            cleaned["slug"] = f"{stem}-{uuid4().hex[:12]}"
        return cleaned


class DepartureForm(forms.ModelForm):
    price = forms.DecimalField(label="Цена за место, ₽", min_value=Decimal("0.01"), max_digits=10, decimal_places=2)
    capacity = forms.IntegerField(label="Вместимость", min_value=1)

    class Meta:
        model = Departure
        fields = ("starts_at", "ends_at", "price", "capacity")
        widgets = {
            name: forms.DateTimeInput(format="%Y-%m-%dT%H:%M:%S", attrs={"type": "datetime-local", "step": 1})
            for name in ("starts_at", "ends_at")
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_booking_history = bool(self.instance.pk and self.instance.bookings.exists())
        if self.has_booking_history:
            for name in ("starts_at", "ends_at"):
                original = getattr(self.instance, name)
                date_format = "%Y-%m-%d %H:%M:%S.%f" if original.microsecond else "%Y-%m-%d %H:%M:%S"
                widget = forms.DateTimeInput(format=date_format, attrs={"readonly": True})
                widget.supports_microseconds = True
                self.fields[name].widget = widget
            self.fields["price"].widget.attrs["readonly"] = True
