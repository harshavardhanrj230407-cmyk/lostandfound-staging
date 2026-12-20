"""Celery configuration for asynchronous matching jobs and periodic retention cleanup."""

from __future__ import annotations

import os

from celery import Celery
from celery.schedules import crontab

if os.environ.get("FINDIT_ENV", "development").lower() == "test":
    broker_url = "memory://"
    result_backend = "cache+memory://"
else:
    broker_url = os.environ.get("FINDIT_CELERY_BROKER_URL", "redis://localhost:6379/1")
    result_backend = os.environ.get("FINDIT_CELERY_RESULT_BACKEND", "redis://localhost:6379/2")

celery_app = Celery("findit_workers", broker=broker_url, backend=result_backend)
celery_app.conf.update(
    include=["app.workers.tasks"],
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "periodic-rematch-open-reports": {
            "task": "app.workers.tasks.rematch_all_open_reports",
            "schedule": crontab(minute="*/30"),
        },
        "daily-dpdp-retention-purge": {
            "task": "app.workers.tasks.purge_expired_retention_data",
            "schedule": crontab(hour=2, minute=30),
        },
    },
)
