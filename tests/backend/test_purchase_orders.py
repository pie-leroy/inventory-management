"""
Tests for the purchase order API endpoints (created from the dashboard backlog).
"""
import pytest

BACKLOG_ITEM_ID = "1"


def po_payload(**overrides):
    payload = {
        "backlog_item_id": BACKLOG_ITEM_ID,
        "supplier_name": "Acme Supply",
        "quantity": 350,
        "unit_cost": 12.5,
        "expected_delivery_date": "2025-11-15",
        "notes": "Rush order",
    }
    payload.update(overrides)
    return payload


class TestCreatePurchaseOrder:
    """Test suite for POST /api/purchase-orders."""

    def test_create_purchase_order(self, client):
        """Test creating a purchase order returns it as pending."""
        response = client.post("/api/purchase-orders", json=po_payload())
        assert response.status_code == 201

        po = response.json()
        assert po["id"].startswith("PO-")
        assert po["backlog_item_id"] == BACKLOG_ITEM_ID
        assert po["supplier_name"] == "Acme Supply"
        assert po["quantity"] == 350
        assert po["unit_cost"] == 12.5
        assert po["expected_delivery_date"] == "2025-11-15"
        assert po["status"] == "pending"
        assert po["created_date"]
        assert po["notes"] == "Rush order"

    def test_notes_are_optional(self, client):
        """Test that notes can be omitted."""
        payload = po_payload()
        del payload["notes"]
        response = client.post("/api/purchase-orders", json=payload)
        assert response.status_code == 201
        assert response.json()["notes"] is None

    def test_unknown_backlog_item(self, client):
        """Test that an unknown backlog item returns 404."""
        response = client.post("/api/purchase-orders", json=po_payload(backlog_item_id="9999"))
        assert response.status_code == 404

    def test_duplicate_purchase_order(self, client):
        """Test that a backlog item cannot get a second purchase order."""
        assert client.post("/api/purchase-orders", json=po_payload()).status_code == 201
        response = client.post("/api/purchase-orders", json=po_payload())
        assert response.status_code == 409

    @pytest.mark.parametrize("overrides", [
        {"supplier_name": ""},
        {"supplier_name": "   "},
        {"quantity": 0},
        {"quantity": -5},
        {"unit_cost": -1},
        {"unit_cost": 1e12},
        {"expected_delivery_date": "soon"},
        {"expected_delivery_date": "2025-13-45"},
        {"notes": "x" * 501},
    ])
    def test_validation(self, client, overrides):
        """Test that invalid payloads are rejected."""
        response = client.post("/api/purchase-orders", json=po_payload(**overrides))
        assert response.status_code == 422


class TestGetPurchaseOrder:
    """Test suite for GET /api/purchase-orders/{backlog_item_id}."""

    def test_get_purchase_order(self, client):
        """Test fetching the purchase order of a backlog item."""
        created = client.post("/api/purchase-orders", json=po_payload()).json()

        response = client.get(f"/api/purchase-orders/{BACKLOG_ITEM_ID}")
        assert response.status_code == 200
        assert response.json() == created

    def test_get_missing_purchase_order(self, client):
        """Test that a backlog item without purchase order returns 404."""
        assert client.get(f"/api/purchase-orders/{BACKLOG_ITEM_ID}").status_code == 404


class TestBacklogPurchaseOrderFlag:
    """The backlog exposes whether (and which) purchase order covers each item."""

    def test_backlog_without_purchase_order(self, client):
        """Test that items start without purchase order."""
        for item in client.get("/api/backlog").json():
            assert item["has_purchase_order"] is False
            assert item["purchase_order_id"] is None

    def test_backlog_reflects_created_purchase_order(self, client):
        """Test that the backlog item links to its new purchase order."""
        po = client.post("/api/purchase-orders", json=po_payload()).json()

        items = {item["id"]: item for item in client.get("/api/backlog").json()}
        assert items[BACKLOG_ITEM_ID]["has_purchase_order"] is True
        assert items[BACKLOG_ITEM_ID]["purchase_order_id"] == po["id"]
        assert items["2"]["has_purchase_order"] is False
