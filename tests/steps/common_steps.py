"""Общие предусловия и проверки для разных функциональностей."""
from behave import given, then, use_step_matcher
from django.contrib.auth.models import AnonymousUser

from tests.catalog_html import parse_html
from tests.support import assert_login_redirect, body, date_time, make_user, sign_in

use_step_matcher("re")


@given(r'текущее время "(?P<value>[^"]+)" в часовом поясе "(?P<zone>[^"]+)"')
def clock(context, value, zone):
    from zoneinfo import ZoneInfo
    context.now = date_time(value).replace(tzinfo=ZoneInfo(zone))


@given("посетитель не вошёл в систему")
def guest(context):
    context.client.logout()
    context.user = AnonymousUser()


@given(r'(?P<name>Анна|Борис) вош(?:ёл|ел|ла) в систему(?: под своим аккаунтом)?')
def signed_in(context, name):
    sign_in(context, name)


@given("Анна и Борис зарегистрированы под разными аккаунтами")
def different_accounts(context):
    make_user(context, "Анна")
    make_user(context, "Борис")


@given("Анна и Вера вошли в систему под разными аккаунтами")
def two_travelers(context):
    context.travelers = [make_user(context, "Анна"), make_user(context, "Вера")]


@then("посетителю предлагается войти в аккаунт")
def login_required(context):
    assert_login_redirect(context.response)


@then("сведения о бронированиях не отображаются")
def no_booking_disclosure(context):
    assert_login_redirect(context.response)
    login_page = context.client.get(context.response.url)
    assert login_page.status_code == 200
    assert not parse_html(login_page).find(attribute="data-booking-code")
    for response in (context.response, login_page):
        for booking in context.bookings.values():
            assert booking.code not in body(response)
