"""
Tests for restocking API endpoints (recommendations and submitted orders).
"""
from datetime import date, timedelta

import pytest

# Expected order of recommendations on the sample data: increasing trends first,
# then stable, then decreasing; each group by decreasing shortfall.
EXPECTED_PRIORITY = ["FLT-405", "GSK-203", "WDG-001", "SNR-420", "CTL-330", "VLV-506", "MTR-304"]
FULL_RESTOCK_COST = 40577.0


class TestDemandEnrichment:
    """Demand forecasts must expose the supplier data used by restocking."""

    def test_demand_forecasts_have_supplier_fields(self, client):
        """Test that every forecast carries cost, stock, supplier and lead time."""
        response = client.get("/api/demand")
        assert response.status_code == 200

        for forecast in response.json():
            assert isinstance(forecast["unit_cost"], (int, float))
            assert forecast["unit_cost"] > 0
            assert isinstance(forecast["current_stock"], int)
            assert forecast["current_stock"] >= 0
            assert isinstance(forecast["supplier_name"], str)
            assert isinstance(forecast["lead_time_days"], int)
            assert forecast["lead_time_days"] > 0


class TestRestockRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_recommendation_structure(self, client):
        """Test the response structure."""
        response = client.get("/api/restocking/recommendations?budget=10000")
        assert response.status_code == 200

        data = response.json()
        for key in ("budget", "total_cost", "remaining_budget", "full_restock_cost", "lines"):
            assert key in data
        assert isinstance(data["lines"], list)
        assert len(data["lines"]) > 0

        line = data["lines"][0]
        for key in ("item_sku", "item_name", "trend", "shortfall", "quantity", "unit_cost",
                    "line_total", "supplier_name", "lead_time_days", "is_partial"):
            assert key in line

    def test_zero_budget_recommends_nothing(self, client):
        """Test that a zero budget returns no lines but still reports the full cost."""
        response = client.get("/api/restocking/recommendations?budget=0")
        assert response.status_code == 200

        data = response.json()
        assert data["lines"] == []
        assert data["total_cost"] == 0
        assert data["remaining_budget"] == 0
        assert abs(data["full_restock_cost"] - FULL_RESTOCK_COST) < 0.01

    def test_cost_never_exceeds_budget(self, client):
        """Test that the plan fits the budget for a range of budgets."""
        for budget in (1, 50, 1000, 5000, 6000, 8545, 12345.67, 30000, 100000):
            data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
            assert data["total_cost"] <= budget + 0.01
            assert abs(data["remaining_budget"] - (budget - data["total_cost"])) < 0.01
            line_sum = sum(line["line_total"] for line in data["lines"])
            assert abs(data["total_cost"] - line_sum) < 0.01

    def test_total_cost_grows_with_budget(self, client):
        """Test that a bigger budget never lowers the spent amount."""
        budgets = [0, 1000, 5000, 6000, 8545, 20000, 40577, 100000]
        costs = [client.get(f"/api/restocking/recommendations?budget={b}").json()["total_cost"]
                 for b in budgets]
        assert costs == sorted(costs)

    def test_large_budget_covers_every_need_in_priority_order(self, client):
        """Test that a large budget restocks every item, in priority order."""
        data = client.get("/api/restocking/recommendations?budget=100000").json()

        assert [line["item_sku"] for line in data["lines"]] == EXPECTED_PRIORITY
        assert all(not line["is_partial"] for line in data["lines"])
        assert abs(data["total_cost"] - FULL_RESTOCK_COST) < 0.01
        assert abs(data["remaining_budget"] - (100000 - FULL_RESTOCK_COST)) < 0.01

    def test_items_without_need_are_excluded(self, client):
        """Test that items whose stock covers the forecast are not recommended."""
        data = client.get("/api/restocking/recommendations?budget=100000").json()
        skus = {line["item_sku"] for line in data["lines"]}

        assert "BRG-102" not in skus
        assert "PSU-501" not in skus

    def test_quantity_equals_shortfall_for_full_lines(self, client):
        """Test that full lines restock exactly forecast minus stock."""
        forecasts = {f["item_sku"]: f for f in client.get("/api/demand").json()}
        data = client.get("/api/restocking/recommendations?budget=100000").json()

        for line in data["lines"]:
            forecast = forecasts[line["item_sku"]]
            expected = forecast["forecasted_demand"] - forecast["current_stock"]
            assert line["shortfall"] == expected
            assert line["quantity"] == expected
            assert abs(line["line_total"] - expected * forecast["unit_cost"]) < 0.01

    def test_first_line_that_does_not_fit_is_partial(self, client):
        """Test that the first unaffordable line is reduced and the plan stops."""
        data = client.get("/api/restocking/recommendations?budget=5000").json()

        assert len(data["lines"]) == 1
        line = data["lines"][0]
        assert line["item_sku"] == "FLT-405"
        assert line["is_partial"] is True
        assert line["quantity"] == 543  # floor(5000 / 9.20)
        assert line["quantity"] < line["shortfall"]

    def test_full_line_then_partial_line(self, client):
        """Test a full line followed by a partial one."""
        data = client.get("/api/restocking/recommendations?budget=6000").json()

        assert [line["item_sku"] for line in data["lines"]] == ["FLT-405", "GSK-203"]
        assert data["lines"][0]["is_partial"] is False
        assert data["lines"][1]["is_partial"] is True
        assert data["lines"][1]["quantity"] == 2  # floor(20 / 6.75)

    def test_exact_budget_gives_full_lines_without_partial(self, client):
        """Test that a budget matching two lines exactly leaves no partial line."""
        data = client.get("/api/restocking/recommendations?budget=8545").json()

        assert [line["item_sku"] for line in data["lines"]] == ["FLT-405", "GSK-203"]
        assert all(not line["is_partial"] for line in data["lines"])
        assert data["remaining_budget"] == 0

    def test_budget_below_one_unit_returns_no_lines(self, client):
        """Test that a budget too small for a single unit returns nothing."""
        data = client.get("/api/restocking/recommendations?budget=5").json()
        assert data["lines"] == []

    def test_negative_budget_rejected(self, client):
        """Test that a negative budget is a validation error."""
        response = client.get("/api/restocking/recommendations?budget=-1")
        assert response.status_code == 422

    def test_missing_budget_rejected(self, client):
        """Test that the budget parameter is required."""
        response = client.get("/api/restocking/recommendations")
        assert response.status_code == 422

    def test_recommendations_do_not_mutate_demand_data(self, client):
        """Test that computing a plan leaves the demand forecasts unchanged."""
        before = client.get("/api/demand").json()
        client.get("/api/restocking/recommendations?budget=20000")
        assert client.get("/api/demand").json() == before


