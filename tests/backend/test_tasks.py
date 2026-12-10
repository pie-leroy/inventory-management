"""
Tests for the tasks API endpoints (in-memory tasks created from the tasks modal).
"""
import pytest


def create_task(client, **overrides):
    payload = {"title": "Review Q4 stock", "priority": "high", "dueDate": "2025-10-08"}
    payload.update(overrides)
    return client.post("/api/tasks", json=payload)


class TestTasks:
    """Test suite for /api/tasks."""

    def test_get_tasks_empty(self, client):
        """Test that there are no tasks before any is created."""
        response = client.get("/api/tasks")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_task(self, client):
        """Test creating a task returns it as pending with a prefixed id."""
        response = create_task(client)
        assert response.status_code == 201

        task = response.json()
        assert task["id"].startswith("task-")
        assert task["title"] == "Review Q4 stock"
        assert task["priority"] == "high"
        assert task["dueDate"] == "2025-10-08"
        assert task["status"] == "pending"

    def test_create_task_trims_title_and_defaults_priority(self, client):
        """Test that the title is trimmed and priority defaults to medium."""
        response = client.post("/api/tasks", json={"title": "  Call supplier  ", "dueDate": "2025-11-01"})
        assert response.status_code == 201
        assert response.json()["title"] == "Call supplier"
        assert response.json()["priority"] == "medium"

    @pytest.mark.parametrize("overrides", [
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 201},
        {"priority": "urgent"},
        {"dueDate": "not-a-date"},
    ])
    def test_create_task_validation(self, client, overrides):
        """Test that invalid payloads are rejected."""
        response = create_task(client, **overrides)
        assert response.status_code == 422

    def test_create_task_requires_due_date(self, client):
        """Test that dueDate is mandatory."""
        response = client.post("/api/tasks", json={"title": "No date"})
        assert response.status_code == 422

    def test_get_tasks_most_recent_first(self, client):
        """Test that tasks are listed most recent first."""
        create_task(client, title="first")
        create_task(client, title="second")

        titles = [t["title"] for t in client.get("/api/tasks").json()]
        assert titles == ["second", "first"]

    def test_ids_are_unique_after_delete(self, client):
        """Test that a deleted task's id is never reused."""
        first = create_task(client).json()
        client.delete(f"/api/tasks/{first['id']}")
        second = create_task(client).json()
        assert second["id"] != first["id"]

    def test_toggle_task(self, client):
        """Test that PATCH toggles between pending and completed."""
        task = create_task(client).json()

        response = client.patch(f"/api/tasks/{task['id']}")
        assert response.status_code == 200
        assert response.json()["status"] == "completed"

        response = client.patch(f"/api/tasks/{task['id']}")
        assert response.json()["status"] == "pending"

    def test_toggle_unknown_task(self, client):
        """Test that toggling an unknown task returns 404."""
        assert client.patch("/api/tasks/task-9999").status_code == 404

    def test_delete_task(self, client):
        """Test that DELETE removes the task."""
        task = create_task(client).json()

        response = client.delete(f"/api/tasks/{task['id']}")
        assert response.status_code == 200
        assert response.json()["id"] == task["id"]
        assert client.get("/api/tasks").json() == []

    def test_delete_unknown_task(self, client):
        """Test that deleting an unknown task returns 404."""
        assert client.delete("/api/tasks/task-9999").status_code == 404
