"""Шаги features/catalog/find_departures.feature: проверяются результаты сайта."""
from behave import given, then, when, use_step_matcher
from django.urls import reverse

from tests.support import CATEGORIES, STATUSES, body, context_rows, make_departure, make_tour

use_step_matcher("re")


@given("опубликованы туры")
def searchable_tours(context):
    for row in context.table:
        make_tour(context, row["название"], direction=row["направление"], category=CATEGORIES[row["категория"]])


@given("существуют открытые выезды опубликованных туров с ценами за место в рублях")
def searchable_departures(context):
    for row in context.table:
        make_departure(context, row["выезд"], row["тур"], start=row["начало"], price=row["цена за место"])
    context.initial_departure_ids = [trip.pk for trip in context.departures.values()]


@given(r'дополнительно существуют выезды тура "(?P<name>[^"]+)"')
def extra_departures(context, name):
    for row in context.table:
        make_departure(context, row["выезд"], name, start=row["начало"], status=STATUSES[row["состояние"]])


def search(context, **filters):
    context.filters.update(filters)
    context.response = context.client.get(reverse("tours:home"), context.filters)


@when(r'посетитель ищет выезды по тексту "(?P<text>[^"]*)"')
def search_text(context, text):
    search(context, q=text)


@given(r'посетитель отобрал выезды категории "(?P<category>[^"]+)"')
@when(r'посетитель отбирает выезды категории "(?P<category>[^"]+)"')
def filter_category(context, category):
    search(context, category=CATEGORIES[category])


@when(r'посетитель отбирает выезды с датой начала от "(?P<start>[^"]+)" до "(?P<end>[^"]+)"')
def filter_dates(context, start, end):
    search(context, date_from=start, date_to=end)


@when(r'посетитель отбирает выезды с ценой за место от (?P<start>\d+) до (?P<end>\d+) рублей')
def filter_price(context, start, end):
    search(context, price_from=start, price_to=end)


@when("посетитель подбирает выезды со следующими условиями")
def combined_filters(context):
    fields = {"текст поиска": "q", "категория": "category", "дата начала от": "date_from", "дата начала до": "date_to", "цена за место до": "price_to"}
    values = {fields[row["условие"]]: row["значение"] for row in context.table}
    if "category" in values:
        values["category"] = CATEGORIES[values["category"]]
    search(context, **values)


@when(r'посетитель сортирует результат по (?P<order>возрастанию|убыванию) цены(?: за место)?')
def sort_price(context, order):
    search(context, sort="price" if order == "возрастанию" else "-price")


@given(r'посетитель применил поиск "(?P<text>[^"]+)" и фильтр цены за место до (?P<price>\d+) рублей')
def initial_filters(context, text, price):
    search(context, q=text, price_to=price)


@when("посетитель сбрасывает поиск и все фильтры")
def reset_filters(context):
    # Ссылка «Сбросить» ведёт на каталог без query string.
    assert f'href="{reverse("tours:home")}#tours"' in body(context.response)
    context.filters = {}
    search(context)


@when(r'посетитель задаёт фильтр "(?P<field>[^"]+)" от "(?P<start>[^"]+)" до "(?P<end>[^"]+)"')
def invalid_range(context, field, start, end):
    prefix = {"дата начала": "date", "цена за место": "price"}[field]
    search(context, **{f"{prefix}_from": start, f"{prefix}_to": end})


def result_departures(context):
    # Проверяется то, что вернул сайт. Нельзя заново строить запрос к БД в тесте:
    # это скрыло бы потерю второго выезда при группировке карточек по турам.
    return [card["departure"] for card in context_rows(context.response, "cards") if card["departure"] is not None]


def departure_labels(context, identifiers):
    names = {trip.pk: label for label, trip in context.departures.items()}
    return [names[identifier] for identifier in identifiers]


@then("результат содержит только следующие выезды")
def result_matches(context):
    expected = {context.departures[row["выезд"]].pk for row in context.table}
    actual = {trip.pk for trip in result_departures(context)}
    assert actual == expected, f"Сайт вернул: {departure_labels(context, sorted(actual))}; ожидались: {departure_labels(context, sorted(expected))}"


@then("выезды показаны в следующем порядке")
def result_order(context):
    expected = [context.departures[row["выезд"]].pk for row in context.table]
    actual = [trip.pk for trip in result_departures(context)]
    assert actual == expected, f"Порядок выездов: {departure_labels(context, actual)}; ожидался: {departure_labels(context, expected)}"


@then("список найденных выездов пуст")
def empty_result(context):
    assert result_departures(context) == []


@then("результат содержит все 4 исходных выезда в порядке возрастания даты начала")
def all_initial_departures(context):
    expected = [trip.pk for trip in sorted(context.departures.values(), key=lambda trip: trip.starts_at)]
    assert len(expected) == 4
    actual = [trip.pk for trip in result_departures(context)]
    assert actual == expected, f"После сброса фильтров сайт вернул: {departure_labels(context, actual)}; ожидались: {departure_labels(context, expected)}"


@then(r'посетитель видит ошибку в диапазоне фильтра "(?P<field>[^"]+)"')
def range_error(context, field):
    key = {"дата начала": "date_to", "цена за место": "price_to"}[field]
    assert context.response.status_code == 200
    assert key in context.response.context["search"].errors
    assert "Проверьте диапазон" in body(context.response)


@then("список подобранных выездов не отображается")
def no_results_for_invalid_range(context):
    assert result_departures(context) == []
