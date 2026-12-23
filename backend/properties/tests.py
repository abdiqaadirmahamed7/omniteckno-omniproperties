from django.test import SimpleTestCase, TestCase
from django.core.exceptions import ValidationError

# Create your tests here.
from datetime import date, timedelta
import calendar
from decimal import Decimal, ROUND_HALF_UP

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from django.core.management import call_command
from django.db import IntegrityError, transaction, connection
from django.utils import timezone
import csv
from io import StringIO
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

from .models import (
    Applicant, Deposit, DepositTransaction, Lease, Listing, Property, Tenant, Unit,
    RentSchedule, RentPayment,
    Invoice, Receipt,
    MaintenanceRequest, MaintenanceUpdate,
)
from .rent_services import generate_rent_schedules, iter_rental_periods
from .billing_services import generate_invoice_for_schedule, generate_receipt_for_payment
from .availability_services import calculate_unit_availability


class AvailabilityCalendarTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="availability-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="availability-other", password="test-pass")
        self.tenant_user = User.objects.create_user(username="availability-tenant", password="test-pass")
        self.owner.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.tenant_user.groups.add(Group.objects.get_or_create(name="Tenant")[0])
        self.property = Property.objects.create(
            owner=self.owner, name="Availability Home", address="1 Calendar St", city="Test",
        )
        self.other_property = Property.objects.create(
            owner=self.other_owner, name="Other Home", address="2 Calendar St", city="Test",
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number="A-1", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1000.00", status=Unit.Status.AVAILABLE,
        )
        self.other_unit = Unit.objects.create(
            property=self.other_property, unit_number="B-1", unit_type=Unit.UnitType.HOUSE,
            monthly_rent="1200.00", status=Unit.Status.AVAILABLE,
        )
        listing = Listing.objects.create(
            unit=self.unit, title="Availability listing", description="Home",
            available_from=timezone.localdate(), created_by=self.owner,
        )
        application = Applicant.objects.create(
            listing=listing, user=self.tenant_user, full_name="Private Tenant",
            email="private@example.com", phone="555-9000", move_in_date=timezone.localdate(),
            status=Applicant.Status.APPROVED,
        )
        tenant = Tenant.objects.create(
            user=self.tenant_user, application=application, full_name=application.full_name,
            email=application.email, phone=application.phone,
        )
        self.tenant = tenant
        self.expired_unit = Unit.objects.create(
            property=self.property, unit_number="A-2", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1000.00", status=Unit.Status.AVAILABLE,
        )
        self.today = timezone.localdate()
        self.url = reverse("availability-list")

    def add_lease(self, *, unit=None, status=Lease.Status.ACTIVE, start=None, end=None):
        return Lease.objects.create(
            tenant=self.tenant, unit=unit or self.unit, created_by=self.owner,
            start_date=start or self.today, end_date=end or self.today + timedelta(days=5),
            monthly_rent="1000.00", security_deposit="0.00", payment_due_day=1,
            status=status,
        )

    def query_range(self, start, end, **params):
        return self.client.get(self.url, {"start_date": start.isoformat(), "end_date": end.isoformat(), **params})

    def test_available_and_active_lease_periods_are_inclusive_and_segmented(self):
        lease = self.add_lease(start=self.today + timedelta(days=1), end=self.today + timedelta(days=2))
        self.client.force_authenticate(self.owner)
        response = self.query_range(self.today, self.today + timedelta(days=3), unit=self.unit.pk)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        row = response.data["results"][0]
        self.assertEqual([period["status"] for period in row["availability_periods"]], ["available", "reserved", "available"])
        self.assertEqual(row["availability_periods"][1]["start_date"], (self.today + timedelta(days=1)).isoformat())
        self.assertEqual(row["leases"][0]["id"], lease.pk)
        self.assertNotIn("tenant", row)

    def test_draft_does_not_block_and_expired_establishes_historical_occupancy(self):
        self.add_lease(status=Lease.Status.DRAFT, start=self.today - timedelta(days=2), end=self.today + timedelta(days=2))
        self.client.force_authenticate(self.owner)
        response = self.query_range(self.today - timedelta(days=1), self.today - timedelta(days=1), unit=self.unit.pk)
        self.assertEqual(response.data["results"][0]["availability_periods"][0]["status"], "available")
        self.add_lease(unit=self.expired_unit, status=Lease.Status.EXPIRED, start=self.today - timedelta(days=2), end=self.today - timedelta(days=1))
        response = self.query_range(self.today - timedelta(days=1), self.today - timedelta(days=1), unit=self.expired_unit.pk)
        self.assertEqual(response.data["results"][0]["availability_periods"][0]["status"], "occupied")

    def test_terminated_lease_is_unknown_historically_and_does_not_block_future(self):
        self.add_lease(status=Lease.Status.TERMINATED, start=self.today - timedelta(days=2), end=self.today + timedelta(days=3))
        self.client.force_authenticate(self.owner)
        historical = self.query_range(self.today - timedelta(days=1), self.today - timedelta(days=1), unit=self.unit.pk)
        future = self.query_range(self.today + timedelta(days=1), self.today + timedelta(days=1), unit=self.unit.pk)
        self.assertEqual(historical.data["results"][0]["availability_periods"][0]["status"], "unknown")
        self.assertEqual(future.data["results"][0]["availability_periods"][0]["status"], "available")

    def test_maintenance_restriction_and_lease_conflict_without_mutation(self):
        self.unit.status = Unit.Status.MAINTENANCE
        self.unit.save()
        lease = self.add_lease(start=self.today, end=self.today + timedelta(days=2))
        before = (self.unit.status, Lease.objects.count())
        self.client.force_authenticate(self.owner)
        response = self.query_range(self.today, self.today + timedelta(days=2), unit=self.unit.pk)
        row = response.data["results"][0]
        self.assertEqual(row["availability_periods"][0]["status"], "maintenance")
        self.assertTrue(row["has_conflicts"])
        self.assertEqual(row["conflicts"][0]["details"][0]["lease_id"], lease.pk)
        self.assertEqual((Unit.objects.get(pk=self.unit.pk).status, Lease.objects.count()), before)

    def test_unit_status_and_maintenance_request_are_respected(self):
        MaintenanceRequest.objects.create(
            unit=self.unit, title="Leaking tap", description="Needs inspection.",
            category=MaintenanceRequest.Category.PLUMBING, created_by=self.owner,
        )
        self.client.force_authenticate(self.owner)
        response = self.query_range(self.today, self.today, unit=self.unit.pk)
        self.assertEqual(response.data["results"][0]["availability_periods"][0]["status"], "available")
        self.unit.status = Unit.Status.OCCUPIED
        self.unit.save()
        response = self.query_range(self.today, self.today, unit=self.unit.pk)
        self.assertEqual(response.data["results"][0]["availability_periods"][0]["status"], "occupied")
        self.assertTrue(response.data["results"][0]["has_conflicts"])

    def test_date_validation_filters_pagination_and_property_isolation(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.query_range(self.today + timedelta(days=1), self.today).status_code, 400)
        self.assertEqual(self.client.get(self.url, {"start_date": "19-12-2026"}).status_code, 400)
        self.assertEqual(self.query_range(self.today, self.today + timedelta(days=366)).status_code, 400)
        response = self.client.get(self.url, {"unit_type": "house", "page_size": 1})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        filtered = self.client.get(self.url, {"property": self.other_property.pk})
        self.assertEqual(filtered.data["count"], 0)
        visible = self.client.get(self.url, {"page_size": 1})
        self.assertEqual(visible.data["count"], 2)
        self.assertIsNotNone(visible.data["next"])
        hidden_unit = self.client.get(self.url, {"unit": self.other_unit.pk})
        self.assertEqual(hidden_unit.data["count"], 0)

    def test_month_boundary_and_leap_day_segments_are_contiguous(self):
        feb_28 = date(2024, 2, 28)
        mar_1 = date(2024, 3, 1)
        result = calculate_unit_availability(
            self.unit, [], feb_28, mar_1, today=date(2024, 2, 29),
        )
        periods = result["availability_periods"]
        self.assertEqual(len(periods), 1)
        self.assertEqual(periods[0]["start_date"], feb_28)
        self.assertEqual(periods[0]["end_date"], mar_1)
        self.assertEqual((mar_1 - feb_28).days + 1, 3)

    def test_manager_scope_tenant_and_anonymous_access(self):
        manager = get_user_model().objects.create_user(username="availability-manager", password="test-pass")
        manager.groups.add(Group.objects.get_or_create(name="Property Manager")[0])
        self.property.manager = manager
        self.property.save(update_fields=["manager"])
        self.client.force_authenticate(manager)
        manager_response = self.client.get(self.url)
        self.assertEqual(manager_response.status_code, 200)
        self.assertEqual(manager_response.data["count"], 2)
        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, 401)


class LeaseRenewalAlertTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="renewal-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="renewal-other", password="test-pass")
        self.manager = User.objects.create_user(username="renewal-manager", password="test-pass")
        self.tenant_user = User.objects.create_user(username="renewal-tenant", password="test-pass")
        self.owner.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.other_owner.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.manager.groups.add(Group.objects.get_or_create(name="Property Manager")[0])
        self.tenant_user.groups.add(Group.objects.get_or_create(name="Tenant")[0])
        self.property = Property.objects.create(
            owner=self.owner, manager=self.manager, name="Renewal Home",
            address="10 Lease Rd", city="Test City",
        )
        self.other_property = Property.objects.create(
            owner=self.other_owner, name="Other Renewal Home",
            address="11 Lease Rd", city="Test City",
        )
        self.today = timezone.localdate()
        self.unit = Unit.objects.create(
            property=self.property, unit_number="R-1", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1000.00", status=Unit.Status.OCCUPIED,
        )
        listing = Listing.objects.create(
            unit=self.unit, title="Renewal listing", description="Home",
            available_from=self.today, created_by=self.owner,
        )
        application = Applicant.objects.create(
            listing=listing, user=self.tenant_user, full_name="Renewal Tenant",
            email="renewal@example.com", phone="555-3333", move_in_date=self.today,
            status=Applicant.Status.APPROVED,
        )
        self.tenant = Tenant.objects.create(
            user=self.tenant_user, application=application, full_name=application.full_name,
            email=application.email, phone=application.phone,
        )
        self.url = reverse("renewal-alert-list")
        self.client.force_authenticate(self.owner)

    def make_unit(self, property_obj=None, unit_number=None):
        property_obj = property_obj or self.property
        unit_number = unit_number or f"R-{Unit.objects.filter(property=property_obj).count() + 1}"
        return Unit.objects.create(
            property=property_obj, unit_number=unit_number,
            unit_type=Unit.UnitType.APARTMENT, monthly_rent="1000.00",
            status=Unit.Status.AVAILABLE,
        )

    def add_lease(self, days_remaining, *, unit=None, tenant=None, lease_status=Lease.Status.ACTIVE, start=None):
        unit = unit or self.make_unit()
        end = self.today + timedelta(days=days_remaining)
        start = start or min(self.today, end - timedelta(days=30))
        return Lease.objects.create(
            tenant=tenant or self.tenant, unit=unit, created_by=self.owner,
            start_date=start, end_date=end, monthly_rent="1000.00",
            security_deposit="0.00", payment_due_day=1, status=lease_status,
        )

    def request_alerts(self, **params):
        return self.client.get(self.url, params)

    def test_priority_boundaries_and_cumulative_summaries(self):
        expected = {7: "urgent", 8: "high", 30: "high", 31: "medium", 60: "medium", 61: "low", 90: "low"}
        leases = {days: self.add_lease(days) for days in expected}
        response = self.request_alerts()
        self.assertEqual(response.status_code, 200)
        rows = {row["lease_id"]: row for row in response.data["results"]}
        self.assertEqual({days: rows[lease.pk]["priority"] for days, lease in leases.items()}, expected)
        self.assertEqual(response.data["summary"], {
            "expiring_within_90_days": 7,
            "expiring_within_60_days": 5,
            "expiring_within_30_days": 3,
            "expiring_within_7_days": 1,
            "overdue_processing": 0,
        })

    def test_today_overdue_window_exclusion_and_future_scheduled_status(self):
        ending_today = self.add_lease(0)
        overdue = self.add_lease(-3)
        outside = self.add_lease(91)
        future = self.add_lease(20, start=self.today + timedelta(days=5))
        excluded = [
            self.add_lease(4, lease_status=Lease.Status.DRAFT),
            self.add_lease(4, lease_status=Lease.Status.EXPIRED),
            self.add_lease(4, lease_status=Lease.Status.TERMINATED),
        ]
        response = self.request_alerts(days=90)
        self.assertEqual(response.status_code, 200)
        rows = {row["lease_id"]: row for row in response.data["results"]}
        self.assertEqual(rows[ending_today.pk]["days_remaining"], 0)
        self.assertEqual(rows[ending_today.pk]["priority"], "urgent")
        self.assertEqual(rows[overdue.pk]["priority"], "overdue")
        self.assertFalse(rows[future.pk]["is_effective"])
        self.assertTrue(rows[ending_today.pk]["is_effective"])
        self.assertNotIn(outside.pk, rows)
        for lease in excluded:
            self.assertNotIn(lease.pk, rows)
        self.assertEqual(response.data["summary"]["overdue_processing"], 1)

    def test_same_tenant_successor_is_returned_and_identified(self):
        current = self.add_lease(20)
        successor = self.add_lease(80, unit=current.unit, start=current.end_date + timedelta(days=1))
        response = self.request_alerts(days=90)
        row = next(item for item in response.data["results"] if item["lease_id"] == current.pk)
        self.assertEqual(row["successor"]["lease_id"], successor.pk)
        self.assertEqual(row["successor"]["relationship"], "same_tenant")
        self.assertEqual(row["successor"]["tenant_name"], self.tenant.full_name)

    def test_replacement_tenant_successor_is_identified(self):
        current = self.add_lease(20)
        replacement_user = get_user_model().objects.create_user(username="renewal-next", password="test-pass")
        replacement_app = Applicant.objects.create(
            listing=self.tenant.application.listing, user=replacement_user,
            full_name="Replacement Tenant", email="replacement@example.com", phone="555-4444",
            move_in_date=self.today + timedelta(days=21), status=Applicant.Status.APPROVED,
        )
        replacement = Tenant.objects.create(
            user=replacement_user, application=replacement_app, full_name=replacement_app.full_name,
            email=replacement_app.email, phone=replacement_app.phone,
        )
        successor = self.add_lease(
            80, unit=current.unit, tenant=replacement, start=current.end_date + timedelta(days=1),
        )
        response = self.request_alerts()
        row = next(item for item in response.data["results"] if item["lease_id"] == current.pk)
        self.assertEqual(row["successor"]["lease_id"], successor.pk)
        self.assertEqual(row["successor"]["relationship"], "replacement_tenant")

    def test_filters_search_priority_pagination_and_ordering(self):
        urgent = self.add_lease(2)
        high = self.add_lease(15)
        medium = self.add_lease(40)
        response = self.request_alerts(page_size=1)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(response.data["results"][0]["lease_id"], urgent.pk)
        self.assertIsNotNone(response.data["next"])
        response = self.request_alerts(priority="medium")
        self.assertEqual([item["lease_id"] for item in response.data["results"]], [medium.pk])
        response = self.request_alerts(search="Renewal Home")
        self.assertEqual(response.data["count"], 3)
        response = self.request_alerts(unit=high.unit_id, tenant=self.tenant.pk, property=self.property.pk)
        self.assertEqual([item["lease_id"] for item in response.data["results"]], [high.pk])

    def test_invalid_days_and_priority_are_rejected(self):
        for value in ("0", "366", "90.5", "abc"):
            self.assertEqual(self.request_alerts(days=value).status_code, 400)
        self.assertEqual(self.request_alerts(priority="critical").status_code, 400)

    def test_owner_manager_isolation_and_tenant_anonymous_denied(self):
        owner_lease = self.add_lease(10)
        other_unit = self.make_unit(self.other_property, "X-1")
        other_lease = self.add_lease(10, unit=other_unit)
        response = self.request_alerts(property=self.other_property.pk)
        self.assertEqual(response.data["count"], 0)
        self.assertNotIn(other_lease.pk, [item["lease_id"] for item in response.data["results"]])
        self.client.force_authenticate(self.manager)
        manager_response = self.request_alerts()
        self.assertEqual(manager_response.data["count"], 1)
        self.assertEqual(manager_response.data["results"][0]["lease_id"], owner_lease.pk)
        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.request_alerts().status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.request_alerts().status_code, 401)

    def test_read_only_and_summary_before_pagination(self):
        first = self.add_lease(7)
        self.add_lease(30)
        initial_updated_at = first.updated_at
        count_before = Lease.objects.count()
        response = self.request_alerts(page_size=1)
        first.refresh_from_db()
        self.assertEqual(response.data["summary"]["expiring_within_30_days"], 2)
        self.assertEqual(Lease.objects.count(), count_before)
        self.assertEqual(first.updated_at, initial_updated_at)


class OccupancyReportingTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="occupancy-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="occupancy-other", password="test-pass")
        self.manager = User.objects.create_user(username="occupancy-manager", password="test-pass")
        self.tenant_user = User.objects.create_user(username="occupancy-tenant", password="test-pass")
        self.owner.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.other_owner.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.manager.groups.add(Group.objects.get_or_create(name="Property Manager")[0])
        self.tenant_user.groups.add(Group.objects.get_or_create(name="Tenant")[0])
        self.property = Property.objects.create(
            owner=self.owner, manager=self.manager, name="Occupancy Home",
            address="20 Report Rd", city="Test City",
        )
        self.second_property = Property.objects.create(
            owner=self.owner, name="Second Home", address="21 Report Rd", city="Test City",
        )
        self.empty_property = Property.objects.create(
            owner=self.owner, name="Empty Home", address="22 Report Rd", city="Test City",
        )
        self.other_property = Property.objects.create(
            owner=self.other_owner, name="Private Home", address="23 Report Rd", city="Test City",
        )
        self.today = timezone.localdate()
        self.occupied_unit = self.make_unit(self.property, "O-1", Unit.Status.OCCUPIED)
        self.available_unit = self.make_unit(self.property, "A-1", Unit.Status.AVAILABLE)
        self.maintenance_unit = self.make_unit(self.property, "M-1", Unit.Status.MAINTENANCE)
        self.second_occupied_unit = self.make_unit(self.second_property, "O-2", Unit.Status.OCCUPIED)
        self.other_unit = self.make_unit(self.other_property, "X-1", Unit.Status.AVAILABLE)
        listing = Listing.objects.create(
            unit=self.occupied_unit, title="Occupancy listing", description="Home",
            available_from=self.today, created_by=self.owner,
        )
        application = Applicant.objects.create(
            listing=listing, user=self.tenant_user, full_name="Occupancy Tenant",
            email="occupancy@example.com", phone="555-7000", move_in_date=self.today,
            status=Applicant.Status.APPROVED,
        )
        self.tenant = Tenant.objects.create(
            user=self.tenant_user, application=application, full_name=application.full_name,
            email=application.email, phone=application.phone,
        )
        self.api_url = reverse("occupancy-report-list")
        self.trends_url = reverse("occupancy-trends")
        self.export_url = reverse("occupancy-report-export")
        self.client.force_authenticate(self.owner)

    def make_unit(self, property_obj, number, stored_status, unit_type=Unit.UnitType.APARTMENT):
        unit = Unit.objects.create(
            property=property_obj, unit_number=number, unit_type=unit_type,
            monthly_rent="1000.00", status=stored_status,
        )
        Unit.objects.filter(pk=unit.pk).update(created_at=timezone.now() - timedelta(days=400))
        unit.refresh_from_db()
        return unit

    def add_lease(self, unit, *, status=Lease.Status.ACTIVE, start=None, end=None):
        return Lease.objects.create(
            tenant=self.tenant, unit=unit, created_by=self.owner,
            start_date=start or self.today - timedelta(days=5),
            end_date=end or self.today + timedelta(days=5),
            monthly_rent="1000.00", security_deposit="0.00", payment_due_day=1,
            status=status,
        )

    def test_current_portfolio_uses_weighted_stored_counts_and_includes_empty_property(self):
        self.add_lease(self.available_unit)
        self.add_lease(self.maintenance_unit)
        response = self.client.get(self.api_url)
        self.assertEqual(response.status_code, 200)
        summary = response.data["portfolio_summary"]
        self.assertEqual(summary["total_properties"], 3)
        self.assertEqual(summary["total_units"], 4)
        self.assertEqual(summary["occupied_units"], 2)
        self.assertEqual(summary["available_units"], 1)
        self.assertEqual(summary["maintenance_units"], 1)
        self.assertEqual(summary["occupancy_rate"], 50.0)
        self.assertEqual(summary["available_unit_rate"], 25.0)
        self.assertEqual(summary["maintenance_rate"], 25.0)
        self.assertEqual(summary["occupancy_rate_excluding_maintenance"], 66.67)
        properties = {item["property_id"]: item for item in response.data["results"]}
        self.assertIn(self.empty_property.pk, properties)
        self.assertEqual(properties[self.empty_property.pk]["total_units"], 0)
        self.assertIsNone(properties[self.empty_property.pk]["occupancy_rate"])
        self.assertEqual(properties[self.second_property.pk]["occupancy_rate"], 100.0)

    def test_repeated_property_status_counts_reconcile_in_report_dashboard_and_csv(self):
        self.make_unit(self.property, "A-2", Unit.Status.AVAILABLE)
        self.make_unit(self.second_property, "A-2", Unit.Status.AVAILABLE)

        first_page = self.client.get(self.api_url, {"page_size": 1})
        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(first_page.data["portfolio_summary"]["total_units"], 6)
        self.assertEqual(first_page.data["portfolio_summary"]["occupied_units"], 2)
        self.assertEqual(first_page.data["portfolio_summary"]["available_units"], 3)
        self.assertEqual(first_page.data["portfolio_summary"]["maintenance_units"], 1)
        self.assertEqual(first_page.data["portfolio_summary"]["occupancy_rate"], 33.33)
        self.assertEqual(first_page.data["portfolio_summary"]["occupancy_rate_excluding_maintenance"], 40.0)

        rows = list(first_page.data["results"])
        next_url = first_page.data["next"]
        while next_url:
            page = self.client.get(next_url)
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.data["portfolio_summary"]["total_units"], 6)
            rows.extend(page.data["results"])
            next_url = page.data["next"]
        by_property = {row["property_id"]: row for row in rows}
        self.assertEqual(by_property[self.property.pk]["total_units"], 4)
        self.assertEqual(by_property[self.property.pk]["available_units"], 2)
        self.assertEqual(by_property[self.second_property.pk]["total_units"], 2)
        self.assertEqual(by_property[self.second_property.pk]["available_units"], 1)
        self.assertEqual(sum(row["total_units"] for row in rows), 6)
        self.assertEqual(sum(row["occupied_units"] for row in rows), 2)
        self.assertEqual(sum(row["available_units"] for row in rows), 3)
        self.assertEqual(sum(row["maintenance_units"] for row in rows), 1)

        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard.status_code, 200)
        dashboard_rows = dashboard.data["portfolio"]["property_breakdown"]
        self.assertEqual(sum(row["total_units"] for row in dashboard_rows), 6)
        self.assertEqual(dashboard.data["portfolio"]["total_units"], 6)

        exported = self.client.get(self.export_url)
        self.assertEqual(exported.status_code, 200)
        csv_rows = list(csv.reader(StringIO(exported.content.decode())))[2:]
        csv_by_property = {int(row[0]): row for row in csv_rows}
        self.assertEqual(int(csv_by_property[self.property.pk][2]), 4)
        self.assertEqual(int(csv_by_property[self.second_property.pk][2]), 2)
        self.assertEqual(sum(int(row[2]) for row in csv_rows), 6)
        self.assertEqual(sum(int(row[3]) for row in csv_rows), 2)
        self.assertEqual(sum(int(row[4]) for row in csv_rows), 3)
        self.assertEqual(sum(int(row[5]) for row in csv_rows), 1)

        self.client.force_authenticate(self.manager)
        manager_report = self.client.get(self.api_url, {"page_size": 1})
        self.assertEqual(manager_report.status_code, 200)
        self.assertEqual(manager_report.data["portfolio_summary"]["total_properties"], 1)
        self.assertEqual(manager_report.data["portfolio_summary"]["total_units"], 4)
        self.assertEqual(len(manager_report.data["results"]), 1)
        self.assertEqual(manager_report.data["results"][0]["property_id"], self.property.pk)
        self.assertEqual(manager_report.data["results"][0]["total_units"], 4)
        self.assertEqual(manager_report.data["results"][0]["available_units"], 2)

    def test_discrepancies_and_conflicts_are_reported_separately(self):
        self.add_lease(self.available_unit)
        self.add_lease(self.maintenance_unit)
        response = self.client.get(self.api_url)
        summary = response.data["portfolio_summary"]
        self.assertGreaterEqual(summary["units_with_availability_conflicts"], 2)
        self.assertGreaterEqual(summary["unit_status_discrepancies"], 1)
        self.assertTrue(any(item["unit_id"] == self.available_unit.pk for item in response.data["conflicts"]))
        property_row = next(item for item in response.data["results"] if item["property_id"] == self.property.pk)
        self.assertGreaterEqual(property_row["availability_conflict_count"], 2)

    def test_property_and_unit_type_filters_and_summary_across_pages(self):
        self.make_unit(self.property, "H-1", Unit.Status.AVAILABLE, Unit.UnitType.HOUSE)
        for index in range(11):
            property_obj = Property.objects.create(
                owner=self.owner, name=f"Page Home {index:02d}",
                address=f"{30 + index} Page Rd", city="Test City",
            )
            self.make_unit(property_obj, f"P-{index}", Unit.Status.AVAILABLE)
        response = self.client.get(self.api_url, {"page_size": 1})
        self.assertEqual(response.data["count"], 14)
        self.assertEqual(response.data["portfolio_summary"]["total_properties"], 14)
        self.assertIsNotNone(response.data["next"])
        filtered = self.client.get(self.api_url, {"property": self.property.pk, "unit_type": "house"})
        self.assertEqual(filtered.data["portfolio_summary"]["total_units"], 1)
        self.assertEqual(filtered.data["count"], 1)

    def test_zero_denominators_and_invalid_filters(self):
        empty = self.client.get(self.api_url, {"property": self.empty_property.pk})
        summary = empty.data["portfolio_summary"]
        self.assertEqual(summary["total_units"], 0)
        self.assertIsNone(summary["occupancy_rate"])
        self.assertIsNone(summary["available_unit_rate"])
        self.assertIsNone(summary["occupancy_rate_excluding_maintenance"])
        self.assertEqual(self.client.get(self.api_url, {"property": "abc"}).status_code, 400)
        self.assertEqual(self.client.get(self.api_url, {"unit_type": "invalid"}).status_code, 400)

    def test_daily_and_monthly_trends_keep_reserved_and_unknown_days_separate(self):
        self.add_lease(self.available_unit, end=self.today + timedelta(days=2))
        expired_unit = self.make_unit(self.property, "E-1", Unit.Status.AVAILABLE)
        self.add_lease(
            expired_unit, status=Lease.Status.EXPIRED,
            start=self.today - timedelta(days=5), end=self.today - timedelta(days=3),
        )
        terminated_unit = self.make_unit(self.property, "T-1", Unit.Status.AVAILABLE)
        self.add_lease(
            terminated_unit, status=Lease.Status.TERMINATED,
            start=self.today - timedelta(days=5), end=self.today - timedelta(days=2),
        )
        start = self.today - timedelta(days=5)
        end = self.today + timedelta(days=2)
        params = {"start_date": start.isoformat(), "end_date": end.isoformat()}
        daily = self.client.get(self.trends_url, params)
        self.assertEqual(daily.status_code, 200)
        self.assertEqual(len(daily.data["buckets"]), 8)
        self.assertGreater(daily.data["summary"]["projected_reserved_unit_days"], 0)
        self.assertGreater(daily.data["summary"]["unknown_unit_days"], 0)
        self.assertLess(daily.data["summary"]["data_coverage_rate"], 100.0)
        monthly = self.client.get(self.trends_url, {**params, "granularity": "monthly"})
        self.assertEqual(monthly.status_code, 200)
        self.assertEqual(len(monthly.data["buckets"]), 1)
        self.assertEqual(monthly.data["buckets"][0]["total_unit_days"], 8 * 6)
        self.assertGreater(monthly.data["buckets"][0]["status_unit_days"]["occupied"], 0)


class DashboardIntegrationTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="dashboard-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="dashboard-other", password="test-pass")
        self.tenant_user = User.objects.create_user(username="dashboard-tenant", password="test-pass")
        self.owner.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.tenant_user.groups.add(Group.objects.get_or_create(name="Tenant")[0])
        today = timezone.localdate()
        self.property = Property.objects.create(
            owner=self.owner, name="Dashboard Home", address="1 Dashboard Way", city="Test",
        )
        self.other_property = Property.objects.create(
            owner=self.other_owner, name="Private Dashboard Home", address="2 Dashboard Way", city="Test",
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number="D-1", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1500.00", status=Unit.Status.OCCUPIED,
        )
        self.other_unit = Unit.objects.create(
            property=self.other_property, unit_number="X-1", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1500.00", status=Unit.Status.AVAILABLE,
        )
        listing = Listing.objects.create(
            unit=self.unit, title="Dashboard listing", description="Home",
            available_from=today, created_by=self.owner,
        )
        application = Applicant.objects.create(
            listing=listing, user=self.tenant_user, full_name="Dashboard Tenant",
            email="dashboard@example.com", phone="555-7000", move_in_date=today,
            status=Applicant.Status.PENDING,
        )
        self.tenant = Tenant.objects.create(
            user=self.tenant_user, application=application, full_name=application.full_name,
            email=application.email, phone=application.phone,
        )
        self.lease = Lease.objects.create(
            tenant=self.tenant, unit=self.unit, created_by=self.owner,
            start_date=today - timedelta(days=10), end_date=today + timedelta(days=20),
            monthly_rent="1500.00", security_deposit="500.00", payment_due_day=1,
            status=Lease.Status.ACTIVE,
        )
        self.schedule = RentSchedule.objects.create(
            lease=self.lease, period_start=today.replace(day=1),
            period_end=today.replace(day=28), due_date=today - timedelta(days=2), amount_due="1500.00",
        )
        RentPayment.objects.create(
            schedule=self.schedule, amount="400.00", payment_date=today,
            recorded_by=self.owner,
        )
        self.deposit, _ = Deposit.objects.get_or_create(lease=self.lease)
        DepositTransaction.objects.create(
            deposit=self.deposit, transaction_type=DepositTransaction.Type.PAYMENT,
            amount="200.00", recorded_by=self.owner,
        )
        self.url = reverse("dashboard")

    def test_dashboard_aggregates_financials_and_applies_property_scope(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["portfolio"]["total_properties"], 1)
        self.assertEqual(response.data["leasing"]["effective_active_lease_count"], 1)
        self.assertEqual(response.data["applications"]["by_status"][Applicant.Status.PENDING], 1)
        self.assertEqual(response.data["rent"]["total_scheduled_rent"], Decimal("1500.00"))
        self.assertEqual(response.data["rent"]["total_rent_payments"], Decimal("400.00"))
        self.assertEqual(response.data["rent"]["overdue_outstanding_rent"], Decimal("1100.00"))
        self.assertEqual(response.data["deposits"]["required_amount"], Decimal("500.00"))
        self.assertEqual(response.data["deposits"]["total_received"], Decimal("200.00"))
        self.assertEqual(response.data["maintenance"]["urgent_unresolved_count"], 0)
        self.assertTrue(response.data["recent_activity"])
        scoped = self.client.get(self.url, {"property": self.other_property.pk})
        self.assertEqual(scoped.status_code, status.HTTP_200_OK)
        self.assertEqual(scoped.data["portfolio"]["total_properties"], 0)
        self.assertEqual(scoped.data["leasing"]["tenant_count"], 0)
        self.assertEqual(scoped.data["rent"]["total_scheduled_rent"], Decimal("0.00"))

    def test_dashboard_rejects_tenants_and_anonymous_users_and_validates_filter(self):
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url, {"property": "bad"}).status_code, status.HTTP_400_BAD_REQUEST)


