"""Отдельная временная БД и реальный HTTP-контракт. Запуск из backend."""
from datetime import timedelta
import secrets

from check_planning_postgres import temporary_app, TestClient


def check():
    with temporary_app() as app, TestClient(app) as c:
        from app.services.expiry import today
        user = c.post("/api/auth/register", json={
            "login": "dates" + secrets.token_hex(4), "password": secrets.token_urlsafe(16)
        }).raise_for_status().json()
        c.headers["Authorization"] = "Bearer " + user["token"]
        root = "/api/groups/" + str(user["groups"][0]["id"])
        bases = c.get("/api/catalog/bases").raise_for_status().json()
        assert len(bases) >= 6 and all(1 <= b["expires_in"] <= 3650 for b in bases)
        milk = next(b for b in bases if b["name"] == "Молоко")
        unit = next(u["id"] for u in c.get("/api/units").json() if u["name"] == "мл")
        place = next(p["id"] for p in c.get("/api/places").json() if p["name"] == "Холодильник")
        data = dict(name="Молоко 3,2%", category="Молочные", unit_id=unit, quantity=400,
                    storage_place_id=place, best_before=None, purchased_at="2024-02-28")
        lot = c.post(root + "/products", json=data).raise_for_status().json()
        assert lot["base_product_id"] == milk["id"] and lot["best_before"] is None
        assert lot["estimated_best_before"] == "2024-03-02"
        del data["purchased_at"]
        edit = root + "/products/" + str(lot["id"])
        assert c.patch(edit, json=data).raise_for_status().json()["estimated_best_before"] == "2024-03-02"
        exact = c.patch(edit, json=dict(data, best_before="2024-03-01")).raise_for_status().json()
        assert exact["best_before"] == "2024-03-01" and exact["estimated_best_before"] is None
        c.post(root + "/products/import", json=dict(operation_id=secrets.token_hex(12),
               items=[data])).raise_for_status()
        order = c.post(root + "/purchases", json={k:data[k] for k in (
            "name", "category", "unit_id", "quantity")}).raise_for_status().json()
        assert order["expires_in"] == milk["expires_in"]
        c.post(root + "/purchase/checkout", json={"items":[dict(id=order["id"], quantity=400,
               storage_place_id=place, best_before=None)]}).raise_for_status()
        lots = c.get(root + "/products").raise_for_status().json()
        expected = (today() + timedelta(days=milk["expires_in"])).isoformat()
        # Две одинаковые партии объединяются в карточку по 800 мл.
        assert sum(r["remaining"] for r in lots
                   if r["estimated_best_before"] == expected and not r["best_before"]) == 800
        assert sum(r["remaining"] for r in lots if r["best_before"] == "2024-03-01") == 400
        print("OK: migration round trip, bases, variant, edits, receipt, checkout, persisted estimates")


if __name__ == "__main__":
    check()
