"""Шаги features/bookings/view_bookings.feature: свои брони и защита чужих."""
from datetime import datetime
import re

from behave import given, then, when, use_step_matcher
from django.urls import reverse
from django.utils.formats import date_format
from django.utils import timezone

from bookings.models import Booking
from tests.catalog_html import parse_html
from tests.support import (
    BOOKING_STATUSES, assert_booking_visible, booking_card, context_rows, date_time,
    make_booking, make_departure,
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


@given(r'у Бориса есть бронь "(?P<alias>[^"]+)" на выезд "(?P<label>[^"]+)" с началом "(?P<start>[^"]+)" на (?P<seats>\d+) места')
def boris_booking(context, alias, label, start, seats):
    make_departure(context, label, tour_name=label.split()[0], start=start)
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
    context.response = context.client.get(reverse("bookings:detail", args=[booking.reference]))


@then(r'список содержит только брони "(?P<first>[^"]+)" и "(?P<second>[^"]+)"')
def only_own_bookings(context, first, second):
    actual = context_rows(context.response, "bookings")
    expected = {context.bookings[first].pk, context.bookings[second].pk}
    assert len(actual) == len(expected) and {booking.pk for booking in actual} == expected
    for alias in (first, second):
        assert_booking_visible(context.response, context.bookings[alias])
    cards = parse_html(context.response).find("article", attribute="data-booking-code")
    assert sorted(card.attributes["data-booking-code"] for card in cards) == sorted(
        context.bookings[alias].code for alias in (first, second)
    )


@then("для каждой брони показаны номер, выезд, дата начала, количество мест и состояние из исходных данных")
def booking_fields_visible(context):
    rows = context_rows(context.response, "bookings")
    expected_rows = {pk: row for row, pk in context.booking_rows}
    for booking in rows:
        expected = expected_rows[booking.pk]
        assert booking.seats == int(expected["мест"])
        assert booking.status == BOOKING_STATUSES[expected["состояние"]]
        assert booking.departure_id == context.departures[expected["выезд"]].pk
        start = date_time(expected["начало"])
        assert booking.departure.starts_at == start
        card = booking_card(context.response, booking)
        assert booking.departure.tour.name in card.text
        seats, = card.find(attribute="data-booking-seats")
        assert seats.text == expected["мест"]
        start_time = card.find("time")[0]
        assert datetime.fromisoformat(start_time.attributes["datetime"]) == start
        assert date_format(start, "j E Y") in start_time.text
        assert_booking_visible(context.response, booking)


@then("Анна может открыть подробности каждой своей брони")
def own_booking_details(context):
    for booking in context_rows(context.response, "bookings"):
        card = booking_card(context.response, booking)
        expected_url = reverse("bookings:detail", args=[booking.reference])
        links = [link for link in card.find("a") if link.text == "Детали брони"]
        assert len(links) == 1 and links[0].attributes.get("href") == expected_url
        response = context.client.get(links[0].attributes["href"])
        assert_booking_visible(response, booking)
        detail = booking_card(response, booking)
        assert booking.departure.tour.name in detail.text
        seats, = detail.find(attribute="data-booking-seats")
        assert seats.text == str(booking.seats)
        expected_start = next(values["начало"] for values, pk in context.booking_rows if pk == booking.pk)
        start_time = detail.find("time")[0]
        assert datetime.fromisoformat(start_time.attributes["datetime"]) == date_time(expected_start)


@then("список бронирований пуст")
def empty_booking_list(context):
    assert context_rows(context.response, "bookings") == []


@then("Анна видит сообщение об отсутствии своих бронирований")
def no_bookings_message(context):
    page = parse_html(context.response)
    empty_states = page.find(css_class="empty-state")
    assert any("Ваша история ещё впереди" in state.text for state in empty_states)
    assert not page.find("article", attribute="data-booking-code")


@then("Анна получает отказ в просмотре чужой брони")
def foreign_booking_forbidden(context):
    assert context.response.status_code in (403, 404)


@then(r'сведения о выезде, количестве мест и владельце брони "(?P<alias>[^"]+)" не отображаются')
@then(r'сведения о брони "(?P<alias>[^"]+)" не отображаются')
def no_booking_details(context, alias):
    booking = context.bookings[alias]
    assert context.response.status_code in (302, 403, 404)
    document = parse_html(context.response)
    assert not document.find("article", attribute="data-booking-code")
    main = document.find("main")
    text = (main[0].text if main else document.text).casefold()
    start = timezone.localtime(booking.departure.starts_at)
    private_values = (
        booking.code,
        booking.user.display_name,
        booking.user.username,
        booking.departure.tour.name,
        booking.departure.tour.program,
        date_format(start, "j E"),
        start.strftime("%d.%m.%Y"),
        start.date().isoformat(),
    )
    for value in private_values:
        assert value.casefold() not in text, f"Ответ раскрыл данные брони: {value}"
    assert not re.search(
        rf"\b{booking.seats}\s*(?:мест[а-я]*|чел[а-я.]*|участник[а-я]*)\b|(?:мест[а-я]*|участник[а-я]*)\s*:\s*{booking.seats}\b",
        text,
    )


@then(r'она видит бронь "(?P<alias>[^"]+)" на выезд "(?P<label>[^"]+)" на (?P<seats>\d+) места в состоянии "(?P<status>[^"]+)"')
def archived_tour_booking_visible(context, alias, label, seats, status):
    expected = context.bookings[alias]
    rows = context_rows(context.response, "bookings")
    assert expected.pk in [booking.pk for booking in rows]
    expected.refresh_from_db()
    assert expected.departure_id == context.departures[label].pk
    assert expected.seats == int(seats) and expected.status == BOOKING_STATUSES[status]
    assert_booking_visible(context.response, expected)
