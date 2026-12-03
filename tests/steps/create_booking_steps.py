"""Шаги бронирования через веб-форму и проверка гонки в PostgreSQL."""
from uuid import UUID, uuid4

from behave import given, then, when, use_step_matcher
from django.urls import reverse

from bookings.models import Booking
from bookings.services import BookingError, create_booking
from tours.models import Departure
from tests.catalog_html import Element, parse_html
from tests.support import (
    arrange_free, assert_booking_visible, assert_inventory, concurrent_calls,
    make_booking, make_departure, make_tour, personal_bookings,
)

use_step_matcher("re")


@given(r'опубликован тур "(?P<name>[^"]+)" организатора Бориса')
def published_tour(context, name):
    make_tour(context, name, owner="Борис")


@given(r'у тура "(?P<name>[^"]+)" есть открытый выезд "(?P<label>[^"]+)" с началом "(?P<start>[^"]+)" и вместимостью (?P<capacity>\d+) мест')
def open_departure(context, name, label, start, capacity):
    make_departure(context, label, name, start=start, capacity=capacity)


@given(r'на выезде "(?P<label>[^"]+)" свободно (?P<free>\d+) мест[ао]?')
def free_places(context, label, free):
    arrange_free(context, label, free)


@given(r'выезд "(?P<label>[^"]+)" (?P<status>закрыт|находится в архиве)')
def departure_status(context, label, status):
    Departure.objects.filter(pk=context.departures[label].pk).update(status="closed" if status == "закрыт" else "archived")


@given(r'тур "(?P<name>[^"]+)" отправлен в архив')
def archived_tour(context, name):
    tour = context.tours[name]
    tour.is_archived = True
    tour.save(update_fields=["is_archived"])


@given(r'у тура "(?P<name>[^"]+)" есть другой открытый выезд "(?P<label>[^"]+)" с (?P<free>\d+) свободными местами')
def second_departure(context, name, label, free):
    make_departure(context, label, name, start="2027-06-20 09:00", capacity=free)


@given(r'у Анны есть подтверждённая бронь "(?P<alias>[^"]+)" на (?P<seats>\d+) места на выезд "(?P<label>[^"]+)"')
def annas_named_booking(context, alias, seats, label):
    make_booking(context, "Анна", seats, label, alias)


@given(r'у Анны есть подтверждённая бронь на (?P<seats>\d+) место на выезд "(?P<label>[^"]+)"')
def annas_booking(context, seats, label):
    make_booking(context, "Анна", seats, label)


@given(r'у Анны не было броней на выезд "(?P<label>[^"]+)"')
def no_previous_booking(context, label):
    assert not Booking.objects.filter(user=context.user, departure=context.departures[label]).exists()


def booking_form(context, trip):
    page = context.client.get(trip.tour.get_absolute_url(), {"departure": trip.pk})
    assert page.status_code == 200
    form, = parse_html(page).find("form", attribute="data-booking-form")
    assert form.attributes["method"].lower() == "post"
    assert any(field.attributes.get("name") == "seats" for field in form.find("input"))
    assert any(
        button.attributes.get("type", "submit") == "submit"
        and "disabled" not in button.attributes
        and "Забронировать" in button.text
        for button in form.find("button")
    )
    request_key, = [
        child.attributes["value"] for child in form.children
        if isinstance(child, Element) and child.tag == "input" and child.attributes.get("name") == "request_key"
    ]
    return form.attributes["action"], UUID(request_key)


def attempt_booking(context, label, seats, *, from_form=False, key=None):
    trip = context.departures[label]
    target = reverse("bookings:create", args=[trip.pk])
    if from_form:
        action, key = booking_form(context, trip)
        assert action == target, f"Форма должна бронировать выезд {label}."
        target = action
    context.request_key = key or uuid4()
    context.booking_ids_before_post = set(context.user.bookings.values_list("pk", flat=True))
    context.response = context.client.post(
        target, {"seats": seats, "request_key": str(context.request_key)}, follow=True,
    )
    context.last_booking = Booking.objects.filter(user=context.user, request_key=context.request_key).first()


def confirmation(context):
    booking = context.last_booking
    assert booking is not None and booking.status == Booking.Status.CONFIRMED
    assert_booking_visible(context.response, booking)
    return booking


@given(r'Анна получила подтверждённую бронь на (?P<seats>\d+) места по запросу при (?P<free>\d+) свободных местах на выезде "(?P<label>[^"]+)"')
def initial_request(context, seats, free, label):
    arrange_free(context, label, free)
    attempt_booking(context, label, seats, from_form=True)
    context.original_booking_pk = confirmation(context).pk


@when(r'Анна (?:бронирует|создаёт новую отдельную бронь на) (?P<seats>\d+) мест[ао]? на выезд "(?P<label>[^"]+)"')
def reserve(context, seats, label):
    attempt_booking(context, label, seats, from_form=True)
    confirmation(context)


@when(r'Анна пытается забронировать (?P<seats>\d+) мест[ао]? на выезд "(?P<label>[^"]+)"')
def attempt_reservation(context, seats, label):
    attempt_booking(context, label, seats)


