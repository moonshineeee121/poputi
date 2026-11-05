"""Шаги features/tours/manage_departures.feature.

Действия организатора отправляются в tours:departure_create/update/close/archive;
список его выездов ожидается в tours:departures. Эти маршруты должны предоставлять
проверку владельца и формы, а не подменяться изменением модели внутри теста.
"""
from decimal import Decimal
from uuid import uuid4

from behave import given, then, when, use_step_matcher
from django.test import Client

from bookings.models import Booking
from bookings.services import BookingError, create_booking
from tours.models import Departure
from tests.support import (
    DEPARTURE_FIELDS, application_url, assert_inventory, assert_status, body,
    concurrent_calls, context_rows, date_time, departure_payload, make_booking,
    make_departure, make_user, table_values,
)

use_step_matcher("re")


def remember_departure(context, trip):
    context.selected_departure = trip
    context.departure_ids_before = set(Departure.objects.filter(tour=trip.tour).values_list("pk", flat=True))
    context.original_conditions = (trip.starts_at, trip.ends_at, trip.price)


@given(r'у тура "(?P<name>[^"]+)" есть выезд "(?P<label>[^"]+)" (?P<history>без истории бронирований|с историей бронирований)')
def departure_history(context, name, label, history):
    trip = make_departure(context, label, name, end="2027-06-15 18:00")
    if history == "с историей бронирований":
        # Даже отменённая бронь фиксирует даты и цену.
        make_booking(context, "Борис", 2, label, alias="history", status="cancelled")
    remember_departure(context, trip)


@given(r'его начало равно "(?P<start>[^"]+)", окончание равно "(?P<end>[^"]+)", а цена за место равна (?P<price>\d+) рублей')
def original_departure_conditions(context, start, end, price):
    expected = (date_time(start), date_time(end), Decimal(price))
    assert context.original_conditions == expected


@given(r'вместимость выезда "(?P<label>[^"]+)" равна (?P<capacity>\d+) местам и подтверждено (?P<reserved>\d+) места')
def occupied_departure(context, label, capacity, reserved):
    trip = make_departure(context, label, capacity=capacity, end="2027-06-15 18:00")
    make_booking(context, "Борис", reserved, label, alias="occupied")
    remember_departure(context, trip)


@given(r'у тура "(?P<name>[^"]+)" есть открытый выезд "(?P<label>[^"]+)" с подтверждённой бронью Бориса на (?P<seats>\d+) места')
def confirmed_departure(context, name, label, seats):
    trip = make_departure(context, label, name)
    make_booking(context, "Борис", seats, label, alias="boris-confirmed")
    remember_departure(context, trip)


@given(r'у тура "(?P<name>[^"]+)" есть выезд "(?P<label>[^"]+)" с отменённой бронью Бориса')
def cancelled_departure(context, name, label):
    trip = make_departure(context, label, name)
    make_booking(context, "Борис", 2, label, alias="boris-cancelled", status="cancelled")
    remember_departure(context, trip)


@given(r'у тура (?:Анны )?"(?P<name>[^"]+)" есть открытый выезд "(?P<label>[^"]+)" вместимостью (?P<capacity>\d+) мест')
def open_owned_departure(context, name, label, capacity):
    trip = make_departure(context, label, name, capacity=capacity, owner="Анна")
    remember_departure(context, trip)


@when(r'Анна добавляет к туру "(?P<name>[^"]+)" выезд со следующими данными')
def create_departure(context, name):
    values = table_values(context.table)
    context.created_label = values.pop("выезд")
    payload = {DEPARTURE_FIELDS[field]: value for field, value in values.items()}
    context.creation_payload = payload
    context.departure_ids_before = set(context.tours[name].departures.values_list("pk", flat=True))
    context.response = context.client.post(application_url("tours:departure_create", context.tours[name].pk), departure_payload(**payload))


