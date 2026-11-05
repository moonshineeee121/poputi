"""Шаги features/catalog/browse_tours.feature: каталог и публичная карточка."""
from decimal import Decimal

from behave import given, then, when, use_step_matcher
from django.urls import reverse

from tours.models import Tour
from tests.support import CATEGORIES, STATUSES, body, context_rows, date_time, make_departure, make_tour, table_values

use_step_matcher("re")


@given("существуют туры")
def tours_with_states(context):
    for row in context.table:
        make_tour(context, row["название"], is_archived=row["состояние"] == "архивный")


@given("опубликован тур со следующими данными")
def tour_description(context):
    values = table_values(context.table)
    context.tour_description = values
    make_tour(context, values["название"], owner=values["организатор"], direction=values["направление"], category=CATEGORIES[values["категория"]], program=values["программа"])


@given(r'у тура "(?P<name>[^"]+)" существуют выезды')
def tour_departures(context, name):
    for row in context.table:
        make_departure(
            context, row["выезд"], name, start=row["начало"], end=row["окончание"],
            price=row["цена за место"], capacity=row["вместимость"],
            reserved=int(row["подтверждено мест"]), status=STATUSES[row["состояние"]],
        )


@given("опубликованные туры отсутствуют")
def no_published_tours(context):
    assert not Tour.objects.filter(is_archived=False).exists()


@given(r'опубликован тур "(?P<name>[^"]+)" без предстоящих открытых выездов')
def no_future_departures(context, name):
    make_tour(context, name)


@given(r'тур "(?P<name>[^"]+)" (?P<state>находится в архиве|не существует)')
def unavailable_tour(context, name, state):
    context.unavailable_name = name
    if state == "находится в архиве":
        make_tour(context, name, is_archived=True)
    else:
        assert not Tour.objects.filter(name=name).exists()


@when("посетитель просматривает каталог туров")
def view_catalog(context):
    context.response = context.client.get(reverse("tours:home"))


@when(r'посетитель (?:просматривает|пытается просмотреть) карточку тура "(?P<name>[^"]+)"')
def view_tour(context, name):
    slug = context.tours[name].slug if name in context.tours else "missing-tour"
    context.response = context.client.get(reverse("tours:detail", args=[slug]))


@then("каталог содержит только следующие туры")
def catalog_contains_tours(context):
    expected = {row["название"] for row in context.table}
    cards = context_rows(context.response, "cards")
    assert {card["tour"].name for card in cards} == expected
    for name in expected:
        assert name in body(context.response)


@then("карточка содержит название, направление, категорию, программу и организатора из описания тура")
def description_visible(context):
    assert context.response.status_code == 200
    for value in context.tour_description.values():
        assert value in body(context.response), f"В карточке не показано: {value}"


@then("в карточке показаны только следующие выезды с ценами в рублях")
def departures_visible(context):
    rows = context_rows(context.response, "departures")
    expected_ids = [context.departures[row["выезд"]].pk for row in context.table]
    assert [trip.pk for trip in rows] == expected_ids
    for actual, expected in zip(rows, context.table):
        assert actual.starts_at == date_time(expected["начало"])
        assert actual.ends_at == date_time(expected["окончание"])
        assert actual.price == Decimal(expected["цена за место"])
        assert actual.available_seats == int(expected["свободно мест"])
        assert f'value="{actual.pk}"' in body(context.response)
        assert f'data-price="{actual.price}"' in body(context.response)
    assert "₽" in body(context.response)


@then("список туров пуст")
def empty_catalog(context):
    assert context_rows(context.response, "cards") == []


@then("посетитель видит сообщение об отсутствии опубликованных туров")
@then("посетитель видит сообщение об отсутствии подходящих выездов")
def empty_catalog_message(context):
    assert "Пока не нашли такой маршрут" in body(context.response)


@then(r'посетитель видит описание тура "(?P<name>[^"]+)"')
def description_still_available(context, name):
    tour = context.tours[name]
    assert context.response.status_code == 200
    assert tour.name in body(context.response) and tour.program in body(context.response)


@then("посетитель видит сообщение об отсутствии доступных выездов")
def no_departures_message(context):
    assert context_rows(context.response, "departures") == []
    assert "Новых доступных выездов пока нет" in body(context.response)


@then("посетитель получает сообщение о недоступности тура")
def tour_not_found(context):
    assert context.response.status_code == 404


@then('описание и выезды тура "Старый маршрут" не отображаются')
def no_archived_tour_disclosure(context):
    assert context.response.status_code == 404
    assert "Маршрут к озеру" not in body(context.response)
    assert "data-departure" not in body(context.response)