class OccupancyReportingContinuationTests(OccupancyReportingTests):
    @staticmethod
    def expected_rate(numerator, denominator):
        if denominator == 0:
            return None
        return float(
            (Decimal(numerator) * Decimal("100") / Decimal(denominator))
            .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        )

    def test_future_only_daily_and_monthly_actual_rates_are_null(self):
        next_month_start = (self.today.replace(day=28) + timedelta(days=4)).replace(day=1)
        next_month_end = (next_month_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        tomorrow = self.today + timedelta(days=1)
        self.add_lease(self.available_unit, start=tomorrow, end=next_month_end)

        daily = self.client.get(self.trends_url, {
            "start_date": tomorrow.isoformat(),
            "end_date": (tomorrow + timedelta(days=2)).isoformat(),
        })
        self.assertEqual(daily.status_code, 200, daily.data)
        self.assertEqual(daily.data["summary"]["elapsed_unit_days"], 0)
        self.assertIsNone(daily.data["summary"]["occupancy_rate"])
        self.assertIsNone(daily.data["summary"]["occupancy_rate_excluding_maintenance"])
        self.assertTrue(all(bucket["occupancy_rate"] is None for bucket in daily.data["buckets"]))
        self.assertTrue(all(bucket["occupancy_rate_excluding_maintenance"] is None for bucket in daily.data["buckets"]))
        self.assertGreater(daily.data["summary"]["projected_reserved_unit_days"], 0)
        self.assertIsNotNone(daily.data["summary"]["projected_occupancy_rate"])

        monthly = self.client.get(self.trends_url, {
            "start_date": next_month_start.isoformat(),
            "end_date": next_month_end.isoformat(),
            "granularity": "monthly",
        })
        self.assertEqual(monthly.status_code, 200, monthly.data)
        self.assertEqual(len(monthly.data["buckets"]), 1)
        self.assertIsNone(monthly.data["buckets"][0]["occupancy_rate"])
        self.assertIsNone(monthly.data["buckets"][0]["occupancy_rate_excluding_maintenance"])
        self.assertGreater(monthly.data["buckets"][0]["projected_reserved_unit_days"], 0)
        self.assertIsNotNone(monthly.data["buckets"][0]["projected_occupancy_rate"])

    def test_mixed_month_uses_elapsed_actual_and_full_period_projection(self):
        self.add_lease(
            self.available_unit,
            start=self.today - timedelta(days=2),
            end=self.today + timedelta(days=2),
        )
        month_start = self.today.replace(day=1)
        month_end = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        monthly = self.client.get(self.trends_url, {
            "start_date": month_start.isoformat(),
            "end_date": month_end.isoformat(),
            "granularity": "monthly",
        })
        self.assertEqual(monthly.status_code, 200, monthly.data)
        bucket = monthly.data["buckets"][0]
        elapsed = bucket["elapsed_status_unit_days"]
        elapsed_known = sum(elapsed[key] for key in ("occupied", "available", "reserved", "maintenance"))
        elapsed_rentable = elapsed_known - elapsed["maintenance"]
        full = bucket["status_unit_days"]
        full_known = sum(full[key] for key in ("occupied", "available", "reserved", "maintenance"))
        full_rentable = full_known - full["maintenance"]

        self.assertGreater(elapsed["occupied"], 0)
        self.assertGreater(elapsed["maintenance"], 0)
        self.assertGreater(elapsed["unknown"], 0)
        self.assertGreater(bucket["elapsed_unit_days"], elapsed_known)
        self.assertGreater(full["reserved"], 0)
        self.assertEqual(bucket["elapsed_known_unit_days"], elapsed_known)
        self.assertEqual(bucket["elapsed_maintenance_unit_days"], elapsed["maintenance"])
        self.assertEqual(bucket["occupancy_rate"], self.expected_rate(elapsed["occupied"], elapsed_known))
        self.assertEqual(
            bucket["occupancy_rate_excluding_maintenance"],
            self.expected_rate(elapsed["occupied"], elapsed_rentable),
        )
        self.assertEqual(
            bucket["projected_occupancy_rate"],
            self.expected_rate(full["occupied"] + full["reserved"], full_rentable),
        )
        self.assertNotEqual(bucket["occupancy_rate_excluding_maintenance"], 0.0)

    def test_today_is_elapsed_historical_zero_and_measured_zero_are_distinct(self):
        self.add_lease(
            self.available_unit,
            start=self.today - timedelta(days=2),
            end=self.today + timedelta(days=2),
        )
        today = self.client.get(self.trends_url, {
            "start_date": self.today.isoformat(),
            "end_date": self.today.isoformat(),
        })
        self.assertEqual(today.status_code, 200, today.data)
        self.assertGreater(today.data["summary"]["elapsed_status_unit_days"]["occupied"], 0)
        self.assertEqual(today.data["summary"]["elapsed_unit_days"], 4)

        historical_day = self.today - timedelta(days=500)
        historical = self.client.get(self.trends_url, {
            "start_date": historical_day.isoformat(),
            "end_date": historical_day.isoformat(),
        })
        self.assertEqual(historical.status_code, 200, historical.data)
        historical_bucket = historical.data["buckets"][0]
        self.assertEqual(historical_bucket["total_unit_days"], 0)
        self.assertIsNone(historical_bucket["occupancy_rate"])
        self.assertIsNone(historical_bucket["occupancy_rate_excluding_maintenance"])
        self.assertIsNone(historical_bucket["projected_occupancy_rate"])

        house = self.make_unit(self.property, "H-0", Unit.Status.AVAILABLE, Unit.UnitType.HOUSE)
        self.assertTrue(house.pk)
        zero = self.client.get(self.trends_url, {
            "start_date": self.today.isoformat(),
            "end_date": self.today.isoformat(),
            "unit_type": Unit.UnitType.HOUSE,
        })
        self.assertEqual(zero.status_code, 200, zero.data)
        self.assertEqual(zero.data["summary"]["elapsed_status_unit_days"]["available"], 1)
        self.assertEqual(zero.data["summary"]["occupancy_rate"], 0.0)
        self.assertEqual(zero.data["summary"]["occupancy_rate_excluding_maintenance"], 0.0)

    def test_summary_uses_weighted_elapsed_unit_day_totals(self):
        self.add_lease(
            self.available_unit,
            start=self.today - timedelta(days=2),
            end=self.today + timedelta(days=2),
        )
        start = self.today - timedelta(days=2)
        end = self.today + timedelta(days=2)
        response = self.client.get(self.trends_url, {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        })
        self.assertEqual(response.status_code, 200, response.data)
        buckets = response.data["buckets"]
        elapsed_occupied = sum(item["elapsed_status_unit_days"]["occupied"] for item in buckets)
        elapsed_known = sum(item["elapsed_known_unit_days"] for item in buckets)
        elapsed_maintenance = sum(item["elapsed_maintenance_unit_days"] for item in buckets)
        full_occupied = sum(item["status_unit_days"]["occupied"] for item in buckets)
        full_reserved = sum(item["status_unit_days"]["reserved"] for item in buckets)
        full_known = sum(item["known_unit_days"] for item in buckets)
        full_maintenance = sum(item["status_unit_days"]["maintenance"] for item in buckets)

        self.assertEqual(
            response.data["summary"]["occupancy_rate"],
            self.expected_rate(elapsed_occupied, elapsed_known),
        )
        self.assertEqual(
            response.data["summary"]["occupancy_rate_excluding_maintenance"],
            self.expected_rate(elapsed_occupied, elapsed_known - elapsed_maintenance),
        )
        self.assertEqual(
            response.data["summary"]["projected_occupancy_rate"],
            self.expected_rate(full_occupied + full_reserved, full_known - full_maintenance),
        )
        self.assertEqual(
            response.data["summary"]["elapsed_status_unit_days"]["occupied"], elapsed_occupied,
        )

    def test_historical_only_bucket_keeps_existing_full_period_rate(self):
        start = self.today - timedelta(days=5)
        end = self.today - timedelta(days=3)
        self.add_lease(self.available_unit, status=Lease.Status.EXPIRED, start=start, end=end)
        response = self.client.get(self.trends_url, {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        })
        self.assertEqual(response.status_code, 200, response.data)
        bucket = response.data["buckets"][0]
        self.assertEqual(bucket["elapsed_status_unit_days"], bucket["status_unit_days"])
        self.assertEqual(bucket["occupancy_rate"], self.expected_rate(
            bucket["status_unit_days"]["occupied"], bucket["known_unit_days"],
        ))
        self.assertEqual(bucket["occupancy_rate_excluding_maintenance"], self.expected_rate(
            bucket["status_unit_days"]["occupied"],
            bucket["known_unit_days"] - bucket["status_unit_days"]["maintenance"],
        ))

    def test_trend_range_validation_and_scoping(self):
        for params in (
            {"start_date": "20-12-2026"},
            {"start_date": (self.today + timedelta(days=1)).isoformat(), "end_date": self.today.isoformat()},
            {"start_date": self.today.isoformat(), "end_date": (self.today + timedelta(days=366)).isoformat()},
            {"granularity": "weekly"},
        ):
            self.assertEqual(self.client.get(self.trends_url, params).status_code, 400)
        hidden = self.client.get(self.trends_url, {"property": self.other_property.pk})
        self.assertEqual(hidden.data["inventory_cohort_units"], 0)
        self.client.force_authenticate(self.manager)
        manager = self.client.get(self.trends_url)
        self.assertEqual(manager.data["inventory_cohort_units"], 3)

    def test_csv_exports_all_matching_properties_and_sanitizes_formulas(self):
        dangerous = Property.objects.create(
            owner=self.owner, name="=2+2", address="31 Formula Rd", city="Test City",
        )
        response = self.client.get(self.export_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("occupancy-report-", response["Content-Disposition"])
        self.assertIn("Occupancy report date", response.content.decode())
        self.assertIn("'=2+2", response.content.decode())
        self.assertIn(str(dangerous.pk), response.content.decode())
        page = self.client.get(self.api_url, {"page_size": 1})
        self.assertGreater(page.data["count"], 1)
        self.assertIn("=2+2", response.content.decode())

    def test_owner_manager_isolation_tenant_and_anonymous_access(self):
        self.add_lease(self.available_unit)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get(self.api_url).data["portfolio_summary"]["total_properties"], 1)
        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.client.get(self.api_url).status_code, 403)
        self.assertEqual(self.client.get(self.trends_url).status_code, 403)
        self.assertEqual(self.client.get(self.export_url).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.api_url).status_code, 401)
        self.assertEqual(self.client.get(self.trends_url).status_code, 401)
        self.assertEqual(self.client.get(self.export_url).status_code, 401)

    def test_reports_are_read_only(self):
        lease = self.add_lease(self.available_unit)
        original_unit_status = self.available_unit.status
        original_updated_at = lease.updated_at
        before_lease_count = Lease.objects.count()
        self.client.get(self.api_url)
        self.client.get(self.trends_url)
        self.client.get(self.export_url)
        lease.refresh_from_db()
        self.available_unit.refresh_from_db()
        self.assertEqual(Lease.objects.count(), before_lease_count)
        self.assertEqual(lease.updated_at, original_updated_at)
        self.assertEqual(self.available_unit.status, original_unit_status)


class MaintenanceManagementTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="maintenance-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="maintenance-other", password="test-pass")
        self.manager = User.objects.create_user(username="maintenance-manager", password="test-pass")
        self.other_manager = User.objects.create_user(username="maintenance-manager-other", password="test-pass")
        self.tenant_user = User.objects.create_user(username="maintenance-tenant", password="test-pass")
        self.unrelated_user = User.objects.create_user(username="maintenance-unrelated", password="test-pass")
        owner_role, _ = Group.objects.get_or_create(name="Owner")
        manager_role, _ = Group.objects.get_or_create(name="Property Manager")
        tenant_role, _ = Group.objects.get_or_create(name="Tenant")
        self.owner.groups.add(owner_role)
        self.other_owner.groups.add(owner_role)
        self.manager.groups.add(manager_role)
        self.other_manager.groups.add(manager_role)
        self.tenant_user.groups.add(tenant_role)

        self.property = Property.objects.create(
            owner=self.owner, manager=self.manager, name="Maintenance Property",
            address="15 Service Rd", city="Test City",
        )
        self.other_property = Property.objects.create(
            owner=self.other_owner, manager=self.other_manager, name="Other Property",
            address="90 Other Rd", city="Test City",
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number="M-1", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="900.00", status=Unit.Status.AVAILABLE,
        )
        self.other_unit = Unit.objects.create(
            property=self.other_property, unit_number="M-2", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="950.00", status=Unit.Status.AVAILABLE,
        )
        listing = Listing.objects.create(
            unit=self.unit, title="Maintenance listing", description="Home",
            available_from=timezone.localdate(), status=Listing.Status.PUBLISHED,
            created_by=self.owner,
        )
        application = Applicant.objects.create(
            listing=listing, user=self.tenant_user, full_name="Maintenance Tenant",
            email="maintenance@example.com", phone="555-2010",
            move_in_date=timezone.localdate(), status=Applicant.Status.APPROVED,
        )
        self.tenant = Tenant.objects.create(
            user=self.tenant_user, application=application, full_name=application.full_name,
            email=application.email, phone=application.phone,
        )
        today = timezone.localdate()
        self.lease = Lease.objects.create(
            tenant=self.tenant, unit=self.unit, created_by=self.owner,
            start_date=today - timedelta(days=1), end_date=today + timedelta(days=90),
            monthly_rent="900.00", security_deposit="0.00", payment_due_day=5,
            status=Lease.Status.ACTIVE,
        )
        self.client.force_authenticate(self.owner)

    @property
    def list_url(self):
        return reverse("maintenance-request-list")

    def create_request(self, **overrides):
        payload = {
            "unit": self.unit.pk,
            "title": "Kitchen sink leak",
            "description": "Water is leaking beneath the kitchen sink.",
            "category": MaintenanceRequest.Category.PLUMBING,
            "priority": MaintenanceRequest.Priority.HIGH,
        }
        payload.update(overrides)
        return self.client.post(self.list_url, payload, format="json")

    def create_for_tenant(self, lease=None, unit=None, **extra):
        self.client.force_authenticate(self.tenant_user)
        payload = {
            "lease": (lease or self.lease).pk,
            "unit": (unit or self.unit).pk,
            "title": "Kitchen sink leak",
            "description": "Water is leaking beneath the kitchen sink.",
            "category": MaintenanceRequest.Category.PLUMBING,
        }
        payload.update(extra)
        return self.client.post(self.list_url, payload, format="json")

    def test_management_request_creation_has_unique_number_history_and_keeps_unit_status(self):
        before = self.unit.status
        first = self.create_request()
        second = self.create_request(title="Loose door handle")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED, second.data)
        self.assertTrue(first.data["request_number"].startswith("MNT-"))
        self.assertNotEqual(first.data["request_number"], second.data["request_number"])
        self.assertEqual(first.data["status"], MaintenanceRequest.Status.OPEN)
        self.assertEqual(MaintenanceUpdate.objects.filter(request_id=first.data["id"]).count(), 1)
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, before)

    def test_tenant_can_create_for_own_current_active_lease_only(self):
        response = self.create_for_tenant()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["tenant"], self.tenant.pk)
        self.assertEqual(response.data["created_by"], self.tenant_user.pk)
        request_obj = MaintenanceRequest.objects.get(pk=response.data["id"])
        self.assertEqual(request_obj.lease_id, self.lease.pk)
        self.assertEqual(request_obj.status, MaintenanceRequest.Status.OPEN)
        self.assertEqual(request_obj.priority, MaintenanceRequest.Priority.MEDIUM)
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, Unit.Status.AVAILABLE)

    def test_tenant_cannot_use_unrelated_expired_future_or_draft_lease(self):
        today = timezone.localdate()
        self.assertEqual(
            self.create_for_tenant(priority=MaintenanceRequest.Priority.URGENT).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.create_for_tenant(estimated_cost="25.00").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        unrelated_application = Applicant.objects.create(
            listing=self.tenant.application.listing, user=self.unrelated_user,
            full_name="Different Tenant", email="different-maintenance@example.com",
            phone="555-2011", move_in_date=today, status=Applicant.Status.APPROVED,
        )
        unrelated_tenant = Tenant.objects.create(
            user=self.unrelated_user, application=unrelated_application,
            full_name=unrelated_application.full_name, email=unrelated_application.email,
            phone=unrelated_application.phone,
        )
        other_lease = Lease.objects.create(
            tenant=unrelated_tenant, unit=self.other_unit, created_by=self.other_owner,
            start_date=today, end_date=today + timedelta(days=30), monthly_rent="950.00",
            security_deposit="0.00", payment_due_day=5, status=Lease.Status.ACTIVE,
        )
        expired = Lease.objects.create(
            tenant=self.tenant, unit=self.unit, created_by=self.owner,
            start_date=today - timedelta(days=40), end_date=today - timedelta(days=1),
            monthly_rent="900.00", security_deposit="0.00", payment_due_day=5,
            status=Lease.Status.EXPIRED,
        )
        future = Lease.objects.create(
            tenant=self.tenant, unit=Unit.objects.create(
                property=self.property, unit_number="M-FUTURE", unit_type=Unit.UnitType.APARTMENT,
                monthly_rent="900.00",
            ), created_by=self.owner,
            start_date=today + timedelta(days=2), end_date=today + timedelta(days=40),
            monthly_rent="900.00", security_deposit="0.00", payment_due_day=5,
            status=Lease.Status.ACTIVE,
        )
        draft = Lease.objects.create(
            tenant=self.tenant, unit=self.unit, created_by=self.owner,
            start_date=today, end_date=today + timedelta(days=40), monthly_rent="900.00",
            security_deposit="0.00", payment_due_day=5, status=Lease.Status.DRAFT,
        )
        invalid = [
            self.create_for_tenant(lease=other_lease, unit=self.other_unit),
            self.create_for_tenant(lease=expired),
            self.create_for_tenant(lease=future, unit=Unit.objects.get(pk=future.unit_id)),
            self.create_for_tenant(lease=draft),
            self.create_for_tenant(lease=self.lease, unit=self.other_unit),
        ]
        self.assertTrue(
            all(response.status_code == status.HTTP_400_BAD_REQUEST for response in invalid),
            [(response.status_code, response.data) for response in invalid],
        )
        self.assertEqual(MaintenanceRequest.objects.count(), 0)

    def test_owner_manager_and_tenant_request_scopes(self):
        record = self.create_request().data
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(self.list_url).data["count"], 0)
        self.assertEqual(self.client.get(reverse("maintenance-request-detail", args=[record["id"]])).status_code, status.HTTP_404_NOT_FOUND)
        self.client.force_authenticate(self.unrelated_user)
        self.assertEqual(self.client.get(self.list_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.create_request().status_code, status.HTTP_403_FORBIDDEN)

        tenant_record = self.create_for_tenant().data
        self.assertEqual(tenant_record["status"], MaintenanceRequest.Status.OPEN)
        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.client.get(reverse("maintenance-request-detail", args=[record["id"]])).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(reverse("maintenance-request-assign", args=[tenant_record["id"]]), {"assigned_to": self.manager.pk}, format="json").status_code, status.HTTP_403_FORBIDDEN)

    def test_assignment_reassignment_and_all_valid_status_transitions_are_audited(self):
        record = self.create_request().data
        detail_url = reverse("maintenance-request-detail", args=[record["id"]])
        assigned = self.client.post(reverse("maintenance-request-assign", args=[record["id"]]), {"assigned_to": self.manager.pk}, format="json")
        self.assertEqual(assigned.status_code, status.HTTP_200_OK, assigned.data)
        self.assertEqual(assigned.data["status"], MaintenanceRequest.Status.ASSIGNED)
        reassigned = self.client.post(reverse("maintenance-request-assign", args=[record["id"]]), {"assigned_to": self.owner.pk}, format="json")
        self.assertEqual(reassigned.status_code, status.HTTP_200_OK, reassigned.data)
        started = self.client.post(reverse("maintenance-request-start", args=[record["id"]]), {}, format="json")
        self.assertEqual(started.status_code, status.HTTP_200_OK, started.data)
        completed = self.client.post(reverse("maintenance-request-complete", args=[record["id"]]), {
            "resolution_notes": "Replaced the damaged pipe.", "actual_cost": "74.50",
        }, format="json")
        self.assertEqual(completed.status_code, status.HTTP_200_OK, completed.data)
        self.assertEqual(completed.data["status"], MaintenanceRequest.Status.COMPLETED)
        self.assertEqual(completed.data["actual_cost"], "74.50")
        self.assertEqual(
            self.client.patch(detail_url, {"title": "Post-completion edit"}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        history = self.client.get(reverse("maintenance-request-history", args=[record["id"]]))
        self.assertEqual(history.status_code, status.HTTP_200_OK)
        comments = [item["comment"] for item in history.data["results"]]
        self.assertTrue(any("created" in comment.lower() for comment in comments))
        self.assertTrue(any("reassigned" in comment.lower() for comment in comments))
        self.assertEqual(MaintenanceRequest.objects.get(pk=record["id"]).status, MaintenanceRequest.Status.COMPLETED)
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, Unit.Status.AVAILABLE)

    def test_invalid_transitions_completion_requirements_and_cancellation_reason(self):
        record = self.create_request().data
        self.assertEqual(self.client.post(reverse("maintenance-request-start", args=[record["id"]]), {}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.post(reverse("maintenance-request-complete", args=[record["id"]]), {}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.post(reverse("maintenance-request-cancel", args=[record["id"]]), {"reason": " "}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        cancelled = self.client.post(reverse("maintenance-request-cancel", args=[record["id"]]), {"reason": "Duplicate request"}, format="json")
        self.assertEqual(cancelled.status_code, status.HTTP_200_OK, cancelled.data)
        self.assertEqual(cancelled.data["status"], MaintenanceRequest.Status.CANCELLED)
        self.assertEqual(self.client.post(reverse("maintenance-request-cancel", args=[record["id"]]), {"reason": "Again"}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        history = self.client.get(reverse("maintenance-request-history", args=[record["id"]])).data["results"]
        self.assertTrue(any("Duplicate request" in item["comment"] for item in history))

    def test_patch_audits_priority_costs_and_rejects_lifecycle_fields_or_negative_costs(self):
        record = self.create_request().data
        detail_url = reverse("maintenance-request-detail", args=[record["id"]])
        response = self.client.patch(detail_url, {
            "priority": MaintenanceRequest.Priority.URGENT,
            "estimated_cost": "20.00",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(self.client.patch(detail_url, {"actual_cost": "-0.01"}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.patch(detail_url, {"status": MaintenanceRequest.Status.COMPLETED}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.patch(detail_url, {"assigned_to": self.manager.pk}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        updates = MaintenanceUpdate.objects.filter(request_id=record["id"])
        self.assertEqual(updates.count(), 2)
        self.assertIn("Priority changed", updates.last().comment)
        self.assertIn("Estimated cost changed", updates.last().comment)

    def test_unassigned_or_cross_property_staff_cannot_be_assigned(self):
        record = self.create_request().data
        url = reverse("maintenance-request-assign", args=[record["id"]])
        self.assertEqual(self.client.post(url, {"assigned_to": self.other_manager.pk}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.post(url, {"assigned_to": self.tenant_user.pk}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get(reverse("maintenance-request-eligible-assignees"), {"unit": self.unit.pk}).status_code, status.HTTP_200_OK)
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(reverse("maintenance-request-eligible-assignees"), {"unit": self.unit.pk}).status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_cost_patch_and_assignment_events_cannot_edit_or_delete_history(self):
        record = self.create_request().data
        self.client.patch(reverse("maintenance-request-detail", args=[record["id"]]), {"estimated_cost": "-1.00"}, format="json")
        update = MaintenanceUpdate.objects.filter(request_id=record["id"]).first()
        update.comment = "changed"
        with self.assertRaises(ValidationError):
            update.save()
        with self.assertRaises(ValidationError):
            update.delete()
        self.assertEqual(MaintenanceUpdate.objects.filter(request_id=record["id"]).count(), 1)

    def test_filters_by_related_fields_and_created_dates(self):
        record = self.create_request(lease=self.lease.pk).data
        response = self.client.get(self.list_url, {
            "property": self.property.pk, "unit": self.unit.pk, "tenant": self.tenant.pk,
            "category": MaintenanceRequest.Category.PLUMBING,
            "priority": MaintenanceRequest.Priority.HIGH,
            "status": MaintenanceRequest.Status.OPEN, "created_after": timezone.localdate().isoformat(),
            "created_before": timezone.localdate().isoformat(), "search": "sink",
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], record["id"])


class TenantManagementTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="other", password="test-pass")
        self.tenant_user = User.objects.create_user(
            username="applicant", email="alice@example.com", password="test-pass"
        )
        owner_role, _ = Group.objects.get_or_create(name="Owner")
        tenant_role, _ = Group.objects.get_or_create(name="Tenant")
        self.owner.groups.add(owner_role)
        self.other_owner.groups.add(owner_role)
        self.tenant_user.groups.add(tenant_role)
        self.client.force_authenticate(self.owner)

    def make_application(self, *, owner=None, name="Alice Example", email="alice@example.com", status_value=Applicant.Status.APPROVED, user=None):
        owner = owner or self.owner
        property = Property.objects.create(
            owner=owner, name=f"Home {Property.objects.count()}",
            address="1 Main St", city="Example City",
        )
        unit = Unit.objects.create(
            property=property, unit_number="1A", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1000.00", status=Unit.Status.AVAILABLE,
        )
        listing = Listing.objects.create(
            unit=unit, title="Available home", description="A home",
            available_from=date.today(), status=Listing.Status.PUBLISHED,
            created_by=owner,
        )
        return Applicant.objects.create(
            listing=listing, user=user, full_name=name, email=email, phone="555-0100",
            move_in_date=date.today() + timedelta(days=1), status=status_value,
        )

    def convert(self, application, **extra):
        return self.client.post(
            reverse("tenant-from-application"),
            {"application_id": application.pk, **extra},
            format="json",
        )

    def test_approved_application_copies_server_identity_and_leaves_unit_available(self):
        application = self.make_application(user=self.tenant_user)
        response = self.convert(
            application, full_name="Spoofed Name", email="spoof@example.com", phone="000"
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        tenant = Tenant.objects.get(application=application)
        self.assertEqual((tenant.full_name, tenant.email, tenant.phone), (
            application.full_name, application.email, application.phone
        ))
        self.assertEqual(tenant.user_id, self.tenant_user.pk)
        self.assertEqual(application.status, Applicant.Status.APPROVED)
        application.listing.unit.refresh_from_db()
        self.assertEqual(application.listing.unit.status, Unit.Status.AVAILABLE)

    def test_pending_under_review_and_rejected_applications_cannot_convert(self):
        for invalid_status in (
            Applicant.Status.PENDING,
            Applicant.Status.UNDER_REVIEW,
            Applicant.Status.REJECTED,
        ):
            with self.subTest(application_status=invalid_status):
                application = self.make_application(
                    email=f"{invalid_status}@example.com", status_value=invalid_status
                )
                response = self.convert(application)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertFalse(Tenant.objects.filter(application=application).exists())

    def test_duplicate_conversion_is_rejected_by_unique_application_relation(self):
        application = self.make_application()
        self.assertEqual(self.convert(application).status_code, status.HTTP_201_CREATED)
        response = self.convert(application)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Tenant.objects.filter(application=application).count(), 1)

    def test_unrelated_owner_cannot_read_tenant_personal_information(self):
        application = self.make_application()
        tenant = Tenant.objects.create(
            application=application, full_name=application.full_name,
            email=application.email, phone=application.phone,
        )
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(reverse("tenant-list")).data["count"], 0)
        self.assertEqual(
            self.client.get(reverse("tenant-detail", args=[tenant.pk])).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_tenant_role_can_only_read_own_linked_record(self):
        application = self.make_application(user=self.tenant_user)
        own_tenant = Tenant.objects.create(
            application=application, user=self.tenant_user,
            full_name=application.full_name, email=application.email, phone=application.phone,
        )
        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(
            self.client.get(reverse("tenant-detail", args=[own_tenant.pk])).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(self.client.get(reverse("tenant-list")).data["count"], 1)

    def test_user_without_a_management_or_tenant_role_is_denied(self):
        unassigned = get_user_model().objects.create_user(
            username="unassigned", password="test-pass"
        )
        self.client.force_authenticate(unassigned)
        self.assertEqual(
            self.client.get(reverse("tenant-list")).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_search_status_filter_and_pagination(self):
        active_app = self.make_application(name="Alice Search", email="alice-search@example.com")
        inactive_app = self.make_application(name="Bob Search", email="bob-search@example.com")
        Tenant.objects.create(
            application=active_app, full_name=active_app.full_name,
            email=active_app.email, phone=active_app.phone,
        )
        Tenant.objects.create(
            application=inactive_app, full_name=inactive_app.full_name,
            email=inactive_app.email, phone=inactive_app.phone,
            status=Tenant.Status.INACTIVE,
        )

        response = self.client.get(reverse("tenant-list"), {
            "status": Tenant.Status.INACTIVE, "search": "Bob", "page_size": 1,
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["full_name"], "Bob Search")

    def test_list_uses_page_number_pagination(self):
        for index in range(2):
            application = self.make_application(
                name=f"Page Tenant {index}", email=f"page{index}@example.com"
            )
            Tenant.objects.create(
                application=application, full_name=application.full_name,
                email=application.email, phone=application.phone,
            )

        first_page = self.client.get(reverse("tenant-list"), {"page_size": 1})
        second_page = self.client.get(
            reverse("tenant-list"), {"page_size": 1, "page": 2}
        )
        self.assertEqual(first_page.data["count"], 2)
        self.assertEqual(len(first_page.data["results"]), 1)
        self.assertIsNotNone(first_page.data["next"])
        self.assertEqual(len(second_page.data["results"]), 1)


class LeaseManagementTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="lease-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="lease-other", password="test-pass")
        self.tenant_user = User.objects.create_user(
            username="lease-tenant", email="lease@example.com", password="test-pass"
        )
        owner_role, _ = Group.objects.get_or_create(name="Owner")
        tenant_role, _ = Group.objects.get_or_create(name="Tenant")
        self.owner.groups.add(owner_role)
        self.other_owner.groups.add(owner_role)
        self.tenant_user.groups.add(tenant_role)
        self.property = Property.objects.create(
            owner=self.owner, name="Lease Property", address="2 Main St", city="Test City"
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number="L-1", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1250.00", status=Unit.Status.AVAILABLE,
        )
        self.listing = Listing.objects.create(
            unit=self.unit, title="Lease Listing", description="Home",
            available_from=timezone.localdate(), status=Listing.Status.PUBLISHED,
            created_by=self.owner,
        )
        self.application = Applicant.objects.create(
            listing=self.listing, user=self.tenant_user, full_name="Lease Tenant",
            email="lease@example.com", phone="555-1000",
            move_in_date=timezone.localdate(), status=Applicant.Status.APPROVED,
        )
        self.tenant = Tenant.objects.create(
            user=self.tenant_user, application=self.application,
            full_name=self.application.full_name, email=self.application.email,
            phone=self.application.phone,
        )
        self.client.force_authenticate(self.owner)

    def lease_payload(self, *, start_date=None, end_date=None, **overrides):
        today = timezone.localdate()
        payload = {
            "tenant": self.tenant.pk,
            "unit": self.unit.pk,
            "start_date": (start_date or today).isoformat(),
            "end_date": (end_date or today + timedelta(days=30)).isoformat(),
            "security_deposit": "500.00",
            "payment_due_day": 5,
            "contract_terms": "Standard terms",
        }
        payload.update(overrides)
        return payload

    def create_lease(self, **kwargs):
        return self.client.post(
            reverse("lease-list"), self.lease_payload(**kwargs), format="json"
        )

    def test_valid_creation_uses_unit_rent_and_does_not_change_availability(self):
        response = self.create_lease()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["monthly_rent"], "1250.00")
        self.assertEqual(response.data["status"], Lease.Status.DRAFT)
        self.assertTrue(response.data["lease_number"].startswith("LSE-"))
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, Unit.Status.AVAILABLE)

    def test_agreed_contract_rent_is_preserved(self):
        response = self.create_lease(monthly_rent="1325.50")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["monthly_rent"], "1325.50")

    def test_invalid_dates_are_rejected(self):
        today = timezone.localdate()
        response = self.create_lease(start_date=today, end_date=today)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("end_date", response.data)

    def test_nonpositive_rent_negative_deposit_and_invalid_due_day_are_rejected(self):
        zero_rent = self.create_lease(monthly_rent="0.00")
        self.assertEqual(zero_rent.status_code, status.HTTP_400_BAD_REQUEST)
        negative_deposit = self.create_lease(security_deposit="-1.00")
        self.assertEqual(negative_deposit.status_code, status.HTTP_400_BAD_REQUEST)
        invalid_due_day = self.create_lease(payment_due_day=32)
        self.assertEqual(invalid_due_day.status_code, status.HTTP_400_BAD_REQUEST)

    def test_inactive_tenant_cannot_enter_a_lease(self):
        self.tenant.status = Tenant.Status.INACTIVE
        self.tenant.save(update_fields=["status"])
        response = self.create_lease()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("tenant", response.data)

    def test_unit_must_match_originating_application(self):
        other_unit = Unit.objects.create(
            property=self.property, unit_number="L-2", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="900.00",
        )
        response = self.create_lease(unit=other_unit.pk)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("unit", response.data)

    def test_active_lease_date_ranges_cannot_overlap(self):
        today = timezone.localdate()
        first = self.create_lease(
            start_date=today, end_date=today + timedelta(days=20)
        )
        first_id = first.data["id"]
        self.assertEqual(
            self.client.post(reverse("lease-activate", args=[first_id])).status_code,
            status.HTTP_200_OK,
        )
        second = self.create_lease(
            start_date=today + timedelta(days=10),
            end_date=today + timedelta(days=25),
        )
        self.assertEqual(second.status_code, status.HTTP_201_CREATED, second.data)
        activation = self.client.post(reverse("lease-activate", args=[second.data["id"]]))
        self.assertEqual(activation.status_code, status.HTTP_400_BAD_REQUEST)

        # PostgreSQL exclusion constraint also protects writes outside the API.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Lease.objects.create(
                    tenant=self.tenant, unit=self.unit, created_by=self.owner,
                    start_date=today + timedelta(days=2),
                    end_date=today + timedelta(days=8), monthly_rent="1250.00",
                    security_deposit="0.00", payment_due_day=1,
                    status=Lease.Status.ACTIVE,
                )

    def test_unavailable_and_maintenance_units_cannot_be_activated(self):
        today = timezone.localdate()
        future_start = today + timedelta(days=5)
        unavailable_lease = self.create_lease(
            start_date=future_start, end_date=future_start + timedelta(days=30)
        )
        self.unit.status = Unit.Status.OCCUPIED
        self.unit.save(update_fields=["status"])
        unavailable_response = self.client.post(
            reverse("lease-activate", args=[unavailable_lease.data["id"]])
        )
        self.assertEqual(unavailable_response.status_code, status.HTTP_400_BAD_REQUEST)

        self.unit.status = Unit.Status.AVAILABLE
        self.unit.save(update_fields=["status"])
        maintenance_lease = self.create_lease(
            start_date=future_start,
            end_date=future_start + timedelta(days=30),
        )
        self.unit.status = Unit.Status.MAINTENANCE
        self.unit.save(update_fields=["status"])
        maintenance_response = self.client.post(
            reverse("lease-activate", args=[maintenance_lease.data["id"]])
        )
        self.assertEqual(maintenance_response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_list_search_and_filters_use_related_fields(self):
        created = self.create_lease()
        response = self.client.get(reverse("lease-list"), {
            "status": Lease.Status.DRAFT,
            "tenant": self.tenant.pk,
            "property": self.property.pk,
            "unit": self.unit.pk,
            "search": self.unit.unit_number,
            "page_size": 1,
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], created.data["id"])

    def test_future_lease_activation_waits_until_start_date_for_occupancy(self):
        today = timezone.localdate()
        start = today + timedelta(days=5)
        response = self.create_lease(
            start_date=start, end_date=start + timedelta(days=30)
        )
        activation = self.client.post(reverse("lease-activate", args=[response.data["id"]]))
        self.assertEqual(activation.status_code, status.HTTP_200_OK, activation.data)
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, Unit.Status.AVAILABLE)

        with patch("properties.management.commands.process_leases.timezone.localdate", return_value=start):
            call_command("process_leases", stdout=StringIO(), stderr=StringIO())
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, Unit.Status.OCCUPIED)

    def test_activation_and_termination_update_unit_availability(self):
        response = self.create_lease()
        lease_id = response.data["id"]
        activated = self.client.post(reverse("lease-activate", args=[lease_id]))
        self.assertEqual(activated.status_code, status.HTTP_200_OK, activated.data)
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, Unit.Status.OCCUPIED)

        terminated = self.client.post(reverse("lease-terminate", args=[lease_id]))
        self.assertEqual(terminated.status_code, status.HTTP_200_OK, terminated.data)
        self.assertEqual(terminated.data["status"], Lease.Status.TERMINATED)
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, Unit.Status.AVAILABLE)
        self.assertTrue(Lease.objects.filter(pk=lease_id).exists())

    def test_expiration_command_expires_ended_lease_and_releases_unit(self):
        today = timezone.localdate()
        lease = Lease.objects.create(
            tenant=self.tenant, unit=self.unit, created_by=self.owner,
            start_date=today - timedelta(days=30), end_date=today - timedelta(days=1),
            monthly_rent="1250.00", security_deposit="0.00", payment_due_day=1,
            status=Lease.Status.ACTIVE,
        )
        self.unit.status = Unit.Status.OCCUPIED
        self.unit.save(update_fields=["status"])
        output = StringIO()
        call_command("process_leases", stdout=output, stderr=StringIO())
        lease.refresh_from_db()
        self.unit.refresh_from_db()
        self.assertEqual(lease.status, Lease.Status.EXPIRED)
        self.assertEqual(self.unit.status, Unit.Status.AVAILABLE)
        self.assertIn("1 expired", output.getvalue())

    def test_invalid_transitions_and_active_contract_edits_are_rejected(self):
        draft = self.create_lease()
        lease_id = draft.data["id"]
        self.assertEqual(
            self.client.post(reverse("lease-terminate", args=[lease_id])).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(reverse("lease-activate", args=[lease_id])).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(reverse("lease-activate", args=[lease_id])).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        updated = self.client.patch(
            reverse("lease-detail", args=[lease_id]),
            {"monthly_rent": "1.00"}, format="json",
        )
        self.assertEqual(updated.status_code, status.HTTP_400_BAD_REQUEST)

    def test_tenant_cannot_manage_lease_and_other_owner_cannot_read_it(self):
        response = self.create_lease()
        lease_id = response.data["id"]
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(reverse("lease-list")).data["count"], 0)
        self.assertEqual(
            self.client.get(reverse("lease-detail", args=[lease_id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(
            self.client.get(reverse("lease-detail", args=[lease_id])).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(reverse("lease-activate", args=[lease_id])).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_tenant_cannot_be_deactivated_while_active_lease_exists(self):
        response = self.create_lease()
        self.client.post(reverse("lease-activate", args=[response.data["id"]]))
        deactivation = self.client.patch(
            reverse("tenant-set-status", args=[self.tenant.pk]),
            {"status": Tenant.Status.INACTIVE}, format="json",
        )
        self.assertEqual(deactivation.status_code, status.HTTP_400_BAD_REQUEST)
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.status, Tenant.Status.ACTIVE)


class DepositManagementTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="deposit-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="deposit-other", password="test-pass")
        self.tenant_user = User.objects.create_user(username="deposit-tenant", password="test-pass")
        owner_role, _ = Group.objects.get_or_create(name="Owner")
        tenant_role, _ = Group.objects.get_or_create(name="Tenant")
        self.owner.groups.add(owner_role)
        self.other_owner.groups.add(owner_role)
        self.tenant_user.groups.add(tenant_role)
        self.property = Property.objects.create(
            owner=self.owner, name="Deposit Property", address="3 Main St", city="Test City"
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number="D-1", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1200.00",
        )
        listing = Listing.objects.create(
            unit=self.unit, title="Deposit Listing", description="Home",
            available_from=timezone.localdate(), status=Listing.Status.PUBLISHED,
            created_by=self.owner,
        )
        application = Applicant.objects.create(
            listing=listing, user=self.tenant_user, full_name="Deposit Tenant",
            email="deposit@example.com", phone="555-2000",
            move_in_date=timezone.localdate(), status=Applicant.Status.APPROVED,
        )
        tenant = Tenant.objects.create(
            user=self.tenant_user, application=application, full_name=application.full_name,
            email=application.email, phone=application.phone,
        )
        lease = Lease.objects.create(
            tenant=tenant, unit=self.unit, created_by=self.owner,
            start_date=timezone.localdate(), end_date=timezone.localdate() + timedelta(days=60),
            monthly_rent="1200.00", security_deposit="500.00", payment_due_day=1,
            status=Lease.Status.DRAFT,
        )
        self.deposit = Deposit.objects.get(lease=lease)
        self.lease = lease
        self.client.force_authenticate(self.owner)

    def transaction(self, kind, amount, notes="", reference=""):
        return self.client.post(
            reverse("deposit-transactions", args=[self.deposit.pk]),
            {"transaction_type": kind, "amount": amount, "notes": notes, "reference": reference},
            format="json",
        )

    def test_partial_and_full_payments_update_derived_balances(self):
        first = self.transaction("payment", "200.00")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.deposit.refresh_from_db()
        self.assertEqual(self.deposit.total_received, Decimal("200.00"))
        self.assertEqual(self.deposit.outstanding_amount, Decimal("300.00"))
        second = self.transaction("payment", "300.00")
        self.assertEqual(second.status_code, status.HTTP_201_CREATED, second.data)
        self.deposit.refresh_from_db()
        self.assertEqual(self.deposit.status, Deposit.Status.PAID)
        self.assertEqual(self.deposit.balance_held, Decimal("500.00"))

    def test_overpayment_zero_and_negative_amounts_are_rejected(self):
        self.assertEqual(self.transaction("payment", "500.01").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.transaction("payment", "0.00").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.transaction("payment", "-1.00").status_code, status.HTTP_400_BAD_REQUEST)

    def test_refunds_and_deductions_require_settled_lease_and_reason(self):
        self.transaction("payment", "500.00")
        self.assertEqual(self.transaction("refund", "100.00").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.transaction("deduction", "100.00").status_code, status.HTTP_400_BAD_REQUEST)
        self.lease.status = Lease.Status.TERMINATED
        self.lease.save(update_fields=["status", "updated_at"])
        self.assertEqual(self.transaction("deduction", "100.00").status_code, status.HTTP_400_BAD_REQUEST)
        deducted = self.transaction("deduction", "100.00", notes="Cleaning damage")
        self.assertEqual(deducted.status_code, status.HTTP_201_CREATED, deducted.data)
        refunded = self.transaction("refund", "400.00")
        self.assertEqual(refunded.status_code, status.HTTP_201_CREATED, refunded.data)
        self.deposit.refresh_from_db()
        self.assertEqual(self.deposit.total_deducted, Decimal("100.00"))
        self.assertEqual(self.deposit.total_refunded, Decimal("400.00"))
        self.assertEqual(self.deposit.balance_held, Decimal("0.00"))
        self.assertEqual(self.deposit.status, Deposit.Status.SETTLED)
        self.assertEqual(self.transaction("payment", "1.00").status_code, status.HTTP_400_BAD_REQUEST)

    def test_settlement_cannot_exceed_funds_held(self):
        self.transaction("payment", "200.00")
        self.lease.status = Lease.Status.EXPIRED
        self.lease.save(update_fields=["status", "updated_at"])
        self.assertEqual(self.transaction("refund", "200.01").status_code, status.HTTP_400_BAD_REQUEST)

    def test_zero_required_deposit_is_explicit_and_rejects_payment(self):
        self.lease.security_deposit = Decimal("0.00")
        self.lease.save(update_fields=["security_deposit", "updated_at"])
        self.assertEqual(self.deposit.status, Deposit.Status.NOT_REQUIRED)
        self.assertEqual(self.transaction("payment", "1.00").status_code, status.HTTP_400_BAD_REQUEST)

    def test_existing_lease_has_one_deposit_and_history_is_read_only(self):
        self.assertEqual(Deposit.objects.filter(lease=self.lease).count(), 1)
        self.assertEqual(self.client.get(reverse("deposit-list")).data["count"], 1)
        filtered = self.client.get(reverse("deposit-list"), {
            "lease": self.lease.pk, "tenant": self.lease.tenant_id,
            "property": self.property.pk, "status": Deposit.Status.UNPAID,
        })
        self.assertEqual(filtered.data["count"], 1)
        self.assertEqual(self.client.get(reverse("deposit-list"), {"status": Deposit.Status.PAID}).data["count"], 0)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Deposit.objects.create(lease=self.lease)
        self.transaction("payment", "100.00")
        response = self.client.get(reverse("deposit-transactions", args=[self.deposit.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            self.client.put(reverse("deposit-transactions", args=[self.deposit.pk]), {}, format="json").status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def test_tenant_can_read_own_deposit_but_cannot_record_transaction(self):
        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.client.get(reverse("deposit-detail", args=[self.deposit.pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(self.transaction("payment", "100.00").status_code, status.HTTP_403_FORBIDDEN)

    def test_unrelated_owner_cannot_read_deposit_or_history(self):
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(reverse("deposit-list")).data["count"], 0)
        self.assertEqual(self.client.get(reverse("deposit-detail", args=[self.deposit.pk])).status_code, status.HTTP_404_NOT_FOUND)

    def test_lease_deposit_amount_is_locked_after_financial_transaction(self):
        self.transaction("payment", "100.00")
        response = self.client.patch(
            reverse("lease-detail", args=[self.lease.pk]),
            {"security_deposit": "600.00"}, format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class RentSchedulePolicyTests(TestCase):
    def test_calendar_day_proration_and_leap_year_due_day_clamping(self):
        from types import SimpleNamespace

        partial = SimpleNamespace(
            start_date=date(2027, 1, 16), end_date=date(2027, 2, 28),
            monthly_rent=Decimal("3100.00"), payment_due_day=31,
        )
        periods = list(iter_rental_periods(partial))
        self.assertEqual(periods[0], (
            date(2027, 1, 16), date(2027, 1, 31), date(2027, 1, 31), Decimal("1600.00")
        ))
        self.assertEqual(periods[1], (
            date(2027, 2, 1), date(2027, 2, 28), date(2027, 2, 28), Decimal("3100.00")
        ))

        leap = SimpleNamespace(
            start_date=date(2028, 1, 31), end_date=date(2028, 3, 31),
            monthly_rent=Decimal("3100.00"), payment_due_day=31,
        )
        leap_periods = list(iter_rental_periods(leap))
        self.assertEqual(leap_periods[0][3], Decimal("100.00"))
        self.assertEqual(leap_periods[1][2], date(2028, 2, 29))
        self.assertEqual(leap_periods[1][3], Decimal("3100.00"))
        self.assertEqual(leap_periods[2][2], date(2028, 3, 31))


class RentScheduleManagementTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="rent-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="rent-other", password="test-pass")
        self.tenant_user = User.objects.create_user(username="rent-tenant", password="test-pass")
        owner_role, _ = Group.objects.get_or_create(name="Owner")
        tenant_role, _ = Group.objects.get_or_create(name="Tenant")
        self.owner.groups.add(owner_role)
        self.other_owner.groups.add(owner_role)
        self.tenant_user.groups.add(tenant_role)
        self.property = Property.objects.create(
            owner=self.owner, name="Rent Schedule Property", address="4 Main St", city="Test City"
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number="R-1", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1000.00", status=Unit.Status.AVAILABLE,
        )
        listing = Listing.objects.create(
            unit=self.unit, title="Rent Schedule Listing", description="Home",
            available_from=timezone.localdate(), status=Listing.Status.PUBLISHED,
            created_by=self.owner,
        )
        application = Applicant.objects.create(
            listing=listing, user=self.tenant_user, full_name="Rent Tenant",
            email="rent@example.com", phone="555-3000",
            move_in_date=timezone.localdate(), status=Applicant.Status.APPROVED,
        )
        self.tenant = Tenant.objects.create(
            user=self.tenant_user, application=application, full_name=application.full_name,
            email=application.email, phone=application.phone,
        )
        self.client.force_authenticate(self.owner)

    def make_lease(self, *, start=None, end=None, due_day=5, rent="1000.00"):
        if start is None:
            today = timezone.localdate()
            start = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
        end = end or (start + timedelta(days=75))
        response = self.client.post(reverse("lease-list"), {
            "tenant": self.tenant.pk,
            "unit": self.unit.pk,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "monthly_rent": rent,
            "security_deposit": "250.00",
            "payment_due_day": due_day,
            "contract_terms": "Rent schedule test",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return Lease.objects.get(pk=response.data["id"])

    def activate(self, lease):
        response = self.client.post(reverse("lease-activate", args=[lease.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        lease.refresh_from_db()
        return response

    def record_payment(self, schedule, amount, **extra):
        return self.client.post(
            reverse("rent-schedule-payments", args=[schedule.pk]),
            {"amount": str(amount), **extra},
            format="json",
        )

    def test_activation_generates_schedules_but_draft_does_not(self):
        lease = self.make_lease()
        self.assertFalse(RentSchedule.objects.filter(lease=lease).exists())
        self.activate(lease)
        schedules = list(RentSchedule.objects.filter(lease=lease).order_by("period_start"))
        self.assertEqual(len(schedules), 3)
        self.assertTrue(all(item.amount_due > 0 for item in schedules))
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.status, Unit.Status.AVAILABLE)

    def test_schedule_generation_is_idempotent_and_periods_are_unique(self):
        lease = self.make_lease()
        self.activate(lease)
        before = RentSchedule.objects.filter(lease=lease).count()
        generate_rent_schedules(lease)
        generate_rent_schedules(lease)
        self.assertEqual(RentSchedule.objects.filter(lease=lease).count(), before)
        first = RentSchedule.objects.filter(lease=lease).first()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RentSchedule.objects.create(
                    lease=lease, period_start=first.period_start,
                    period_end=first.period_end, due_date=first.due_date,
                    amount_due=first.amount_due,
                )

    def test_partial_and_full_payments_and_overpayment_validation(self):
        lease = self.make_lease()
        self.activate(lease)
        schedule = RentSchedule.objects.filter(lease=lease).order_by("period_start").first()
        partial = self.record_payment(schedule, "300.00", reference="rent-partial")
        self.assertEqual(partial.status_code, status.HTTP_201_CREATED, partial.data)
        details = self.client.get(reverse("rent-schedule-detail", args=[schedule.pk]))
        self.assertEqual(Decimal(details.data["total_paid"]), Decimal("300.00"))
        self.assertEqual(Decimal(details.data["outstanding_amount"]), Decimal("700.00"))
        full = self.record_payment(schedule, "700.00")
        self.assertEqual(full.status_code, status.HTTP_201_CREATED, full.data)
        details = self.client.get(reverse("rent-schedule-detail", args=[schedule.pk]))
        self.assertEqual(details.data["status"], RentSchedule.Status.PAID)
        self.assertEqual(len(self.client.get(reverse("rent-schedule-payments", args=[schedule.pk])).data), 2)
        self.assertEqual(self.record_payment(schedule, "0.00").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.record_payment(schedule, "-1.00").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.record_payment(schedule, "0.01").status_code, status.HTTP_400_BAD_REQUEST)

    def test_overdue_status_is_derived_from_due_date_and_outstanding_balance(self):
        lease = self.make_lease()
        self.activate(lease)
        schedule = RentSchedule.objects.create(
            lease=lease,
            period_start=timezone.localdate() - timedelta(days=35),
            period_end=timezone.localdate() - timedelta(days=5),
            due_date=timezone.localdate() - timedelta(days=5),
            amount_due=Decimal("100.00"),
        )
        response = self.client.get(reverse("rent-schedule-detail", args=[schedule.pk]))
        self.assertEqual(response.data["status"], RentSchedule.Status.OVERDUE)
        self.record_payment(schedule, "40.00")
        response = self.client.get(reverse("rent-schedule-detail", args=[schedule.pk]))
        self.assertEqual(response.data["status"], RentSchedule.Status.OVERDUE)
        self.record_payment(schedule, "60.00")
        response = self.client.get(reverse("rent-schedule-detail", args=[schedule.pk]))
        self.assertEqual(response.data["status"], RentSchedule.Status.PAID)

    def test_termination_cancels_only_unpaid_future_periods_and_reports_prepaid_ones(self):
        start = timezone.localdate() + timedelta(days=40)
        lease = self.make_lease(start=start, end=start + timedelta(days=100))
        self.activate(lease)
        schedules = list(RentSchedule.objects.filter(lease=lease).order_by("period_start"))
        self.assertGreaterEqual(len(schedules), 3)
        self.assertEqual(self.record_payment(schedules[0], schedules[0].amount_due).status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.record_payment(schedules[1], "100.00").status_code, status.HTTP_201_CREATED)
        response = self.client.post(reverse("lease-terminate", args=[lease.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        reported_ids = {item["schedule_id"] for item in response.data["financial_reconciliation_required"]}
        self.assertEqual(reported_ids, {schedules[0].pk, schedules[1].pk})
        schedules[0].refresh_from_db()
        schedules[1].refresh_from_db()
        self.assertFalse(schedules[0].is_cancelled)
        self.assertFalse(schedules[1].is_cancelled)
        self.assertEqual(schedules[0].payments.count(), 1)
        self.assertEqual(schedules[1].payments.count(), 1)
        for unpaid in schedules[2:]:
            unpaid.refresh_from_db()
            self.assertTrue(unpaid.is_cancelled)
            self.assertIsNotNone(unpaid.cancelled_at)
        self.assertEqual(self.unit.status, Unit.Status.AVAILABLE)

    def test_cancelled_schedules_reject_payment_and_history_is_immutable(self):
        start = timezone.localdate() + timedelta(days=40)
        lease = self.make_lease(start=start, end=start + timedelta(days=65))
        self.activate(lease)
        schedule = RentSchedule.objects.filter(lease=lease).first()
        self.client.post(reverse("lease-terminate", args=[lease.pk]))
        schedule.refresh_from_db()
        self.assertTrue(schedule.is_cancelled)
        self.assertEqual(self.record_payment(schedule, "10.00").status_code, status.HTTP_400_BAD_REQUEST)

        # Existing payments cannot be updated or deleted through model methods.
        active = self.make_lease(start=start + timedelta(days=90), end=start + timedelta(days=120))
        self.activate(active)
        payment_schedule = RentSchedule.objects.filter(lease=active).first()
        self.record_payment(payment_schedule, "10.00")
        payment = RentPayment.objects.get(schedule=payment_schedule)
        payment.notes = "Changed history"
        with self.assertRaises(ValidationError):
            payment.save()
        with self.assertRaises(ValidationError):
            payment.delete()

    def test_tenant_can_read_own_schedule_but_cannot_record_payment(self):
        lease = self.make_lease()
        self.activate(lease)
        schedule = RentSchedule.objects.filter(lease=lease).first()
        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.client.get(reverse("rent-schedule-detail", args=[schedule.pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.get(reverse("rent-schedule-list")).data["count"],
            RentSchedule.objects.filter(lease__tenant=self.tenant).count(),
        )
        self.assertEqual(self.record_payment(schedule, "10.00").status_code, status.HTTP_403_FORBIDDEN)

    def test_other_owner_cannot_read_or_filter_another_property_schedule(self):
        lease = self.make_lease()
        self.activate(lease)
        schedule = RentSchedule.objects.filter(lease=lease).first()
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(reverse("rent-schedule-list")).data["count"], 0)
        self.assertEqual(self.client.get(reverse("rent-schedule-detail", args=[schedule.pk])).status_code, status.HTTP_404_NOT_FOUND)

    def test_schedule_filters_by_lease_tenant_property_unit_status_and_period(self):
        lease = self.make_lease()
        self.activate(lease)
        schedule = RentSchedule.objects.filter(lease=lease).order_by("period_start").first()
        response = self.client.get(reverse("rent-schedule-list"), {
            "lease": lease.pk, "tenant": self.tenant.pk,
            "property": self.property.pk, "unit": self.unit.pk,
            "status": RentSchedule.Status.PENDING,
            "period_start": schedule.period_start.isoformat(),
            "page_size": 1,
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["count"], 1)


class InvoiceReceiptManagementTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="document-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="document-other", password="test-pass")
        self.tenant_user = User.objects.create_user(username="document-tenant", password="test-pass")
        owner_role, _ = Group.objects.get_or_create(name="Owner")
        tenant_role, _ = Group.objects.get_or_create(name="Tenant")
        self.owner.groups.add(owner_role)
        self.other_owner.groups.add(owner_role)
        self.tenant_user.groups.add(tenant_role)
        self.property = Property.objects.create(
            owner=self.owner, name="Document Property", address="5 Main St", city="Test City"
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number="DOC-1", unit_type=Unit.UnitType.APARTMENT,
            monthly_rent="1000.00",
        )
        listing = Listing.objects.create(
            unit=self.unit, title="Document Listing", description="Home",
            available_from=timezone.localdate(), status=Listing.Status.PUBLISHED,
            created_by=self.owner,
        )
        application = Applicant.objects.create(
            listing=listing, user=self.tenant_user, full_name="Document Tenant",
            email="document@example.com", phone="555-4000",
            move_in_date=timezone.localdate(), status=Applicant.Status.APPROVED,
        )
        self.tenant = Tenant.objects.create(
            user=self.tenant_user, application=application, full_name=application.full_name,
            email=application.email, phone=application.phone,
        )
        self.client.force_authenticate(self.owner)

    def make_lease(self, *, start=None, end=None):
        if start is None:
            today = timezone.localdate()
            start = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
        end = end or start + timedelta(days=75)
        response = self.client.post(reverse("lease-list"), {
            "tenant": self.tenant.pk,
            "unit": self.unit.pk,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "monthly_rent": "1000.00",
            "security_deposit": "100.00",
            "payment_due_day": 5,
            "contract_terms": "Invoice/receipt test",
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        lease = Lease.objects.get(pk=response.data["id"])
        activation = self.client.post(reverse("lease-activate", args=[lease.pk]))
        self.assertEqual(activation.status_code, status.HTTP_200_OK, activation.data)
        lease.refresh_from_db()
        return lease

    def pay(self, schedule, amount, **extra):
        return self.client.post(
            reverse("rent-schedule-payments", args=[schedule.pk]),
            {"amount": str(amount), **extra},
            format="json",
        )

    def test_activation_creates_one_immutable_invoice_per_schedule(self):
        lease = self.make_lease()
        schedules = RentSchedule.objects.filter(lease=lease).order_by("period_start")
        self.assertEqual(Invoice.objects.filter(rent_schedule__lease=lease).count(), schedules.count())
        schedule = schedules.first()
        invoice = Invoice.objects.get(rent_schedule=schedule)
        self.assertEqual(invoice.original_amount, schedule.amount_due)
        self.assertEqual(invoice.tenant_name, self.tenant.full_name)
        self.assertEqual(invoice.status, RentSchedule.Status.PENDING)
        self.assertEqual(generate_invoice_for_schedule(schedule).pk, invoice.pk)
        self.assertEqual(Invoice.objects.filter(rent_schedule=schedule).count(), 1)
        self.assertEqual(self.client.get(reverse("invoice-list")).data["count"], schedules.count())
        filtered = self.client.get(reverse("invoice-list"), {
            "tenant": self.tenant.pk,
            "lease": lease.pk,
            "property": self.property.pk,
            "unit": self.unit.pk,
            "status": Invoice.Status.PENDING,
            "period_from": schedule.period_start.isoformat(),
            "period_to": schedule.period_end.isoformat(),
            "search": invoice.invoice_number,
        })
        self.assertEqual(filtered.status_code, status.HTTP_200_OK, filtered.data)
        self.assertEqual(filtered.data["count"], 1)
        invoice.tenant_name = "Changed historical tenant"
        with self.assertRaises(ValidationError):
            invoice.save()
        with self.assertRaises(ValidationError):
            invoice.delete()

    def test_partial_payments_generate_one_receipt_each_and_current_invoice_balances(self):
        lease = self.make_lease()
        schedule = RentSchedule.objects.filter(lease=lease).order_by("period_start").first()
        invoice = Invoice.objects.get(rent_schedule=schedule)
        first = self.pay(schedule, "200.00", reference="rent-a")
        second = self.pay(schedule, "300.00", reference="rent-b")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED, second.data)
        receipts = Receipt.objects.filter(invoice=invoice).order_by("payment_date", "pk")
        self.assertEqual(receipts.count(), 2)
        self.assertEqual({receipt.payment_amount for receipt in receipts}, {Decimal("200.00"), Decimal("300.00")})
        self.assertTrue(all(receipt.rent_payment.schedule_id == invoice.rent_schedule_id for receipt in receipts))
        self.assertTrue(all(receipt.recorded_by_name == self.owner.username for receipt in receipts))
        invoice_response = self.client.get(reverse("invoice-detail", args=[invoice.pk]))
        self.assertEqual(invoice_response.data["total_paid"], "500.00")
        self.assertEqual(invoice_response.data["outstanding_balance"], "500.00")
        self.assertEqual(invoice_response.data["status"], Invoice.Status.PARTIALLY_PAID)
        self.assertEqual(self.client.get(reverse("receipt-list")).data["count"], 2)
        self.assertEqual(generate_receipt_for_payment(RentPayment.objects.get(pk=first.data["id"])).pk, receipts.first().pk)
        receipt = receipts.first()
        receipt.payment_reference = "modified-history"
        with self.assertRaises(ValidationError):
            receipt.save()
        with self.assertRaises(ValidationError):
            receipt.delete()
        filtered = self.client.get(reverse("receipt-list"), {
            "invoice": invoice.pk, "lease": lease.pk, "tenant": self.tenant.pk,
            "property": self.property.pk, "unit": self.unit.pk,
            "payment_after": receipt.payment_date.isoformat(),
            "payment_before": receipt.payment_date.isoformat(),
            "search": invoice.invoice_number,
        })
        self.assertEqual(filtered.status_code, status.HTTP_200_OK, filtered.data)
        self.assertEqual(filtered.data["count"], 2)

    def test_rejected_overpayment_creates_neither_payment_nor_receipt(self):
        lease = self.make_lease()
        schedule = RentSchedule.objects.filter(lease=lease).first()
        response = self.pay(schedule, schedule.amount_due + Decimal("0.01"))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(RentPayment.objects.filter(schedule=schedule).count(), 0)
        self.assertEqual(Receipt.objects.filter(invoice__rent_schedule=schedule).count(), 0)

    def test_failed_receipt_creation_rolls_back_the_rent_payment(self):
        lease = self.make_lease()
        schedule = RentSchedule.objects.filter(lease=lease).first()
        with patch("properties.views.generate_receipt_for_payment", side_effect=IntegrityError("receipt insert failed")):
            response = self.pay(schedule, "100.00")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(RentPayment.objects.filter(schedule=schedule).count(), 0)
        self.assertEqual(Receipt.objects.filter(invoice__rent_schedule=schedule).count(), 0)

    def test_cancelled_schedule_is_exposed_as_cancelled_invoice(self):
        start = timezone.localdate() + timedelta(days=40)
        lease = self.make_lease(start=start, end=start + timedelta(days=60))
        schedule = RentSchedule.objects.filter(lease=lease).order_by("period_start").first()
        response = self.client.post(reverse("lease-terminate", args=[lease.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        schedule.refresh_from_db()
        invoice = Invoice.objects.get(rent_schedule=schedule)
        self.assertTrue(schedule.is_cancelled)
        self.assertEqual(invoice.status, Invoice.Status.CANCELLED)
        self.assertTrue(Invoice.objects.filter(pk=invoice.pk).exists())

    def test_receipt_rejects_invoice_and_payment_from_different_schedules(self):
        lease = self.make_lease()
        schedules = list(RentSchedule.objects.filter(lease=lease).order_by("period_start")[:2])
        payment = RentPayment.objects.create(
            schedule=schedules[0], amount="50.00", recorded_by=self.owner,
        )
        invoice_for_other_period = Invoice.objects.get(rent_schedule=schedules[1])
        with self.assertRaises(ValidationError):
            Receipt(rent_payment=payment, invoice=invoice_for_other_period).save()

    def test_data_backfill_preserves_payment_date_and_creates_no_extra_payments(self):
        lease = Lease.objects.create(
            tenant=self.tenant, unit=self.unit, created_by=self.owner,
            start_date=date(2025, 1, 1), end_date=date(2025, 1, 31),
            monthly_rent="1000.00", security_deposit="0.00", payment_due_day=5,
        )
        schedule = RentSchedule.objects.create(
            lease=lease, period_start=date(2025, 1, 1), period_end=date(2025, 1, 31),
            due_date=date(2025, 1, 5), amount_due="1000.00",
        )
        payment_date = date(2025, 1, 7)
        payment = RentPayment.objects.create(
            schedule=schedule, amount="250.00", payment_date=payment_date,
            recorded_by=self.owner,
        )
        from importlib import import_module
        from types import SimpleNamespace

        migration = import_module("properties.migrations.0012_backfill_rent_invoices_receipts")
        historical_models = {"RentSchedule": RentSchedule, "RentPayment": RentPayment, "Invoice": Invoice, "Receipt": Receipt}
        apps = SimpleNamespace(get_model=lambda _app, model_name: historical_models[model_name])
        migration.backfill_documents(apps, SimpleNamespace(connection=connection))
        invoice = Invoice.objects.get(rent_schedule=schedule)
        receipt = Receipt.objects.get(rent_payment=payment)
        self.assertEqual(receipt.payment_date, payment_date)
        self.assertEqual(receipt.issued_date, timezone.localdate())
        self.assertEqual(receipt.invoice_id, invoice.pk)
        self.assertEqual(RentPayment.objects.filter(schedule=schedule).count(), 1)

    def test_corrective_migration_uses_username_and_preserves_receipt_history(self):
        lease = self.make_lease()
        schedule = RentSchedule.objects.filter(lease=lease).first()
        payment_response = self.pay(schedule, "125.00", reference="preserve-this")
        receipt = Receipt.objects.get(rent_payment_id=payment_response.data["id"])
        receipt_number = receipt.receipt_number
        payment_amount = receipt.payment_amount
        payment_date = receipt.payment_date
        issued_date = receipt.issued_date
        invoice_id = receipt.invoice_id
        Receipt.objects.filter(pk=receipt.pk).update(recorded_by_name="User object (1)")

        from importlib import import_module
        from types import SimpleNamespace

        migration = import_module("properties.migrations.0013_correct_receipt_recorded_by_names")
        apps = SimpleNamespace(get_model=lambda _app, _name: Receipt)
        migration.correct_recorded_by_names(apps, SimpleNamespace(connection=connection))

        receipt.refresh_from_db()
        self.assertEqual(receipt.recorded_by_name, self.owner.username)
        self.assertEqual(receipt.receipt_number, receipt_number)
        self.assertEqual(receipt.payment_amount, payment_amount)
        self.assertEqual(receipt.payment_date, payment_date)
        self.assertEqual(receipt.issued_date, issued_date)
        self.assertEqual(receipt.invoice_id, invoice_id)

    def test_pdf_header_breaks_and_wraps_long_document_numbers(self):
        from properties.pdf_services import _header, _styles

        reference = "INV-" + ("0123456789ABCDEF" * 2)
        header = _header("INVOICE", reference, date(2026, 12, 19), _styles())
        metadata = header._cellvalues[1][1]
        self.assertNotIn("&lt;br", metadata.text)
        self.assertIn("<br/>Issued: Dec 19, 2026", metadata.text)
        self.assertGreater(metadata.wrap(85 * 2.83464567, 1000)[1], 10)
        self.assertEqual("".join(metadata.getPlainText().split()), reference + "Issued:Dec19,2026")

    def test_invoice_and_receipt_pdfs_are_valid_and_scoped_to_the_tenant(self):
        lease = self.make_lease()
        schedule = RentSchedule.objects.filter(lease=lease).first()
        invoice = Invoice.objects.get(rent_schedule=schedule)
        payment_response = self.pay(schedule, "100.00", reference="pdf-test")
        receipt = Receipt.objects.get(rent_payment_id=payment_response.data["id"])

        invoice_pdf = self.client.get(reverse("invoice-pdf", args=[invoice.pk]))
        receipt_pdf = self.client.get(reverse("receipt-pdf", args=[receipt.pk]))
        for response in (invoice_pdf, receipt_pdf):
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertTrue(response.content.startswith(b"%PDF-"))
            self.assertIn("attachment; filename=", response["Content-Disposition"])

        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(reverse("invoice-detail", args=[invoice.pk])).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(reverse("invoice-pdf", args=[invoice.pk])).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(reverse("receipt-pdf", args=[receipt.pk])).status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.client.get(reverse("invoice-detail", args=[invoice.pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(reverse("invoice-pdf", args=[invoice.pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(reverse("receipt-detail", args=[receipt.pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(reverse("receipt-pdf", args=[receipt.pk])).status_code, status.HTTP_200_OK)

    def test_real_jwt_login_respects_property_and_tenant_pdf_scope(self):
        from django.core.cache import cache
        from rest_framework.test import APIClient

        lease = self.make_lease()
        schedule = RentSchedule.objects.filter(lease=lease).first()
        invoice = Invoice.objects.get(rent_schedule=schedule)
        cache.clear()
        client = APIClient(enforce_csrf_checks=True)
        csrf = client.get("/api/v1/auth/csrf/").cookies["csrftoken"].value

        def login(user):
            response = client.post("/api/v1/auth/login/", {
                "username": user.username, "password": "test-pass",
            }, format="json", HTTP_X_CSRFTOKEN=csrf)
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")

        login(self.owner)
        self.assertEqual(client.get(reverse("invoice-detail", args=[invoice.pk])).status_code, status.HTTP_200_OK)
        login(self.other_owner)
        self.assertEqual(client.get(reverse("invoice-detail", args=[invoice.pk])).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(client.get(reverse("invoice-pdf", args=[invoice.pk])).status_code, status.HTTP_404_NOT_FOUND)
        login(self.tenant_user)
        self.assertEqual(client.get(reverse("invoice-detail", args=[invoice.pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(client.get(reverse("invoice-pdf", args=[invoice.pk])).status_code, status.HTTP_200_OK)


class PDFRenderingTests(SimpleTestCase):
    def test_header_metadata_and_currency_are_formatted_without_html_leaks(self):
        from properties.pdf_services import _document_meta, _money, _styles

        reference = "INV-" + "0123456789ABCDEF" * 3
        metadata = _document_meta(reference, date(2026, 12, 19), _styles())
        self.assertIn("<br/>Issued: Dec 19, 2026", metadata.text)
        self.assertNotIn("&lt;br", metadata.text)
        self.assertEqual("".join(metadata.getPlainText().split()), reference + "Issued:Dec19,2026")
        self.assertEqual(_money(Decimal("1234.5")), "$1,234.50")

    def test_branded_invoice_and_receipt_render_long_special_text(self):
        from properties.pdf_services import render_invoice_pdf, render_receipt_pdf

        long_text = ("Long note with <tags>, ampersands & references. " * 90)
        invoice = SimpleNamespace(
            invoice_number="INV-" + "0123456789ABCDEF" * 5,
            issued_date=date(2026, 12, 19), due_date=date(2027, 1, 5),
            period_start=date(2027, 1, 1), period_end=date(2027, 1, 31),
            tenant_name="A & B <Properties>", tenant_email="tenant@example.test",
            property_name="North & South", property_address="A & B <Street>",
            property_city="City <One>", unit_number="UNIT-<LONG>", lease_number="LEASE-123",
            original_amount=Decimal("1234.50"), total_paid=Decimal("234.50"),
            outstanding_balance=Decimal("1000.00"), status="partially_paid",
        )
        receipt = SimpleNamespace(
            receipt_number="RCT-" + "ABCDEF0123456789" * 3,
            invoice_number=invoice.invoice_number, issued_date=invoice.issued_date,
            payment_date=date(2027, 1, 3), payment_amount=Decimal("234.50"),
            payment_reference="Ref & <" + "X" * 180, recorded_by_name="user&name",
            recorded_by=SimpleNamespace(username="user&name"), tenant_name=invoice.tenant_name,
            property_name=invoice.property_name, property_address=invoice.property_address,
            property_city=invoice.property_city, unit_number=invoice.unit_number,
            lease_number=invoice.lease_number, period_start=invoice.period_start,
            period_end=invoice.period_end, rent_payment=SimpleNamespace(notes=long_text),
        )

        for pdf in (render_invoice_pdf(invoice), render_receipt_pdf(receipt)):
            self.assertTrue(pdf.startswith(b"%PDF-"))
            self.assertGreater(len(pdf), 3000)

    @patch("properties.pdf_services.LOGO_PATH", Path("missing-omniteckno-logo.png"))
    def test_missing_logo_falls_back_to_brand_text(self):
        from properties.pdf_services import render_invoice_pdf

        invoice = SimpleNamespace(
            invoice_number="INV-MISSING-LOGO", issued_date=date(2026, 12, 19),
            due_date=date(2027, 1, 5), period_start=date(2027, 1, 1),
            period_end=date(2027, 1, 31), tenant_name="Tenant", tenant_email="",
            property_name="Property", property_address="Address", property_city="City",
            unit_number="1", lease_number="LEASE-1", original_amount=Decimal("100.00"),
            total_paid=Decimal("0.00"), outstanding_balance=Decimal("100.00"), status="pending",
        )
        self.assertTrue(render_invoice_pdf(invoice).startswith(b"%PDF-"))


class RealJwtRoleAuthorizationTests(APITestCase):
    """Exercise property and tenant scopes using the public JWT login flow."""

    def setUp(self):
        User = get_user_model()
        self.users = {
            "admin": User.objects.create_superuser(
                username="authscope-admin", email="authscope-admin@example.test", password="QA-Only-Pass-91!",
            ),
            "owner_a": User.objects.create_user(
                username="authscope-owner-a", password="QA-Only-Pass-91!",
            ),
            "owner_b": User.objects.create_user(
                username="authscope-owner-b", password="QA-Only-Pass-91!",
            ),
            "manager_a": User.objects.create_user(
                username="authscope-manager-a", password="QA-Only-Pass-91!",
            ),
            "manager_b": User.objects.create_user(
                username="authscope-manager-b", password="QA-Only-Pass-91!",
            ),
            "tenant_a": User.objects.create_user(
                username="authscope-tenant-a", password="QA-Only-Pass-91!",
            ),
            "tenant_b": User.objects.create_user(
                username="authscope-tenant-b", password="QA-Only-Pass-91!",
            ),
        }
        for username, role in (
            ("owner_a", "Owner"), ("owner_b", "Owner"),
            ("manager_a", "Property Manager"), ("manager_b", "Property Manager"),
            ("tenant_a", "Tenant"), ("tenant_b", "Tenant"),
        ):
            self.users[username].groups.add(Group.objects.get_or_create(name=role)[0])

        self.records = {}
        today = timezone.localdate()
        for suffix in ("a", "b"):
            owner = self.users[f"owner_{suffix}"]
            manager = self.users[f"manager_{suffix}"]
            tenant_user = self.users[f"tenant_{suffix}"]
            property_obj = Property.objects.create(
                owner=owner, manager=manager, name=f"JWT Scope Property {suffix.upper()}",
                address=f"{suffix.upper()} Example Road", city="Fictional Test City",
            )
            unit = Unit.objects.create(
                property=property_obj, unit_number=f"JWT-{suffix.upper()}-1",
                unit_type=Unit.UnitType.APARTMENT, monthly_rent="1000.00",
            )
            listing = Listing.objects.create(
                unit=unit, title=f"JWT Listing {suffix.upper()}", description="Fixture",
                available_from=today, status=Listing.Status.PUBLISHED,
                published_at=timezone.now(), created_by=owner,
            )
            application = Applicant.objects.create(
                listing=listing, user=tenant_user, full_name=f"JWT Tenant {suffix.upper()}",
                email=f"authscope-tenant-{suffix}@example.test", phone="555-0100",
                move_in_date=today, status=Applicant.Status.APPROVED,
                reviewed_by=owner, reviewed_at=timezone.now(),
            )
            tenant = Tenant.objects.create(
                user=tenant_user, application=application, full_name=application.full_name,
                email=application.email, phone=application.phone,
            )
            lease = Lease.objects.create(
                tenant=tenant, unit=unit, created_by=owner,
                start_date=today - timedelta(days=1), end_date=today + timedelta(days=75),
                monthly_rent="1000.00", security_deposit="300.00", payment_due_day=min(today.day, 28),
                status=Lease.Status.ACTIVE,
            )
            lease.refresh_from_db()
            schedules = generate_rent_schedules(lease)
            schedule = schedules[0]
            invoice = generate_invoice_for_schedule(schedule)
            payment = RentPayment.objects.create(
                schedule=schedule, amount="100.00", payment_date=today,
                reference=f"JWT-TEST-{suffix.upper()}", recorded_by=owner,
            )
            receipt = generate_receipt_for_payment(payment)
            self.records[suffix] = {
                "property": property_obj, "unit": unit, "tenant": tenant,
                "lease": lease, "deposit": Deposit.objects.get(lease=lease),
                "schedule": schedule, "invoice": invoice, "receipt": receipt,
            }

        self.clients = {}
        for index, (key, user) in enumerate(self.users.items(), start=1):
            client = APIClient(enforce_csrf_checks=True)
            remote_addr = f"10.0.0.{index}"
            csrf = client.get("/api/v1/auth/csrf/", REMOTE_ADDR=remote_addr).cookies["csrftoken"].value
            login = client.post(
                "/api/v1/auth/login/",
                {"username": user.username, "password": "QA-Only-Pass-91!"},
                format="json", HTTP_X_CSRFTOKEN=csrf, REMOTE_ADDR=remote_addr,
            )
            self.assertEqual(login.status_code, status.HTTP_200_OK)
            profile = client.get("/api/v1/auth/me/", HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
            self.assertEqual(profile.status_code, status.HTTP_200_OK)
            if key == "admin":
                self.assertTrue(profile.data["is_superuser"])
            else:
                expected_role = "Owner" if key.startswith("owner") else (
                    "Property Manager" if key.startswith("manager") else "Tenant"
                )
                self.assertIn(expected_role, profile.data["roles"])
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
            self.clients[key] = client

    def test_admin_owner_manager_and_tenant_property_and_reporting_scope(self):
        for key, expected_property in (("owner_a", "a"), ("owner_b", "b"),
                                       ("manager_a", "a"), ("manager_b", "b")):
            client = self.clients[key]
            response = client.get(reverse("property-list"))
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response.data["count"], 1)
            own_id = self.records[expected_property]["property"].pk
            other_id = self.records["b" if expected_property == "a" else "a"]["property"].pk
            self.assertEqual(client.get(reverse("property-detail", args=[own_id])).status_code, status.HTTP_200_OK)
            self.assertEqual(client.get(reverse("property-detail", args=[other_id])).status_code, status.HTTP_404_NOT_FOUND)
            self.assertEqual(client.get(reverse("dashboard")).status_code, status.HTTP_200_OK)
            self.assertEqual(client.get(reverse("occupancy-report-list")).status_code, status.HTTP_200_OK)

        admin = self.clients["admin"]
        self.assertEqual(admin.get(reverse("property-list")).data["count"], 2)
        self.assertEqual(admin.get(reverse("dashboard")).status_code, status.HTTP_200_OK)
        self.assertEqual(admin.get(reverse("occupancy-report-list")).status_code, status.HTTP_200_OK)

        tenant_a = self.clients["tenant_a"]
        self.assertEqual(tenant_a.get(reverse("property-list")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(tenant_a.get(reverse("dashboard")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(tenant_a.get(reverse("occupancy-report-list")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(tenant_a.get(reverse("availability-list")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(tenant_a.get(reverse("tenant-list")).data["count"], 1)
        self.assertEqual(
            tenant_a.get(reverse("tenant-detail", args=[self.records["b"]["tenant"].pk])).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_tenant_financial_read_only_pdf_and_maintenance_boundaries(self):
        own = self.records["a"]
        other = self.records["b"]
        tenant = self.clients["tenant_a"]
        self.assertEqual(tenant.get(reverse("lease-list")).data["count"], 1)
        self.assertEqual(tenant.get(reverse("deposit-list")).data["count"], 1)
        self.assertEqual(tenant.get(reverse("rent-schedule-list")).data["count"], own["lease"].rent_schedules.count())
        self.assertEqual(tenant.get(reverse("invoice-list")).status_code, status.HTTP_200_OK)
        self.assertEqual(tenant.get(reverse("receipt-list")).data["count"], 1)
        self.assertEqual(tenant.get(reverse("invoice-pdf", args=[own["invoice"].pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(tenant.get(reverse("receipt-pdf", args=[own["receipt"].pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(tenant.get(reverse("invoice-detail", args=[other["invoice"].pk])).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(tenant.get(reverse("invoice-pdf", args=[other["invoice"].pk])).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(tenant.get(reverse("lease-detail", args=[other["lease"].pk])).status_code, status.HTTP_404_NOT_FOUND)

        self.assertEqual(tenant.post(reverse("deposit-transactions", args=[own["deposit"].pk]), {
            "transaction_type": "payment", "amount": "1.00",
        }, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(tenant.post(reverse("rent-schedule-payments", args=[own["schedule"].pk]), {
            "amount": "1.00", "payment_date": timezone.localdate().isoformat(),
        }, format="json").status_code, status.HTTP_403_FORBIDDEN)

        own_request = tenant.post(reverse("maintenance-request-list"), {
            "unit": own["unit"].pk, "lease": own["lease"].pk,
            "title": "Tenant JWT maintenance request", "description": "Fictional QA request.",
            "category": MaintenanceRequest.Category.OTHER,
        }, format="json")
        self.assertEqual(own_request.status_code, status.HTTP_201_CREATED)
        other_request = tenant.post(reverse("maintenance-request-list"), {
            "unit": other["unit"].pk, "lease": other["lease"].pk,
            "title": "Cross tenant request", "description": "Must be rejected.",
            "category": MaintenanceRequest.Category.OTHER,
        }, format="json")
        self.assertEqual(other_request.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(tenant.patch(reverse("maintenance-request-detail", args=[own_request.data["id"]]), {
            "title": "Tenant cannot change manager-controlled request",
        }, format="json").status_code, status.HTTP_403_FORBIDDEN)

        owner_a = self.clients["owner_a"]
        owner_b = self.clients["owner_b"]
        manager_a = self.clients["manager_a"]
        self.assertEqual(owner_a.get(reverse("invoice-pdf", args=[own["invoice"].pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(manager_a.get(reverse("invoice-pdf", args=[own["invoice"].pk])).status_code, status.HTTP_200_OK)
        self.assertEqual(owner_b.get(reverse("invoice-pdf", args=[own["invoice"].pk])).status_code, status.HTTP_404_NOT_FOUND)


class EndToEndBusinessWorkflowTests(APITestCase):
    """Exercise the public API across the connected rental lifecycle."""

    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="e2e-owner", password="test-pass")
        self.manager = User.objects.create_user(username="e2e-manager", password="test-pass")
        self.tenant_user = User.objects.create_user(
            username="e2e-tenant", email="e2e-account@example.test", password="test-pass",
        )
        self.owner.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.manager.groups.add(Group.objects.get_or_create(name="Property Manager")[0])
        self.tenant_user.groups.add(Group.objects.get_or_create(name="Tenant")[0])
        self.today = timezone.localdate()
        self.client.force_authenticate(self.owner)

    def test_api_lifecycle_reconciles_rent_deposit_maintenance_and_reporting(self):
        property_response = self.client.post(reverse("property-list"), {
            "name": "E2E Fictional Home", "address": "100 Example Way", "city": "Test City",
            "property_type": "residential", "manager": self.manager.pk,
        }, format="json")
        self.assertEqual(property_response.status_code, status.HTTP_201_CREATED, property_response.data)
        property_id = property_response.data["id"]

        unit_response = self.client.post(reverse("unit-list"), {
            "property": property_id, "unit_number": "E2E-1", "unit_type": "apartment",
            "bedrooms": 2, "bathrooms": 1, "monthly_rent": "300.00",
        }, format="json")
        self.assertEqual(unit_response.status_code, status.HTTP_201_CREATED, unit_response.data)
        unit_id = unit_response.data["id"]

        listing_response = self.client.post(reverse("listing-list"), {
            "unit": unit_id, "title": "E2E Available Home", "description": "Fictional integration fixture.",
            "available_from": self.today.isoformat(),
        }, format="json")
        self.assertEqual(listing_response.status_code, status.HTTP_201_CREATED, listing_response.data)
        listing_id = listing_response.data["id"]
        published = self.client.post(reverse("listing-publish", args=[listing_id]), {}, format="json")
        self.assertEqual(published.status_code, status.HTTP_200_OK, published.data)
        self.assertEqual(published.data["unit"], unit_id)
        self.assertEqual(published.data["status"], Listing.Status.PUBLISHED)
        self.assertEqual(self.client.get(reverse("unit-detail", args=[unit_id])).data["status"], Unit.Status.AVAILABLE)

        # Tenants discover the same eligible listing through the limited serializer.
        self.client.force_authenticate(self.tenant_user)
        discovered = self.client.get(reverse("available-listing-list"))
        self.assertEqual(discovered.status_code, status.HTTP_200_OK, discovered.data)
        self.assertEqual([row["id"] for row in discovered.data["results"]], [listing_id])
        application_response = self.client.post(reverse("application-list"), {
            "listing": listing_id, "full_name": "Fictional E2E Tenant", "email": "e2e-tenant@example.test",
            "phone": "555-0150", "move_in_date": self.today.isoformat(), "message": "Integration test.",
        }, format="json")
        self.assertEqual(application_response.status_code, status.HTTP_201_CREATED, application_response.data)
        application_id = application_response.data["id"]

        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(reverse("application-review", args=[application_id]), {}, format="json").status_code, status.HTTP_200_OK)
        approved = self.client.post(reverse("application-approve", args=[application_id]), {
            "screening_notes": "Fictional integration approval.",
        }, format="json")
        self.assertEqual(approved.status_code, status.HTTP_200_OK, approved.data)
        self.assertEqual(approved.data["status"], Applicant.Status.APPROVED)
        converted = self.client.post(reverse("tenant-from-application"), {"application_id": application_id}, format="json")
        self.assertEqual(converted.status_code, status.HTTP_201_CREATED, converted.data)
        tenant_id = converted.data["id"]
        duplicate = self.client.post(reverse("tenant-from-application"), {"application_id": application_id}, format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)

        rejected_response = self.client.post(reverse("application-list"), {
            "listing": listing_id, "full_name": "Rejected E2E Applicant", "email": "rejected-e2e@example.test",
            "phone": "555-0151", "move_in_date": self.today.isoformat(),
        }, format="json")
        self.assertEqual(rejected_response.status_code, status.HTTP_201_CREATED, rejected_response.data)
        rejected_id = rejected_response.data["id"]
        self.client.post(reverse("application-review", args=[rejected_id]), {}, format="json")
        rejected = self.client.post(reverse("application-reject", args=[rejected_id]), {
            "screening_notes": "Does not meet fictional criteria.",
        }, format="json")
        self.assertEqual(rejected.status_code, status.HTTP_200_OK, rejected.data)
        self.assertEqual(self.client.post(reverse("tenant-from-application"), {"application_id": rejected_id}, format="json").status_code, status.HTTP_400_BAD_REQUEST)

        current_month_start = self.today.replace(day=1)
        first_month_number = current_month_start.month + 1
        first_year = current_month_start.year + (first_month_number - 1) // 12
        first_month = (first_month_number - 1) % 12 + 1
        month_start = date(first_year, first_month, 1)
        end_month_number = month_start.month + 2
        end_year = month_start.year + (end_month_number - 1) // 12
        end_month = (end_month_number - 1) % 12 + 1
        lease_end = date(end_year, end_month, calendar.monthrange(end_year, end_month)[1])
        # Simulate the effective date at the lease's first day so all three
        # calendar periods are full and occupancy/termination use one date.
        with patch("django.utils.timezone.localdate", return_value=month_start):
            lease_response = self.client.post(reverse("lease-list"), {
                "tenant": tenant_id, "unit": unit_id, "start_date": month_start.isoformat(),
                "end_date": lease_end.isoformat(), "monthly_rent": "300.00", "security_deposit": "300.00",
                "payment_due_day": 1, "contract_terms": "Fictional integration lease.",
            }, format="json")
        self.assertEqual(lease_response.status_code, status.HTTP_201_CREATED, lease_response.data)
        lease_id = lease_response.data["id"]
        self.assertEqual(lease_response.data["status"], Lease.Status.DRAFT)
        self.assertEqual(self.client.get(reverse("unit-detail", args=[unit_id])).data["status"], Unit.Status.AVAILABLE)
        with patch("django.utils.timezone.localdate", return_value=month_start):
            activation = self.client.post(reverse("lease-activate", args=[lease_id]), {}, format="json")
        self.assertEqual(activation.status_code, status.HTTP_200_OK, activation.data)
        self.assertEqual(self.client.get(reverse("unit-detail", args=[unit_id])).data["status"], Unit.Status.OCCUPIED)
        schedules = list(RentSchedule.objects.filter(lease_id=lease_id).order_by("period_start"))
        self.assertEqual(len(schedules), 3)
        self.assertEqual(sum((row.amount_due for row in schedules), Decimal("0.00")), Decimal("900.00"))
        self.assertEqual(Invoice.objects.filter(rent_schedule__lease_id=lease_id).count(), 3)
        deposit = Deposit.objects.get(lease_id=lease_id)
        self.assertEqual(deposit.lease.security_deposit, Decimal("300.00"))
        deposit_url = reverse("deposit-transactions", args=[deposit.pk])
        deposit_payment = self.client.post(deposit_url, {"transaction_type": "payment", "amount": "300.00"}, format="json")
        self.assertEqual(deposit_payment.status_code, status.HTTP_201_CREATED, deposit_payment.data)
        self.assertEqual(self.client.post(deposit_url, {"transaction_type": "payment", "amount": "0.01"}, format="json").status_code, status.HTTP_400_BAD_REQUEST)

        schedule = schedules[0]
        payment_url = reverse("rent-schedule-payments", args=[schedule.pk])
        payment = self.client.post(payment_url, {
            "amount": "200.00", "payment_date": self.today.isoformat(), "reference": "E2E-RENT-200",
        }, format="json")
        self.assertEqual(payment.status_code, status.HTTP_201_CREATED, payment.data)
        invoice = Invoice.objects.get(rent_schedule=schedule)
        invoice_detail = self.client.get(reverse("invoice-detail", args=[invoice.pk]))
        self.assertEqual(invoice_detail.data["total_paid"], "200.00")
        self.assertEqual(invoice_detail.data["outstanding_balance"], "100.00")
        receipt = Receipt.objects.get(rent_payment_id=payment.data["id"])
        self.assertEqual(receipt.payment_amount, Decimal("200.00"))
        self.assertTrue(self.client.get(reverse("invoice-pdf", args=[invoice.pk])).content.startswith(b"%PDF-"))
        self.assertTrue(self.client.get(reverse("receipt-pdf", args=[receipt.pk])).content.startswith(b"%PDF-"))
        pretermination_dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(pretermination_dashboard.data["rent"]["total_scheduled_rent"], Decimal("900.00"))
        self.assertEqual(pretermination_dashboard.data["rent"]["total_rent_payments"], Decimal("200.00"))
        self.assertEqual(pretermination_dashboard.data["rent"]["outstanding_rent"], Decimal("700.00"))
        self.assertEqual(pretermination_dashboard.data["deposits"]["required_amount"], Decimal("300.00"))
        self.assertEqual(pretermination_dashboard.data["deposits"]["total_received"], Decimal("300.00"))
        overpay = self.client.post(payment_url, {
            "amount": "100.01", "payment_date": self.today.isoformat(), "reference": "E2E-OVERPAY",
        }, format="json")
        self.assertEqual(overpay.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(RentPayment.objects.filter(schedule=schedule).count(), 1)
        self.assertEqual(Receipt.objects.filter(invoice=invoice).count(), 1)

        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.client.get(reverse("available-listing-list")).data["count"], 0)
        with patch("django.utils.timezone.localdate", return_value=month_start):
            maintenance_response = self.client.post(reverse("maintenance-request-list"), {
                "unit": unit_id, "lease": lease_id, "title": "E2E fictional repair",
                "description": "Repair a test fixture tap.", "category": MaintenanceRequest.Category.PLUMBING,
            }, format="json")
        self.assertEqual(maintenance_response.status_code, status.HTTP_201_CREATED, maintenance_response.data)
        maintenance_id = maintenance_response.data["id"]
        self.client.force_authenticate(self.manager)
        assigned = self.client.post(reverse("maintenance-request-assign", args=[maintenance_id]), {"assigned_to": self.manager.pk}, format="json")
        self.assertEqual(assigned.status_code, status.HTTP_200_OK, assigned.data)
        started = self.client.post(reverse("maintenance-request-start", args=[maintenance_id]), {}, format="json")
        self.assertEqual(started.status_code, status.HTTP_200_OK, started.data)
        completed = self.client.post(reverse("maintenance-request-complete", args=[maintenance_id]), {
            "resolution_notes": "Replaced the test tap washer.", "actual_cost": "45.00",
        }, format="json")
        self.assertEqual(completed.status_code, status.HTTP_200_OK, completed.data)
        self.assertEqual(MaintenanceUpdate.objects.filter(request_id=maintenance_id).count(), 4)
        self.assertEqual(self.client.get(reverse("unit-detail", args=[unit_id])).data["status"], Unit.Status.OCCUPIED)
        self.assertEqual(self.client.get(reverse("dashboard")).data["maintenance"]["by_status"][MaintenanceRequest.Status.COMPLETED], 1)
        self.assertEqual(self.client.get(reverse("maintenance-request-history", args=[maintenance_id])).data["count"], 4)

        self.client.force_authenticate(self.owner)
        alerts_before = self.client.get(reverse("renewal-alert-list"), {"days": 120})
        self.assertTrue(any(row["lease_id"] == lease_id for row in alerts_before.data["results"]))
        with patch("django.utils.timezone.localdate", return_value=month_start):
            termination = self.client.post(reverse("lease-terminate", args=[lease_id]), {}, format="json")
        self.assertEqual(termination.status_code, status.HTTP_200_OK, termination.data)
        self.assertEqual(termination.data["financial_reconciliation_required"], [])
        self.assertEqual(self.client.get(reverse("unit-detail", args=[unit_id])).data["status"], Unit.Status.AVAILABLE)
        future_schedules = [row for row in schedules if row.period_start > month_start]
        self.assertTrue(future_schedules)
        self.assertTrue(all(RentSchedule.objects.get(pk=row.pk).is_cancelled for row in future_schedules))
        self.assertEqual(RentPayment.objects.filter(schedule__lease_id=lease_id).count(), 1)
        self.assertEqual(Receipt.objects.filter(invoice__rent_schedule__lease_id=lease_id).count(), 1)
        self.assertFalse(any(row["lease_id"] == lease_id for row in self.client.get(reverse("renewal-alert-list"), {"days": 120}).data["results"]))

        settlement_url = reverse("deposit-transactions", args=[deposit.pk])
        deduction = self.client.post(settlement_url, {
            "transaction_type": "deduction", "amount": "50.00", "notes": "Fictional cleaning cost.",
        }, format="json")
        self.assertEqual(deduction.status_code, status.HTTP_201_CREATED, deduction.data)
        refund = self.client.post(settlement_url, {"transaction_type": "refund", "amount": "250.00"}, format="json")
        self.assertEqual(refund.status_code, status.HTTP_201_CREATED, refund.data)
        self.assertEqual(self.client.post(settlement_url, {"transaction_type": "refund", "amount": "0.01"}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        deposit_detail = self.client.get(reverse("deposit-detail", args=[deposit.pk]))
        self.assertEqual(deposit_detail.data["balance_held"], "0.00")
        self.assertEqual(deposit_detail.data["status"], Deposit.Status.SETTLED)

        report = self.client.get(reverse("occupancy-report-list"), {
            "start_date": self.today.isoformat(), "end_date": self.today.isoformat(), "property": property_id,
        })
        self.assertEqual(report.status_code, status.HTTP_200_OK, report.data)
        self.assertEqual(report.data["portfolio_summary"]["available_units"], 1)
        trend = self.client.get(reverse("occupancy-trends"), {
            "start_date": self.today.isoformat(), "end_date": self.today.isoformat(), "property": property_id,
        })
        self.assertEqual(trend.status_code, status.HTTP_200_OK, trend.data)
        export = self.client.get(reverse("occupancy-report-export"), {
            "start_date": self.today.isoformat(), "end_date": self.today.isoformat(), "property": property_id,
        })
        self.assertEqual(export.status_code, status.HTTP_200_OK)
        self.assertIn(b"Occupancy Rate (%)", export.content)


class TenantListingDiscoveryTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="browse-owner", password="test-pass")
        self.other_owner = User.objects.create_user(username="browse-other-owner", password="test-pass")
        self.manager = User.objects.create_user(username="browse-manager", password="test-pass")
        self.tenant_user = User.objects.create_user(
            username="browse-tenant", email="browse-tenant@example.test", password="test-pass",
        )
        self.owner.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.other_owner.groups.add(Group.objects.get_or_create(name="Owner")[0])
        self.manager.groups.add(Group.objects.get_or_create(name="Property Manager")[0])
        self.tenant_user.groups.add(Group.objects.get_or_create(name="Tenant")[0])
        self.today = timezone.localdate()
        self.url = reverse("available-listing-list")

    def make_listing(
        self, suffix, *, status=Listing.Status.PUBLISHED, unit_status=Unit.Status.AVAILABLE,
        active=True, unit_type=Unit.UnitType.APARTMENT, owner=None,
    ):
        owner = owner or self.owner
        property_obj = Property.objects.create(
            owner=owner, name=f"Browse Property {suffix}", address=f"{suffix} Example Road",
            city="Fictional City", is_active=active,
        )
        unit = Unit.objects.create(
            property=property_obj, unit_number=f"B-{suffix}", unit_type=unit_type,
            bedrooms=2, bathrooms=1, monthly_rent="1234.50", status=unit_status,
        )
        listing = Listing.objects.create(
            unit=unit, title=f"Browse Home {suffix}", description=f"Advertised details {suffix}",
            available_from=self.today, status=status, published_at=timezone.now() if status == Listing.Status.PUBLISHED else None,
            created_by=owner,
        )
        return listing, unit, property_obj

    def application_payload(self, listing):
        return {
            "listing": listing.pk, "full_name": "Browse Applicant", "email": "apply-browse@example.test",
            "phone": "555-0220", "move_in_date": self.today.isoformat(),
        }

    def test_tenant_sees_only_eligible_listings_and_only_advertised_fields(self):
        eligible, _, _ = self.make_listing("eligible")
        self.make_listing("draft", status=Listing.Status.DRAFT)
        self.make_listing("closed", status=Listing.Status.CLOSED)
        self.make_listing("occupied", unit_status=Unit.Status.OCCUPIED)
        self.make_listing("maintenance", unit_status=Unit.Status.MAINTENANCE)
        self.make_listing("inactive", active=False)

        self.client.force_authenticate(self.tenant_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["count"], 1)
        item = response.data["results"][0]
        self.assertEqual(item["id"], eligible.pk)
        self.assertEqual(set(item), {
            "id", "title", "description", "property_name", "city", "unit_number", "unit_type",
            "bedrooms", "bathrooms", "monthly_rent", "available_from",
        })
        for forbidden in ("owner", "manager", "created_by", "status", "published_at", "unit", "applicants"):
            self.assertNotIn(forbidden, item)

    def test_endpoint_requires_authenticated_tenant_and_management_listing_permissions_are_unchanged(self):
        listing, _, _ = self.make_listing("permissions")
        anonymous = self.client.get(self.url)
        self.assertIn(anonymous.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.tenant_user)
        self.assertEqual(self.client.get(reverse("listing-list")).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(reverse("listing-detail", args=[listing.pk]), {"title": "Changed"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(reverse("listing-detail", args=[listing.pk])).status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.owner)
        managed = self.client.get(reverse("listing-list"))
        self.assertEqual(managed.status_code, status.HTTP_200_OK)
        self.assertEqual(managed.data["count"], 1)
        self.client.force_authenticate(self.other_owner)
        self.assertEqual(self.client.get(reverse("listing-list")).data["count"], 0)

    def test_search_unit_type_filter_pagination_application_and_stale_eligibility(self):
        listings = [
            self.make_listing(f"page-{index:02d}", unit_type=(
                Unit.UnitType.HOUSE if index % 2 else Unit.UnitType.APARTMENT
            ))[0]
            for index in range(12)
        ]
        self.client.force_authenticate(self.tenant_user)
        first_page = self.client.get(self.url, {"page_size": 5})
        self.assertEqual(first_page.status_code, status.HTTP_200_OK, first_page.data)
        self.assertEqual(first_page.data["count"], 12)
        self.assertEqual(len(first_page.data["results"]), 5)
        self.assertIsNotNone(first_page.data["next"])
        second_page = self.client.get(self.url, {"page_size": 5, "page": 2})
        self.assertEqual(len(second_page.data["results"]), 5)
        apartment_page = self.client.get(self.url, {"unit_type": Unit.UnitType.APARTMENT})
        self.assertEqual(apartment_page.data["count"], 6)
        self.assertTrue(all(item["unit_type"] == Unit.UnitType.APARTMENT for item in apartment_page.data["results"]))
        searched = self.client.get(self.url, {"search": "page-03"})
        self.assertEqual(searched.data["count"], 1)
        self.assertEqual(searched.data["results"][0]["id"], listings[3].pk)
        invalid_filter = self.client.get(self.url, {"unit_type": "invalid"})
        self.assertEqual(invalid_filter.status_code, status.HTTP_400_BAD_REQUEST)

        stale_listing = listings[0]
        Unit.objects.filter(pk=stale_listing.unit_id).update(status=Unit.Status.OCCUPIED)
        stale_application = self.client.post(reverse("application-list"), self.application_payload(stale_listing), format="json")
        self.assertEqual(stale_application.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Applicant.objects.filter(listing=stale_listing).exists())

        eligible_listing = listings[1]
        application = self.client.post(reverse("application-list"), self.application_payload(eligible_listing), format="json")
        self.assertEqual(application.status_code, status.HTTP_201_CREATED, application.data)
        duplicate = self.client.post(reverse("application-list"), self.application_payload(eligible_listing), format="json")
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
