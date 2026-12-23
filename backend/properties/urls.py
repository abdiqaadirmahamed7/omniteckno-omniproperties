from django.urls import path
from rest_framework.routers import DefaultRouter
from .views import (
    PropertyViewSet,
    UnitViewSet,
    ListingViewSet,
    ApplicantViewSet,
    TenantViewSet,
    LeaseViewSet,
    DepositViewSet,
    RentScheduleViewSet,
    InvoiceViewSet,
    ReceiptViewSet,
    MaintenanceRequestViewSet,
    AvailabilityView,
    RenewalAlertView,
    OccupancyReportView,
    OccupancyTrendView,
    OccupancyExportView,
    DashboardView,
    AvailableListingView,
)

router = DefaultRouter()
router.register("properties", PropertyViewSet, basename="property")
router.register("units", UnitViewSet, basename="unit")
router.register(
    "listings",
    ListingViewSet,
    basename="listing"
)
router.register(
    "applications",
    ApplicantViewSet,
    basename="application"
)
router.register("tenants", TenantViewSet, basename="tenant")
router.register("leases", LeaseViewSet, basename="lease")
router.register("deposits", DepositViewSet, basename="deposit")
router.register("rent-schedules", RentScheduleViewSet, basename="rent-schedule")
router.register("invoices", InvoiceViewSet, basename="invoice")
router.register("receipts", ReceiptViewSet, basename="receipt")
router.register("maintenance-requests", MaintenanceRequestViewSet, basename="maintenance-request")

urlpatterns = [
    path("available-listings/", AvailableListingView.as_view(), name="available-listing-list"),
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("availability/", AvailabilityView.as_view(), name="availability-list"),
    path("renewal-alerts/", RenewalAlertView.as_view(), name="renewal-alert-list"),
    path("occupancy-reports/trends/", OccupancyTrendView.as_view(), name="occupancy-trends"),
    path("occupancy-reports/export/", OccupancyExportView.as_view(), name="occupancy-report-export"),
    path("occupancy-reports/", OccupancyReportView.as_view(), name="occupancy-report-list"),
] + router.urls