@when(r'Анна пытается добавить к туру "(?P<name>[^"]+)" выезд со следующими данными')
def invalid_departure(context, name):
    row = context.table[0]
    payload = {DEPARTURE_FIELDS[field]: value for field, value in row.items()}
    context.departure_ids_before = set(context.tours[name].departures.values_list("pk", flat=True))
    context.response = context.client.post(application_url("tours:departure_create", context.tours[name].pk), departure_payload(**payload))


@when(r'Анна меняет его начало на "(?P<start>[^"]+)", окончание на "(?P<end>[^"]+)" и цену за место на (?P<price>\d+) рублей')
def change_dates_price(context, start, end, price):
    trip = context.selected_departure
    context.response = context.client.post(application_url("tours:departure_update", trip.pk), departure_payload(trip, starts_at=start, ends_at=end, price=price))


@when(r'Анна пытается изменить поле "(?P<field>[^"]+)" выезда "(?P<label>[^"]+)" на "(?P<value>[^"]+)"')
def change_fixed_field(context, field, label, value):
    trip = context.departures[label]
    context.response = context.client.post(application_url("tours:departure_update", trip.pk), departure_payload(trip, **{DEPARTURE_FIELDS[field]: value}))


@when(r'Анна (?:увеличивает|уменьшает|пытается уменьшить) вместимость выезда "(?P<label>[^"]+)" до (?P<capacity>\d+) мест')
def change_capacity(context, label, capacity):
    trip = context.departures[label]
    context.response = context.client.post(application_url("tours:departure_update", trip.pk), departure_payload(trip, capacity=capacity))


@when(r'Анна закрывает бронирование выезда "(?P<label>[^"]+)"')
def close_departure(context, label):
    context.response = context.client.post(application_url("tours:departure_close", context.departures[label].pk))


@when(r'Анна отправляет выезд "(?P<label>[^"]+)" в архив')
def archive_departure(context, label):
    context.response = context.client.post(application_url("tours:departure_archive", context.departures[label].pk))


@when(r'(?:Борис|посетитель) пытается добавить новый выезд к туру "(?P<name>[^"]+)"')
def forbidden_create(context, name):
    context.response = context.client.post(application_url("tours:departure_create", context.tours[name].pk), departure_payload(starts_at="2027-06-20 09:00", ends_at="2027-06-25 18:00"))


@when(r'(?:Борис|посетитель) пытается изменить вместимость выезда "(?P<label>[^"]+)" до (?P<capacity>\d+) мест')
def forbidden_resize(context, label, capacity):
    trip = context.departures[label]
    context.response = context.client.post(application_url("tours:departure_update", trip.pk), departure_payload(trip, capacity=capacity))


@when(r'(?:Борис|посетитель) пытается закрыть бронирование выезда "(?P<label>[^"]+)"')
def forbidden_close(context, label):
    context.response = context.client.post(application_url("tours:departure_close", context.departures[label].pk))


@when(r'Анна уменьшает вместимость выезда "(?P<label>[^"]+)" до (?P<capacity>\d+) мест одновременно с попыткой Бориса забронировать ещё (?P<seats>\d+) места')
def resize_and_book(context, label, capacity, seats):
    trip = context.departures[label]
    url = application_url("tours:departure_update", trip.pk)
    owner_client = Client()
    owner_client.force_login(make_user(context, "Анна"))
    context.race_trip = trip
    context.resize_target = int(capacity)
    context.results = concurrent_calls([
        lambda: owner_client.post(url, departure_payload(trip, capacity=capacity)),
        lambda: create_booking(user=context.user, departure_id=trip.pk, seats=int(seats), request_key=uuid4()),
    ])


