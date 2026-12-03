"""Шаги features/bookings/cancel_booking.feature: возврат мест ровно один раз."""
from uuid import uuid4

from behave import given, then, when, use_step_matcher
from django.db.models import Sum
from django.test import Client
from django.urls import reverse

from bookings.models import Booking
from bookings.services import BookingError, cancel_booking
from tours.models import Departure
from tests.catalog_html import parse_html
from tests.support import (
    assert_booking_visible, assert_inventory, assert_status, booking_card,
    concurrent_calls, make_booking, personal_bookings,
)

use_step_matcher("re")


@given(r'остальные путешественники занимают (?P<seats>\d+) подтверждённых места на выезде "(?P<label>[^"]+)"')
def other_bookings(context, seats, label):
    make_booking(context, "fixture_traveler", seats, label)


def attempt_cancellation(context, alias, *, from_list=False):
    booking = context.bookings[alias]
    target = reverse("bookings:cancel", args=[booking.reference])
    if from_list:
        page = context.client.get(reverse("bookings:mine"))
        form, = booking_card(page, booking).find("form", attribute="data-cancel-form")
        assert form.attributes["method"].lower() == "post"
        assert form.attributes["action"] == target
        assert any("Отменить бронь" in button.text for button in form.find("button"))
        target = form.attributes["action"]
    context.response = context.client.post(target, follow=True)


@given(r'Анна уже отменила свою бронь "(?P<alias>[^"]+)"')
def previously_cancelled(context, alias):
    attempt_cancellation(context, alias, from_list=True)
    assert context.response.redirect_chain == [(reverse("bookings:mine"), 302)]
    assert_status(context.bookings[alias], Booking.Status.CANCELLED)


@given(r'бронирование выезда "(?P<label>[^"]+)" закрыто организатором')
def closed_sales(context, label):
    departure = context.departures[label]
    organizer = Client()
    organizer.force_login(departure.tour.organizer)
    response = organizer.post(reverse("tours:departure_close", args=[departure.pk]))
    assert response.status_code in (302, 303)
    departure.refresh_from_db()
    assert departure.status == Departure.Status.CLOSED


@when(r'Анна отменяет свою бронь "(?P<alias>[^"]+)"')
def cancel_own(context, alias):
    attempt_cancellation(context, alias, from_list=True)
    assert context.response.redirect_chain == [(reverse("bookings:mine"), 302)]


@when(r'Анна (?:пытается отменить свою|повторно пытается отменить) бронь "(?P<alias>[^"]+)"')
@when(r'Борис пытается отменить бронь Анны "(?P<alias>[^"]+)"')
def cancel(context, alias):
    attempt_cancellation(context, alias)


@when(r'посетитель пытается отменить бронь "(?P<alias>[^"]+)"')
def guest_cancellation(context, alias):
    context.response = context.client.post(reverse("bookings:cancel", args=[context.bookings[alias].reference]))


@when(r'Анна одновременно отправляет два запроса отмены одной брони "(?P<alias>[^"]+)"')
def simultaneous_cancellation(context, alias):
    booking = context.bookings[alias]
    context.results = concurrent_calls([
        lambda: cancel_booking(user=context.user, reference=booking.reference),
        lambda: cancel_booking(user=context.user, reference=booking.reference),
    ], departure_id=booking.departure_id)
    successes = [result for result in context.results if isinstance(result, Booking)]
    assert successes and all(result.pk == booking.pk and result.status == Booking.Status.CANCELLED for result in successes)
    assert all(
        isinstance(result, Booking)
        or isinstance(result, BookingError) and result.code == "already_cancelled"
        for result in context.results
    ), context.results


@then(r'бронь "(?P<alias>[^"]+)" (?:показана в её списке в состоянии|остаётся в состоянии) "отменена"')
def cancelled_booking(context, alias):
    booking = context.bookings[alias]
    assert_status(booking, "cancelled")
    assert booking.cancelled_at is not None
    response, rows = personal_bookings(context)
    assert booking.pk in [row.pk for row in rows]
    assert_booking_visible(response, booking)


@then(r'бронь (?:Анны )?"(?P<alias>[^"]+)" остаётся подтверждённой на (?P<seats>\d+) места')
def still_confirmed(context, alias, seats):
    assert_status(context.bookings[alias], "confirmed", seats)


@then("Борис получает отказ в отмене чужой брони")
def forbidden_cancellation(context):
    assert context.response.status_code in (403, 404)
    page, = parse_html(context.response).find("main")
    assert "Бронь недоступна" in page.text or "Доступ запрещён" in page.text


@then(r'брони остальных путешественников по-прежнему подтверждают (?P<seats>\d+) места')
def others_unchanged(context, seats):
    occupied = Booking.objects.filter(user__username="fixture_traveler", status="confirmed").aggregate(total=Sum("seats"))["total"]
    assert occupied == int(seats)


@then(r'организатор видит на выезде "(?P<label>[^"]+)" (?P<free>\d+) свободных места')
def organizer_inventory(context, label, free):
    assert_inventory(context, label, free)
    departure = context.departures[label]
    organizer = Client()
    organizer.force_login(departure.tour.organizer)
    response = organizer.get(reverse("tours:departure_bookings", args=[departure.pk]))
    assert response.status_code == 200
    counters, = parse_html(response).find("section", attribute="data-departure-occupancy")
    available, = counters.find("dd", attribute="data-available")
    assert available.text == free


@then(r'новые бронирования выезда "(?P<label>[^"]+)" остаются недоступны')
def sales_still_closed(context, label):
    departure = context.departures[label]
    departure.refresh_from_db()
    assert departure.status == Departure.Status.CLOSED
    visitor = Client()
    visitor.force_login(context.user)
    key = uuid4()
    response = visitor.post(reverse("bookings:create", args=[departure.pk]), {"seats": 1, "request_key": str(key)})
    assert response.status_code in (400, 409)
    page, = parse_html(response).find("main")
    assert "Бронирование этого выезда закрыто" in page.text
    assert not Booking.objects.filter(user=context.user, request_key=key).exists()
    assert_inventory(context, label, departure.available_seats)
