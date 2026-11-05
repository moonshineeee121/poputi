"""Шаги features/tours/manage_tours.feature.

Ожидаемый HTTP-интерфейс кабинета: tours:mine/create/update/archive.
Отсутствие маршрута является провалом сценария; ORM используется для исходных
данных и проверок, публикация и редактирование выполняются через HTTP.
"""
from uuid import uuid4

from behave import given, then, when, use_step_matcher
from django.test import Client
from django.urls import reverse

from bookings.services import BookingError, create_booking
from tours.models import Tour
from tests.support import (
    CATEGORIES, TOUR_FIELDS, application_url, assert_booking_visible, assert_status,
    body, context_rows, make_booking, make_departure, make_tour, sign_in,
    table_values, tour_payload,
)

use_step_matcher("re")


@given(r'Анна вошла в систему и является организатором опубликованного тура "(?P<name>[^"]+)"')
def anna_organizes_tour(context, name):
    sign_in(context, "Анна")
    make_tour(context, name, owner="Анна")


@given(r'Анна является организатором опубликованного тура "(?P<name>[^"]+)" с программой "(?P<program>[^"]+)"')
def annas_tour(context, name, program):
    make_tour(context, name, owner="Анна", program=program)


@given(r'программа тура "(?P<name>[^"]+)" равна "(?P<program>[^"]+)"')
def initial_program(context, name, program):
    tour = context.tours[name]
    tour.program = program
    tour.save(update_fields=["program"])


@given(r'Анне принадлежат туры "(?P<first>[^"]+)" и "(?P<second>[^"]+)"')
def two_owned_tours(context, first, second):
    make_tour(context, first, owner="Анна")
    make_tour(context, second, owner="Анна")


@given(r'Борису принадлежит тур "(?P<name>[^"]+)"')
def boris_tour(context, name):
    make_tour(context, name, owner="Борис")


@given(r'у Бориса есть подтверждённая бронь на (?P<seats>\d+) места на выезд тура "(?P<name>[^"]+)"')
def tour_with_booking(context, seats, name):
    label = f"{name} 10 июня"
    make_departure(context, label, name)
    make_booking(context, "Борис", seats, label, alias="boris-confirmed")


@when("Анна публикует тур со следующими данными")
def publish_tour(context):
    data = table_values(context.table)
    payload = {TOUR_FIELDS[field]: value for field, value in data.items()}
    payload["category"] = CATEGORIES[payload["category"]]
    context.tour_submission = payload
    context.response = context.client.post(application_url("tours:create"), tour_payload(**payload))


@when(r'посетитель пытается опубликовать тур "(?P<name>[^"]+)"')
def guest_publish_tour(context, name):
    context.response = context.client.post(application_url("tours:create"), tour_payload(name=name))


@when(r'Анна пытается опубликовать корректно заполненный тур "(?P<name>[^"]+)" без поля "(?P<field>[^"]+)"')
def publish_without_required_field(context, name, field):
    payload = tour_payload(name=name)
    payload[TOUR_FIELDS[field]] = ""
    context.response = context.client.post(application_url("tours:create"), payload)


@when(r'Анна изменяет программу тура "(?P<name>[^"]+)" на "(?P<program>[^"]+)"')
def update_program(context, name, program):
    tour = context.tours[name]
    context.response = context.client.post(application_url("tours:update", tour.pk), tour_payload(tour, program=program))


@when(r'Анна пытается сохранить тур "(?P<name>[^"]+)" с пустой программой')
def save_empty_program(context, name):
    tour = context.tours[name]
    context.response = context.client.post(application_url("tours:update", tour.pk), tour_payload(tour, program=""))


@when("Анна просматривает список своих туров")
def my_tours(context):
    context.response = context.client.get(application_url("tours:mine"))


@when(r'Анна отправляет тур "(?P<name>[^"]+)" в архив')
def archive_tour(context, name):
    context.response = context.client.post(application_url("tours:archive", context.tours[name].pk))


@when(r'(?:Борис|посетитель) пытается изменить программу тура "(?P<name>[^"]+)" на "(?P<program>[^"]+)"')
def unauthorized_update(context, name, program):
    tour = context.tours[name]
    context.response = context.client.post(application_url("tours:update", tour.pk), tour_payload(tour, program=program))


@when(r'(?:Борис|посетитель) пытается отправить тур "(?P<name>[^"]+)" в архив')
def unauthorized_archive(context, name):
    context.response = context.client.post(application_url("tours:archive", context.tours[name].pk))


