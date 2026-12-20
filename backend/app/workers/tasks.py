"""Celery background tasks for matching and DPDP/GDPR data retention."""

from __future__ import annotations

from app.core.container import build_container
from app.services.matching import MatchingEngine
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.match_report_task")
def match_report_task(report_type: str, report_id: str) -> int:
    container = build_container()
    try:
        return MatchingEngine(container).run_for_report(report_type, report_id)
    finally:
        container.db.close()


@celery_app.task(name="app.workers.tasks.rematch_all_open_reports")
def rematch_all_open_reports() -> int:
    container = build_container()
    try:
        return MatchingEngine(container).run_all_open()
    finally:
        container.db.close()


@celery_app.task(name="app.workers.tasks.purge_expired_retention_data")
def purge_expired_retention_data() -> dict[str, int]:
    from app.services.admin_service import AdminRetentionService

    container = build_container()
    try:
        return AdminRetentionService(container).purge_expired_retention()
    finally:
        container.db.close()