class TestRestockOrders:
    """Test suite for POST and GET /api/restocking/orders."""

    def test_list_is_empty_initially(self, client):
        """Test that no order exists before any submission."""
        response = client.get("/api/restocking/orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_order(self, client):
        """Test submitting a valid order."""
        payload = {"items": [{"item_sku": "WDG-001", "quantity": 10},
                             {"item_sku": "CTL-330", "quantity": 1}]}
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert order["id"] == "RST-0001"
        assert order["status"] == "Submitted"
        assert len(order["lines"]) == 2
        assert abs(order["total_cost"] - (10 * 18.5 + 148.0)) < 0.01

    def test_lead_time_is_the_longest_line_lead_time(self, client):
        """Test that the order lead time is the max of its lines and sets the delivery date."""
        payload = {"items": [{"item_sku": "WDG-001", "quantity": 10},   # 14 days
                             {"item_sku": "CTL-330", "quantity": 1}]}   # 18 days
        order = client.post("/api/restocking/orders", json=payload).json()

        assert order["lead_time_days"] == 18
        expected = (date.today() + timedelta(days=18)).isoformat()
        assert order["expected_delivery"] == expected

    def test_costs_are_computed_server_side(self, client):
        """Test that client-provided prices are ignored."""
        payload = {"items": [{"item_sku": "GSK-203", "quantity": 100, "unit_cost": 0.01}]}
        order = client.post("/api/restocking/orders", json=payload).json()

        assert order["lines"][0]["unit_cost"] == 6.75
        assert abs(order["total_cost"] - 675.0) < 0.01

    def test_order_from_recommendation(self, client):
        """Test placing the order suggested by a recommendation."""
        reco = client.get("/api/restocking/recommendations?budget=15000").json()
        payload = {
            "items": [{"item_sku": l["item_sku"], "quantity": l["quantity"]} for l in reco["lines"]],
            "budget": 15000,
        }
        response = client.post("/api/restocking/orders", json=payload)

        assert response.status_code == 201
        assert abs(response.json()["total_cost"] - reco["total_cost"]) < 0.01

    def test_submitted_orders_are_listed_most_recent_first(self, client):
        """Test that GET returns submitted orders, newest first."""
        client.post("/api/restocking/orders", json={"items": [{"item_sku": "WDG-001", "quantity": 1}]})
        client.post("/api/restocking/orders", json={"items": [{"item_sku": "GSK-203", "quantity": 1}]})

        data = client.get("/api/restocking/orders").json()
        assert [o["id"] for o in data] == ["RST-0002", "RST-0001"]

    def test_empty_order_rejected(self, client):
        """Test that an order without lines is a validation error."""
        response = client.post("/api/restocking/orders", json={"items": []})
        assert response.status_code == 422

    @pytest.mark.parametrize("quantity", [0, -5])
    def test_non_positive_quantity_rejected(self, client, quantity):
        """Test that zero or negative quantities are validation errors."""
        payload = {"items": [{"item_sku": "WDG-001", "quantity": quantity}]}
        assert client.post("/api/restocking/orders", json=payload).status_code == 422

    def test_unknown_sku_returns_404(self, client):
        """Test that an unknown SKU is reported as not found."""
        payload = {"items": [{"item_sku": "NOPE-999", "quantity": 1}]}
        response = client.post("/api/restocking/orders", json=payload)

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_quantity_above_shortfall_rejected(self, client):
        """Test that an order cannot exceed the shortfall of an item."""
        payload = {"items": [{"item_sku": "WDG-001", "quantity": 331}]}  # shortfall is 330
        response = client.post("/api/restocking/orders", json=payload)

        assert response.status_code == 400
        assert "shortfall" in response.json()["detail"].lower()
        assert client.get("/api/restocking/orders").json() == []

    def test_quantity_equal_to_shortfall_accepted(self, client):
        """Test that ordering exactly the shortfall is allowed."""
        payload = {"items": [{"item_sku": "WDG-001", "quantity": 330}]}
        assert client.post("/api/restocking/orders", json=payload).status_code == 201

    @pytest.mark.parametrize("sku", ["PSU-501", "BRG-102"])
    def test_item_without_need_rejected(self, client, sku):
        """Test that items whose stock already covers the forecast cannot be ordered."""
        payload = {"items": [{"item_sku": sku, "quantity": 1}]}
        response = client.post("/api/restocking/orders", json=payload)

        assert response.status_code == 400
        assert "does not need restocking" in response.json()["detail"]

    def test_huge_budget_rejected(self, client):
        """Test that absurd budgets (including infinity) are validation errors."""
        assert client.get("/api/restocking/recommendations?budget=1e12").status_code == 422
        assert client.get("/api/restocking/recommendations?budget=inf").status_code == 422
        payload = {"items": [{"item_sku": "WDG-001", "quantity": 1}], "budget": 1e12}
        assert client.post("/api/restocking/orders", json=payload).status_code == 422

    def test_duplicate_sku_rejected(self, client):
        """Test that the same SKU cannot appear twice in an order."""
        payload = {"items": [{"item_sku": "WDG-001", "quantity": 1},
                             {"item_sku": "WDG-001", "quantity": 2}]}
        assert client.post("/api/restocking/orders", json=payload).status_code == 400

    def test_order_over_budget_rejected_and_not_stored(self, client):
        """Test that an order above the stated budget is refused and not saved."""
        payload = {"items": [{"item_sku": "MTR-304", "quantity": 25}], "budget": 100}
        response = client.post("/api/restocking/orders", json=payload)

        assert response.status_code == 400
        assert client.get("/api/restocking/orders").json() == []

    def test_submitted_orders_do_not_alter_customer_orders(self, client):
        """Test that restocking orders stay out of the customer orders and dashboard."""
        orders_before = client.get("/api/orders").json()
        dashboard_before = client.get("/api/dashboard/summary").json()

        client.post("/api/restocking/orders", json={"items": [{"item_sku": "WDG-001", "quantity": 5}]})

        assert client.get("/api/orders").json() == orders_before
        assert client.get("/api/dashboard/summary").json() == dashboard_before
