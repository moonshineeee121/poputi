"""Шаги features/bookings/view_bookings.feature: свои брони и защита чужих."""
from behave import given, then, when, use_step_matcher
from django.urls import reverse
from django.utils.formats import date_format
from django.utils import timezone

from bookings.models import Booking
from tests.support import (
    BOOKING_STATUSES, application_url, assert_booking_visible, body, booking_article,
    context_rows, make_booking, make_departure,
)

use_step_matcher("re")


@given("существуют брони")
def existing_bookings(context):
    for row in context.table:
        make_departure(context, row["выезд"], tour_name=row["выезд"].split()[0], start=row["начало"])
        booking = make_booking(context, row["путешественник"], row["мест"], row["выезд"], row["номер"], BOOKING_STATUSES[row["состояние"]])
        context.booking_rows.append((dict(row.items()), booking.pk))


@given("у Анны нет бронирований")
def no_bookings(context):
    assert not Booking.objects.filter(user=context.user).exists()


@given(r'у Бориса есть бронь "(?P<alias>[^"]+)" на выезд "(?P<label>[^"]+)" на (?P<seats>\d+) места')
def boris_booking(context, alias, label, seats):
    make_booking(context, "Борис", seats, label, alias)


@given("Анна не является организатором этого выезда")
def not_organizer(context):
    booking = next(iter(context.bookings.values()))
    assert booking.departure.tour.organizer_id != context.user.pk


@given(r'у Анны есть бронь "(?P<alias>[^"]+)" на выезд "(?P<label>[^"]+)"')
def annas_booking(context, alias, label):
    make_booking(context, "Анна", 1, label, alias)


@when("Анна просматривает свои бронирования")
def view_own_bookings(context):
    context.response = context.client.get(reverse("bookings:mine"))


@when(r'Анна пытается просмотреть бронь "(?P<alias>[^"]+)" как свою')
@when(r'посетитель пытается просмотреть бронь "(?P<alias>[^"]+)"')
def view_booking_by_reference(context, alias):
    booking = context.bookings[alias]
    context.response = context.client.get(application_url("bookings:detail", booking.reference))


@then(r'список содержит только брони "(?P<first>[^"]+)" и "(?P<second>[^"]+)"')
def only_own_bookings(context, first, second):
    actual = context_rows(context.response, "bookings")
    expected = {context.bookings[first].pk, context.bookings[second].pk}
    assert {booking.pk for booking in actual} == expected
    for alias in (first, second):
        assert_booking_visible(context.response, context.bookings[alias])
    for alias, booking in context.bookings.items():
        if alias not in (first, second):
            assert booking.code not in body(context.response)


@then("для каждой брони показаны номер, выезд, дата начала, количество мест и состояние из исходных данных")
def booking_fields_visible(context):
    rows = context_rows(context.response, "bookings")
    expected_rows = {pk: row for row, pk in context.booking_rows}
    for booking in rows:
        expected = expected_rows[booking.pk]
        assert booking.seats == int(expected["мест"])
        assert booking.status == BOOKING_STATUSES[expected["состояние"]]
        assert booking.departure_id == context.departures[expected["выезд"]].pk
        article = booking_article(context.response, booking)
        for value in (booking.code, booking.departure.tour.name, booking.get_status_display(), f"{booking.seats} чел."):
            assert value in article
        start = date_format(timezone.localtime(booking.departure.starts_at), "j E Y")
        assert start in article


@then("список бронирований пуст")
def empty_booking_list(context):
    assert context_rows(context.response, "bookings") == []


@then("Анна видит сообщение об отсутствии своих бронирований")
def no_bookings_message(context):
    assert "Ваша история ещё впереди" in body(context.response)


@then("Анна получает отказ в просмотре чужой брони")
def foreign_booking_forbidden(context):
    assert context.response.status_code in (403, 404)


@then(r'сведения о выезде, количестве мест и владельце брони "(?P<alias>[^"]+)" не отображаются')
@then(r'сведения о брони "(?P<alias>[^"]+)" не отображаются')
def no_booking_details(context, alias):
    booking = context.bookings[alias]
    assert context.response.status_code in (302, 403, 404)
    assert booking.code not in body(context.response)
    assert booking.departure.tour.program not in body(context.response)
    assert 'data-booking-code=' not in body(context.response)


@then(r'она видит бронь "(?P<alias>[^"]+)" на выезд "(?P<label>[^"]+)" на (?P<seats>\d+) места в состоянии "(?P<status>[^"]+)"')
def archived_tour_booking_visible(context, alias, label, seats, status):
    expected = context.bookings[alias]
    rows = context_rows(context.response, "bookings")
    assert expected.pk in [booking.pk for booking in rows]
    expected.refresh_from_db()
    assert expected.departure_id == context.departures[label].pk
    assert expected.seats == int(seats) and expected.status == BOOKING_STATUSES[status]
    assert_booking_visible(context.response, expected)
