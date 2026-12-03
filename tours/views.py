import unicodedata

from django.db.models import F, Q
from django.shortcuts import render
from django.utils import timezone
from .forms import SearchForm
from .models import Departure, Tour


def open_departures():
    return Departure.objects.filter(tour__is_archived=False, status=Departure.Status.OPEN, starts_at__gt=timezone.now())


def filter_departures(departures, data):
    if data["q"]:
        query = unicodedata.normalize("NFKC", data["q"]).casefold()
        departures = departures.filter(
            Q(tour__name_search__contains=query) | Q(tour__direction_search__contains=query)
        )
    if data["category"]:
        departures = departures.filter(tour__category=data["category"])
    if data["date_from"]:
        departures = departures.filter(starts_at__date__gte=data["date_from"])
    if data["date_to"]:
        departures = departures.filter(starts_at__date__lte=data["date_to"])
    if data["price_from"] is not None:
        departures = departures.filter(price__gte=data["price_from"])
    if data["price_to"] is not None:
        departures = departures.filter(price__lte=data["price_to"])
    if data["guests"]:
        departures = departures.filter(capacity__gte=F("reserved_seats") + data["guests"])
    return departures


def tour_cards(tours, departures):
    cards = {}
    for departure in departures:
        if departure.tour_id not in cards:
            cards[departure.tour_id] = {
                "tour": departure.tour, "departure": departure, "price": departure.price,
            }
        else:
            card = cards[departure.tour_id]
            card["price"] = min(card["price"], departure.price)
    for tour in tours.exclude(pk__in=cards):
        cards[tour.pk] = {"tour": tour, "departure": None, "price": None}
    return list(cards.values())


def home(request):
    filtered = any(field in request.GET for field in SearchForm.base_fields)
    departure_view = filtered or request.GET.get("view") == "departures"
    form = SearchForm(request.GET if filtered else None)
    tours = Tour.objects.filter(is_archived=False)
    available = open_departures()
    departures = available.select_related("tour")
    sort = "date"
    if filtered:
        if form.is_valid():
            departures = filter_departures(departures, form.cleaned_data)
            sort = form.cleaned_data["sort"] or "date"
        else:
            departures = departures.none()

    ordering = {
        "date": ("starts_at", "tour__name", "pk"),
        "price": ("price", "starts_at", "tour__name", "pk"),
        "-price": ("-price", "starts_at", "tour__name", "pk"),
    }
    departures = departures.order_by(*ordering[sort])
    if departure_view:
        cards = [{"tour": trip.tour, "departure": trip, "price": trip.price} for trip in departures]
    else:
        cards = tour_cards(tours, departures)

    return render(request, "tours/home.html", {
        "cards": cards, "search": form, "sort": sort,
        "categories": Tour.Category.choices, "destinations": tours.order_by("pk")[:4],
        "tour_count": tours.count(), "departure_count": available.count(),
        "filtered": filtered, "departure_view": departure_view,
    })


def detail_response(request, tour, form=None, selected_departure=None, status=200):
    from bookings.forms import BookingForm
    departures = list(open_departures().filter(tour=tour).order_by("starts_at", "pk"))
    requested_departure = str(selected_departure.pk) if selected_departure is not None else request.GET.get("departure")
    selected = next((trip for trip in departures if str(trip.pk) == requested_departure), None)
    if selected is None and departures:
        selected = next((trip for trip in departures if trip.available_seats > 0), departures[0])
    return render(request, "tours/detail.html", {
        "tour": tour, "departures": departures,
        "selected": selected, "booking_form": form if form is not None else BookingForm(),
    }, status=status)


def detail(request, slug):
    tour = Tour.objects.select_related("organizer").filter(slug=slug, is_archived=False).first()
    if tour is None:
        return render(request, "tours/unavailable.html", status=404)
    return detail_response(request, tour)
