import itertools
import math
import threading
from datetime import date, datetime, timedelta

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator
from mock_data import inventory_items, orders, demand_forecasts, backlog_items, spending_summary, monthly_spending, category_spending, recent_transactions, purchase_orders, submitted_restock_orders, tasks

app = FastAPI(title="Factory Inventory Management System")

# Quarter mapping for date filtering
QUARTER_MAP = {
    'Q1-2025': ['2025-01', '2025-02', '2025-03'],
    'Q2-2025': ['2025-04', '2025-05', '2025-06'],
    'Q3-2025': ['2025-07', '2025-08', '2025-09'],
    'Q4-2025': ['2025-10', '2025-11', '2025-12']
}

def filter_by_month(items: list, month: Optional[str]) -> list:
    """Filter items by month/quarter based on order_date field"""
    if not month or month == 'all':
        return items

    if month.startswith('Q'):
        # Handle quarters
        if month in QUARTER_MAP:
            months = QUARTER_MAP[month]
            return [item for item in items if any(m in item.get('order_date', '') for m in months)]
    else:
        # Direct month match
        return [item for item in items if month in item.get('order_date', '')]

    return items

def apply_filters(items: list, warehouse: Optional[str] = None, category: Optional[str] = None,
                 status: Optional[str] = None) -> list:
    """Apply common filters to a list of items"""
    filtered = items

    if warehouse and warehouse != 'all':
        filtered = [item for item in filtered if item.get('warehouse') == warehouse]

    if category and category != 'all':
        filtered = [item for item in filtered if item.get('category', '').lower() == category.lower()]

    if status and status != 'all':
        filtered = [item for item in filtered if item.get('status', '').lower() == status.lower()]

    return filtered

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data models
class InventoryItem(BaseModel):
    id: str
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    location: str
    last_updated: str

class Order(BaseModel):
    id: str
    order_number: str
    customer: str
    items: List[dict]
    status: str
    order_date: str
    expected_delivery: str
    total_value: float
    actual_delivery: Optional[str] = None
    warehouse: Optional[str] = None
    category: Optional[str] = None

class DemandForecast(BaseModel):
    id: str
    item_sku: str
    item_name: str
    current_demand: int
    forecasted_demand: int
    trend: str
    period: str
    unit_cost: Optional[float] = None
    current_stock: Optional[int] = None
    supplier_name: Optional[str] = None
    lead_time_days: Optional[int] = None

class BacklogItem(BaseModel):
    id: str
    order_id: str
    item_sku: str
    item_name: str
    quantity_needed: int
    quantity_available: int
    days_delayed: int
    priority: str
    has_purchase_order: Optional[bool] = False
    purchase_order_id: Optional[str] = None

class PurchaseOrder(BaseModel):
    id: str
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    status: str
    created_date: str
    notes: Optional[str] = None

# Upper bound for unit costs: rejects inf/huge values that would break JSON serialization
MAX_UNIT_COST = 1_000_000

class CreatePurchaseOrderRequest(BaseModel):
    backlog_item_id: str
    supplier_name: str = Field(max_length=200)
    quantity: int = Field(gt=0)
    unit_cost: float = Field(ge=0, le=MAX_UNIT_COST)
    expected_delivery_date: str
    notes: Optional[str] = Field(default=None, max_length=500)

    @field_validator('supplier_name')
    @classmethod
    def supplier_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('supplier_name must not be blank')
        return value

    @field_validator('expected_delivery_date')
    @classmethod
    def delivery_date_is_iso(cls, value: str) -> str:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError('expected_delivery_date must be a YYYY-MM-DD date')

class Task(BaseModel):
    id: str
    title: str
    priority: Literal['high', 'medium', 'low']
    dueDate: str
    status: Literal['pending', 'completed']

class CreateTaskRequest(BaseModel):
    title: str = Field(max_length=200)
    priority: Literal['high', 'medium', 'low'] = 'medium'
    dueDate: date

    @field_validator('title')
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('title must not be blank')
        return value

# Upper bound for budgets: rejects inf/huge values that would break JSON serialization
MAX_RESTOCK_BUDGET = 1_000_000_000

class RestockLine(BaseModel):
    item_sku: str
    item_name: str
    trend: str
    shortfall: int
    quantity: int
    unit_cost: float
    line_total: float
    supplier_name: str
    lead_time_days: int
    is_partial: bool

class RestockRecommendation(BaseModel):
    budget: float
    total_cost: float
    remaining_budget: float
    full_restock_cost: float
    lines: List[RestockLine]

