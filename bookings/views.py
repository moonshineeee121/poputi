from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe
from tours.models import Departure
from tours.views import detail_response
from .forms import BookingForm
from .models import Booking
from .services import BookingError, cancel_booking, create_booking


@login_required
def mine(request):
    bookings = request.user.bookings.select_related("departure__tour")
    return render(request, "bookings/mine.html", {"bookings": bookings, "now": timezone.now()})


def _unavailable(request, title, explanation, *, status):
    return render(request, "bookings/unavailable.html", {
        "title": title,
        "explanation": explanation,
    }, status=status)


def _booking_not_found(request):
    return _unavailable(request, "Бронь недоступна", "Проверьте ссылку или вернитесь к своим бронированиям.", status=404)


@login_required
@require_safe
def detail(request, reference):
    booking = request.user.bookings.select_related("departure__tour__organizer").filter(reference=reference).first()
    if booking is None:
        return _booking_not_found(request)
    return render(request, "bookings/detail.html", {"booking": booking, "now": timezone.now()})


@login_required
@require_POST
def create(request, departure_id):
    departure = get_object_or_404(Departure.objects.select_related("tour"), pk=departure_id)
    form = BookingForm(request.POST)
    if form.is_valid():
        try:
            booking = create_booking(user=request.user, departure_id=departure.pk, **form.cleaned_data)
        except BookingError as exc:
            if exc.code in ("unavailable", "started"):
                return _unavailable(request, "Бронирование недоступно", str(exc), status=400)
            form.add_error(None, str(exc))
        else:
            if booking.status == Booking.Status.CONFIRMED:
                messages.success(request, f"Бронь {booking.code} подтверждена. До встречи в путешествии!")
            else:
                messages.info(request, f"Бронь {booking.code} уже отменена.")
            return redirect("bookings:mine")
    # После ошибки форма должна показать актуальные места и только открытые выезды.
    departure.refresh_from_db()
    if departure.tour.is_archived or departure.status != Departure.Status.OPEN:
        return _unavailable(request, "Бронирование недоступно", "Бронирование этого выезда закрыто.", status=400)
    if departure.starts_at <= timezone.now():
        return _unavailable(request, "Бронирование недоступно", "Выезд уже начался. Выберите другие даты.", status=400)
    return detail_response(request, departure.tour, form=form, selected_departure=departure, status=400)


@login_required
@require_POST
def cancel(request, reference):
    if not Booking.objects.filter(reference=reference, user=request.user).exists():
        return _booking_not_found(request)
    try:
        cancel_booking(user=request.user, reference=reference)
    except BookingError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Бронь отменена.")
    return redirect("bookings:mine")
