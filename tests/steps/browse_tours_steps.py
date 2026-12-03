"""Шаги features/catalog/browse_tours.feature: каталог и публичная карточка."""
from collections import Counter
from decimal import Decimal
import re

from behave import given, then, when, use_step_matcher
from django.urls import reverse
from django.utils.formats import date_format

from tours.models import Tour
from tests.catalog_html import parse_html
from tests.support import CATEGORIES, STATUSES, date_time, make_departure, make_tour, table_values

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
        make_departure(context, "Выезд архивного тура", name)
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
    assert context.response.status_code == 200
    expected = [(row["название"], context.tours[row["название"]].get_absolute_url()) for row in context.table]
    cards = parse_html(context.response).find("article", attribute="data-tour-card")
    actual = []
    for card in cards:
        [heading] = card.find("h3")
        [link] = heading.find("a", attribute="href")
        actual.append((link.text, link.attributes["href"]))
    assert Counter(actual) == Counter(expected)


@then("карточка содержит название, направление, категорию, программу и организатора из описания тура")
def description_visible(context):
    assert context.response.status_code == 200
    page = parse_html(context.response)
    source = context.tour_description
    [main] = page.find("main")
    [heading] = main.find("h1")
    [overview] = main.find("div", css_class="detail-heading")
    [program] = main.find("div", css_class="program")
    [guide] = main.find("div", css_class="guide-line")
    assert heading.text == source["название"]
    assert source["направление"] in overview.text
    assert source["категория"] in overview.text
    assert program.text == source["программа"]
    assert [name.text for name in guide.find("strong")] == [source["организатор"]]


@then("в карточке показаны только следующие выезды с ценами в рублях")
def departures_visible(context):
    assert context.response.status_code == 200
    [schedule] = parse_html(context.response).find("ul", css_class="departure-schedule")
    rows = schedule.find("li")
    assert len(rows) == len(context.table.rows)
    for actual, expected in zip(rows, context.table):
        assert [time.text for time in actual.find("time")] == [
            date_format(date_time(expected[field]), "j E Y, H:i") for field in ("начало", "окончание")
        ]
        [price] = actual.find("strong")
        assert price.text.endswith(" ₽")
        amount = Decimal(price.text.removesuffix(" ₽").replace(" ", "").replace(",", "."))
        assert amount == Decimal(expected["цена за место"])
        seats = re.search(r"Свободно мест: (\d+)\b", actual.text)
        assert seats is not None
        assert seats.group(1) == expected["свободно мест"]


@then("список туров пуст")
def empty_catalog(context):
    assert context.response.status_code == 200
    assert not parse_html(context.response).find("article", attribute="data-tour-card")


@then("посетитель видит сообщение об отсутствии опубликованных туров")
def empty_catalog_message(context):
    [state] = parse_html(context.response).find(css_class="empty-state")
    assert "Опубликованных туров пока нет" in state.text


@then("посетитель видит сообщение об отсутствии подходящих выездов")
def empty_departure_search_message(context):
    [state] = parse_html(context.response).find(css_class="empty-state")
    assert "Подходящих выездов пока нет" in state.text


@then(r'посетитель видит описание тура "(?P<name>[^"]+)"')
def description_still_available(context, name):
    tour = context.tours[name]
    assert context.response.status_code == 200
    page = parse_html(context.response)
    [heading] = page.find("h1")
    [program] = page.find(css_class="program")
    assert heading.text == tour.name and program.text == tour.program


@then("посетитель видит сообщение об отсутствии доступных выездов")
def no_departures_message(context):
    page = parse_html(context.response)
    assert not page.find(css_class="departure-schedule")
    [message] = page.find(css_class="empty-departures")
    assert "Новых доступных выездов пока нет" in message.text


@then("посетитель получает сообщение о недоступности тура")
def tour_not_found(context):
    assert context.response.status_code == 404
    [heading] = parse_html(context.response).find("h1")
    assert heading.text == "Тур недоступен"


@then('описание и выезды тура "Старый маршрут" не отображаются')
def no_archived_tour_disclosure(context):
    assert context.response.status_code == 404
    [main] = parse_html(context.response).find("main")
    assert context.unavailable_name not in main.text
    assert "Маршрут к озеру" not in main.text
    assert not main.find("time")