class RestockItemRequest(BaseModel):
    item_sku: str
    quantity: int = Field(gt=0)

class CreateRestockOrderRequest(BaseModel):
    items: List[RestockItemRequest] = Field(min_length=1)
    budget: Optional[float] = Field(default=None, ge=0, le=MAX_RESTOCK_BUDGET)

class SubmittedRestockOrder(BaseModel):
    id: str
    created_at: str
    status: str
    lines: List[RestockLine]
    total_cost: float
    lead_time_days: int
    expected_delivery: str

# Restocking helpers
TREND_RANK = {'increasing': 0, 'stable': 1, 'decreasing': 2}

# Routes run in a thread pool: guard order id generation and insertion
restock_order_lock = threading.Lock()

def _is_restockable(forecast: dict) -> bool:
    """A forecast can be restocked only if it carries supplier data."""
    return all(forecast.get(key) is not None
               for key in ('unit_cost', 'current_stock', 'supplier_name', 'lead_time_days'))

def _restock_line(forecast: dict, quantity: int, shortfall: int) -> dict:
    return {
        "item_sku": forecast["item_sku"],
        "item_name": forecast["item_name"],
        "trend": forecast["trend"],
        "shortfall": shortfall,
        "quantity": quantity,
        "unit_cost": forecast["unit_cost"],
        "line_total": round(quantity * forecast["unit_cost"], 2),
        "supplier_name": forecast["supplier_name"],
        "lead_time_days": forecast["lead_time_days"],
        "is_partial": quantity < shortfall,
    }

def build_recommendation(budget: float) -> dict:
    """Greedy restocking plan: needs are ordered by trend then by shortfall.

    Lines are added in full while they fit in the budget. The first line that
    does not fit gets a partial quantity (if at least one unit is affordable)
    and the plan stops there.
    """
    candidates = []
    for forecast in demand_forecasts:
        if not _is_restockable(forecast):
            continue
        shortfall = forecast["forecasted_demand"] - forecast["current_stock"]
        if shortfall > 0:
            candidates.append((forecast, shortfall))

    candidates.sort(key=lambda c: (TREND_RANK.get(c[0]["trend"], len(TREND_RANK)), -c[1]))

    full_restock_cost = round(sum(s * f["unit_cost"] for f, s in candidates), 2)

    lines = []
    remaining = budget
    for forecast, shortfall in candidates:
        full_cost = shortfall * forecast["unit_cost"]
        if full_cost <= remaining + 1e-9:
            lines.append(_restock_line(forecast, shortfall, shortfall))
            remaining -= full_cost
            continue
        affordable = math.floor(round(remaining / forecast["unit_cost"], 9))
        if affordable >= 1:
            lines.append(_restock_line(forecast, affordable, shortfall))
            remaining -= affordable * forecast["unit_cost"]
        break

    total_cost = round(sum(line["line_total"] for line in lines), 2)
    return {
        "budget": budget,
        "total_cost": total_cost,
        "remaining_budget": round(budget - total_cost, 2),
        "full_restock_cost": full_restock_cost,
        "lines": lines,
    }

# API endpoints
@app.get("/")
def root():
    return {"message": "Factory Inventory Management System API", "version": "1.0.0"}

@app.get("/api/inventory", response_model=List[InventoryItem])
def get_inventory(
    warehouse: Optional[str] = None,
    category: Optional[str] = None
):
    """Get all inventory items with optional filtering"""
    return apply_filters(inventory_items, warehouse, category)

