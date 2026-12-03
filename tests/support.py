"""Подготовка исходных данных и общие проверки. Действия выполняют сами шаги."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from queue import Empty, Queue
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connections, transaction
from django.db.models import Sum
from django.urls import NoReverseMatch, reverse

from bookings.models import Booking
from bookings.services import BookingError
from tests.catalog_html import parse_html
from tours.models import Departure, Tour


CATEGORIES = dict((label, value) for value, label in Tour.Category.choices)
STATUSES = {"открыт": "open", "закрыт": "closed", "архивный": "archived"}
BOOKING_STATUSES = {"подтверждена": "confirmed", "отменена": "cancelled"}
TOUR_FIELDS = {"название": "name", "направление": "direction", "категория": "category", "программа": "program"}
DEPARTURE_FIELDS = {"начало": "starts_at", "окончание": "ends_at", "цена за место": "price", "вместимость": "capacity"}


def date_time(value):
    return datetime.fromisoformat(value).replace(tzinfo=ZoneInfo("Europe/Moscow"))


def table_values(table):
    return {row["поле"]: row["значение"] for row in table}


def make_user(context, name, password="Travel2027!"):
    username = {"Анна": "anna", "Борис": "boris", "Вера": "vera", "Глеб": "gleb"}.get(name, name)
    user = get_user_model().objects.filter(username=username).first()
    if user is None:
        user = get_user_model().objects.create_user(username=username, password=password, first_name=name)
    context.users[name] = user
    return user


def sign_in(context, name):
    context.user = make_user(context, name)
    context.client.force_login(context.user)


def make_tour(context, name="Алтай", owner="Борис", **values):
    if name in context.tours:
        return context.tours[name]
    data = dict(
        organizer=make_user(context, owner), name=name, slug=f"tour-{uuid4().hex[:12]}",
        direction="Республика Алтай", category="hiking", program="Маршрут к озеру",
    )
    data.update(values)
    tour = Tour.objects.create(**data)
    context.tours[name] = tour
    return tour


def make_departure(context, label="Алтай 10 июня", tour_name="Алтай", start="2027-06-10 09:00", end=None, price=20000, capacity=6, reserved=0, status="open", owner="Борис"):
    if label in context.departures:
        return context.departures[label]
    starts_at = date_time(start)
    trip = Departure(
        tour=make_tour(context, tour_name, owner=owner), starts_at=starts_at,
        ends_at=date_time(end) if end else starts_at + timedelta(days=5),
        price=Decimal(str(price)), capacity=int(capacity), status=status,
    )
    # Исходные данные могут содержать прошедший выезд; обходится только проверка
    # модели на создание в будущем, ограничения настоящей БД продолжают работать.
    Departure.objects.bulk_create([trip])
    context.departures[label] = trip
    if reserved:
        make_booking(context, "fixture_traveler", int(reserved), label)
    return trip


def make_booking(context, owner, seats=1, label="Алтай 10 июня", alias=None, status="confirmed"):
    trip = context.departures.get(label) or make_departure(context, label, tour_name=label.split()[0])
    booking = Booking.objects.create(
        user=make_user(context, owner), departure=trip, seats=int(seats),
        unit_price=trip.price, request_key=uuid4(), status=status,
        cancelled_at=context.now if status == "cancelled" else None,
    )
    occupied = trip.bookings.filter(status="confirmed").aggregate(total=Sum("seats"))["total"] or 0
    Departure.objects.filter(pk=trip.pk).update(reserved_seats=occupied)
    if alias:
        # A-101 и подобные номера — метки примеров; приложение выдаёт UUID и свой code.
        context.bookings[alias] = booking
    return booking


def arrange_free(context, label, free):
    trip = context.departures[label]
    trip.refresh_from_db()
    extra = trip.available_seats - int(free)
    assert extra >= 0, "Исходные брони противоречат указанному числу свободных мест."
    if extra:
        make_booking(context, "fixture_traveler", extra, label)


def assert_inventory(context, label, free):
    trip = context.departures[label]
    trip.refresh_from_db()
    occupied = trip.bookings.filter(status="confirmed").aggregate(total=Sum("seats"))["total"] or 0
    assert trip.available_seats == int(free), (trip.available_seats, free)
    assert trip.reserved_seats == occupied


def assert_status(booking, status, seats=None):
    booking.refresh_from_db()
    assert booking.status == status
    if seats is not None:
        assert booking.seats == int(seats)


def body(response):
    return response.content.decode(response.charset or "utf-8")


def context_rows(response, key):
    assert response.status_code == 200, f"Ожидался ответ 200, получен {response.status_code}"
    assert response.context is not None and key in response.context, f"В ответе нет списка {key}"
    return list(response.context[key])


def personal_bookings(context):
    response = context.client.get(reverse("bookings:mine"))
    return response, context_rows(response, "bookings")


def assert_booking_visible(response, booking):
    card = booking_card(response, booking)
    assert booking.code in card.text
    badges = card.find(css_class="status-badge")
    assert [badge.text for badge in badges] == [booking.get_status_display()]


def booking_card(response, booking):
    assert response.status_code == 200
    cards = parse_html(response).find("article", attribute="data-booking-code")
    matches = [card for card in cards if card.attributes["data-booking-code"] == booking.code]
    assert len(matches) == 1, f"Ожидалась одна карточка брони {booking.code}, найдено {len(matches)}"
    return matches[0]


def assert_login_redirect(response):
    assert response.status_code == 302, f"Ожидалось приглашение войти, получен {response.status_code}"
    target = urlsplit(response.url)
    assert not target.netloc and target.path == reverse("accounts:login")
    assert parse_qs(target.query).get("next") == [response.wsgi_request.get_full_path()]


def application_url(name, *args):
    # Отсутствующая функция должна давать провал теста, а не успешную заглушку.
    try:
        return reverse(name, args=args)
    except NoReverseMatch as error:
        raise AssertionError(f"В приложении пока не реализован маршрут {name}. Аргументы: {args}") from error


def tour_payload(tour=None, **changes):
    values = dict(name="Алтай", slug="altai-proposal", direction="Республика Алтай", category="hiking", program="Маршрут к озеру")
    if tour is not None:
        values.update({field: getattr(tour, field) for field in values})
    values.update(changes)
    return values


def departure_payload(trip=None, **changes):
    values = dict(starts_at="2027-06-10 09:00", ends_at="2027-06-15 18:00", price="20000", capacity="6", status="open")
    if trip is not None:
        from django.utils import timezone
        values.update(starts_at=timezone.localtime(trip.starts_at).strftime("%Y-%m-%d %H:%M"), ends_at=timezone.localtime(trip.ends_at).strftime("%Y-%m-%d %H:%M"), price=str(trip.price), capacity=str(trip.capacity), status=trip.status)
    values.update(changes)
    return values


def concurrent_calls(functions, *, departure_id):
    """Hold the row until all independent connections are waiting on its lock."""
    worker_pids = Queue()

    def run(function):
        connection = connections["default"]
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = '15s'")
                cursor.execute("SELECT pg_backend_pid()")
                worker_pids.put(cursor.fetchone()[0])
            try:
                return function()
            except (BookingError, ValidationError) as error:
                return error
        finally:
            connection.close()

    def blocked_by_coordinator(pid, wait_graph, coordinator, visited):
        if pid == coordinator:
            return True
        if pid in visited:
            return False
        return any(
            blocked_by_coordinator(blocker, wait_graph, coordinator, visited | {pid})
            for blocker in wait_graph.get(pid, ())
        )

    with ThreadPoolExecutor(max_workers=len(functions)) as pool:
        with transaction.atomic():
            Departure.objects.select_for_update().get(pk=departure_id)
            with connections["default"].cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                coordinator = cursor.fetchone()[0]
                futures = [pool.submit(run, function) for function in functions]
                try:
                    pids = [worker_pids.get(timeout=5) for _ in futures]
                except Empty as error:
                    raise AssertionError("Потоки не открыли отдельные соединения PostgreSQL.") from error

                deadline = monotonic() + 8
                while True:
                    cursor.execute(
                        "SELECT pid, pg_blocking_pids(pid) FROM unnest(%s::integer[]) AS workers(pid)",
                        [pids],
                    )
                    wait_graph = dict(cursor.fetchall())
                    if all(blocked_by_coordinator(pid, wait_graph, coordinator, set()) for pid in pids):
                        break
                    if monotonic() >= deadline or any(future.done() for future in futures):
                        raise AssertionError(f"Операции не пересеклись на блокировке выезда: {wait_graph}")
                    sleep(0.02)
        return [future.result(timeout=30) for future in futures]
