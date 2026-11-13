import asyncio
import logging
import os
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .database import SessionLocal
from .models import CareerRole, MilestoneAlert, RoadmapItem, User


logger = logging.getLogger(__name__)
DUE_SOON_WINDOW = timedelta(hours=24)
MILESTONE_THRESHOLDS = (25, 50, 75, 100)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    # SQLite may return a naive datetime even when DateTime(timezone=True) is used.
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def utc_iso(value: datetime | None) -> str | None:
    return as_utc(value).isoformat().replace("+00:00", "Z") if value else None


def _add_once(db: Session, alert: MilestoneAlert) -> None:
    existing = db.scalar(select(MilestoneAlert.id).where(MilestoneAlert.dedupe_key == alert.dedupe_key))
    if existing:
        return
    try:
        # The unique dedupe_key is the final guard if two requests check at once.
        with db.begin_nested():
            db.add(alert)
            db.flush()
    except IntegrityError:
        pass


def create_due_alerts(db: Session, user_id: int, now: datetime | None = None) -> None:
    now = as_utc(now or utc_now())
    items = db.scalars(
        select(RoadmapItem)
        .where(RoadmapItem.user_id == user_id, RoadmapItem.due_at.is_not(None), RoadmapItem.status != "completed")
        .options(joinedload(RoadmapItem.skill))
    ).all()

    for item in items:
        deadline = as_utc(item.due_at)
        if deadline <= now:
            kind = "deadline_overdue"
            title = "Milestone deadline passed"
            message = f"{item.title} is overdue. Update your progress or choose a new deadline."
        elif deadline <= now + DUE_SOON_WINDOW:
            kind = "deadline_soon"
            title = "Milestone due soon"
            message = f"{item.title} is due within 24 hours."
        else:
            continue

        _add_once(db, MilestoneAlert(
            user_id=user_id,
            item_id=item.id,
            role_id=item.role_id,
            kind=kind,
            deadline_at=deadline,
            dedupe_key=f"deadline:{item.id}:{kind}:{deadline.isoformat()}",
            title=title,
            message=message,
        ))


def create_milestone_alerts(db: Session, user_id: int, role_id: int) -> None:
    items = db.scalars(
        select(RoadmapItem).where(
            RoadmapItem.user_id == user_id,
            RoadmapItem.role_id == role_id,
        )
    ).all()
    total = len(items)
    if not total:
        return

    completed = sum(item.status == "completed" for item in items)
    role = db.get(CareerRole, role_id)
    role_name = role.name if role else "your selected role"
    for threshold in MILESTONE_THRESHOLDS:
        if completed * 100 < threshold * total:
            continue
        _add_once(db, MilestoneAlert(
            user_id=user_id,
            role_id=role_id,
            kind="milestone_progress",
            threshold=threshold,
            dedupe_key=f"milestone:{user_id}:{role_id}:{threshold}",
            title=f"{threshold}% roadmap milestone reached",
            message=f"You have completed at least {threshold}% of your {role_name} roadmap.",
        ))


def list_alerts(db: Session, user_id: int, now: datetime | None = None) -> list[MilestoneAlert]:
    now = as_utc(now or utc_now())
    alerts = db.scalars(
        select(MilestoneAlert)
        .where(MilestoneAlert.user_id == user_id)
        .order_by(MilestoneAlert.created_at.desc(), MilestoneAlert.id.desc())
    ).all()
    item_ids = {alert.item_id for alert in alerts if alert.item_id is not None}
    items = db.scalars(select(RoadmapItem).where(RoadmapItem.id.in_(item_ids))).all() if item_ids else []
    items_by_id = {item.id: item for item in items}

    visible = []
    for alert in alerts:
        if alert.kind.startswith("deadline_"):
            item = items_by_id.get(alert.item_id)
            if not item or item.status == "completed" or not item.due_at:
                continue
            deadline = as_utc(alert.deadline_at)
            if as_utc(item.due_at) != deadline:
                continue  # A deadline edit makes alerts for the previous deadline stale.
            if alert.kind == "deadline_soon" and not now < deadline <= now + DUE_SOON_WINDOW:
                continue
            if alert.kind == "deadline_overdue" and not deadline <= now:
                continue
        visible.append(alert)
    return visible


def alert_json(alert: MilestoneAlert) -> dict:
    return {
        "id": alert.id,
        "kind": alert.kind,
        "title": alert.title,
        "message": alert.message,
        "item_id": alert.item_id,
        "role_id": alert.role_id,
        "threshold": alert.threshold,
        "deadline_at": utc_iso(alert.deadline_at),
        "created_at": utc_iso(alert.created_at),
        "read_at": utc_iso(alert.read_at),
    }


def deliver_pending_emails(db: Session, user_id: int) -> None:
    """Send each alert once when SMTP is configured; alerts remain in-app otherwise."""
    host = os.getenv("SMTP_HOST")
    sender = os.getenv("SMTP_FROM")
    if not host or not sender:
        return

    user = db.get(User, user_id)
    if not user:
        return

    visible_ids = {alert.id for alert in list_alerts(db, user_id) if alert.read_at is None}
    if not visible_ids:
        return

    alerts = db.scalars(
        select(MilestoneAlert)
        .where(
            MilestoneAlert.user_id == user_id,
            MilestoneAlert.email_attempted_at.is_(None),
            MilestoneAlert.read_at.is_(None),
            MilestoneAlert.id.in_(visible_ids),
        )
        .order_by(MilestoneAlert.created_at, MilestoneAlert.id)
    ).all()
    for alert in alerts:
        claim = db.execute(
            update(MilestoneAlert)
            .where(MilestoneAlert.id == alert.id, MilestoneAlert.email_attempted_at.is_(None))
            .values(email_attempted_at=utc_now())
        )
        db.commit()
        if claim.rowcount != 1:
            continue

        message = EmailMessage()
        message["Subject"] = f"Pathfinder: {alert.title}"
        message["From"] = sender
        message["To"] = user.email
        message.set_content(alert.message)

        try:
            port = int(os.getenv("SMTP_PORT", "587"))
            use_tls = os.getenv("SMTP_USE_TLS", "true").lower() in {"1", "true", "yes", "on"}
            with smtplib.SMTP(host, port, timeout=10) as server:
                if use_tls:
                    server.starttls()
                username = os.getenv("SMTP_USERNAME")
                password = os.getenv("SMTP_PASSWORD")
                if username and password:
                    server.login(username, password)
                server.send_message(message)
        except Exception:
            # Keep the in-app alert even if external email delivery is unavailable.
            logger.exception("Could not send Pathfinder alert email %s", alert.id)
            continue

        alert.email_sent_at = utc_now()
        db.commit()


def sweep_due_alerts() -> None:
    """Create due/overdue alerts periodically, even when a student is offline."""
    with SessionLocal() as db:
        student_ids = db.scalars(select(User.id).where(User.role == "student")).all()
        for user_id in student_ids:
            create_due_alerts(db, user_id)
        db.commit()
        for user_id in student_ids:
            deliver_pending_emails(db, user_id)


async def notification_loop() -> None:
    interval = max(15, int(os.getenv("ALERT_CHECK_INTERVAL_SECONDS", "60")))
    while True:
        try:
            await asyncio.to_thread(sweep_due_alerts)
        except Exception:
            logger.exception("Pathfinder reminder sweep failed")
        await asyncio.sleep(interval)
