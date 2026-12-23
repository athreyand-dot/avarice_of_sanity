from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import TypedDict

from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session, contains_eager, selectinload

from app.models import EvaluationEvent, Membership, RubricVersion, Submission, SubmissionRevision
from app.schemas import (
    DailyReportFinding,
    DailyReportModality,
    DailyReportRepeatedIssue,
    DailyReportResponse,
    DailyReportTrend,
    DeliveredEvaluationDraft,
    MonthlyReportResponse,
)
from app.review_delivery import public_review


class PeriodMetrics(TypedDict):
    total_submissions: int
    completed_reviews: int
    total_revisions: int
    text: DailyReportModality
    image: DailyReportModality


def _utc_bounds(report_date: date) -> tuple[datetime, datetime]:
    start = datetime.combine(report_date, time.min, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def _month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    if month == 12:
        end = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        end = datetime(year, month + 1, 1, tzinfo=timezone.utc)
    return start, end


def _event_datetime(event: EvaluationEvent) -> datetime:
    created_at = event.created_at
    return created_at.replace(tzinfo=timezone.utc) if created_at.tzinfo is None else created_at.astimezone(timezone.utc)


def _validated_result(event: EvaluationEvent) -> DeliveredEvaluationDraft:
    if not isinstance(event.result_json, dict):
        raise ValueError(f"Evaluation event {event.id} contains an invalid stored result")
    result, _, _ = public_review(event.result_json, event.evaluation_context_snapshot)
    try:
        draft = DeliveredEvaluationDraft.model_validate(result)
    except ValidationError as exc:
        raise ValueError(f"Evaluation event {event.id} contains an invalid stored result") from exc
    expected_keys = {criterion.criterion_key for criterion in event.rubric_version.criteria}
    actual_keys = [finding.criterion_key for finding in draft.criteria]
    if len(actual_keys) != len(set(actual_keys)) or set(actual_keys) != expected_keys:
        raise ValueError(f"Evaluation event {event.id} does not match its stored rubric")
    return draft


def _finding_list(counter: Counter[str]) -> list[DailyReportFinding]:
    return [
        DailyReportFinding(text=text, count=count)
        for text, count in sorted(counter.items(), key=lambda item: (-item[1], item[0].casefold()))
    ]


def _build_period_metrics(
    db: Session,
    *,
    tenant_id: int,
    start: datetime,
    end: datetime,
    previous_start: datetime,
    user_id: int | None,
    subrole: str | None,
) -> PeriodMetrics:
    event_query = (
        db.query(EvaluationEvent)
        .join(Submission, Submission.id == EvaluationEvent.submission_id)
        .join(RubricVersion, RubricVersion.id == EvaluationEvent.rubric_version_id)
        .options(
            contains_eager(EvaluationEvent.submission),
            selectinload(EvaluationEvent.rubric_version).selectinload(RubricVersion.criteria),
        )
        .filter(
            EvaluationEvent.tenant_id == tenant_id,
            Submission.tenant_id == tenant_id,
            EvaluationEvent.created_at >= previous_start,
            EvaluationEvent.created_at < end,
            RubricVersion.evaluation_type == "general",
        )
    )
    submission_query = db.query(Submission).filter(
        Submission.tenant_id == tenant_id,
        Submission.created_at >= start,
        Submission.created_at < end,
    )
    revision_query = (
        db.query(SubmissionRevision)
        .join(Submission, Submission.id == SubmissionRevision.submission_id)
        .filter(
            Submission.tenant_id == tenant_id,
            SubmissionRevision.created_at >= start,
            SubmissionRevision.created_at < end,
        )
    )
    if user_id is not None:
        event_query = event_query.filter(EvaluationEvent.user_id == user_id)
        submission_query = submission_query.filter(Submission.user_id == user_id)
        revision_query = revision_query.filter(Submission.user_id == user_id)
    if subrole is not None:
        event_query = event_query.filter(EvaluationEvent.subrole == subrole)
        subrole_user_ids = [
            user_id
            for user_id, assigned_subroles in db.query(Membership.user_id, Membership.subroles).filter(
                Membership.tenant_id == tenant_id
            ).all()
            if subrole in assigned_subroles
        ]
        submission_query = submission_query.filter(Submission.user_id.in_(subrole_user_ids))
        revision_query = revision_query.filter(Submission.user_id.in_(subrole_user_ids))

    events = event_query.order_by(EvaluationEvent.created_at, EvaluationEvent.id)
    submission_counts = dict(
        submission_query.with_entities(Submission.work_type, func.count(Submission.id))
        .group_by(Submission.work_type)
        .all()
    )
    revision_counts = dict(
        revision_query.with_entities(Submission.work_type, func.count(SubmissionRevision.id))
        .group_by(Submission.work_type)
        .all()
    )

    modality_data: dict[str, dict] = {
        work_type: {
            "submissions": 0,
            "revisions": 0,
            "reviews": [],
            "strengths": Counter(),
            "mistakes": Counter(),
            "improvements": Counter(),
            "issue_submissions": defaultdict(set),
            "current_latest": {},
            "previous_latest": {},
        }
        for work_type in ("text", "image")
    }

    for modality, count in submission_counts.items():
        if modality in modality_data:
            modality_data[modality]["submissions"] = count
    for modality, count in revision_counts.items():
        if modality in modality_data:
            modality_data[modality]["revisions"] = count

    for event in events.yield_per(250):
        modality = event.submission.work_type
        if modality not in modality_data:
            continue
        data = modality_data[modality]
        event_is_current = _event_datetime(event) >= start
        if event_is_current:
            data["reviews"].append(event)
        result = _validated_result(event)
        if event_is_current:
            for name, items in (
                ("strengths", result.strengths),
                ("mistakes", result.mistakes),
                ("improvements", result.improvements),
            ):
                data[name].update(items)

        rubric_criteria = {
            criterion.criterion_key: criterion.name
            for criterion in event.rubric_version.criteria
        }
        for finding in result.criteria:
            if finding.assessment in {"partial", "needs_work"}:
                criterion_name = rubric_criteria.get(
                    finding.criterion_key,
                    finding.criterion_key.replace("_", " "),
                )
                if event_is_current:
                    data["issue_submissions"][
                        (
                            event.user_id,
                            event.rubric_version_id,
                            finding.criterion_key,
                            criterion_name,
                        )
                    ].add(event.submission_id)
            if finding.assessment in {"met", "partial", "needs_work"}:
                key = (event.user_id, event.submission_id, event.rubric_version_id, finding.criterion_key)
                latest_name = "current_latest" if event_is_current else "previous_latest"
                data[latest_name][key] = finding.assessment

    modalities: dict[str, DailyReportModality] = {}
    for work_type, data in modality_data.items():
        trend_counts = Counter()
        for key, current_assessment in data["current_latest"].items():
            previous_assessment = data["previous_latest"].get(key)
            if previous_assessment is None:
                continue
            trend_counts["compared_reviews"] += 1
            severity = {"met": 0, "partial": 1, "needs_work": 2}
            if severity[current_assessment] < severity[previous_assessment]:
                trend_counts["improved"] += 1
            elif severity[current_assessment] > severity[previous_assessment]:
                trend_counts["declined"] += 1
            else:
                trend_counts["unchanged"] += 1

        repeated_issues = []
        issue_totals: Counter[tuple[int, str, str]] = Counter()
        for (_, rubric_version_id, criterion_key, criterion_name), submission_ids in data["issue_submissions"].items():
            if len(submission_ids) >= 2:
                issue_totals[(rubric_version_id, criterion_key, criterion_name)] += len(submission_ids)
        for (rubric_version_id, criterion_key, criterion_name), affected_submissions in sorted(
            issue_totals.items(),
            key=lambda item: (-item[1], item[0][0], item[0][1], item[0][2].casefold()),
        ):
            repeated_issues.append(
                DailyReportRepeatedIssue(
                    criterion_key=criterion_key,
                    criterion_name=criterion_name,
                    rubric_version_id=rubric_version_id,
                    affected_submissions=affected_submissions,
                    work_type=work_type,
                )
            )

        modalities[work_type] = DailyReportModality(
            submissions=data["submissions"],
            completed_reviews=len(data["reviews"]),
            revisions=data["revisions"],
            strengths=_finding_list(data["strengths"]),
            mistakes=_finding_list(data["mistakes"]),
            improvements=_finding_list(data["improvements"]),
            repeated_issues=repeated_issues,
            improvement_trend=DailyReportTrend(
                compared_reviews=trend_counts["compared_reviews"],
                improved=trend_counts["improved"],
                unchanged=trend_counts["unchanged"],
                declined=trend_counts["declined"],
            ),
        )

    return {
        "total_submissions": sum(item.submissions for item in modalities.values()),
        "completed_reviews": sum(item.completed_reviews for item in modalities.values()),
        "total_revisions": sum(item.revisions for item in modalities.values()),
        "text": modalities["text"],
        "image": modalities["image"],
    }


def build_daily_report(
    db: Session,
    *,
    tenant_id: int,
    report_date: date,
    user_id: int | None,
    scope: str,
    subrole: str | None = None,
) -> DailyReportResponse:
    start, end = _utc_bounds(report_date)
    metrics = _build_period_metrics(
        db,
        tenant_id=tenant_id,
        start=start,
        end=end,
        previous_start=start - timedelta(days=1),
        user_id=user_id,
        subrole=subrole,
    )
    return DailyReportResponse(
        date=report_date,
        tenant_id=tenant_id,
        scope=scope,
        subrole=subrole,
        **metrics,
    )


def build_monthly_report(
    db: Session,
    *,
    tenant_id: int,
    year: int,
    month: int,
    user_id: int | None,
    scope: str,
    subrole: str | None = None,
) -> MonthlyReportResponse:
    start, end = _month_bounds(year, month)
    if month == 1 and year == 1:
        previous_start = start
    elif month == 1:
        previous_start = _month_bounds(year - 1, 12)[0]
    else:
        previous_start = _month_bounds(year, month - 1)[0]
    metrics = _build_period_metrics(
        db,
        tenant_id=tenant_id,
        start=start,
        end=end,
        previous_start=previous_start,
        user_id=user_id,
        subrole=subrole,
    )
    return MonthlyReportResponse(
        month=f"{year:04d}-{month:02d}",
        tenant_id=tenant_id,
        scope=scope,
        subrole=subrole,
        **metrics,
    )
