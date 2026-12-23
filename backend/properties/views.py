from django.db import transaction
from django.db.models import Q, Sum, Case, When, Value, F, DecimalField, CharField
from django.db.models.functions import Coalesce
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from decimal import Decimal, ROUND_HALF_UP
import logging
from datetime import timedelta
from django.http import HttpResponse
import csv
from io import StringIO
from rest_framework import viewsets, filters, generics
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import NotFound

from .models import (
    Property, Unit, Listing, Applicant, Tenant, Lease, Deposit, DepositTransaction,
    RentSchedule, RentPayment,
    Invoice, Receipt, MaintenanceRequest, MaintenanceUpdate,
)

from .serializers import (
    PropertySerializer,
    UnitSerializer,
    ListingSerializer,
    AvailableListingSerializer,
    ApplicantSerializer,
    TenantSerializer,
    LeaseSerializer,
    DepositSerializer,
    DepositTransactionSerializer,
    RentScheduleSerializer,
    RentPaymentSerializer,
    RentPaymentCreateSerializer,
    InvoiceSerializer,
    ReceiptSerializer,
    MaintenanceRequestSerializer,
    MaintenanceUpdateSerializer,
    AvailabilityUnitSerializer,
    RenewalAlertSerializer,
    OccupancyPropertySerializer,
    OccupancyTrendBucketSerializer,
)

from .permissions import (
    PropertyPermission,
    UnitPermission,
    ListingPermission,
    AvailableListingPermission,
    ApplicantPermission,
    TenantPermission,
    LeasePermission,
    DepositPermission,
    RentSchedulePermission,
    FinancialDocumentPermission,
    MaintenanceRequestPermission,
    AvailabilityPermission,
    RenewalAlertPermission,
    OccupancyReportPermission,
)
from .lease_services import synchronize_unit_occupancy
from .rent_services import generate_rent_schedules, cancel_future_unpaid_schedules
from .billing_services import generate_invoice_for_schedule, generate_receipt_for_payment
from .pdf_services import render_invoice_pdf, render_receipt_pdf
from .availability_services import calculate_unit_availability, LEASE_STATUSES_RELEVANT_TO_AVAILABILITY
from .renewal_services import (
    PRIORITY_FILTERS, renewal_alert_rows, renewal_order_key, summarize_renewal_alerts,
)
from .occupancy_services import (
    current_occupancy_report, occupancy_trends, csv_safe_text,
)
from .dashboard_services import build_dashboard

from django.db import transaction, IntegrityError
from rest_framework.exceptions import (
    ValidationError,
    PermissionDenied
)

logger = logging.getLogger(__name__)


class PropertyPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class AvailabilityView(APIView):
    permission_classes = [AvailabilityPermission]
    pagination_class = PropertyPagination

    def get(self, request):
        today = timezone.localdate()
        month_start = today.replace(day=1)
        if today.month == 12:
            next_month = today.replace(year=today.year + 1, month=1, day=1)
        else:
            next_month = today.replace(month=today.month + 1, day=1)
        month_end = next_month - timedelta(days=1)

        start_date = self._parse_date(request.query_params.get("start_date"), "start_date", month_start)
        end_date = self._parse_date(request.query_params.get("end_date"), "end_date", month_end)
        if end_date < start_date:
            raise ValidationError({"end_date": "End date must be on or after start date."})
        if (end_date - start_date).days + 1 > 366:
            raise ValidationError({"end_date": "The requested date range cannot exceed 366 inclusive days."})

        units = Unit.objects.select_related("property")
        user = request.user
        if not user.is_superuser:
            roles = set(user.groups.values_list("name", flat=True))
            scope = Q()
            if "Owner" in roles:
                scope |= Q(property__owner_id=user.pk)
            if "Property Manager" in roles:
                scope |= Q(property__manager_id=user.pk)
            units = units.filter(scope)

        property_id = request.query_params.get("property")
        unit_id = request.query_params.get("unit")
        for param, value in (("property", property_id), ("unit", unit_id)):
            if value and not value.isdecimal():
                raise ValidationError({param: "Must be a valid integer ID."})
        if property_id:
            units = units.filter(property_id=int(property_id))
        if unit_id:
            units = units.filter(pk=int(unit_id))
        unit_type = request.query_params.get("unit_type")
        if unit_type:
            if unit_type not in Unit.UnitType.values:
                raise ValidationError({"unit_type": "Select a valid unit type."})
            units = units.filter(unit_type=unit_type)
        search = request.query_params.get("search", "").strip()
        if search:
            units = units.filter(Q(unit_number__icontains=search) | Q(property__name__icontains=search))

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(units.order_by("property__name", "unit_number"), request, view=self)
        unit_ids = [unit.pk for unit in page]
        leases = Lease.objects.filter(
            unit_id__in=unit_ids,
            status__in=LEASE_STATUSES_RELEVANT_TO_AVAILABILITY,
            start_date__lte=end_date,
            end_date__gte=start_date,
        ).order_by("unit_id", "start_date", "lease_number")
        by_unit = {}
        for lease in leases:
            by_unit.setdefault(lease.unit_id, []).append(lease)
        results = [
            calculate_unit_availability(unit, by_unit.get(unit.pk, []), start_date, end_date, today=today)
            for unit in page
        ]
        serializer = AvailabilityUnitSerializer(results, many=True)
        response = paginator.get_paginated_response(serializer.data)
        response.data.update({
            "start_date": start_date,
            "end_date": end_date,
            "current_date": today,
            "limitations": [
                "Terminated leases have no termination timestamp; affected historical dates are reported as unknown.",
                "Maintenance start and end dates are not stored; current restrictions have an unknown end date and historical maintenance cannot be reconstructed.",
            ],
        })
        return response

    @staticmethod
    def _parse_date(value, field, default):
        if value is None:
            return default
        parsed = parse_date(value)
        if parsed is None:
            raise ValidationError({field: "Use a valid ISO date in YYYY-MM-DD format."})
        return parsed


class RenewalAlertPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class RenewalAlertView(APIView):
    permission_classes = [RenewalAlertPermission]
    pagination_class = RenewalAlertPagination

    def get(self, request):
        today = timezone.localdate()
        days = self._parse_days(request.query_params.get("days", "90"))

        queryset = Lease.objects.all()
        user = request.user
        if not user.is_superuser:
            roles = set(user.groups.values_list("name", flat=True))
            scope = Q(pk__in=[])
            if "Owner" in roles:
                scope |= Q(unit__property__owner_id=user.pk)
            if "Property Manager" in roles:
                scope |= Q(unit__property__manager_id=user.pk)
            queryset = queryset.filter(scope)

        for parameter, field in (
            ("property", "unit__property_id"),
            ("unit", "unit_id"),
            ("tenant", "tenant_id"),
        ):
            value = request.query_params.get(parameter)
            if value:
                if not value.isdecimal():
                    raise ValidationError({parameter: "Enter a valid ID."})
                queryset = queryset.filter(**{field: int(value)})

        search = request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(lease_number__icontains=search)
                | Q(tenant__full_name__icontains=search)
                | Q(unit__unit_number__icontains=search)
                | Q(unit__property__name__icontains=search)
            )

        rows = renewal_alert_rows(queryset, today=today, days=days)
        priority = request.query_params.get("priority")
        if priority:
            if priority not in PRIORITY_FILTERS:
                raise ValidationError({
                    "priority": "Use overdue, urgent, high, medium, low, or unprioritized."
                })
            rows = [
                row for row in rows
                if (row["priority"] or "unprioritized") == priority
            ]

        rows.sort(key=renewal_order_key)
        summary = summarize_renewal_alerts(rows)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(rows, request, view=self)
        serialized = RenewalAlertSerializer(page, many=True).data
        response = paginator.get_paginated_response(serialized)
        response.data.update({
            "current_date": today,
            "alert_window_days": days,
            "summary": summary,
            "summary_scope": (
                "Counts include all authorized records matching the selected days window, property, unit, "
                "tenant, search, and priority filters before pagination. Expiration windows are cumulative."
            ),
        })
        return response

    @staticmethod
    def _parse_days(value):
        if not isinstance(value, str) or not value.isdecimal():
            raise ValidationError({"days": "Enter a whole number from 1 through 365."})
        days = int(value)
        if not 1 <= days <= 365:
            raise ValidationError({"days": "Enter a whole number from 1 through 365."})
        return days


class OccupancyReportPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class OccupancyReportView(APIView):
    permission_classes = [OccupancyReportPermission]
    pagination_class = OccupancyReportPagination

    def get(self, request):
        filters_data = self._parse_current_filters(request)
        report = current_occupancy_report(request.user, **filters_data)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(report["property_breakdown"], request, view=self)
        serialized = OccupancyPropertySerializer(page, many=True).data
        response = paginator.get_paginated_response(serialized)
        response.data.update({
            "server_date": timezone.localdate(),
            "applied_filters": filters_data,
            "portfolio_summary": report["portfolio_summary"],
            "data_quality_warnings": report["data_quality_warnings"],
            "conflicts": report["conflicts"],
            "methodology": self._methodology(),
        })
        return response

    @staticmethod
    def _parse_current_filters(request):
        property_value = request.query_params.get("property")
        if property_value and not property_value.isdecimal():
            raise ValidationError({"property": "Enter a valid property ID."})
        unit_type = request.query_params.get("unit_type", "")
        if unit_type and unit_type not in Unit.UnitType.values:
            raise ValidationError({"unit_type": "Select a valid unit type."})
        return {
            "property_id": int(property_value) if property_value else None,
            "unit_type": unit_type or None,
            "search": request.query_params.get("search", "").strip() or None,
        }

    @staticmethod
    def _methodology():
        return {
            "current_overview": "Counts use stored unit statuses. Availability calculations identify conflicts and status discrepancies separately.",
            "occupancy_rate": "occupied units / total units * 100",
            "available_unit_rate": "available units / total units * 100",
            "maintenance_rate": "maintenance units / total units * 100",
            "occupancy_rate_excluding_maintenance": "occupied units / (total units - maintenance units) * 100",
            "rounding": "Percentages use decimal arithmetic and round half up to two decimal places. Rates with zero denominators are null.",
            "filters": "Property, unit type, and search filters are applied before portfolio totals and property counts are calculated.",
        }


class DashboardView(APIView):
    """Single scoped summary endpoint for the management dashboard."""
    permission_classes = [OccupancyReportPermission]

    def get(self, request):
        property_value = request.query_params.get("property")
        if property_value and not property_value.isdecimal():
            raise ValidationError({"property": "Enter a valid property ID."})
        today = timezone.localdate()
        return Response(build_dashboard(
            request.user,
            today=today,
            property_id=int(property_value) if property_value else None,
        ))

class OccupancyTrendView(APIView):
    permission_classes = [OccupancyReportPermission]

    def get(self, request):
        today = timezone.localdate()
        month_start = today.replace(day=1)
        if today.month == 12:
            next_month = today.replace(year=today.year + 1, month=1, day=1)
        else:
            next_month = today.replace(month=today.month + 1, day=1)
        month_end = next_month - timedelta(days=1)
        start_date = self._parse_date(request.query_params.get("start_date"), "start_date", month_start)
        end_date = self._parse_date(request.query_params.get("end_date"), "end_date", month_end)
        if end_date < start_date:
            raise ValidationError({"end_date": "End date must be on or after start date."})
        if (end_date - start_date).days + 1 > 366:
            raise ValidationError({"end_date": "The requested date range cannot exceed 366 inclusive days."})
        property_value = request.query_params.get("property")
        if property_value and not property_value.isdecimal():
            raise ValidationError({"property": "Enter a valid property ID."})
        unit_type = request.query_params.get("unit_type", "")
        if unit_type and unit_type not in Unit.UnitType.values:
            raise ValidationError({"unit_type": "Select a valid unit type."})
        granularity = request.query_params.get("granularity", "daily")
        if granularity not in {"daily", "monthly"}:
            raise ValidationError({"granularity": "Use daily or monthly."})

        filters_data = {
            "start_date": start_date,
            "end_date": end_date,
            "property": int(property_value) if property_value else None,
            "unit_type": unit_type or None,
            "granularity": granularity,
        }
        buckets, cohort_units = occupancy_trends(
            request.user,
            start_date=start_date,
            end_date=end_date,
            property_id=filters_data["property"],
            unit_type=filters_data["unit_type"],
            granularity=granularity,
            today=today,
        )
        serialized = OccupancyTrendBucketSerializer(buckets, many=True).data
        totals = {status: sum(item["status_unit_days"][status] for item in buckets)
                  for status in ("occupied", "available", "reserved", "maintenance", "unknown")}
        elapsed_totals = {
            status: sum(item["elapsed_status_unit_days"][status] for item in buckets)
            for status in ("occupied", "available", "reserved", "maintenance", "unknown")
        }
        eligible_unit_days = sum(item["total_unit_days"] for item in buckets)
        known_unit_days = sum(item["known_unit_days"] for item in buckets)
        elapsed_unit_days = sum(item["elapsed_unit_days"] for item in buckets)
        elapsed_known_unit_days = sum(item["elapsed_known_unit_days"] for item in buckets)
        response = Response({
            "server_date": today,
            "applied_filters": filters_data,
            "inventory_cohort_units": cohort_units,
            "summary": {
                "status_unit_days": totals,
                "eligible_unit_days": eligible_unit_days,
                "known_unit_days": known_unit_days,
                "unknown_unit_days": totals["unknown"],
                "elapsed_unit_days": elapsed_unit_days,
                "elapsed_known_unit_days": elapsed_known_unit_days,
                "elapsed_status_unit_days": elapsed_totals,
                "elapsed_maintenance_unit_days": elapsed_totals["maintenance"],
                "occupancy_rate": self._percent(elapsed_totals["occupied"], elapsed_known_unit_days),
                "occupancy_rate_excluding_maintenance": self._percent(
                    elapsed_totals["occupied"], elapsed_known_unit_days - elapsed_totals["maintenance"],
                ),
                "projected_reserved_unit_days": totals["reserved"],
                "projected_occupancy_rate": self._percent(
                    totals["occupied"] + totals["reserved"], known_unit_days - totals["maintenance"],
                ),
                "data_coverage_rate": self._percent(known_unit_days, eligible_unit_days),
            },
            "buckets": serialized,
            "data_quality_warnings": [
                "The cohort uses units that exist now. Historical inventory membership before a unit was created or before deleted records is unavailable.",
                "Historical occupancy for terminated leases and maintenance periods may be unknown because reliable event dates are not stored.",
                "Projected reservations are reported separately and are not counted as actual occupied unit-days.",
            ],
            "methodology": {
                "unit_days": "Each eligible unit contributes one unit-day for each date from its local creation date through the requested end date.",
                "actual_occupancy": "Actual occupancy uses occupied unit-days through server_date, inclusive, divided by known elapsed unit-days. Future unit-days and unknown unit-days are excluded.",
                "actual_occupancy_excluding_maintenance": "The maintenance-adjusted actual rate uses occupied elapsed unit-days divided by known elapsed unit-days minus elapsed maintenance unit-days. Unknown unit-days are excluded.",
                "projected_occupancy": "Projected occupancy uses occupied plus reserved unit-days across the full requested period, divided by full-period known unit-days minus full-period maintenance unit-days. Unknown unit-days are excluded.",
                "coverage": "Data coverage rate is known unit-days divided by eligible current-cohort unit-days.",
            },
        })
        return response

    @staticmethod
    def _parse_date(value, field, default):
        if value is None:
            return default
        parsed = parse_date(value)
        if parsed is None:
            raise ValidationError({field: "Use a valid ISO date in YYYY-MM-DD format."})
        return parsed

    @staticmethod
    def _percent(numerator, denominator):
        if denominator == 0:
            return None
        value = Decimal(numerator) * Decimal("100") / Decimal(denominator)
        return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class OccupancyExportView(APIView):
    permission_classes = [OccupancyReportPermission]

    def get(self, request):
        filters_data = OccupancyReportView._parse_current_filters(request)
        report = current_occupancy_report(request.user, **filters_data)
        output = StringIO()
        writer = csv.writer(output)
        today = timezone.localdate()
        writer.writerow(["Occupancy report date", today.isoformat()])
        writer.writerow([
            "Property ID", "Property Name", "Total Units", "Occupied Units",
            "Available Units", "Maintenance Units", "Occupancy Rate (%)",
            "Available Unit Rate (%)", "Maintenance Rate (%)",
            "Occupancy Rate Excluding Maintenance (%)", "Availability Conflict Count",
            "Unit Status Discrepancy Count",
        ])
        for item in report["property_breakdown"]:
            writer.writerow([
                item["property_id"], csv_safe_text(item["property_name"]), item["total_units"],
                item["occupied_units"], item["available_units"], item["maintenance_units"],
                item["occupancy_rate"], item["available_unit_rate"], item["maintenance_rate"],
                item["occupancy_rate_excluding_maintenance"], item["availability_conflict_count"],
                item["unit_status_discrepancy_count"],
            ])
        response = HttpResponse(output.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="occupancy-report-{today.isoformat()}.csv"'
        return response


class PropertyViewSet(viewsets.ModelViewSet):

    serializer_class = PropertySerializer
    permission_classes = [PropertyPermission]
    pagination_class = PropertyPagination

    http_method_names = [
        "get", "post", "put", "patch",
        "head", "options"
    ]

    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter
    ]

    search_fields = [
        "name",
        "city",
        "address",
        "property_type"
    ]

    ordering_fields = [
        "name",
        "city",
        "created_at"
    ]

    def get_queryset(self):
        user = self.request.user

        queryset = Property.objects.select_related(
            "owner", "manager"
        )

        if user.is_superuser:
            return queryset

        roles = set(
            user.groups.values_list("name", flat=True)
        )

        conditions = Q(pk__in=[])

        if "Owner" in roles:
            conditions |= Q(owner=user)

        if "Property Manager" in roles:
            conditions |= Q(manager=user)

        return queryset.filter(conditions)

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class UnitViewSet(viewsets.ModelViewSet):

    serializer_class = UnitSerializer
    permission_classes = [UnitPermission]
    pagination_class = PropertyPagination

    http_method_names = [
        "get", "post", "put", "patch",
        "head", "options"
    ]

    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter
    ]

    search_fields = [
        "unit_number",
        "property__name",
        "unit_type",
        "status"
    ]

    ordering_fields = [
        "unit_number",
        "monthly_rent",
        "created_at"
    ]

    def get_queryset(self):
        user = self.request.user

        queryset = Unit.objects.select_related(
            "property",
            "property__owner",
            "property__manager"
        )

        if not user.is_superuser:
            roles = set(
                user.groups.values_list("name", flat=True)
            )

            conditions = Q(pk__in=[])

            if "Owner" in roles:
                conditions |= Q(property__owner=user)

            if "Property Manager" in roles:
                conditions |= Q(property__manager=user)

            queryset = queryset.filter(conditions)

        property_id = self.request.query_params.get("property")
        status = self.request.query_params.get("status")

        if property_id:
            if not property_id.isdecimal():
                raise ValidationError({
                    "property": "Invalid property ID."
                })

            queryset = queryset.filter(property_id=property_id)

        if status:
            queryset = queryset.filter(status=status)

        return queryset


