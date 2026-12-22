"""Timestamps leave the API with a zone on every backend. SQLite drops it, and
a browser reads a zoneless time as local, which broke lab countdowns."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import DateTime

from palestrix.db import Base


def test_every_timestamp_column_is_utc():
    plain = [
        f"{t.name}.{c.name}"
        for t in Base.metadata.sorted_tables
        for c in t.columns
        if isinstance(c.type, DateTime)
    ]
    assert plain == []


def test_due_date_keeps_its_instant_through_the_api(client, teacher):
    course = client.post("/api/v1/courses", json={"code": "TZ 1", "title": "Zones", "section": "A"}, headers=teacher).json()
    manila = datetime(2027, 1, 5, 9, 30, tzinfo=timezone(timedelta(hours=8)))
    url = f"/api/v1/courses/{course['id']}/assignments"
    made = client.post(url, json={"title": "Zoned", "kind": "lab", "due_at": manila.isoformat()}, headers=teacher)
    assert made.status_code == 201, made.text
    page = client.get(f"{url}/{made.json()['id']}", headers=teacher).json()
    due = datetime.fromisoformat((page.get("assignment") or page)["due_at"])
    assert due.tzinfo is not None and due == manila
