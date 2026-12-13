from django.urls import path

from . import views

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("dashboard/", views.DashboardView.as_view(), name="dashboard"),
    path("f/<slug:slug>/", views.FormFillView.as_view(), name="fill"),
    path("f/<slug:slug>/thanks/", views.ThanksView.as_view(), name="thanks"),
    path("f/<slug:slug>/results/", views.ResultsView.as_view(), name="results"),
    path("f/<slug:slug>/results.pdf", views.ResultsPdfView.as_view(), name="results_pdf"),
    path("f/<slug:slug>/results.xlsx", views.ResultsXlsxView.as_view(), name="results_xlsx"),
    path("f/<slug:slug>/results.csv", views.ResultsCsvView.as_view(), name="results_csv"),
]