@then(r'в карточке тура "(?P<name>[^"]+)" доступен для бронирования выезд "(?P<label>[^"]+)"')
def new_departure_visible(context, name, label):
    assert context.response.status_code in (200, 302)
    tour = context.tours[name]
    new_ids = set(tour.departures.values_list("pk", flat=True)) - context.departure_ids_before
    assert len(new_ids) == 1
    trip = tour.departures.get(pk=new_ids.pop())
    assert label == context.created_label
    assert trip.starts_at == date_time(context.creation_payload["starts_at"])
    assert trip.ends_at == date_time(context.creation_payload["ends_at"])
    assert trip.price == Decimal(context.creation_payload["price"])
    assert trip.capacity == int(context.creation_payload["capacity"])
    context.departures[label] = trip
    context.selected_departure = trip
    response = context.client.get(tour.get_absolute_url())
    assert trip.pk in [row.pk for row in context_rows(response, "departures")]
    assert trip.status == "open" and trip.starts_at > context.now


@then(r'его цена за место равна (?P<price>\d+) рублей')
def departure_price(context, price):
    trip = context.selected_departure
    trip.refresh_from_db()
    assert trip.price == Decimal(price)
    response = context.client.get(trip.tour.get_absolute_url())
    displayed = next(row for row in context_rows(response, "departures") if row.pk == trip.pk)
    assert displayed.price == Decimal(price)


@then(r'Анна видит ошибку поля "(?P<field>[^"]+)"')
def invalid_departure_field(context, field):
    assert context.response.status_code in (200, 400)
    errors = context.response.context["form"].errors
    key = DEPARTURE_FIELDS[field]
    assert key in errors, errors
    assert errors[key][0] in body(context.response)


@then(r'новый выезд не появляется в карточке тура "(?P<name>[^"]+)"')
def no_new_departure(context, name):
    tour = context.tours[name]
    assert set(tour.departures.values_list("pk", flat=True)) == context.departure_ids_before
    response = context.client.get(tour.get_absolute_url())
    assert {row.pk for row in context_rows(response, "departures")} <= context.departure_ids_before


@then(r'в публичной карточке тура выезд "(?P<label>[^"]+)" начинается "(?P<start>[^"]+)" и заканчивается "(?P<end>[^"]+)"')
def modified_dates(context, label, start, end):
    trip = context.departures[label]
    response = context.client.get(trip.tour.get_absolute_url())
    displayed = next(row for row in context_rows(response, "departures") if row.pk == trip.pk)
    assert displayed.starts_at == date_time(start) and displayed.ends_at == date_time(end)


@then("Анна получает отказ в изменении условий выезда с историей бронирований")
def historical_change_forbidden(context):
    assert context.response.status_code in (200, 400)
    errors = context.response.context["form"].errors
    assert errors and "бронирован" in str(errors).lower(), errors


@then("начало, окончание и цена выезда сохраняют исходные значения")
def unchanged_conditions(context):
    trip = context.selected_departure
    trip.refresh_from_db()
    assert (trip.starts_at, trip.ends_at, trip.price) == context.original_conditions


@then(r'в карточке выезда "(?P<label>[^"]+)" свободно (?P<free>\d+) мест[ао]?')
def public_inventory(context, label, free):
    trip = context.departures[label]
    response = context.client.get(trip.tour.get_absolute_url())
    displayed = next(row for row in context_rows(response, "departures") if row.pk == trip.pk)
    assert displayed.available_seats == int(free)
    assert_inventory(context, label, free)


@then(r'существующие брони по-прежнему подтверждают (?P<seats>\d+) места')
def confirmed_inventory_preserved(context, seats):
    trip = context.selected_departure
    rows = list(trip.bookings.filter(status="confirmed"))
    assert sum(row.seats for row in rows) == int(seats)
    assert_status(context.bookings["occupied"], "confirmed", seats)


@then(r'вместимость выезда "(?P<label>[^"]+)" (?:равна|остаётся равной) (?P<capacity>\d+) местам')
def capacity_equals(context, label, capacity):
    trip = context.departures[label]
    trip.refresh_from_db()
    assert trip.capacity == int(capacity)