@app.get("/api/inventory/{item_id}", response_model=InventoryItem)
def get_inventory_item(item_id: str):
    """Get a specific inventory item"""
    item = next((item for item in inventory_items if item["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

@app.get("/api/orders", response_model=List[Order])
def get_orders(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get all orders with optional filtering"""
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)
    return filtered_orders

@app.get("/api/orders/{order_id}", response_model=Order)
def get_order(order_id: str):
    """Get a specific order"""
    order = next((order for order in orders if order["id"] == order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.get("/api/demand", response_model=List[DemandForecast])
def get_demand_forecasts():
    """Get demand forecasts"""
    return demand_forecasts

@app.get("/api/restocking/recommendations", response_model=RestockRecommendation)
def get_restock_recommendations(budget: float = Query(ge=0, le=MAX_RESTOCK_BUDGET)):
    """Recommend items to restock from the demand forecast within a budget"""
    return build_recommendation(budget)

@app.post("/api/restocking/orders", response_model=SubmittedRestockOrder, status_code=201)
def create_restock_order(request: CreateRestockOrderRequest):
    """Submit a restocking order. Costs and lead times are computed server-side."""
    skus = [item.item_sku for item in request.items]
    if len(set(skus)) != len(skus):
        raise HTTPException(status_code=400, detail="Duplicate SKU in order")

    lines = []
    for item in request.items:
        forecast = next((f for f in demand_forecasts if f["item_sku"] == item.item_sku), None)
        if not forecast or not _is_restockable(forecast):
            raise HTTPException(status_code=404, detail=f"SKU {item.item_sku} not found")
        shortfall = max(forecast["forecasted_demand"] - forecast["current_stock"], 0)
        if shortfall == 0:
            raise HTTPException(status_code=400, detail=f"SKU {item.item_sku} does not need restocking")
        if item.quantity > shortfall:
            raise HTTPException(
                status_code=400,
                detail=f"Quantity for {item.item_sku} exceeds the shortfall ({shortfall})"
            )
        lines.append(_restock_line(forecast, item.quantity, shortfall))

    total_cost = round(sum(line["line_total"] for line in lines), 2)
    if request.budget is not None and total_cost > request.budget + 1e-9:
        raise HTTPException(status_code=400, detail="Order total exceeds budget")

    lead_time_days = max(line["lead_time_days"] for line in lines)
    now = datetime.now()
    with restock_order_lock:
        order = {
            "id": f"RST-{len(submitted_restock_orders) + 1:04d}",
            "created_at": now.isoformat(timespec="seconds"),
            "status": "Submitted",
            "lines": lines,
            "total_cost": total_cost,
            "lead_time_days": lead_time_days,
            "expected_delivery": (now + timedelta(days=lead_time_days)).date().isoformat(),
        }
        submitted_restock_orders.append(order)
    return order

@app.get("/api/restocking/orders", response_model=List[SubmittedRestockOrder])
def get_restock_orders():
    """Get submitted restocking orders, most recent first"""
    return list(reversed(submitted_restock_orders))

# Tasks (in memory only, reset on restart). Ids are prefixed so they never collide
# with the client-side mock tasks, whose ids are plain integers.
task_lock = threading.Lock()
task_id_counter = itertools.count(1)

@app.get("/api/tasks", response_model=List[Task])
def get_tasks():
    """Get tasks, most recent first"""
    return list(reversed(tasks))

@app.post("/api/tasks", response_model=Task, status_code=201)
def create_task(request: CreateTaskRequest):
    """Create a pending task"""
    with task_lock:
        task = {
            "id": f"task-{next(task_id_counter)}",
            "title": request.title,
            "priority": request.priority,
            "dueDate": request.dueDate.isoformat(),
            "status": "pending",
        }
        tasks.append(task)
    return task

@app.patch("/api/tasks/{task_id}", response_model=Task)
def toggle_task(task_id: str):
    """Toggle a task between pending and completed"""
    with task_lock:
        task = next((t for t in tasks if t["id"] == task_id), None)
        if not task:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
        task["status"] = "pending" if task["status"] == "completed" else "completed"
        return dict(task)

@app.delete("/api/tasks/{task_id}", response_model=Task)
def delete_task(task_id: str):
    """Delete a task and return it"""
    with task_lock:
        task = next((t for t in tasks if t["id"] == task_id), None)
        if not task:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
        tasks.remove(task)
        return task

@app.get("/api/backlog", response_model=List[BacklogItem])
def get_backlog():
    """Get backlog items with purchase order status"""
    # Add has_purchase_order flag to each backlog item
    result = []
    for item in backlog_items:
        item_dict = dict(item)
        # Check if this backlog item has a purchase order
        po = next((po for po in purchase_orders if po["backlog_item_id"] == item["id"]), None)
        item_dict["has_purchase_order"] = po is not None
        item_dict["purchase_order_id"] = po["id"] if po else None
        result.append(item_dict)
    return result

# Purchase orders created at runtime live in the in-memory purchase_orders list
purchase_order_lock = threading.Lock()
purchase_order_id_counter = itertools.count(1)

@app.post("/api/purchase-orders", response_model=PurchaseOrder, status_code=201)
def create_purchase_order(request: CreatePurchaseOrderRequest):
    """Create a purchase order for a backlog item (one per backlog item)"""
    if not any(item["id"] == request.backlog_item_id for item in backlog_items):
        raise HTTPException(status_code=404, detail=f"Backlog item {request.backlog_item_id} not found")

    with purchase_order_lock:
        if any(po["backlog_item_id"] == request.backlog_item_id for po in purchase_orders):
            raise HTTPException(
                status_code=409,
                detail=f"Backlog item {request.backlog_item_id} already has a purchase order"
            )
        po = {
            "id": f"PO-{next(purchase_order_id_counter):04d}",
            "backlog_item_id": request.backlog_item_id,
            "supplier_name": request.supplier_name,
            "quantity": request.quantity,
            "unit_cost": request.unit_cost,
            "expected_delivery_date": request.expected_delivery_date,
            "status": "pending",
            "created_date": date.today().isoformat(),
            "notes": request.notes,
        }
        purchase_orders.append(po)
    return po

@app.get("/api/purchase-orders/{backlog_item_id}", response_model=PurchaseOrder)
def get_purchase_order_by_backlog_item(backlog_item_id: str):
    """Get the purchase order of a backlog item"""
    po = next((po for po in purchase_orders if po["backlog_item_id"] == backlog_item_id), None)
    if not po:
        raise HTTPException(status_code=404, detail=f"No purchase order for backlog item {backlog_item_id}")
    return po

@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get summary statistics for dashboard with optional filtering"""
    # Filter inventory
    filtered_inventory = apply_filters(inventory_items, warehouse, category)

    # Filter orders
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)

    total_inventory_value = sum(item["quantity_on_hand"] * item["unit_cost"] for item in filtered_inventory)
    low_stock_items = len([item for item in filtered_inventory if item["quantity_on_hand"] <= item["reorder_point"]])
    pending_orders = len([order for order in filtered_orders if order["status"] in ["Processing", "Backordered"]])
    total_backlog_items = len(backlog_items)

    return {
        "total_inventory_value": round(total_inventory_value, 2),
        "low_stock_items": low_stock_items,
        "pending_orders": pending_orders,
        "total_backlog_items": total_backlog_items,
        "total_orders_value": sum(order["total_value"] for order in filtered_orders)
    }

@app.get("/api/spending/summary")
def get_spending_summary():
    """Get spending summary statistics"""
    return spending_summary

@app.get("/api/spending/monthly")
def get_monthly_spending():
    """Get monthly spending breakdown"""
    return monthly_spending

@app.get("/api/spending/categories")
def get_category_spending():
    """Get spending by category"""
    return category_spending

@app.get("/api/spending/transactions")
def get_recent_transactions():
    """Get recent transactions"""
    return recent_transactions

@app.get("/api/reports/quarterly")
def get_quarterly_reports():
    """Get quarterly performance reports"""
    # Calculate quarterly statistics from orders
    quarters = {}

    for order in orders:
        order_date = order.get('order_date', '')
        # Determine quarter
        if '2025-01' in order_date or '2025-02' in order_date or '2025-03' in order_date:
            quarter = 'Q1-2025'
        elif '2025-04' in order_date or '2025-05' in order_date or '2025-06' in order_date:
            quarter = 'Q2-2025'
        elif '2025-07' in order_date or '2025-08' in order_date or '2025-09' in order_date:
            quarter = 'Q3-2025'
        elif '2025-10' in order_date or '2025-11' in order_date or '2025-12' in order_date:
            quarter = 'Q4-2025'
        else:
            continue

        if quarter not in quarters:
            quarters[quarter] = {
                'quarter': quarter,
                'total_orders': 0,
                'total_revenue': 0,
                'delivered_orders': 0,
                'avg_order_value': 0
            }

        quarters[quarter]['total_orders'] += 1
        quarters[quarter]['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            quarters[quarter]['delivered_orders'] += 1

    # Calculate averages and fulfillment rate
    result = []
    for q, data in quarters.items():
        if data['total_orders'] > 0:
            data['avg_order_value'] = round(data['total_revenue'] / data['total_orders'], 2)
            data['fulfillment_rate'] = round((data['delivered_orders'] / data['total_orders']) * 100, 1)
        result.append(data)

    # Sort by quarter
    result.sort(key=lambda x: x['quarter'])
    return result

@app.get("/api/reports/monthly-trends")
def get_monthly_trends():
    """Get month-over-month trends"""
    months = {}

    for order in orders:
        order_date = order.get('order_date', '')
        if not order_date:
            continue

        # Extract month (format: YYYY-MM-DD)
        month = order_date[:7]  # Gets YYYY-MM

        if month not in months:
            months[month] = {
                'month': month,
                'order_count': 0,
                'revenue': 0,
                'delivered_count': 0
            }

        months[month]['order_count'] += 1
        months[month]['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            months[month]['delivered_count'] += 1

    # Convert to list and sort
    result = list(months.values())
    result.sort(key=lambda x: x['month'])
    return result

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