@when(r'Анна запрашивает количество мест "(?P<value>[^"]*)" на выезд "(?P<label>[^"]+)"')
def invalid_quantity(context, value, label):
    attempt_booking(context, label, value, from_form=True)


@when(r'посетитель пытается забронировать (?P<seats>\d+) места на выезд "(?P<label>[^"]+)"')
def guest_booking(context, seats, label):
    context.response = context.client.post(
        reverse("bookings:create", args=[context.departures[label].pk]),
        {"seats": seats, "request_key": str(uuid4())},
    )


@when("Анна повторно отправляет тот же запрос бронирования")
def repeat_request(context):
    previous = context.last_booking
    label = next(label for label, trip in context.departures.items() if trip.pk == previous.departure_id)
    attempt_booking(context, label, previous.seats, key=context.request_key)


@when(r'Анна и Вера одновременно пытаются забронировать по 1 месту на выезд "(?P<label>[^"]+)"')
def simultaneous_booking(context, label):
    trip = context.departures[label]
    context.results = concurrent_calls([
        lambda user=user: create_booking(user=user, departure_id=trip.pk, seats=1, request_key=uuid4())
        for user in context.travelers
    ], departure_id=trip.pk)


@then(r'Анна получает подтверждённую бронь на (?P<seats>\d+) места на выезд "(?P<label>[^"]+)"')
def confirmed_booking(context, seats, label):
    booking = context.last_booking
    assert booking.status == "confirmed" and booking.seats == int(seats)
    assert booking.user_id == context.user.pk and booking.departure_id == context.departures[label].pk


@then(r'на выезде "(?P<label>[^"]+)" (?:остаётся|по-прежнему свободно|свободно(?: ровно)?) (?P<free>\d+) (?:свободн[а-я]+ )?мест[ао]?')
def remaining_places(context, label, free):
    assert_inventory(context, label, free)


@then("Анна получает отказ из-за нехватки мест")
def insufficient_places(context):
    assert context.response.status_code == 400
    panel, = parse_html(context.response).find("aside", css_class="booking-panel")
    assert "Недостаточно мест" in panel.text


@then("Анна получает отказ из-за недоступности бронирования этого выезда")
def unavailable_departure(context):
    assert context.response.status_code in (400, 409)
    page, = parse_html(context.response).find("main")
    assert "Бронирование этого выезда закрыто" in page.text
    assert context.last_booking is None


@then("Анна получает отказ из-за начала выезда")
def already_started(context):
    if context.response.redirect_chain:
        assert context.response.redirect_chain == [(reverse("bookings:mine"), 302)]
        messages = parse_html(context.response).find("div", css_class="error")
        assert any("Отменить бронь можно только до начала выезда" in message.text for message in messages)
    else:
        assert context.response.status_code in (400, 409)
        page, = parse_html(context.response).find("main")
        assert "Выезд уже начался. Выберите другие даты" in page.text


@then("Анна видит требование указать целое положительное количество мест")
def quantity_error(context):
    assert context.response.status_code == 400
    form, = parse_html(context.response).find("form", attribute="data-booking-form")
    assert "Укажите целое положительное количество мест" in form.text
    assert context.response.context["booking_form"].has_error("seats")


@then("подтверждённая бронь по этому запросу отсутствует в её списке броней")
def no_new_booking(context):
    assert context.last_booking is None
    _, rows = personal_bookings(context)
    assert {booking.pk for booking in rows} == context.booking_ids_before_post
    assert set(context.user.bookings.values_list("pk", flat=True)) == context.booking_ids_before_post


@then("Анна получает сведения о той же подтверждённой брони")
def same_booking(context):
    assert confirmation(context).pk == context.original_booking_pk


@then(r'в её списке присутствует ровно 1 бронь на выезд "(?P<label>[^"]+)" на (?P<seats>\d+) места')
def one_booking(context, label, seats):
    response, rows = personal_bookings(context)
    rows = [row for row in rows if row.departure_id == context.departures[label].pk]
    assert len(rows) == 1 and rows[0].seats == int(seats)
    assert_booking_visible(response, rows[0])


@then(r'в её списке присутствуют 2 подтверждённые брони на выезд "(?P<label>[^"]+)" суммарно на (?P<seats>\d+) места')
def two_bookings(context, label, seats):
    response, rows = personal_bookings(context)
    rows = [row for row in rows if row.departure_id == context.departures[label].pk and row.status == "confirmed"]
    assert len(rows) == 2 and sum(row.seats for row in rows) == int(seats)
    for row in rows:
        assert_booking_visible(response, row)


@then("ровно один из пользователей получает подтверждённую бронь на 1 место")
def one_winner(context):
    winners = [result for result in context.results if isinstance(result, Booking)]
    assert len(winners) == 1 and winners[0].seats == 1, context.results
    assert Booking.objects.filter(user__in=context.travelers, status="confirmed").count() == 1


@then("другой пользователь получает отказ из-за нехватки мест")
def one_loser(context):
    errors = [result for result in context.results if isinstance(result, BookingError)]
    assert len(errors) == 1 and errors[0].code == "capacity", context.results
