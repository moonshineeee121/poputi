"""Шаги features/tours/view_departure_bookings.feature: доступ только владельцу."""
from behave import given, then, when, use_step_matcher

from tests.support import (
    BOOKING_STATUSES, application_url, body, context_rows, make_booking, make_departure,
)

use_step_matcher("re")


@given(r'(?P<owner>Анна|Борис) организует выезд "(?P<label>[^"]+)" вместимостью (?P<capacity>\d+) мест')
def organized_departure(context, owner, label, capacity):
    make_departure(context, label, tour_name=label.split()[0], owner=owner, capacity=capacity)


@given(r'на выезде "(?P<label>[^"]+)" существуют брони')
def departure_bookings(context, label):
    for row in context.table:
        booking = make_booking(context, row["путешественник"], row["мест"], label, row["номер"], BOOKING_STATUSES[row["состояние"]])
        context.booking_rows.append((dict(row.items()), booking.pk))


@given(r'у выезда "(?P<label>[^"]+)" нет бронирований')
def no_departure_bookings(context, label):
    assert not context.departures[label].bookings.exists()


@given(r'на выезд Бориса "(?P<label>[^"]+)" существует бронь "(?P<alias>[^"]+)" путешественника Глеба')
def foreign_traveler_booking(context, label, alias):
    make_booking(context, "Глеб", 1, label, alias)


@given(r'у Бориса есть бронь "(?P<alias>[^"]+)" на выезд Анны "(?P<label>[^"]+)"')
def participant_booking(context, alias, label):
    make_booking(context, "Борис", 1, label, alias)
    context.participant_departure = label


@given(r'у Веры есть бронь "(?P<alias>[^"]+)" на тот же выезд')
def other_participant(context, alias):
    make_booking(context, "Вера", 1, context.participant_departure, alias)


@given(r'на выезде "(?P<label>[^"]+)" существует бронь Бориса "(?P<alias>[^"]+)"')
def booking_hidden_from_guest(context, label, alias):
    make_booking(context, "Борис", 1, label, alias)


@when(r'(?:Анна|Борис|посетитель) (?:просматривает|пытается просмотреть) (?:список всех )?бронировани[яй] выезда "(?P<label>[^"]+)"')
def view_departure_bookings(context, label):
    context.viewed_departure = context.departures[label]
    context.response = context.client.get(application_url("tours:departure_bookings", context.viewed_departure.pk))


@then(r'список содержит брони "(?P<first>[^"]+)", "(?P<second>[^"]+)" и "(?P<third>[^"]+)" с указанными путешественниками, количеством мест и состояниями')
def full_booking_list(context, first, second, third):
    rows = context_rows(context.response, "bookings")
    expected = {context.bookings[alias].pk for alias in (first, second, third)}
    assert {booking.pk for booking in rows} == expected
    source = {pk: data for data, pk in context.booking_rows}
    for booking in rows:
        data = source[booking.pk]
        assert booking.user_id == context.users[data["путешественник"]].pk
        assert booking.seats == int(data["мест"])
        assert booking.status == BOOKING_STATUSES[data["состояние"]]
        assert booking.code in body(context.response)
        assert booking.user.display_name in body(context.response)
        assert booking.get_status_display() in body(context.response)


@then(r'Анна видит вместимость (?P<capacity>\d+) мест, занято (?P<occupied>\d+) мест[ао]? и свободно (?P<free>\d+) мест')
def occupancy_visible(context, capacity, occupied, free):
    assert context.response.status_code == 200
    trip = context.response.context["departure"]
    assert trip.pk == context.viewed_departure.pk
    assert (trip.capacity, trip.reserved_seats, trip.available_seats) == (int(capacity), int(occupied), int(free))
    for value in (capacity, occupied, free):
        assert value in body(context.response)


@then(r'(?:Анна|Борис) получает отказ в просмотре бронирований этого выезда')
def foreign_bookings_forbidden(context):
    assert context.response.status_code in (403, 404)


@then(r'номер брони "(?P<alias>[^"]+)" и данные (?P<name>Глеба|Веры) не отображаются')
def other_person_hidden(context, alias, name):
    booking = context.bookings[alias]
    assert booking.code not in body(context.response)
    assert booking.user.display_name not in body(context.response)
