from datetime import date

from django import forms
from django.contrib.auth.decorators import user_passes_test
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from PIL import Image, UnidentifiedImageError

from .models import Consumer, Meter, MeterReading, SupplyObject

employee_only = user_passes_test(lambda user: user.is_authenticated and user.is_employee)


class HistoryFilter(forms.Form):
    start = forms.DateField(label="С даты", required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    end = forms.DateField(label="По дату", required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    meter = forms.ModelChoiceField(label="Прибор", required=False, queryset=Meter.objects.none())
    kind = forms.ChoiceField(label="Тип записи", required=False, choices=(
        ("", "Все записи"), ("readings", "Показания"), ("contracts", "Договоры"),
        ("meters", "Приборы и замены"), ("repairs", "Ремонты"),
    ))

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["start"] > data["end"]:
            self.add_error("end", "Конечная дата не может быть раньше начальной.")
        return data


def page_for(request, records, size=20):
    return Paginator(records, size).get_page(request.GET.get("page"))


@employee_only
def meter_search(request):
    term = request.GET.get("q", "").strip()
    meters = Meter.objects.select_related("supply_object__consumer").order_by("serial_number", "pk")
    if term:
        meters = meters.filter(serial_number__icontains=term)
    return render(request, "consumers/meter_search.html", {"page": page_for(request, meters), "term": term})


@employee_only
def meter_history(request, pk):
    meter = get_object_or_404(Meter.objects.select_related("supply_object__consumer", "replaced_by"), pk=pk)
    readings = meter.readings.select_related("meter").order_by("-reading_date", "-created_at", "-pk")
    return render(request, "consumers/meter_history.html", {"meter": meter, "page": page_for(request, readings)})


@employee_only
def consumer_reading_history(request, pk):
    consumer = get_object_or_404(Consumer, pk=pk)
    readings = consumer.meter_readings.select_related("meter").order_by("-reading_date", "-created_at", "-pk")
    return render(request, "consumers/consumer_reading_history.html", {
        "consumer": consumer, "page": page_for(request, readings),
    })


@employee_only
def reading_photo(request, pk):
    reading = get_object_or_404(MeterReading, pk=pk)
    if not reading.photo:
        raise Http404
    try:
        image = reading.photo.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    try:
        content_type = Image.MIME.get(Image.open(image).format, "application/octet-stream")
        image.seek(0)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        image.close()
        raise Http404 from None
    response = FileResponse(image, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    return response


@employee_only
def supply_history(request, pk):
    supply = get_object_or_404(SupplyObject.objects.select_related("consumer", "network_object"), pk=pk)
    meters = supply.meters.select_related("replaced_by").order_by("serial_number", "pk")
    form = HistoryFilter(request.GET)
    form.fields["meter"].queryset = meters
    context = {"supply": supply, "form": form}
    if form.is_valid():
        start, end = form.cleaned_data["start"], form.cleaned_data["end"]
        meter, kind = form.cleaned_data["meter"], form.cleaned_data["kind"]
        selected = meters.filter(pk=meter.pk) if meter else meters
        if kind in ("", "readings"):
            readings = MeterReading.objects.filter(meter__in=selected).select_related("meter")
            if start:
                readings = readings.filter(reading_date__gte=start)
            if end:
                readings = readings.filter(reading_date__lte=end)
            context["page"] = page_for(request, readings.order_by("-reading_date", "-created_at", "-pk"))
        if kind in ("", "meters"):
            events = Q()
            if start or end:
                bounds = (start or date.min, end or date.max)
                events = Q(install_date__range=bounds) | Q(replacement_date__range=bounds)
            context["meters"] = selected.filter(events)
            context["show_meters"] = True
        if kind in ("", "contracts"):
            contracts = supply.contracts.all()
            if start:
                contracts = contracts.filter(Q(end_date__gte=start) | Q(end_date__isnull=True))
            if end:
                contracts = contracts.filter(start_date__lte=end)
            context.update(contracts=contracts, show_contracts=True)
        if kind in ("", "repairs"):
            repairs = supply.network_object.repairs.all() if supply.network_object_id else None
            if repairs is not None:
                if start:
                    repairs = repairs.filter(planned_end__gte=start)
                if end:
                    repairs = repairs.filter(planned_start__lte=end)
            context.update(repairs=repairs, show_repairs=True)
    return render(request, "consumers/supply_history.html", context)
