"""Шаги features/accounts/registration.feature: реальные HTTP-запросы Django."""
from behave import given, then, when, use_step_matcher
from django.contrib.auth import get_user_model
from django.urls import reverse

from tests.catalog_html import parse_html
from tests.support import make_user, personal_bookings

use_step_matcher("re")


@given(r'логин "(?P<username>[^"]+)" свободен')
def free_username(context, username):
    assert not get_user_model().objects.filter(username=username).exists()


@given(r'зарегистрирован пользователь с логином "(?P<username>[^"]+)"')
def existing_username(context, username):
    make_user(context, username)


def register(context, username, password, confirmation):
    context.attempt_username = username
    context.users_before_registration = get_user_model().objects.count()
    context.response = context.client.post(reverse("accounts:register"), {
        "username": username, "password1": password, "password2": confirmation,
    })


@when(r'посетитель регистрируется с логином "(?P<username>[^"]*)", паролем "(?P<password>[^"]*)" и подтверждением "(?P<confirmation>[^"]*)"')
def submit_registration(context, username, password, confirmation):
    register(context, username, password, confirmation)


@when("посетитель отправляет следующие данные регистрации")
def incomplete_registration(context):
    row = context.table[0]
    register(context, row["логин"], row["пароль"], row["подтверждение"])


@then("посетитель получает подтверждение регистрации")
def registered_successfully(context):
    assert context.response.status_code == 302
    assert get_user_model().objects.filter(username=context.attempt_username).exists()
    assert get_user_model().objects.count() == context.users_before_registration + 1
    response = context.client.get(context.response.url)
    assert response.status_code == 200
    notices = parse_html(response).find(css_class="success")
    assert any("Аккаунт создан" in notice.text for notice in notices)


@then("список его бронирований доступен и пуст")
def empty_personal_bookings(context):
    response, bookings = personal_bookings(context)
    assert not bookings


def assert_form_error(context, field, code):
    assert context.response.status_code == 200
    form = context.response.context["form"]
    errors = form.errors.as_data()
    assert field in errors, errors
    expected_messages = [message for error in errors[field] if error.code == code for message in error.messages]
    assert expected_messages, errors[field]
    fields = parse_html(context.response).find(css_class="form-field")
    field_id = form[field].id_for_label
    matching_fields = [container for container in fields if any(
        label.attributes.get("for") == field_id for label in container.find("label")
    )]
    assert len(matching_fields) == 1, f"Поле {field} не найдено в форме регистрации."
    alerts = matching_fields[0].find(css_class="field-error")
    assert all(any(message in alert.text for alert in alerts) for message in expected_messages)


@then("посетитель видит сообщение о занятом логине")
def duplicate_login(context):
    assert_form_error(context, "username", "unique")
    assert get_user_model().objects.count() == context.users_before_registration


@then("посетитель видит ошибку несовпадения паролей")
def mismatched_passwords(context):
    assert_form_error(context, "password2", "password_mismatch")


@then("посетитель видит требование пароля длиной не менее 8 символов")
def short_password(context):
    assert_form_error(context, "password2", "password_too_short")


@then(r'посетитель видит ошибку обязательного поля "(?P<field>[^"]+)"')
def required_registration_field(context, field):
    key = {"логин": "username", "пароль": "password1", "подтверждение": "password2"}[field]
    assert_form_error(context, key, "required")


@then("учётная запись по этой попытке регистрации не создана")
def account_not_created(context):
    assert get_user_model().objects.count() == context.users_before_registration
    assert not get_user_model().objects.filter(username=context.attempt_username).exists()