class ListingViewSet(viewsets.ModelViewSet):

    serializer_class = ListingSerializer
    permission_classes = [ListingPermission]
    pagination_class = PropertyPagination

    http_method_names = [
        "get", "post", "put", "patch",
        "head", "options"
    ]

    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter
    ]

    search_fields = [
        "title",
        "unit__unit_number",
        "unit__property__name"
    ]

    ordering_fields = [
        "created_at",
        "available_from",
        "published_at"
    ]

    def get_queryset(self):
        user = self.request.user

        queryset = Listing.objects.select_related(
            "unit",
            "unit__property"
        )

        if not user.is_superuser:
            roles = set(
                user.groups.values_list("name", flat=True)
            )

            conditions = Q(pk__in=[])

            if "Owner" in roles:
                conditions |= Q(unit__property__owner=user)

            if "Property Manager" in roles:
                conditions |= Q(unit__property__manager=user)

            queryset = queryset.filter(conditions)

        status = self.request.query_params.get("status")

        if status:
            queryset = queryset.filter(status=status)

        return queryset

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def publish(self, request, pk=None):
        listing = self.get_object()

        unit = Unit.objects.select_for_update().get(
            pk=listing.unit_id
        )

        listing.refresh_from_db()

        if listing.status != Listing.Status.DRAFT:
            raise ValidationError({
                "status": "Only draft listings can be published."
            })

        if not unit.property.is_active:
            raise ValidationError({
                "unit": "The property is inactive."
            })

        if unit.status != Unit.Status.AVAILABLE:
            raise ValidationError({
                "unit": "Only available units can be published."
            })

        if listing.available_from < timezone.localdate():
            raise ValidationError({
                "available_from": "Select today or a future date."
            })

        if Listing.objects.filter(
            unit=unit,
            status=Listing.Status.PUBLISHED
        ).exclude(pk=listing.pk).exists():
            raise ValidationError({
                "unit": "This unit already has a published listing."
            })

        listing.status = Listing.Status.PUBLISHED
        listing.published_at = timezone.now()

        listing.save(update_fields=[
            "status",
            "published_at",
            "updated_at"
        ])

        return Response(self.get_serializer(listing).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def close(self, request, pk=None):
        listing = self.get_object()

        Unit.objects.select_for_update().get(
            pk=listing.unit_id
        )

        listing.refresh_from_db()

        if listing.status != Listing.Status.PUBLISHED:
            raise ValidationError({
                "status": "Only published listings can be closed."
            })

        listing.status = Listing.Status.CLOSED

        listing.save(update_fields=[
            "status",
            "updated_at"
        ])

        return Response(self.get_serializer(listing).data)


class AvailableListingView(generics.ListAPIView):
    """Tenant-only discovery of currently eligible published listings."""

    serializer_class = AvailableListingSerializer
    permission_classes = [AvailableListingPermission]
    pagination_class = PropertyPagination
    filter_backends = [filters.SearchFilter]
    search_fields = [
        "title", "description", "unit__property__name", "unit__property__city",
        "unit__unit_number", "unit__unit_type",
    ]

    def get_queryset(self):
        queryset = Listing.objects.select_related("unit", "unit__property").filter(
            status=Listing.Status.PUBLISHED,
            unit__status=Unit.Status.AVAILABLE,
            unit__property__is_active=True,
        )
        unit_type = self.request.query_params.get("unit_type")
        if unit_type:
            if unit_type not in Unit.UnitType.values:
                raise ValidationError({
                    "unit_type": f"Choose one of: {', '.join(Unit.UnitType.values)}.",
                })
            queryset = queryset.filter(unit__unit_type=unit_type)
        return queryset.order_by("-published_at", "pk")

class ApplicantViewSet(viewsets.ModelViewSet):

    serializer_class = ApplicantSerializer
    permission_classes = [ApplicantPermission]
    pagination_class = PropertyPagination

    http_method_names = [
        "get", "post", "put", "patch",
        "head", "options"
    ]

    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter
    ]

    search_fields = [
        "full_name",
        "email",
        "listing__title",
        "listing__unit__unit_number"
    ]

    ordering_fields = [
        "created_at",
        "move_in_date",
        "status"
    ]

    def get_queryset(self):
        user = self.request.user

        queryset = Applicant.objects.select_related(
            "listing",
            "listing__unit",
            "listing__unit__property",
            "user",
            "reviewed_by"
        )

        if not user.is_superuser:
            roles = set(
                user.groups.values_list("name", flat=True)
            )

            conditions = Q(pk__in=[])

            if "Owner" in roles:
                conditions |= Q(
                    listing__unit__property__owner=user
                )

            if "Property Manager" in roles:
                conditions |= Q(
                    listing__unit__property__manager=user
                )

            if "Tenant" in roles:
                conditions |= Q(user=user)

            queryset = queryset.filter(conditions)

        status = self.request.query_params.get("status")

        if status:
            queryset = queryset.filter(status=status)

        return queryset

    def perform_create(self, serializer):
        user = self.request.user

        listing = serializer.validated_data["listing"]
        property = listing.unit.property

        manager = (
            user.is_superuser
            or (
                user.groups.filter(name="Owner").exists()
                and property.owner_id == user.id
            )
            or (
                user.groups.filter(
                    name="Property Manager"
                ).exists()
                and property.manager_id == user.id
            )
        )

        try:
            with transaction.atomic():
                listing = Listing.objects.select_for_update().get(
                    pk=serializer.validated_data["listing"].pk
                )
                unit = Unit.objects.select_for_update().get(pk=listing.unit_id)
                property_obj = Property.objects.select_for_update().get(pk=unit.property_id)
                if (
                    listing.status != Listing.Status.PUBLISHED
                    or unit.status != Unit.Status.AVAILABLE
                    or not property_obj.is_active
                ):
                    raise ValidationError({
                        "listing": "This listing is no longer available.",
                    })
                serializer.save(
                    listing=listing,
                    user=None if manager else user
                )
        except IntegrityError:
            raise ValidationError({
                "email": "An application already exists."
            })

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        applicant = self.get_object()

        Applicant.objects.select_for_update().get(
            pk=applicant.pk
        )

        try:
            with transaction.atomic():
                return super().update(
                    request, *args, **kwargs
                )
        except IntegrityError:
            raise ValidationError({
                "email": "An application already exists."
            })

    def transition(self, request, target):
        with transaction.atomic():

            applicant = self.get_object()

            applicant = Applicant.objects.select_for_update().get(
                pk=applicant.pk
            )

            self.check_object_permissions(
                request, applicant
            )

            user = request.user
            property = applicant.listing.unit.property

            manager = (
                user.is_superuser
                or (
                    user.groups.filter(name="Owner").exists()
                    and property.owner_id == user.id
                )
                or (
                    user.groups.filter(
                        name="Property Manager"
                    ).exists()
                    and property.manager_id == user.id
                )
            )

            if not manager:
                raise PermissionDenied(
                    "You cannot screen applications."
                )

            allowed = {
                "pending": ["under_review"],
                "under_review": ["approved", "rejected"],
                "approved": [],
                "rejected": [],
            }

            if target not in allowed.get(
                applicant.status, []
            ):
                raise ValidationError({
                    "status": "Invalid status transition."
                })

            notes = request.data.get("screening_notes", "")

            if not isinstance(notes, str):
                raise ValidationError({
                    "screening_notes": "Enter valid text."
                })

            if len(notes) > 2000:
                raise ValidationError({
                    "screening_notes": "Maximum 2000 characters."
                })

            if target in ["approved", "rejected"]:
                if not notes.strip():
                    raise ValidationError({
                        "screening_notes": "Screening notes are required."
                    })

            if target == "approved":
                if (
                    applicant.listing.status != "published"
                    or applicant.listing.unit.status != "available"
                    or not property.is_active
                ):
                    raise ValidationError({
                        "listing": "This unit is no longer available."
                    })

            applicant.status = target

            if notes.strip():
                applicant.screening_notes = notes.strip()

            applicant.reviewed_by = user
            applicant.reviewed_at = timezone.now()

            applicant.save()

            return Response(
                self.get_serializer(applicant).data
            )

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        return self.transition(request, "under_review")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self.transition(request, "approved")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self.transition(request, "rejected")    


class TenantPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class TenantViewSet(viewsets.ReadOnlyModelViewSet):
    """Read tenant records, convert approved applications, and change status."""
    serializer_class = TenantSerializer
    permission_classes = [TenantPermission]
    pagination_class = TenantPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["full_name", "email", "phone", "application__listing__title"]
    ordering_fields = ["created_at", "full_name", "status"]

    def get_queryset(self):
        user = self.request.user
        queryset = Tenant.objects.select_related(
            "user", "application", "application__listing",
            "application__listing__unit", "application__listing__unit__property",
            "application__listing__unit__property__owner",
            "application__listing__unit__property__manager",
        )
        if not user.is_superuser:
            roles = set(user.groups.values_list("name", flat=True))
            scope = Q(pk__in=[])
            if "Owner" in roles:
                scope |= Q(application__listing__unit__property__owner=user)
            if "Property Manager" in roles:
                scope |= Q(application__listing__unit__property__manager=user)
            if "Tenant" in roles:
                scope |= Q(user=user)
            queryset = queryset.filter(scope)

        status = self.request.query_params.get("status")
        if status:
            if status not in Tenant.Status.values:
                raise ValidationError({"status": "Use active or inactive."})
            queryset = queryset.filter(status=status)
        return queryset

    @action(detail=False, methods=["post"], url_path="from-application")
    def from_application(self, request):
        application_id = request.data.get("application_id")
        if not isinstance(application_id, (str, int)) or not str(application_id).isdecimal():
            raise ValidationError({"application_id": "Enter a valid application ID."})

        from rest_framework.exceptions import NotFound

        try:
            with transaction.atomic():
                application = Applicant.objects.select_for_update().select_related(
                    "listing__unit__property"
                ).get(pk=application_id)
                property = application.listing.unit.property
                user = request.user
                roles = set(user.groups.values_list("name", flat=True))
                allowed = (
                    user.is_superuser
                    or ("Owner" in roles and property.owner_id == user.id)
                    or ("Property Manager" in roles and property.manager_id == user.id)
                )
                if not allowed:
                    raise NotFound("Application not found.")
                if application.status != Applicant.Status.APPROVED:
                    raise ValidationError({
                        "application": "Only approved applications can be converted."
                    })
                tenant = Tenant.objects.create(
                    application=application,
                    user=application.user,
                    full_name=application.full_name,
                    email=application.email,
                    phone=application.phone,
                )
        except Applicant.DoesNotExist:
            raise NotFound("Application not found.")
        except IntegrityError:
            raise ValidationError({
                "application": "A tenant has already been created from this application."
            })

        return Response(self.get_serializer(tenant).data, status=201)

    @action(detail=True, methods=["patch"], url_path="status")
    def set_status(self, request, pk=None):
        with transaction.atomic():
            tenant = self.get_object()
            tenant = Tenant.objects.select_for_update().get(pk=tenant.pk)
            self.check_object_permissions(request, tenant)
            next_status = request.data.get("status")
            if next_status not in Tenant.Status.values:
                raise ValidationError({"status": "Use active or inactive."})
            if next_status == Tenant.Status.INACTIVE and tenant.leases.filter(
                status=Lease.Status.ACTIVE
            ).exists():
                raise ValidationError({
                    "status": "Terminate active or scheduled leases before deactivating this tenant."
                })
            tenant.status = next_status
            tenant.save(update_fields=["status", "updated_at"])
        return Response(self.get_serializer(tenant).data)


class LeasePagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class LeaseViewSet(viewsets.ModelViewSet):
    serializer_class = LeaseSerializer
    permission_classes = [LeasePermission]
    pagination_class = LeasePagination
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = [
        "lease_number", "tenant__full_name", "tenant__email",
        "unit__unit_number", "unit__property__name",
    ]
    ordering_fields = ["lease_number", "start_date", "end_date", "created_at"]

    def get_queryset(self):
        user = self.request.user
        queryset = Lease.objects.select_related(
            "tenant", "tenant__user", "tenant__application",
            "unit", "unit__property", "created_by",
        )
        if not user.is_superuser:
            roles = set(user.groups.values_list("name", flat=True))
            scope = Q(pk__in=[])
            if "Owner" in roles:
                scope |= Q(unit__property__owner=user)
            if "Property Manager" in roles:
                scope |= Q(unit__property__manager=user)
            if "Tenant" in roles:
                scope |= Q(tenant__user=user)
            queryset = queryset.filter(scope)

        status_filter = self.request.query_params.get("status")
        if status_filter:
            if status_filter not in Lease.Status.values:
                raise ValidationError({"status": "Use draft, active, expired, or terminated."})
            queryset = queryset.filter(status=status_filter)

        for parameter, field in (("tenant", "tenant_id"), ("unit", "unit_id"), ("property", "unit__property_id")):
            value = self.request.query_params.get(parameter)
            if value:
                if not value.isdecimal():
                    raise ValidationError({parameter: "Enter a valid ID."})
                queryset = queryset.filter(**{field: value})
        return queryset

    def perform_create(self, serializer):
        tenant_id = serializer.validated_data["tenant"].pk
        unit_id = serializer.validated_data["unit"].pk
        try:
            with transaction.atomic():
                unit = Unit.objects.select_for_update().select_related("property").get(pk=unit_id)
                tenant = Tenant.objects.select_for_update().select_related(
                    "application__listing__unit"
                ).get(pk=tenant_id)
                self.validate_lease_parties(tenant, unit)
                serializer.save(
                    created_by=self.request.user,
                    monthly_rent=serializer.validated_data.get("monthly_rent", unit.monthly_rent),
                )
        except IntegrityError:
            raise ValidationError({"unit": "This lease conflicts with an existing lease."})

    @staticmethod
    def validate_lease_parties(tenant, unit):
        if tenant.status != Tenant.Status.ACTIVE:
            raise ValidationError({"tenant": "Only active tenants can enter a lease."})
        if tenant.application.status != Applicant.Status.APPROVED:
            raise ValidationError({"tenant": "The originating application must be approved."})
        if tenant.application.listing.unit_id != unit.pk:
            raise ValidationError({
                "unit": "The unit must match the tenant's approved application."
            })

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        original = self.get_object()
        try:
            with transaction.atomic():
                deposit = Deposit.objects.select_for_update().filter(lease_id=original.pk).first()
                Unit.objects.select_for_update().get(pk=original.unit_id)
                lease = Lease.objects.select_for_update().select_related(
                    "tenant__application__listing__unit", "unit__property"
                ).get(pk=original.pk)
                self.check_object_permissions(request, lease)
                if lease.status != Lease.Status.DRAFT:
                    raise ValidationError({
                        "status": "Only draft leases can be edited; active contracts are locked."
                    })
                serializer = self.get_serializer(
                    lease, data=request.data, partial=partial
                )
                serializer.is_valid(raise_exception=True)
                serializer.save()
        except IntegrityError:
            raise ValidationError({"unit": "This lease conflicts with an existing lease."})
        return Response(serializer.data)

    @staticmethod
    def _check_active_overlap(lease):
        overlap = Lease.objects.filter(
            unit_id=lease.unit_id,
            status=Lease.Status.ACTIVE,
            start_date__lte=lease.end_date,
            end_date__gte=lease.start_date,
        ).exclude(pk=lease.pk).exists()
        if overlap:
            raise ValidationError({"unit": "This lease overlaps another active lease for the unit."})

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        original = self.get_object()
        try:
            with transaction.atomic():
                unit = Unit.objects.select_for_update().get(pk=original.unit_id)
                tenant = Tenant.objects.select_for_update().select_related(
                    "application__listing__unit"
                ).get(pk=original.tenant_id)
                lease = Lease.objects.select_for_update().select_related(
                    "unit__property", "tenant"
                ).get(pk=original.pk)
                self.check_object_permissions(request, lease)
                if lease.status != Lease.Status.DRAFT:
                    raise ValidationError({"status": "Only draft leases can be activated."})
                self.validate_lease_parties(tenant, unit)
                self._check_active_overlap(lease)

                today = timezone.localdate()
                if unit.status != Unit.Status.AVAILABLE:
                    raise ValidationError({
                        "unit": "Only an available unit can be activated; maintenance or occupied units are not eligible."
                    })

                lease.status = Lease.Status.ACTIVE
                lease.save(update_fields=["status", "updated_at"])
                generate_rent_schedules(lease)
                for schedule in RentSchedule.objects.filter(lease=lease).order_by("period_start", "pk"):
                    generate_invoice_for_schedule(schedule)
                if lease.start_date <= today:
                    synchronize_unit_occupancy(unit, today=today)
        except IntegrityError:
            raise ValidationError({"unit": "This lease overlaps another active lease for the unit."})
        lease.refresh_from_db()
        return Response(self.get_serializer(lease).data)

    @action(detail=True, methods=["post"])
    def terminate(self, request, pk=None):
        original = self.get_object()
        reconciliation = []
        with transaction.atomic():
            unit = Unit.objects.select_for_update().get(pk=original.unit_id)
            lease = Lease.objects.select_for_update().select_related(
                "unit__property", "tenant"
            ).get(pk=original.pk)
            self.check_object_permissions(request, lease)
            if lease.status != Lease.Status.ACTIVE:
                raise ValidationError({"status": "Only active leases can be terminated."})
            lease.status = Lease.Status.TERMINATED
            lease.save(update_fields=["status", "updated_at"])
            reconciliation = cancel_future_unpaid_schedules(
                lease, actor=request.user, today=timezone.localdate()
            )
            synchronize_unit_occupancy(unit)
        response_data = self.get_serializer(lease).data
        response_data["financial_reconciliation_required"] = reconciliation
        if reconciliation:
            logger.warning(
                "Lease %s terminated with paid future rent schedules requiring manual reconciliation: %s",
                lease.lease_number,
                [item["schedule_id"] for item in reconciliation],
            )
        return Response(response_data)


class RentSchedulePagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class RentScheduleViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = RentScheduleSerializer
    permission_classes = [RentSchedulePermission]
    pagination_class = RentSchedulePagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = [
        "lease__lease_number", "lease__tenant__full_name", "lease__tenant__email",
        "lease__unit__unit_number", "lease__unit__property__name",
    ]
    ordering_fields = ["period_start", "period_end", "due_date", "amount_due", "created_at"]

    def get_queryset(self):
        user = self.request.user
        today = timezone.localdate()
        queryset = RentSchedule.objects.select_related(
            "lease", "lease__tenant", "lease__tenant__user", "lease__unit", "lease__unit__property",
            "cancelled_by",
        ).annotate(
            _total_paid_value=Coalesce(
                Sum("payments__amount"),
                Value(Decimal("0.00")),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            ),
        ).annotate(
            _computed_status=Case(
                When(is_cancelled=True, then=Value(RentSchedule.Status.CANCELLED)),
                When(_total_paid_value__gte=F("amount_due"), then=Value(RentSchedule.Status.PAID)),
                When(due_date__lt=today, then=Value(RentSchedule.Status.OVERDUE)),
                When(_total_paid_value__gt=0, then=Value(RentSchedule.Status.PARTIALLY_PAID)),
                default=Value(RentSchedule.Status.PENDING),
                output_field=CharField(max_length=20),
            ),
        )
        if not user.is_superuser:
            roles = set(user.groups.values_list("name", flat=True))
            scope = Q(pk__in=[])
            if "Owner" in roles:
                scope |= Q(lease__unit__property__owner=user)
            if "Property Manager" in roles:
                scope |= Q(lease__unit__property__manager=user)
            if "Tenant" in roles:
                scope |= Q(lease__tenant__user=user)
            queryset = queryset.filter(scope)

        id_filters = (
            ("lease", "lease_id"),
            ("tenant", "lease__tenant_id"),
            ("property", "lease__unit__property_id"),
            ("unit", "lease__unit_id"),
        )
        for parameter, field in id_filters:
            value = self.request.query_params.get(parameter)
            if value:
                if not value.isdecimal():
                    raise ValidationError({parameter: "Enter a valid ID."})
                queryset = queryset.filter(**{field: value})

        status_filter = self.request.query_params.get("status")
        if status_filter:
            if status_filter not in RentSchedule.Status.values:
                raise ValidationError({"status": "Use pending, partially_paid, paid, overdue, or cancelled."})
            queryset = queryset.filter(_computed_status=status_filter)

        date_filters = (
            ("period_start", "period_start"),
            ("period_end", "period_end"),
            ("period_from", "period_end__gte"),
            ("period_to", "period_start__lte"),
        )
        for parameter, field in date_filters:
            value = self.request.query_params.get(parameter)
            if value:
                parsed = parse_date(value)
                if parsed is None:
                    raise ValidationError({parameter: "Use a valid date in YYYY-MM-DD format."})
                queryset = queryset.filter(**{field: parsed})
        return queryset.order_by("period_start", "pk")

    @action(detail=True, methods=["get", "post"])
    def payments(self, request, pk=None):
        if request.method == "GET":
            schedule = self.get_object()
            rows = schedule.payments.select_related("recorded_by").all()
            return Response(RentPaymentSerializer(rows, many=True).data)

        original = self.get_object()
        try:
            with transaction.atomic():
                schedule = RentSchedule.objects.select_for_update().get(pk=original.pk)
                self.check_object_permissions(request, schedule)
                if schedule.is_cancelled:
                    raise ValidationError({"schedule": "Payments cannot be recorded against a cancelled rental period."})
                serializer = RentPaymentCreateSerializer(data=request.data)
                serializer.is_valid(raise_exception=True)
                paid = RentPayment.objects.filter(schedule=schedule).aggregate(
                    total=Sum("amount")
                )["total"] or Decimal("0.00")
                amount = serializer.validated_data["amount"]
                outstanding = max(schedule.amount_due - paid, Decimal("0.00"))
                if amount > outstanding:
                    raise ValidationError({"amount": "Payment exceeds the outstanding amount for this rental period."})
                payment = serializer.save(schedule=schedule, recorded_by=request.user)
                generate_receipt_for_payment(payment)
        except IntegrityError:
            raise ValidationError({"detail": "The rent payment could not be recorded. Please retry."})
        return Response(RentPaymentSerializer(payment).data, status=201)


class DepositPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class DepositViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DepositSerializer
    permission_classes = [DepositPermission]
    pagination_class = DepositPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["lease__lease_number", "lease__tenant__full_name", "lease__unit__unit_number", "lease__unit__property__name"]
    ordering_fields = ["created_at", "updated_at"]

    def get_queryset(self):
        user = self.request.user
        queryset = Deposit.objects.select_related(
            "lease", "lease__tenant", "lease__tenant__user", "lease__unit", "lease__unit__property"
        ).prefetch_related("transactions")
        if not user.is_superuser:
            roles = set(user.groups.values_list("name", flat=True))
            scope = Q(pk__in=[])
            if "Owner" in roles:
                scope |= Q(lease__unit__property__owner=user)
            if "Property Manager" in roles:
                scope |= Q(lease__unit__property__manager=user)
            if "Tenant" in roles:
                scope |= Q(lease__tenant__user=user)
            queryset = queryset.filter(scope)
        for parameter, field in (
            ("lease", "lease_id"), ("tenant", "lease__tenant_id"),
            ("property", "lease__unit__property_id"), ("unit", "lease__unit_id"),
        ):
            value = self.request.query_params.get(parameter)
            if value:
                if not value.isdecimal():
                    raise ValidationError({parameter: "Enter a valid ID."})
                queryset = queryset.filter(**{field: value})
        status_filter = self.request.query_params.get("status")
        if status_filter:
            if status_filter not in Deposit.Status.values:
                raise ValidationError({"status": "Use not_required, unpaid, partially_paid, paid, partially_settled, or settled."})
            matches = [deposit.pk for deposit in queryset.order_by("pk") if deposit.status == status_filter]
            queryset = queryset.filter(pk__in=matches)
        return queryset

    @action(detail=True, methods=["get", "post"], url_path="transactions")
    def transactions(self, request, pk=None):
        if request.method == "GET":
            deposit = self.get_object()
            rows = deposit.transactions.select_related("recorded_by").all()
            return Response(DepositTransactionSerializer(rows, many=True).data)
        deposit_obj = self.get_object()
        try:
            with transaction.atomic():
                deposit = Deposit.objects.select_for_update().select_related("lease").get(pk=deposit_obj.pk)
                lease = Lease.objects.select_for_update().get(pk=deposit.lease_id)
                self.check_object_permissions(request, deposit)
                incoming = request.data.get("transaction_type")
                serializer = DepositTransactionSerializer(data=request.data)
                serializer.is_valid(raise_exception=True)
                amount = serializer.validated_data["amount"]
                received = DepositTransaction.objects.filter(
                    deposit=deposit, transaction_type=DepositTransaction.Type.PAYMENT
                ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
                refunds = DepositTransaction.objects.filter(
                    deposit=deposit, transaction_type=DepositTransaction.Type.REFUND
                ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
                deductions = DepositTransaction.objects.filter(
                    deposit=deposit, transaction_type=DepositTransaction.Type.DEDUCTION
                ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
                held = received - refunds - deductions
                if incoming == DepositTransaction.Type.PAYMENT:
                    if refunds or deductions:
                        raise ValidationError({"transaction_type": "Payments cannot be recorded after deposit settlement begins."})
                    if received + amount > lease.security_deposit:
                        raise ValidationError({"amount": "Payment exceeds the remaining required deposit."})
                else:
                    if lease.status not in (Lease.Status.EXPIRED, Lease.Status.TERMINATED):
                        raise ValidationError({"transaction_type": "Refunds and deductions are allowed only after a lease expires or is terminated."})
                    if amount > held:
                        raise ValidationError({"amount": "Amount exceeds the funds currently held."})
                transaction_row = serializer.save(deposit=deposit, recorded_by=request.user)
        except IntegrityError:
            raise ValidationError({"detail": "The deposit transaction could not be recorded."})
        return Response(DepositTransactionSerializer(transaction_row).data, status=201)


class FinancialDocumentPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class InvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = [FinancialDocumentPermission]
    pagination_class = FinancialDocumentPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = [
        "invoice_number", "lease_number", "tenant_name", "tenant_email",
        "property_name", "unit_number",
    ]
    ordering_fields = ["issued_date", "due_date", "original_amount", "created_at"]

    def get_queryset(self):
        user = self.request.user
        queryset = Invoice.objects.select_related(
            "rent_schedule", "rent_schedule__lease", "rent_schedule__lease__tenant",
            "rent_schedule__lease__unit__property",
        ).annotate(
            _total_paid_value=Coalesce(
                Sum("rent_schedule__payments__amount"),
                Value(Decimal("0.00")),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            ),
        ).annotate(
            _computed_status=Case(
                When(rent_schedule__is_cancelled=True, then=Value(Invoice.Status.CANCELLED)),
                When(_total_paid_value__gte=F("rent_schedule__amount_due"), then=Value(Invoice.Status.PAID)),
                When(rent_schedule__due_date__lt=timezone.localdate(), then=Value(Invoice.Status.OVERDUE)),
                When(_total_paid_value__gt=0, then=Value(Invoice.Status.PARTIALLY_PAID)),
                default=Value(Invoice.Status.PENDING),
                output_field=CharField(max_length=20),
            ),
        )
        if not user.is_superuser:
            roles = set(user.groups.values_list("name", flat=True))
            scope = Q(pk__in=[])
            if "Owner" in roles:
                scope |= Q(rent_schedule__lease__unit__property__owner=user)
            if "Property Manager" in roles:
                scope |= Q(rent_schedule__lease__unit__property__manager=user)
            if "Tenant" in roles:
                scope |= Q(rent_schedule__lease__tenant__user=user)
            queryset = queryset.filter(scope)

        for parameter, field in (
            ("lease", "rent_schedule__lease_id"),
            ("tenant", "rent_schedule__lease__tenant_id"),
            ("property", "rent_schedule__lease__unit__property_id"),
            ("unit", "rent_schedule__lease__unit_id"),
        ):
            value = self.request.query_params.get(parameter)
            if value:
                if not value.isdecimal():
                    raise ValidationError({parameter: "Enter a valid ID."})
                queryset = queryset.filter(**{field: value})

        status_filter = self.request.query_params.get("status")
        if status_filter:
            if status_filter not in Invoice.Status.values:
                raise ValidationError({"status": "Use pending, partially_paid, paid, overdue, or cancelled."})
            queryset = queryset.filter(_computed_status=status_filter)

        date_filters = (
            ("issued_after", "issued_date__gte"), ("issued_before", "issued_date__lte"),
            ("due_after", "due_date__gte"), ("due_before", "due_date__lte"),
            ("period_from", "rent_schedule__period_end__gte"),
            ("period_to", "rent_schedule__period_start__lte"),
        )
        for parameter, field in date_filters:
            value = self.request.query_params.get(parameter)
            if value:
                parsed = parse_date(value)
                if parsed is None:
                    raise ValidationError({parameter: "Use a valid date in YYYY-MM-DD format."})
                queryset = queryset.filter(**{field: parsed})
        return queryset.order_by("-issued_date", "-pk")

    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        invoice = self.get_object()
        response = HttpResponse(render_invoice_pdf(invoice), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="invoice-{invoice.invoice_number}.pdf"'
        return response


class ReceiptViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ReceiptSerializer
    permission_classes = [FinancialDocumentPermission]
    pagination_class = FinancialDocumentPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = [
        "receipt_number", "invoice_number", "lease_number", "tenant_name",
        "property_name", "unit_number", "payment_reference",
    ]
    ordering_fields = ["issued_date", "payment_date", "payment_amount", "created_at"]

    def get_queryset(self):
        user = self.request.user
        queryset = Receipt.objects.select_related(
            "invoice", "invoice__rent_schedule", "invoice__rent_schedule__lease",
            "invoice__rent_schedule__lease__tenant", "invoice__rent_schedule__lease__unit__property",
            "rent_payment", "recorded_by",
        )
        if not user.is_superuser:
            roles = set(user.groups.values_list("name", flat=True))
            scope = Q(pk__in=[])
            if "Owner" in roles:
                scope |= Q(invoice__rent_schedule__lease__unit__property__owner=user)
            if "Property Manager" in roles:
                scope |= Q(invoice__rent_schedule__lease__unit__property__manager=user)
            if "Tenant" in roles:
                scope |= Q(invoice__rent_schedule__lease__tenant__user=user)
            queryset = queryset.filter(scope)

        for parameter, field in (
            ("invoice", "invoice_id"),
            ("lease", "invoice__rent_schedule__lease_id"),
            ("tenant", "invoice__rent_schedule__lease__tenant_id"),
            ("property", "invoice__rent_schedule__lease__unit__property_id"),
            ("unit", "invoice__rent_schedule__lease__unit_id"),
        ):
            value = self.request.query_params.get(parameter)
            if value:
                if not value.isdecimal():
                    raise ValidationError({parameter: "Enter a valid ID."})
                queryset = queryset.filter(**{field: value})

        date_filters = (
            ("payment_after", "payment_date__gte"), ("payment_before", "payment_date__lte"),
            ("issued_after", "issued_date__gte"), ("issued_before", "issued_date__lte"),
            ("period_from", "invoice__rent_schedule__period_end__gte"),
            ("period_to", "invoice__rent_schedule__period_start__lte"),
        )
        for parameter, field in date_filters:
            value = self.request.query_params.get(parameter)
            if value:
                parsed = parse_date(value)
                if parsed is None:
                    raise ValidationError({parameter: "Use a valid date in YYYY-MM-DD format."})
                queryset = queryset.filter(**{field: parsed})
        return queryset.order_by("-issued_date", "-pk")

    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        receipt = self.get_object()
        response = HttpResponse(render_receipt_pdf(receipt), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="receipt-{receipt.receipt_number}.pdf"'
        return response


class MaintenanceRequestPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


class MaintenanceRequestViewSet(viewsets.ModelViewSet):
    serializer_class = MaintenanceRequestSerializer
    permission_classes = [MaintenanceRequestPermission]
    pagination_class = MaintenanceRequestPagination
    http_method_names = ["get", "post", "patch", "head", "options"]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = [
        "request_number", "title", "description", "unit__unit_number",
        "unit__property__name", "lease__tenant__full_name", "lease__tenant__email",
    ]
    ordering_fields = ["created_at", "updated_at", "priority", "status", "request_number"]

    def get_queryset(self):
        user = self.request.user
        queryset = MaintenanceRequest.objects.select_related(
            "unit", "unit__property", "lease", "lease__tenant", "assigned_to", "created_by",
        )
        if not user.is_superuser:
            roles = set(user.groups.values_list("name", flat=True))
            scope = Q(pk__in=[])
            if "Owner" in roles:
                scope |= Q(unit__property__owner=user)
            if "Property Manager" in roles:
                scope |= Q(unit__property__manager=user)
            if "Tenant" in roles:
                scope |= Q(lease__tenant__user=user)
            queryset = queryset.filter(scope)

        for parameter, field in (
            ("property", "unit__property_id"),
            ("unit", "unit_id"),
            ("tenant", "lease__tenant_id"),
            ("assigned_to", "assigned_to_id"),
        ):
            value = self.request.query_params.get(parameter)
            if value:
                if not value.isdecimal():
                    raise ValidationError({parameter: "Enter a valid ID."})
                queryset = queryset.filter(**{field: value})

        for parameter, field, choices in (
            ("category", "category", MaintenanceRequest.Category.values),
            ("priority", "priority", MaintenanceRequest.Priority.values),
            ("status", "status", MaintenanceRequest.Status.values),
        ):
            value = self.request.query_params.get(parameter)
            if value:
                if value not in choices:
                    raise ValidationError({parameter: f"Choose one of: {', '.join(choices)}."})
                queryset = queryset.filter(**{field: value})

        for parameter, lookup in (
            ("created_after", "created_at__date__gte"),
            ("created_before", "created_at__date__lte"),
        ):
            value = self.request.query_params.get(parameter)
            if value:
                parsed = parse_date(value)
                if parsed is None:
                    raise ValidationError({parameter: "Use a valid date in YYYY-MM-DD format."})
                queryset = queryset.filter(**{lookup: parsed})
        return queryset.order_by("-created_at", "-pk")

    @staticmethod
    def _management_scope(user, property_obj):
        if user.is_superuser:
            return True
        roles = set(user.groups.values_list("name", flat=True))
        return (
            ("Owner" in roles and property_obj.owner_id == user.pk)
            or ("Property Manager" in roles and property_obj.manager_id == user.pk)
        )

    @staticmethod
    def _is_tenant_only(user):
        roles = set(user.groups.values_list("name", flat=True))
        return (
            not user.is_superuser
            and "Tenant" in roles
            and not roles.intersection({"Owner", "Property Manager"})
        )

    def perform_create(self, serializer):
        try:
            with transaction.atomic():
                unit = Unit.objects.select_for_update().select_related("property").get(
                    pk=serializer.validated_data["unit"].pk
                )
                lease_data = serializer.validated_data.get("lease")
                lease = None
                if lease_data:
                    lease = Lease.objects.select_for_update().select_related(
                        "tenant", "unit__property"
                    ).get(pk=lease_data.pk)
                    if lease.unit_id != unit.pk:
                        raise ValidationError({"lease": "The selected lease must belong to the selected unit."})

                user = self.request.user
                if self._is_tenant_only(user):
                    if not lease:
                        raise ValidationError({"lease": "Select an active lease for this maintenance request."})
                    tenant = Tenant.objects.select_for_update().get(pk=lease.tenant_id)
                    today = timezone.localdate()
                    if tenant.user_id != user.pk:
                        raise ValidationError({"lease": "You may only submit requests for your own lease."})
                    if tenant.status != Tenant.Status.ACTIVE:
                        raise ValidationError({"lease": "Your tenant account must be active."})
                    if lease.status != Lease.Status.ACTIVE or not lease.start_date <= today <= lease.end_date:
                        raise ValidationError({"lease": "Requests require an active lease covering today."})
                elif not self._management_scope(user, unit.property):
                    raise ValidationError({"unit": "You cannot manage maintenance for this property."})

                request_obj = serializer.save(unit=unit, lease=lease, created_by=user, status=MaintenanceRequest.Status.OPEN)
                MaintenanceUpdate.objects.create(
                    request=request_obj,
                    previous_status="",
                    new_status=request_obj.status,
                    comment="Maintenance request created.",
                    updated_by=user,
                )
        except IntegrityError:
            raise ValidationError({"request_number": "A unique request number could not be generated. Please retry."})

    def partial_update(self, request, *args, **kwargs):
        original = self.get_object()
        with transaction.atomic():
            maintenance_request = MaintenanceRequest.objects.select_for_update().select_related(
                "unit__property", "created_by"
            ).get(pk=original.pk)
            self.check_object_permissions(request, maintenance_request)
            if maintenance_request.status in {
                MaintenanceRequest.Status.COMPLETED,
                MaintenanceRequest.Status.CANCELLED,
            }:
                raise ValidationError({"status": "Completed and cancelled requests cannot be edited."})
            previous = {
                "priority": maintenance_request.priority,
                "estimated_cost": maintenance_request.estimated_cost,
                "actual_cost": maintenance_request.actual_cost,
            }
            serializer = self.get_serializer(maintenance_request, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            updated = serializer.save()
            audit = []
            if previous["priority"] != updated.priority:
                audit.append(f"Priority changed from {previous['priority']} to {updated.priority}.")
            for field in ("estimated_cost", "actual_cost"):
                if previous[field] != getattr(updated, field):
                    before = "not set" if previous[field] is None else str(previous[field])
                    after_value = getattr(updated, field)
                    after = "not set" if after_value is None else str(after_value)
                    audit.append(f"{field.replace('_', ' ').capitalize()} changed from {before} to {after}.")
            if audit:
                MaintenanceUpdate.objects.create(
                    request=updated,
                    previous_status=updated.status,
                    new_status=updated.status,
                    comment=" ".join(audit),
                    updated_by=request.user,
                )
        return Response(self.get_serializer(updated).data)

    @action(detail=False, methods=["get"], url_path="eligible-assignees")
    def eligible_assignees(self, request):
        unit_id = request.query_params.get("unit")
        if not unit_id or not unit_id.isdecimal():
            raise ValidationError({"unit": "Provide a valid unit ID."})
        unit = get_object_or_404(Unit.objects.select_related("property"), pk=unit_id)
        if not self._management_scope(request.user, unit.property):
            raise PermissionDenied("You cannot manage maintenance for this property.")

        User = get_user_model()
        staff = User.objects.filter(is_active=True).filter(
            Q(is_superuser=True)
            | Q(groups__name="Owner", owned_properties=unit.property)
            | Q(groups__name="Property Manager", managed_properties=unit.property)
        ).distinct().order_by("username")
        return Response([{"id": person.pk, "username": person.username} for person in staff])

    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        original = self.get_object()
        assigned_to_id = request.data.get("assigned_to")
        if assigned_to_id is None or not str(assigned_to_id).isdecimal():
            raise ValidationError({"assigned_to": "Provide a valid eligible user ID."})
        with transaction.atomic():
            maintenance_request = MaintenanceRequest.objects.select_for_update().select_related(
                "unit__property"
            ).get(pk=original.pk)
            self.check_object_permissions(request, maintenance_request)
            if maintenance_request.status not in {
                MaintenanceRequest.Status.OPEN,
                MaintenanceRequest.Status.ASSIGNED,
                MaintenanceRequest.Status.IN_PROGRESS,
            }:
                raise ValidationError({"status": "Completed or cancelled requests cannot be assigned."})
            User = get_user_model()
            assigned_to = get_object_or_404(User, pk=assigned_to_id, is_active=True)
            if not self._management_scope(assigned_to, maintenance_request.unit.property):
                raise ValidationError({"assigned_to": "Select active staff authorized for this property."})
            if maintenance_request.assigned_to_id == assigned_to.pk:
                raise ValidationError({"assigned_to": "This user is already assigned to the request."})

            old_status = maintenance_request.status
            previous_assignee = maintenance_request.assigned_to.username if maintenance_request.assigned_to_id else None
            maintenance_request.assigned_to = assigned_to
            maintenance_request.assigned_at = timezone.now()
            if old_status == MaintenanceRequest.Status.OPEN:
                maintenance_request.status = MaintenanceRequest.Status.ASSIGNED
            maintenance_request.save(update_fields=["assigned_to", "assigned_at", "status", "updated_at"])
            action_word = "Reassigned" if previous_assignee else "Assigned"
            detail = f"{action_word} to {assigned_to.username}."
            if previous_assignee:
                detail = f"Reassigned from {previous_assignee} to {assigned_to.username}."
            note = request.data.get("comment", "")
            if note:
                detail = f"{detail} {str(note).strip()}"
            MaintenanceUpdate.objects.create(
                request=maintenance_request, previous_status=old_status,
                new_status=maintenance_request.status, comment=detail, updated_by=request.user,
            )
        return Response(self.get_serializer(maintenance_request).data)

    def _transition(self, request, *, target, allowed, comment, resolution_notes=None, actual_cost=None):
        original = self.get_object()
        with transaction.atomic():
            maintenance_request = MaintenanceRequest.objects.select_for_update().select_related(
                "unit__property"
            ).get(pk=original.pk)
            self.check_object_permissions(request, maintenance_request)
            if maintenance_request.status not in allowed:
                allowed_text = ", ".join(allowed)
                raise ValidationError({"status": f"This action requires status: {allowed_text}."})

            old_status = maintenance_request.status
            fields = ["status", "updated_at"]
            maintenance_request.status = target
            if target == MaintenanceRequest.Status.IN_PROGRESS:
                if not maintenance_request.assigned_to_id:
                    raise ValidationError({"assigned_to": "Assign the request before starting work."})
                maintenance_request.started_at = timezone.now()
                fields.append("started_at")
            if target == MaintenanceRequest.Status.COMPLETED:
                notes = resolution_notes if resolution_notes is not None else maintenance_request.resolution_notes
                if not isinstance(notes, str) or not notes.strip():
                    raise ValidationError({"resolution_notes": "Resolution notes are required before completion."})
                maintenance_request.resolution_notes = notes.strip()
                maintenance_request.completed_at = timezone.now()
                fields.extend(["resolution_notes", "completed_at"])
                if actual_cost is not None:
                    serializer = MaintenanceRequestSerializer(context={"request": request})
                    maintenance_request.actual_cost = serializer.fields["actual_cost"].run_validation(actual_cost)
                    fields.append("actual_cost")
            maintenance_request.save(update_fields=fields)
            update_comment = comment
            if target == MaintenanceRequest.Status.COMPLETED:
                update_comment = f"Completed. Resolution: {maintenance_request.resolution_notes}"
                if actual_cost is not None:
                    update_comment += f" Actual cost: {maintenance_request.actual_cost}."
            MaintenanceUpdate.objects.create(
                request=maintenance_request, previous_status=old_status,
                new_status=target, comment=update_comment, updated_by=request.user,
            )
        return Response(self.get_serializer(maintenance_request).data)

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return self._transition(
            request, target=MaintenanceRequest.Status.IN_PROGRESS,
            allowed=[MaintenanceRequest.Status.ASSIGNED], comment="Work started.",
        )

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        notes = request.data.get("resolution_notes")
        if notes is not None and not isinstance(notes, str):
            raise ValidationError({"resolution_notes": "Enter resolution notes as text."})
        return self._transition(
            request, target=MaintenanceRequest.Status.COMPLETED,
            allowed=[MaintenanceRequest.Status.IN_PROGRESS], comment="Completed.",
            resolution_notes=notes, actual_cost=request.data.get("actual_cost"),
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        reason = request.data.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError({"reason": "A cancellation reason is required."})
        return self._transition(
            request, target=MaintenanceRequest.Status.CANCELLED,
            allowed=[
                MaintenanceRequest.Status.OPEN,
                MaintenanceRequest.Status.ASSIGNED,
                MaintenanceRequest.Status.IN_PROGRESS,
            ],
            comment=f"Cancelled: {reason.strip()}",
        )

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        maintenance_request = self.get_object()
        updates = maintenance_request.history.select_related("updated_by").all()
        page = self.paginate_queryset(updates)
        serializer = MaintenanceUpdateSerializer(page or updates, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