@then(r'Анна видит сообщение о (?P<seats>\d+) уже занятых местах')
def occupied_seats_error(context, seats):
    assert context.response.status_code in (200, 400)
    errors = context.response.context["form"].errors
    assert "capacity" in errors and str(seats) in str(errors["capacity"]), errors
    assert errors["capacity"][0] in body(context.response)


@then(r'новые бронирования выезда "(?P<label>[^"]+)" недоступны')
def closed_departure_cannot_be_booked(context, label):
    trip = context.departures[label]
    before = trip.bookings.count()
    try:
        create_booking(user=context.user, departure_id=trip.pk, seats=1, request_key=uuid4())
    except BookingError as error:
        assert error.code == "unavailable"
    else:
        raise AssertionError("Закрытый выезд всё ещё можно забронировать.")
    assert trip.bookings.count() == before


@then(r'бронь Бориса на (?P<seats>\d+) места остаётся подтверждённой')
def boris_still_confirmed(context, seats):
    assert_status(context.bookings["boris-confirmed"], "confirmed", seats)


@then(r'выезд "(?P<label>[^"]+)" остаётся доступен Анне в управлении выездами')
def closed_departure_manageable(context, label):
    trip = context.departures[label]
    response = context.client.get(application_url("tours:departures", trip.tour_id))
    assert trip.pk in [row.pk for row in context_rows(response, "departures")]


@then(r'выезд "(?P<label>[^"]+)" не отображается в публичной карточке тура')
def archived_departure_hidden(context, label):
    trip = context.departures[label]
    trip.refresh_from_db()
    assert trip.status == "archived"
    response = context.client.get(trip.tour.get_absolute_url())
    assert trip.pk not in [row.pk for row in context_rows(response, "departures")]


@then("Анна по-прежнему может просмотреть отменённую бронь Бориса на этот выезд")
def cancelled_history_accessible(context):
    booking = context.bookings["boris-cancelled"]
    assert_status(booking, "cancelled")
    response = context.client.get(application_url("tours:departure_bookings", booking.departure_id))
    assert booking.pk in [row.pk for row in context_rows(response, "bookings")]
    assert booking.code in body(response)


@then(r'Борис получает отказ в управлении выездами тура "(?P<name>[^"]+)"')
def foreign_departure_forbidden(context, name):
    assert context.response.status_code in (403, 404)


@then(r'выезд "(?P<label>[^"]+)" остаётся открытым с вместимостью (?P<capacity>\d+) мест')
def departure_unchanged(context, label, capacity):
    trip = context.departures[label]
    trip.refresh_from_db()
    assert trip.status == "open" and trip.capacity == int(capacity)


@then(r'у тура "(?P<name>[^"]+)" не появляются новые выезды')
def no_extra_departures(context, name):
    assert set(context.tours[name].departures.values_list("pk", flat=True)) == context.departure_ids_before


@then("подтверждается ровно одна из этих двух операций")
def exactly_one_operation(context):
    trip = context.race_trip
    trip.refresh_from_db()
    response, booking = context.results
    resize_ok = trip.capacity == context.resize_target and response.status_code in (200, 302)
    booking_ok = isinstance(booking, Booking)
    assert int(resize_ok) + int(booking_ok) == 1, context.results
    context.resize_succeeded = resize_ok


@then("другая операция получает отказ из-за несовместимого числа мест")
def incompatible_operation_rejected(context):
    response, booking = context.results
    if context.resize_succeeded:
        assert isinstance(booking, BookingError) and booking.code == "capacity", booking
    else:
        assert response.status_code in (200, 400)
        assert "capacity" in response.context["form"].errors


@then("число подтверждённых мест на выезде не превышает его вместимость")
def never_overbooked(context):
    trip = context.race_trip
    trip.refresh_from_db()
    occupied = sum(trip.bookings.filter(status="confirmed").values_list("seats", flat=True))
    assert trip.reserved_seats == occupied <= trip.capacity
