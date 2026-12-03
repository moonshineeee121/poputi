"""Шаги features/catalog/find_departures.feature: проверяются результаты сайта."""
from collections import Counter
from decimal import Decimal
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from behave import given, then, when, use_step_matcher
from django.urls import reverse
from django.utils.formats import date_format

from tests.catalog_html import parse_html
from tests.support import CATEGORIES, STATUSES, make_departure, make_tour

use_step_matcher("re")


@given("опубликованы туры")
def searchable_tours(context):
    for row in context.table:
        make_tour(context, row["название"], direction=row["направление"], category=CATEGORIES[row["категория"]])


@given("существуют открытые выезды опубликованных туров с ценами за место в рублях")
def searchable_departures(context):
    for row in context.table:
        make_departure(context, row["выезд"], row["тур"], start=row["начало"], price=row["цена за место"])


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
    if context.response is None:
        context.response = context.client.get(reverse("tours:home"))
    page = parse_html(context.response)
    [link] = [item for item in page.find("a", css_class="category-chip") if item.text == category]
    follow_link(context, link)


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
    if context.response is None:
        context.response = context.client.get(reverse("tours:home"), {"view": "departures"})
    [form] = parse_html(context.response).find("form", attribute="data-filters")
    assert form.attributes.get("method", "").lower() == "get"
    [sort] = [element for element in form.find("select") if element.attributes.get("name") == "sort"]
    label = "Дешевле" if order == "возрастанию" else "Дороже"
    [option] = [option for option in sort.find("option") if option.text == label]
    data = {
        element.attributes["name"]: element.attributes.get("value", "")
        for element in form.find("input", attribute="name", visible=False)
        if "disabled" not in element.attributes
    }
    data[sort.attributes["name"]] = option.attributes["value"]
    target = target_url(context, form.attributes.get("action", ""))
    context.response = context.client.get(target, data)


@given('посетитель применил поиск "Алтай" и фильтр цены за место до 20000 рублей')
def initial_filters(context):
    search(context, q="Алтай", price_to=20000)
    assert result_departures(context) == ["Алтай 10 июня"]


@when("посетитель сбрасывает поиск и все фильтры")
def reset_filters(context):
    [form] = parse_html(context.response).find("form", attribute="data-filters")
    [link] = [element for element in form.find("a", attribute="href") if element.text == "Сбросить"]
    follow_link(context, link)
    assert not any(key in context.response.wsgi_request.GET for key in ("q", "category", "date_from", "date_to", "price_from", "price_to", "guests", "sort"))


def target_url(context, href):
    resolved = urlsplit(urljoin(context.response.wsgi_request.get_full_path(), href))
    assert not resolved.netloc and not resolved.scheme, href
    return urlunsplit(("", "", resolved.path, resolved.query, ""))


def follow_link(context, link):
    context.response = context.client.get(target_url(context, link.attributes["href"]))


@when(r'посетитель задаёт фильтр "(?P<field>[^"]+)" от "(?P<start>[^"]+)" до "(?P<end>[^"]+)"')
def invalid_range(context, field, start, end):
    prefix = {"дата начала": "date", "цена за место": "price"}[field]
    search(context, **{f"{prefix}_from": start, f"{prefix}_to": end})


def result_links(context):
    assert context.response.status_code == 200
    trips = {str(trip.pk): (label, trip) for label, trip in context.departures.items()}
    results = []
    for card in parse_html(context.response).find("article", attribute="data-tour-card"):
        [heading] = card.find("h3")
        [link] = heading.find("a", attribute="href")
        target = urlsplit(link.attributes["href"])
        [identifier] = parse_qs(target.query).get("departure", [])
        assert identifier in trips, f"Неизвестный выезд {identifier}"
        label, trip = trips[identifier]
        assert target.path == trip.tour.get_absolute_url()
        assert link.text == trip.tour.name
        [time] = card.find("time")
        assert time.text == date_format(trip.starts_at, "j E Y, H:i")
        [price] = card.find("strong")
        assert price.text.endswith(" ₽")
        amount = Decimal(price.text.removesuffix(" ₽").replace(" ", "").replace(",", "."))
        assert amount == trip.price
        results.append((label, link))
    return results


def result_departures(context):
    return [label for label, link in result_links(context)]


@when(r'посетитель открывает из результата выезд "(?P<label>[^"]+)"')
def open_departure_result(context, label):
    [link] = [link for name, link in result_links(context) if name == label]
    follow_link(context, link)


@then(r'в форме бронирования выбран выезд "(?P<label>[^"]+)"')
def selected_departure(context, label):
    assert context.response.status_code == 200
    expected = context.departures[label]
    [form] = parse_html(context.response).find("form", attribute="data-booking-form")
    [option] = form.find("option", attribute="selected")
    assert option.attributes["value"] == str(expected.pk)
    assert form.attributes["action"] == reverse("bookings:create", args=[expected.pk])


@then("результат содержит только следующие выезды")
def result_matches(context):
    expected = [row["выезд"] for row in context.table]
    actual = result_departures(context)
    assert Counter(actual) == Counter(expected), f"Сайт вернул: {actual}; ожидались: {expected}"


@then("выезды показаны в следующем порядке")
def result_order(context):
    expected = [row["выезд"] for row in context.table]
    actual = result_departures(context)
    assert actual == expected, f"Порядок выездов: {actual}; ожидался: {expected}"


@then("список найденных выездов пуст")
def empty_result(context):
    assert result_departures(context) == []


@then("результат содержит все 4 исходных выезда в порядке возрастания даты начала")
def all_initial_departures(context):
    expected = ["Алтай 10 июня", "Казань 15 июня", "Алтай 20 июня", "Карелия 25 июня"]
    actual = result_departures(context)
    assert actual == expected, f"После сброса фильтров сайт вернул: {actual}; ожидались: {expected}"


@then(r'посетитель видит ошибку в диапазоне фильтра "(?P<field>[^"]+)"')
def range_error(context, field):
    label = {"дата начала": "дат", "цена за место": "цен"}[field]
    assert context.response.status_code == 200
    page = parse_html(context.response)
    alerts = [element for element in page.find(attribute="role") if element.attributes.get("role") == "alert"]
    assert any(f"Проверьте диапазон {label}" in alert.text for alert in alerts)


@then("список подобранных выездов не отображается")
def no_results_for_invalid_range(context):
    assert result_departures(context) == []
