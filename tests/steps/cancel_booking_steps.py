"""Шаги features/bookings/cancel_booking.feature: возврат мест ровно один раз."""
from behave import given, then, when, use_step_matcher
from django.db.models import Sum
from django.urls import reverse

from bookings.models import Booking
from bookings.services import BookingError, cancel_booking
from tours.models import Departure
from tests.support import (
    assert_booking_visible, assert_inventory, assert_status, concurrent_calls,
    make_booking, personal_bookings,
)

use_step_matcher("re")


@given(r'остальные путешественники занимают (?P<seats>\d+) подтверждённых места на выезде "(?P<label>[^"]+)"')
def other_bookings(context, seats, label):
    make_booking(context, "fixture_traveler", seats, label)


def attempt_cancellation(context, alias):
    context.error = None
    try:
        context.last_booking = cancel_booking(user=context.user, reference=context.bookings[alias].reference)
    except BookingError as error:
        context.error = error


@given(r'Анна уже отменила свою бронь "(?P<alias>[^"]+)"')
def previously_cancelled(context, alias):
    attempt_cancellation(context, alias)
    assert context.error is None


@given(r'бронирование выезда "(?P<label>[^"]+)" закрыто организатором')
def closed_sales(context, label):
    Departure.objects.filter(pk=context.departures[label].pk).update(status="closed")


@when(r'Анна (?:отменяет свою|пытается отменить свою|повторно пытается отменить) бронь "(?P<alias>[^"]+)"')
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
    ])
    assert all(isinstance(result, Booking) for result in context.results), context.results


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
    assert isinstance(context.error, BookingError) and context.error.code == "permission", context.error


@then(r'брони остальных путешественников по-прежнему подтверждают (?P<seats>\d+) места')
def others_unchanged(context, seats):
    occupied = Booking.objects.filter(user__username="fixture_traveler", status="confirmed").aggregate(total=Sum("seats"))["total"]
    assert occupied == int(seats)


@then(r'организатор видит на выезде "(?P<label>[^"]+)" (?P<free>\d+) свободных места')
def organizer_inventory(context, label, free):
    assert_inventory(context, label, free)


@then(r'новые бронирования выезда "(?P<label>[^"]+)" остаются недоступны')
def sales_still_closed(context, label):
    assert Departure.objects.get(pk=context.departures[label].pk).status == "closed"
