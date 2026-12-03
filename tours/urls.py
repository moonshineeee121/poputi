from django.urls import path
from . import organizer_views, views

app_name = "tours"
urlpatterns = [
    path("", views.home, name="home"),
    path("tours/<slug:slug>/", views.detail, name="detail"),
    path("organizer/", organizer_views.mine, name="mine"),
    path("organizer/tours/new/", organizer_views.edit_tour, name="create"),
    path("organizer/tours/<int:tour_id>/edit/", organizer_views.edit_tour, name="update"),
    path("organizer/tours/<int:tour_id>/archive/", organizer_views.archive_tour, name="archive"),
    path("organizer/tours/<int:tour_id>/departures/", organizer_views.departures, name="departures"),
    path("organizer/tours/<int:tour_id>/departures/new/", organizer_views.departure_create, name="departure_create"),
    path("organizer/departures/<int:departure_id>/edit/", organizer_views.departure_update, name="departure_update"),
    path("organizer/departures/<int:departure_id>/close/", organizer_views.departure_close, name="departure_close"),
    path("organizer/departures/<int:departure_id>/archive/", organizer_views.departure_archive, name="departure_archive"),
    path("organizer/departures/<int:departure_id>/bookings/", organizer_views.departure_bookings, name="departure_bookings"),
]
