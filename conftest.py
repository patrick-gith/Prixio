"""Fixtures pytest partagées — à la racine, chargées par tous les tests."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from CatalogApp.models import Product
from PricingApp.models import BatchJob, PricePoint, Source, Watchlist


@pytest.fixture
def user(db):
    User = get_user_model()
    return User.objects.create_user(
        username="testuser", email="test@example.com", password="testpass123",
    )


@pytest.fixture
def user_client(client, user):
    client.login(username="testuser", password="testpass123")
    return client


@pytest.fixture
def book(db):
    """Un Product de type 'book' avec un ISBN valide (GoogleBooksAdapter-friendly)."""
    return Product.objects.create(
        canonical_type=Product.TYPE_BOOK,
        primary_id="9782070408504",
        title="Le Petit Prince",
        brand="Gallimard",
        attributes={"isbn": "9782070408504"},
    )


@pytest.fixture
def source(db):
    return Source.objects.create(
        name="Amazon FR", adapter_key="amazon", region="FR", currency="EUR",
    )


@pytest.fixture
def watchlist(db, user, book):
    return Watchlist.objects.create(user=user, product=book)


@pytest.fixture
def job(db, user):
    return BatchJob.objects.create(
        user=user,
        original_file="batch/test.csv",
        original_name="test.csv",
        original_format="csv",
    )


@pytest.fixture
def price_history_factory(db, book):
    """Crée N PricePoints pour `book`, espacés régulièrement sur `start_days_ago` jours.

    Contourne `PricePoint.captured_at.auto_now_add=True` via `.update()` post-création.
    """
    def _factory(prices, start_days_ago=180, currency="EUR", region="FR"):
        src, _ = Source.objects.get_or_create(
            adapter_key="history", region=region,
            defaults={"name": "History", "currency": currency},
        )
        now = timezone.now()
        n = max(len(prices), 1)
        interval_days = start_days_ago / max(n - 1, 1)

        points = []
        for i, price in enumerate(prices):
            days_ago = start_days_ago - i * interval_days
            pp = PricePoint.objects.create(
                product=book,
                source=src,
                price_local=Decimal(str(price)),
                currency=currency,
            )
            # auto_now_add ignore captured_at au create() → on force après
            PricePoint.objects.filter(pk=pp.pk).update(
                captured_at=now - timedelta(days=days_ago),
            )
            points.append(pp)
        return points
    return _factory
