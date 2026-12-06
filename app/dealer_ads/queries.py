"""Watchlist for Instagram dealer-ad monitoring (v1: pickups, Brazil-wide).

One entry per model. `terms` is the keyword list sent to the Ad Library
actor for that model — one run per entry. Terms use the full "Brand Model"
phrase: the Ad Library keyword search matches ad text, and a bare model
name is too noisy ("Toro" is also a bull, "Strada" is a street, "Montana"
is a US state, "Ranger" and "S10" match everything). The actor charges
per ad returned, so precise terms also keep the bill down.

There is no per-dealer list: the repo only has brand-level dealer counts
(data/dealer_network.csv), so monitoring is by brand/model across Brazil
and the advertiser (dealer name + page) comes back inside each ad.

To add a model, append one entry. To watch a specific dealership instead,
add its Facebook Page ID to `page_ids` (a future collector input — the
actor accepts page IDs as well as keywords).
"""
from __future__ import annotations

PICKUP_QUERIES = [
    {"brand": "Fiat", "model": "Titano", "terms": ["Fiat Titano"]},
    {"brand": "Fiat", "model": "Toro", "terms": ["Fiat Toro"]},
    {"brand": "Fiat", "model": "Strada", "terms": ["Fiat Strada"]},
    {"brand": "Chevrolet", "model": "Montana", "terms": ["Chevrolet Montana"]},
    {"brand": "Chevrolet", "model": "S10", "terms": ["Chevrolet S10"]},
    {"brand": "Toyota", "model": "Hilux", "terms": ["Toyota Hilux"]},
    {"brand": "Ford", "model": "Ranger", "terms": ["Ford Ranger"]},
    {"brand": "Volkswagen", "model": "Saveiro", "terms": ["Volkswagen Saveiro"]},
    {"brand": "Volkswagen", "model": "Amarok", "terms": ["Volkswagen Amarok"]},
    {"brand": "Renault", "model": "Oroch", "terms": ["Renault Oroch"]},
    {"brand": "Nissan", "model": "Frontier", "terms": ["Nissan Frontier"]},
    {"brand": "Mitsubishi", "model": "Triton", "terms": ["Mitsubishi Triton"]},
]

DEFAULT_QUERIES = PICKUP_QUERIES
