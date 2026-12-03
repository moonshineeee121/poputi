"""Шаги features/accounts/authentication.feature: сеансы, вход и выход."""
from behave import given, then, when, use_step_matcher
from django.contrib.auth import get_user_model
from django.urls import reverse

from tests.catalog_html import parse_html
from tests.support import assert_login_redirect, body, make_booking, make_user, personal_bookings, sign_in

use_step_matcher("re")


@given(r'зарегистрирован пользователь "(?P<username>[^"]+)" с паролем "(?P<password>[^"]+)"')
def existing_account(context, username, password):
    make_user(context, username, password)


@given(r'пользователь вошёл в систему под логином "(?P<username>[^"]+)"')
def logged_in_as(context, username):
    sign_in(context, username)


@given(r'пользователь "(?P<username>[^"]+)" завершил свой сеанс')
def previous_session_ended(context, username):
    sign_in(context, username)
    response = context.client.post(reverse("accounts:logout"))
    assert response.status_code == 302
    assert "_auth_user_id" not in context.client.session


@given(r'пользователю "(?P<first>[^"]+)" принадлежит бронь "(?P<first_alias>[^"]+)", а пользователю "(?P<second>[^"]+)" принадлежит бронь "(?P<second_alias>[^"]+)"')
def separate_bookings(context, first, first_alias, second, second_alias):
    make_booking(context, first, alias=first_alias)
    make_booking(context, second, alias=second_alias)


@given(r'у пользователя "(?P<username>[^"]+)" есть бронь "(?P<alias>[^"]+)"')
def existing_booking(context, username, alias):
    make_booking(context, username, alias=alias)


@when(r'посетитель входит с логином "(?P<username>[^"]+)" и паролем "(?P<password>[^"]+)"')
def login(context, username, password):
    context.response = context.client.post(reverse("accounts:login"), {"username": username, "password": password})


@when("посетитель пытается просмотреть свои бронирования")
def request_personal_bookings(context):
    context.response = context.client.get(reverse("bookings:mine"))


@when("пользователь выходит из аккаунта")
def logout(context):
    context.response = context.client.post(reverse("accounts:logout"))
    assert context.response.status_code == 302


@then(r'посетитель вошёл в систему под логином "(?P<username>[^"]+)"')
def authenticated_as(context, username):
    user = get_user_model().objects.get(username=username)
    assert int(context.client.session["_auth_user_id"]) == user.pk


@then("список его бронирований доступен")
def bookings_accessible(context):
    response, bookings = personal_bookings(context)
    assert response.status_code == 200


@then('посетитель видит сообщение "Неверный логин или пароль"')
def incorrect_credentials(context):
    assert context.response.status_code == 200
    assert "Неверный логин или пароль" in body(context.response)


@then("посетитель остаётся неавторизованным")
@then("пользователь становится неавторизованным")
def unauthenticated(context):
    assert "_auth_user_id" not in context.client.session


@then("при новом запросе своих бронирований ему предлагается войти в аккаунт")
def logged_out_cannot_read_bookings(context):
    assert_login_redirect(context.client.get(reverse("bookings:mine")))


@then(r'в списке его бронирований присутствует только бронь "(?P<alias>[^"]+)"')
def only_own_booking(context, alias):
    response, bookings = personal_bookings(context)
    expected = context.bookings[alias]
    assert [booking.pk for booking in bookings] == [expected.pk]
    cards = parse_html(response).find("article", attribute="data-booking-code")
    assert [card.attributes["data-booking-code"] for card in cards] == [expected.code]
    assert expected.code in cards[0].text
