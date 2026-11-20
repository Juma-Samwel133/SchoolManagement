from django.urls import path

from . import views

app_name = "fees"

urlpatterns = [
    path("schools/<int:school_id>/fees/", views.fee_workspace_view, name="workspace"),
    path("schools/<int:school_id>/fees/items/new/", views.fee_item_create_view, name="item-create"),
    path("schools/<int:school_id>/fees/invoices/generate/", views.invoice_generate_view, name="invoice-generate"),
    path("schools/<int:school_id>/fees/invoices/", views.invoice_list_view, name="invoice-list"),
    path(
        "schools/<int:school_id>/fees/reports/",
        views.financial_report_view,
        name="financial-report",
    ),
    path(
        "schools/<int:school_id>/fees/invoices/export.csv",
        views.invoice_export_view,
        name="invoice-export",
    ),
    path(
        "schools/<int:school_id>/fees/invoices/<int:invoice_id>/",
        views.invoice_detail_view,
        name="invoice-detail",
    ),
    path(
        "schools/<int:school_id>/fees/invoices/<int:invoice_id>/payments/new/",
        views.payment_create_view,
        name="payment-create",
    ),
    path(
        "schools/<int:school_id>/fees/payments/<int:payment_id>/receipt/",
        views.payment_receipt_view,
        name="payment-receipt",
    ),
]
