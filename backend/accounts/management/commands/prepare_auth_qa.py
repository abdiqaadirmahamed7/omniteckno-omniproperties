import os
import secrets
import subprocess
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import BaseCommand, CommandError
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.qa_security import protect_private_file

from properties.models import (
    Applicant,
    Deposit,
    Lease,
    Listing,
    MaintenanceRequest,
    Property,
    RentSchedule,
    Tenant,
    Unit,
)


class Command(BaseCommand):
    help = "Create isolated fictional role accounts and two-property authorization fixtures."

    target_users = (
        "qa_admin", "qa_owner_a", "qa_owner_b", "qa_manager_a",
        "qa_manager_b", "qa_tenant_a", "qa_tenant_b",
    )
    role_names = ("Owner", "Property Manager", "Tenant")

    @transaction.atomic
    def handle(self, *args, **options):
        database_name = settings.DATABASES["default"]["NAME"]
        expected_database = os.environ.get("QA_DATABASE_NAME")
        protected_database = os.environ.get("QA_PROTECTED_DATABASE_NAME")
        if not expected_database or database_name != expected_database:
            raise CommandError("Refusing to seed: selected database does not match QA_DATABASE_NAME.")
        if database_name == protected_database:
            raise CommandError("Refusing to seed: selected database is marked as the protected development database.")

        User = get_user_model()
        if User.objects.exists() or Property.objects.exists() or Unit.objects.exists():
            raise CommandError("Refusing to seed: the selected QA database is not empty.")

        passwords = {username: secrets.token_urlsafe(24) for username in self.target_users}
        users = {}
        for username in self.target_users:
            user = User(username=username, email=f"{username}@example.test")
            validate_password(passwords[username], user=user)
            if username == "qa_admin":
                user = User.objects.create_superuser(
                    username=username, email=user.email, password=passwords[username],
                )
            else:
                user = User.objects.create_user(
                    username=username, email=user.email, password=passwords[username],
                )
            users[username] = user

        groups = {name: Group.objects.get_or_create(name=name)[0] for name in self.role_names}
        users["qa_owner_a"].groups.add(groups["Owner"])
        users["qa_owner_b"].groups.add(groups["Owner"])
        users["qa_manager_a"].groups.add(groups["Property Manager"])
        users["qa_manager_b"].groups.add(groups["Property Manager"])
        users["qa_tenant_a"].groups.add(groups["Tenant"])
        users["qa_tenant_b"].groups.add(groups["Tenant"])

        today = timezone.localdate()
        fixtures = []
        for suffix, owner_name, manager_name, tenant_name, city, rent in (
            ("A", "qa_owner_a", "qa_manager_a", "qa_tenant_a", "Fictional Cedar Bay", "1250.00"),
            ("B", "qa_owner_b", "qa_manager_b", "qa_tenant_b", "Fictional Maple Harbor", "975.00"),
        ):
            owner = users[owner_name]
            manager = users[manager_name]
            tenant_user = users[tenant_name]
            property_obj = Property.objects.create(
                owner=owner,
                manager=manager,
                name=f"QA Fictional Property {suffix}",
                address=f"{10 if suffix == 'A' else 20} Example Way",
                city=city,
                description="Disposable authorization test fixture.",
            )
            unit = Unit.objects.create(
                property=property_obj,
                unit_number=f"QA-{suffix}-101",
                unit_type=Unit.UnitType.APARTMENT,
                bedrooms=2,
                bathrooms=1,
                monthly_rent=Decimal(rent),
                description="Fictional QA unit.",
            )
            listing = Listing.objects.create(
                unit=unit,
                title=f"QA Rental Listing {suffix}",
                description="Fictional published listing for authorization checks.",
                available_from=today,
                status=Listing.Status.PUBLISHED,
                published_at=timezone.now(),
                created_by=owner,
            )
            application = Applicant.objects.create(
                listing=listing,
                user=tenant_user,
                full_name=f"QA Tenant {suffix}",
                email=f"{tenant_name}@example.test",
                phone=f"555-010{1 if suffix == 'A' else 2}",
                move_in_date=today,
                message="Fictional authorization test application.",
                status=Applicant.Status.APPROVED,
                screening_notes="Approved for the isolated QA environment.",
                reviewed_by=owner,
                reviewed_at=timezone.now(),
            )
            tenant = Tenant.objects.create(
                user=tenant_user,
                application=application,
                full_name=application.full_name,
                email=application.email,
                phone=application.phone,
            )

            client = APIClient()
            client.force_authenticate(user=owner)
            lease_response = client.post(
                "/api/v1/leases/",
                {
                    "tenant": tenant.pk,
                    "unit": unit.pk,
                    "start_date": today.isoformat(),
                    "end_date": (today + timedelta(days=90)).isoformat(),
                    "monthly_rent": rent,
                    "security_deposit": "300.00",
                    "payment_due_day": min(today.day, 28),
                    "contract_terms": "Fictional disposable QA lease.",
                },
                format="json",
                HTTP_HOST="localhost",
            )
            self._expect(lease_response, 201, "lease creation")
            lease_id = lease_response.data["id"]
            activation_response = client.post(
                f"/api/v1/leases/{lease_id}/activate/", {}, format="json", HTTP_HOST="localhost",
            )
            self._expect(activation_response, 200, "lease activation")
            lease = Lease.objects.get(pk=lease_id)
            schedule = RentSchedule.objects.filter(lease=lease).order_by("period_start", "pk").first()
            if not schedule:
                raise CommandError("Lease activation did not create a rent schedule.")

            payment_amount = min(schedule.amount_due, Decimal("100.00"))
            payment_response = client.post(
                f"/api/v1/rent-schedules/{schedule.pk}/payments/",
                {
                    "amount": str(payment_amount),
                    "payment_date": today.isoformat(),
                    "reference": f"QA-RENT-{suffix}",
                    "notes": "Fictional QA payment fixture.",
                },
                format="json",
                HTTP_HOST="localhost",
            )
            self._expect(payment_response, 201, "rent payment")

            deposit = Deposit.objects.get(lease=lease)
            deposit_response = client.post(
                f"/api/v1/deposits/{deposit.pk}/transactions/",
                {
                    "transaction_type": "payment",
                    "amount": "100.00",
                    "reference": f"QA-DEPOSIT-{suffix}",
                    "notes": "Fictional QA deposit payment.",
                },
                format="json",
                HTTP_HOST="localhost",
            )
            self._expect(deposit_response, 201, "deposit payment")

            client.force_authenticate(user=tenant_user)
            maintenance_response = client.post(
                "/api/v1/maintenance-requests/",
                {
                    "unit": unit.pk,
                    "lease": lease.pk,
                    "title": f"QA maintenance request {suffix}",
                    "description": "Fictional request to test tenant ownership and history scope.",
                    "category": MaintenanceRequest.Category.OTHER,
                },
                format="json",
                HTTP_HOST="localhost",
            )
            self._expect(maintenance_response, 201, "tenant maintenance request")
            fixtures.append((property_obj.pk, unit.pk, listing.pk, application.pk, tenant.pk, lease.pk))

        credentials_path = Path(settings.BASE_DIR).parent / ".qa-credentials.txt"
        try:
            with credentials_path.open("x", encoding="utf-8") as credential_file:
                credential_file.write(
                    "Temporary disposable QA credentials. Keep this file private and delete it when finished.\n"
                    + "\n".join(f"{username}={passwords[username]}" for username in self.target_users)
                    + "\n"
                )
            protect_private_file(credentials_path)
        except FileExistsError as exc:
            raise CommandError(
                "The QA credentials file already exists; refusing to overwrite it."
            ) from exc
        except (OSError, subprocess.CalledProcessError) as exc:
            credentials_path.unlink(missing_ok=True)
            raise CommandError(
                "Could not securely protect the QA credentials file; it was removed."
            ) from exc

        self.stdout.write(self.style.SUCCESS(
            f"Prepared {len(users)} fictional QA accounts, 2 properties, and {len(fixtures)} full tenant/lease/finance/maintenance fixtures."
        ))
        self.stdout.write(f"Temporary credentials were written to {credentials_path.name}; their values were not displayed.")

    @staticmethod
    def _expect(response, expected_status, operation):
        if response.status_code != expected_status:
            raise CommandError(f"QA fixture {operation} failed with HTTP {response.status_code}; no response payload was printed.")
