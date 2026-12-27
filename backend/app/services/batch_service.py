from dataclasses import dataclass

from app.core.config import get_settings
from app.models.order import Order, OrderStatus
from app.models.restaurant import Restaurant
from app.services.tracking_service import haversine_km


@dataclass
class BatchEvaluation:
    compatible: bool
    pickup_distance_km: float
    best_sequence: str
    batched_distance_km: float
    detour_km: float
    reason: str


def _route_distance(start: tuple[float, float], points: list[tuple[float, float]]) -> float:
    total = 0.0
    cur = start
    for pt in points:
        total += haversine_km(cur[0], cur[1], pt[0], pt[1])
        cur = pt
    return total


def evaluate_batch_compatibility(
    rider_pos: tuple[float, float] | None,
    existing_order: Order,
    existing_restaurant: Restaurant,
    new_order: Order,
    new_restaurant: Restaurant,
) -> BatchEvaluation:
    """
    Evaluate whether `new_order` can be safely batched onto a rider currently carrying `existing_order`.
    Enforces pickup-before-delivery for every order and compares all valid sequences.
    """
    settings = get_settings()
    p1 = (existing_restaurant.lat, existing_restaurant.lng)
    d1 = (existing_order.delivery_lat, existing_order.delivery_lng)
    p2 = (new_restaurant.lat, new_restaurant.lng)
    d2 = (new_order.delivery_lat, new_order.delivery_lng)
    start = rider_pos if rider_pos is not None else p1

    pickup_dist = haversine_km(p1[0], p1[1], p2[0], p2[1])
    if pickup_dist > settings.BATCH_MAX_PICKUP_DISTANCE_KM:
        return BatchEvaluation(
            compatible=False,
            pickup_distance_km=round(pickup_dist, 3),
            best_sequence="NONE",
            batched_distance_km=0.0,
            detour_km=round(pickup_dist, 3),
            reason="PICKUP_TOO_FAR",
        )

    new_direct_km = haversine_km(p2[0], p2[1], d2[0], d2[1])
    if existing_order.status == OrderStatus.PICKED_UP:
        existing_remaining_km = haversine_km(start[0], start[1], d1[0], d1[1])
        candidates: list[tuple[str, list[tuple[float, float]]]] = [
            ("P2->D1->D2", [p2, d1, d2]),
            ("P2->D2->D1", [p2, d2, d1]),
            ("D1->P2->D2", [d1, p2, d2]),
        ]
    else:
        existing_remaining_km = haversine_km(start[0], start[1], p1[0], p1[1]) + haversine_km(p1[0], p1[1], d1[0], d1[1])
        candidates = [
            ("P1->P2->D1->D2", [p1, p2, d1, d2]),
            ("P1->P2->D2->D1", [p1, p2, d2, d1]),
            ("P2->P1->D1->D2", [p2, p1, d1, d2]),
            ("P2->P1->D2->D1", [p2, p1, d2, d1]),
            ("P1->D1->P2->D2", [p1, d1, p2, d2]),
        ]

    best_seq = ""
    best_dist = float("inf")
    for label, pts in candidates:
        dist = _route_distance(start, pts)
        if dist < best_dist:
            best_dist = dist
            best_seq = label

    detour_km = best_dist - (existing_remaining_km + new_direct_km)
    compatible = detour_km <= settings.BATCH_MAX_DETOUR_KM
    return BatchEvaluation(
        compatible=compatible,
        pickup_distance_km=round(pickup_dist, 3),
        best_sequence=best_seq,
        batched_distance_km=round(best_dist, 3),
        detour_km=round(detour_km, 3),
        reason="COMPATIBLE" if compatible else "EXCESSIVE_DETOUR",
    )
