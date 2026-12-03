"""Шаги features/tours/view_departure_bookings.feature: доступ только владельцу."""
from behave import given, then, when, use_step_matcher

from tests.catalog_html import parse_html
from tests.support import (
    BOOKING_STATUSES, application_url, body, context_rows, make_booking, make_departure,
)

use_step_matcher("re")


@given(r'(?P<owner>Анна|Борис) организует выезд "(?P<label>[^"]+)" с началом "(?P<start>[^"]+)" и вместимостью (?P<capacity>\d+) мест')
def organized_departure(context, owner, label, start, capacity):
    make_departure(context, label, tour_name=label.split()[0], owner=owner, start=start, capacity=capacity)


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
    assert context.response.status_code == 200
    rows = parse_html(context.response).find("tr", attribute="data-booking-code")
    expected = {context.bookings[alias].code: context.bookings[alias] for alias in (first, second, third)}
    assert sorted(row.attributes["data-booking-code"] for row in rows) == sorted(expected)
    source = {pk: data for data, pk in context.booking_rows}
    for row in rows:
        booking = expected[row.attributes["data-booking-code"]]
        data = source[booking.pk]
        assert [cell.text for cell in row.find("th")] == [booking.code]
        assert [cell.text for cell in row.find("td", attribute="data-traveler")] == [data["путешественник"]]
        assert [cell.text for cell in row.find("td", attribute="data-seats")] == [data["мест"]]
        shown_status = [cell.text.casefold() for cell in row.find("td", attribute="data-status")]
        assert shown_status == [data["состояние"].casefold()]


@then(r'Анна видит вместимость (?P<capacity>\d+) мест, занято (?P<occupied>\d+) мест[ао]? и свободно (?P<free>\d+) мест')
def occupancy_visible(context, capacity, occupied, free):
    assert context.response.status_code == 200
    trip = context.response.context["departure"]
    assert trip.pk == context.viewed_departure.pk
    assert (trip.capacity, trip.reserved_seats, trip.available_seats) == (int(capacity), int(occupied), int(free))
    page = parse_html(context.response)
    scopes = page.find("section", attribute="data-departure-occupancy")
    assert len(scopes) == 1
    assert [label.text for label in scopes[0].find("dt")] == ["Вместимость", "Занято", "Свободно"]
    for field, value in (("data-capacity", capacity), ("data-occupied", occupied), ("data-available", free)):
        assert [metric.text for metric in scopes[0].find("dd", attribute=field)] == [value]


@then("список бронирований выезда пуст")
def empty_departure_booking_list(context):
    assert context.response.status_code == 200
    page = parse_html(context.response)
    assert not page.find("tr", attribute="data-booking-code", visible=False)
    assert any("пока нет бронирований" in heading.text for heading in page.find("h2"))


@then(r'(?:Анна|Борис) получает отказ в просмотре бронирований этого выезда')
def foreign_bookings_forbidden(context):
    assert context.response.status_code in (403, 404)
    assert not parse_html(context.response).find("tr", attribute="data-booking-code", visible=False)


@then(r'номер брони "(?P<alias>[^"]+)" и данные (?P<name>Глеба|Веры) не отображаются')
def other_person_hidden(context, alias, name):
    booking = context.bookings[alias]
    assert booking.code not in body(context.response)
    assert booking.user.display_name not in parse_html(context.response).text
    assert booking.user.username not in parse_html(context.response).text