@then(r'тур "(?P<name>[^"]+)" появляется в публичном каталоге')
def tour_published(context, name):
    assert context.response.status_code in (200, 302)
    tour = Tour.objects.get(name=name)
    context.tours[name] = tour
    for field, value in context.tour_submission.items():
        assert getattr(tour, field) == value, f"Неверно сохранено поле тура: {field}"
    response = context.client.get(reverse("tours:home"))
    assert tour.pk in [card["tour"].pk for card in context_rows(response, "cards")]
    assert name in body(response)


@then("в его карточке организатором указана Анна")
def organizer_is_anna(context):
    tour = Tour.objects.get(name="Алтай")
    assert tour.organizer_id == context.user.pk
    response = context.client.get(tour.get_absolute_url())
    assert response.status_code == 200
    assert "Анна" in body(response)


@then(r'(?:архивный )?тур "(?P<name>[^"]+)" (?:присутствует|остаётся доступен Анне) в списке (?:туров Анны|своих туров)')
def owned_tour_visible(context, name):
    response = context.client.get(application_url("tours:mine"))
    assert name in [tour.name for tour in context_rows(response, "tours")]
    assert name in body(response)


@then(r'новый тур "(?P<name>[^"]+)" не появляется в каталоге')
def no_new_tour(context, name):
    assert not Tour.objects.filter(name=name).exists()
    response = context.client.get(reverse("tours:home"))
    assert name not in [card["tour"].name for card in context_rows(response, "cards")]


@then(r'Анна видит ошибку обязательного поля "(?P<field>[^"]+)"')
def required_tour_field(context, field):
    assert context.response.status_code in (200, 400)
    errors = context.response.context["form"].errors.as_data()
    key = TOUR_FIELDS[field]
    assert key in errors and any(error.code == "required" for error in errors[key]), errors
    assert context.response.context["form"].errors[key][0] in body(context.response)


@then(r'в публичной карточке тура "(?P<name>[^"]+)" (?:показана|по-прежнему показана) программа "(?P<program>[^"]+)"')
def program_visible(context, name, program):
    tour = context.tours[name]
    tour.refresh_from_db()
    assert tour.program == program
    response = context.client.get(tour.get_absolute_url())
    assert response.status_code == 200 and program in body(response)


@then(r'список содержит только туры "(?P<first>[^"]+)" и "(?P<second>[^"]+)"')
def only_owned_tours(context, first, second):
    rows = context_rows(context.response, "tours")
    assert {tour.name for tour in rows} == {first, second}
    assert all(tour.organizer_id == context.user.pk for tour in rows)
    for tour in context.tours.values():
        if tour.organizer_id != context.user.pk:
            assert tour.name not in body(context.response)


@then("Борис получает отказ в управлении туром")
def management_forbidden(context):
    assert context.response.status_code in (403, 404)


@then(r'тур "(?P<name>[^"]+)" остаётся в публичном каталоге с программой "(?P<program>[^"]+)"')
def tour_unchanged(context, name, program):
    tour = context.tours[name]
    tour.refresh_from_db()
    assert not tour.is_archived and tour.program == program
    response = context.client.get(reverse("tours:home"))
    assert tour.pk in [card["tour"].pk for card in context_rows(response, "cards")]
    response = context.client.get(tour.get_absolute_url())
    assert program in body(response)


@then(r'тур "(?P<name>[^"]+)" больше не отображается в публичном каталоге')
def archived_tour_hidden(context, name):
    tour = context.tours[name]
    tour.refresh_from_db()
    assert tour.is_archived
    response = context.client.get(reverse("tours:home"))
    assert tour.pk not in [card["tour"].pk for card in context_rows(response, "cards")]


@then(r'новые бронирования выездов тура "(?P<name>[^"]+)" недоступны')
def archived_tour_cannot_be_booked(context, name):
    trips = list(context.tours[name].departures.all())
    assert trips, "Для проверки прекращения продаж нужен выезд."
    for trip in trips:
        before = trip.reserved_seats
        try:
            create_booking(user=context.user, departure_id=trip.pk, seats=1, request_key=uuid4())
        except BookingError as error:
            assert error.code == "unavailable"
        else:
            raise AssertionError("Архивный тур всё ещё можно забронировать.")
        trip.refresh_from_db()
        assert trip.reserved_seats == before


@then(r'подтверждённая бронь Бориса на (?P<seats>\d+) места остаётся в его списке броней')
def boris_history_kept(context, seats):
    booking = context.bookings["boris-confirmed"]
    assert_status(booking, "confirmed", seats)
    client = Client()
    client.force_login(booking.user)
    response = client.get(reverse("bookings:mine"))
    assert booking.pk in [row.pk for row in context_rows(response, "bookings")]
    assert_booking_visible(response, booking)
