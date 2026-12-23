from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Deposit, Lease


@receiver(post_save, sender=Lease)
def create_lease_deposit(sender, instance, created, **kwargs):
    if created:
        Deposit.objects.get_or_create(lease=instance)
