from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .forms import DepartureForm, TourForm
from .models import Departure, Tour


def owned_tour(request, tour_id, *, lock=False):
    tours = Tour.objects.filter(organizer=request.user)
    if lock:
        tours = tours.select_for_update()
    return get_object_or_404(tours, pk=tour_id)


def owned_departure(request, departure_id):
    departures = Departure.objects.select_related("tour").filter(tour__organizer=request.user)
    return get_object_or_404(departures, pk=departure_id)


def lock_departure(request, departure_id):
    # Match the order of the booking transaction: lock the tour before its departure.
    tours = Tour.objects.filter(organizer=request.user).select_for_update(of=("self",))
    tour = get_object_or_404(tours, departures__pk=departure_id)
    departure = get_object_or_404(Departure.objects.select_for_update(), pk=departure_id, tour=tour)
    departure.tour = tour
    return departure


@login_required
@require_safe
def mine(request):
    tours = request.user.tours.annotate(departure_count=Count("departures")).order_by("is_archived", "name", "pk")
    return render(request, "tours/organizer_tours.html", {"tours": tours})


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit_tour(request, tour_id=None):
    creating = tour_id is None
    if request.method == "POST":
        with transaction.atomic():
            tour = Tour(organizer=request.user) if creating else owned_tour(request, tour_id, lock=True)
            form = TourForm(request.POST, instance=tour)
            if form.is_valid():
                try:
                    with transaction.atomic():
                        form.save()
                except IntegrityError:
                    # The submitted slug may have been taken after form validation.
                    if not creating or not Tour.objects.filter(slug=form.cleaned_data["slug"]).exists():
                        raise
                    form.add_error("slug", "Этот адрес уже занят. Обновите страницу и попробуйте снова.")
                else:
                    if creating:
                        messages.success(request, "Тур опубликован.")
                        return redirect("tours:departures", tour_id=tour.pk)
                    messages.success(request, "Изменения сохранены.")
                    return redirect("tours:mine")
    else:
        tour = Tour(organizer=request.user) if creating else owned_tour(request, tour_id)
        form = TourForm(instance=tour)
    return render(request, "tours/organizer_form.html", {
        "form": form,
        "title": "Новый тур" if creating else "Редактирование тура",
        "submit_label": "Опубликовать тур" if creating else "Сохранить изменения",
    }, status=400 if request.method == "POST" else 200)


@login_required
@require_POST
@transaction.atomic
def archive_tour(request, tour_id):
    tour = owned_tour(request, tour_id, lock=True)
    if not tour.is_archived:
        tour.is_archived = True
        tour.save(update_fields=["is_archived"])
    messages.success(request, "Тур в архиве. Существующие бронирования сохранены.")
    return redirect("tours:mine")


@login_required
@require_safe
def departures(request, tour_id):
    tour = owned_tour(request, tour_id)
    trips = tour.departures.order_by("starts_at", "pk")
    return render(request, "tours/organizer_departures.html", {"tour": tour, "departures": trips})


def save_departure(form):
    if not form.is_valid():
        return False
    try:
        form.save()
    except ValidationError as error:
        form.add_error(None, error)
        return False
    return True


def departure_form_page(request, form, tour, *, creating):
    return render(request, "tours/organizer_form.html", {
        "form": form,
        "tour": tour,
        "title": "Новый выезд" if creating else "Редактирование выезда",
        "submit_label": "Добавить выезд" if creating else "Сохранить изменения",
    }, status=400 if request.method == "POST" else 200)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def departure_create(request, tour_id):
    if request.method == "POST":
        with transaction.atomic():
            tour = owned_tour(request, tour_id, lock=True)
            form = DepartureForm(request.POST, instance=Departure(tour=tour))
            if tour.is_archived:
                form.is_valid()
                form.add_error(None, "К архивному туру нельзя добавить выезд.")
            elif save_departure(form):
                messages.success(request, "Выезд добавлен в карточку тура.")
                return redirect("tours:departures", tour_id=tour.pk)
    else:
        tour = owned_tour(request, tour_id)
        if tour.is_archived:
            messages.error(request, "К архивному туру нельзя добавить выезд.")
            return redirect("tours:departures", tour_id=tour.pk)
        form = DepartureForm(instance=Departure(tour=tour))
    return departure_form_page(request, form, tour, creating=True)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def departure_update(request, departure_id):
    if request.method == "POST":
        with transaction.atomic():
            departure = lock_departure(request, departure_id)
            form = DepartureForm(request.POST, instance=departure)
            if save_departure(form):
                messages.success(request, "Изменения выезда сохранены.")
                return redirect("tours:departures", tour_id=departure.tour_id)
    else:
        departure = owned_departure(request, departure_id)
        form = DepartureForm(instance=departure)
    return departure_form_page(request, form, departure.tour, creating=False)


@login_required
@require_POST
@transaction.atomic
def departure_close(request, departure_id):
    departure = lock_departure(request, departure_id)
    if departure.status == Departure.Status.OPEN:
        departure.status = Departure.Status.CLOSED
        departure.save(update_fields=["status"])
        messages.success(request, "Бронирование закрыто. Существующие бронирования сохранены.")
    return redirect("tours:departures", tour_id=departure.tour_id)


@login_required
@require_POST
@transaction.atomic
def departure_archive(request, departure_id):
    departure = lock_departure(request, departure_id)
    if departure.status != Departure.Status.ARCHIVED:
        departure.status = Departure.Status.ARCHIVED
        departure.save(update_fields=["status"])
        messages.success(request, "Выезд в архиве. История бронирований сохранена.")
    return redirect("tours:departures", tour_id=departure.tour_id)


@login_required
@require_safe
def departure_bookings(request, departure_id):
    departure = owned_departure(request, departure_id)
    bookings = departure.bookings.select_related("user").order_by("-created_at", "-pk")
    return render(request, "tours/organizer_bookings.html", {"departure": departure, "bookings": bookings})
