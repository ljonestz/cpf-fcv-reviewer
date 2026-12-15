from __future__ import annotations

import json
import unicodedata
from collections.abc import Mapping
from datetime import UTC, datetime
from io import BytesIO
from threading import RLock
from time import monotonic, sleep
from uuid import uuid4

from flask import (
    Blueprint,
    Response,
    current_app,
    jsonify,
    request,
    send_file,
    stream_with_context,
    url_for,
)

from .contracts import (
    ContextFraming,
    DetailLevel,
    EvidenceItem,
    PeerEmailDraft,
    ReviewResult,
)
from .country_detection import (
    COUNTRY_DETECTION_MAX_ARCHIVE_MEMBERS,
    COUNTRY_DETECTION_MAX_CHARACTERS,
    COUNTRY_DETECTION_MAX_PDF_PAGES,
    COUNTRY_DETECTION_MAX_SEGMENTS,
    COUNTRY_DETECTION_MAX_UNCOMPRESSED_BYTES,
    COUNTRY_DETECTION_MAX_UPLOAD_BYTES,
    detect_country,
)
from .email_draft import (
    fallback_review_comments,
    render_peer_email,
    validate_email_refinement,
)
from .export_docx import (
    EvidenceCompletenessError,
    build_docx,
    build_email_docx,
    validate_evidence_completeness,
)
from .extraction import extract_document, require_readable_primary
from .orchestrator import safe_failure_code, safe_failure_data
from .prior_comments import PriorCommentReport
from .review_profiles import STAGE_PROFILES
from .session_store import SessionExpired
from .validators import validate_reproducibility_metadata

bp = Blueprint("reviews", __name__)

CORRECTION_TEXT_MAX_LENGTH = 2000
CORRECTION_PRIORITY_AREA_MAX_LENGTH = 200
CORRECTION_RATIONALE_MAX_LENGTH = 1000
RETRYABLE_RESEARCH_CODES = {
    "research_provider_failed",
    "research_timeout",
    "research_malformed",
    "research_insufficient",
}
RETRYABLE_REVIEW_CODES = {
    "review_failed",
    "review_schema_invalid",
    "model_timeout",
    "model_capacity",
}
MAX_REVIEW_RETRIES = 1
LEGACY_REVIEW_RESULT_ERROR = (
    "This review was created by an earlier version. Start a new review."
)
EVENT_STREAM_KEEPALIVE_SECONDS = 5
ASSISTANT_MESSAGE_MAX_LENGTH = 10_000
ASSISTANT_HISTORY_MAX_MESSAGES = 20
ASSISTANT_RETRY_MESSAGE = "The request could not be completed. Please try again."
ASSISTANT_PROCESS_OWNER = uuid4().hex
_ASSISTANT_REQUEST_LOCK = RLock()


def _reject_legacy_result(result_payload):
    if isinstance(result_payload, Mapping) and "strategy_readout" not in result_payload:
        return jsonify(error=LEGACY_REVIEW_RESULT_ERROR), 409
    return None


def store():
    return current_app.extensions["session_store"]


def _queue_position(assessment_id: str) -> int:
    """Reviews waiting ahead of this one; 0 for stores without a durable queue."""
    position = getattr(store(), "queue_position", None)
    if position is None:
        return 0
    try:
        return int(position(assessment_id))
    except SessionExpired:
        return 0


def _status_payload(assessment_id: str, status: str) -> dict:
    payload = {"status": status}
    if status in {"queued", "running"}:
        payload["queue_position"] = _queue_position(assessment_id)
    return payload


def _partial_research_keys(payload: dict) -> tuple[str, ...]:
    return tuple(
        key
        for key in payload
        if key.startswith("research_") or key.endswith("_research")
    )


def _assistant_context(payload: dict):
    if payload.get("status") != "complete":
        raise ValueError("Review is not complete.")
    result_payload = payload.get("result")
    if not isinstance(result_payload, Mapping) or "strategy_readout" not in result_payload:
        raise ValueError("Review result is unavailable.")
    evidence_payload = payload.get("evidence_by_id")
    if not isinstance(evidence_payload, dict):
        raise ValueError("Traceable evidence is unavailable.")

    result = ReviewResult.model_validate(result_payload)
    evidence = {
        evidence_id: EvidenceItem.model_validate(item)
        for evidence_id, item in evidence_payload.items()
    }
    if any(
        evidence_id != item.evidence_id
        for evidence_id, item in evidence.items()
    ):
        raise ValueError("Traceable evidence is invalid.")
    referenced_ids = {
        evidence_id
        for assessment in (
            *result.priority_areas,
            *result.rra_driver_assessments,
            *result.fcv_strategy_assessments,
            *result.core_findings,
            *result.cmu_downstream_notes,
        )
        for evidence_id in assessment.evidence_ids
    }
    if result.corporate_checkpoints is not None:
        referenced_ids.update(
            result.corporate_checkpoints.ida21_fcv_policy_commitment.evidence_ids
        )
        referenced_ids.update(
            result.corporate_checkpoints.fcv_envelope_alignment.evidence_ids
        )
    if result.proposed_context_framing is not None:
        referenced_ids.update(result.proposed_context_framing.evidence_ids)
    report = payload.get("prior_comment_report")
    if report is not None:
        report = PriorCommentReport.model_validate(report)
        for check in report.checks:
            referenced_ids.update((*check.prior_evidence_ids, *check.current_evidence_ids))
    if not referenced_ids <= set(evidence):
        raise ValueError("Traceable evidence is incomplete.")

    history_payload = payload.get("assistant_history", [])
    if not isinstance(history_payload, list):
        raise ValueError("Assistant history is invalid.")
    history = []
    for item in history_payload[-ASSISTANT_HISTORY_MAX_MESSAGES:]:
        if (
            not isinstance(item, dict)
            or item.get("role") not in {"user", "assistant"}
            or not isinstance(item.get("content"), str)
        ):
            raise ValueError("Assistant history is invalid.")
        history.append({"role": item["role"], "content": item["content"]})

    relevant_evidence = {
        evidence_id: evidence[evidence_id].model_dump(mode="json")
        for evidence_id in sorted(referenced_ids)
    }
    review = result.model_dump(mode="json")
    if report is not None:
        review["prior_comment_report"] = report.model_dump(mode="json")
    return (
        review,
        relevant_evidence,
        tuple(history),
    )


@bp.get("/api/reviews/<assessment_id>/assistant")
def assistant_history(assessment_id):
    try:
        state = store().get(assessment_id)
        _, _, history = _assistant_context(state.payload)
    except SessionExpired:
        return jsonify(error="Assessment expired."), 410
    except ValueError:
        return jsonify(error="Assistant is available after a completed review."), 409
    response = jsonify(list(history))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.post("/api/reviews/<assessment_id>/assistant")
def assistant_response(assessment_id):
    body = request.get_json(silent=True)
    message = body.get("message") if isinstance(body, dict) else None
    if not isinstance(message, str) or not message.strip():
        return jsonify(error="Assistant message is required."), 400
    message = message.strip()
    if len(message) > ASSISTANT_MESSAGE_MAX_LENGTH:
        return jsonify(error="Assistant message is too long."), 400

    mode = body.get("mode", "discuss")
    if mode not in ("discuss", "tailor_email", "query"):
        return jsonify(error="Unsupported follow-on request."), 400
    email_text = body.get("email_text")
    if email_text is not None and (not isinstance(email_text, str) or len(email_text) > 12_000):
        return jsonify(error="Review comments must be text within 12,000 characters."), 400

    with _ASSISTANT_REQUEST_LOCK:
        try:
            state = store().get(assessment_id)
            review, evidence, history = _assistant_context(state.payload)
            if mode in ("tailor_email", "query"):
                review["current_email"] = (
                    email_text if email_text is not None
                    else _email_state(
                        state.payload, ReviewResult.model_validate(state.payload["result"]),
                    )["email_text"]
                )
                review["follow_on_task"] = mode

        except SessionExpired:
            return jsonify(error="Assessment expired."), 410
        except ValueError:
            return jsonify(error="Assistant is available after a completed review."), 409
        if (
            state.payload.get("assistant_active") is True
            and state.payload.get("assistant_active_owner") == ASSISTANT_PROCESS_OWNER
        ):
            return jsonify(error="An assistant response is already in progress."), 409
        store().update(
            assessment_id,
            assistant_active=True,
            assistant_active_owner=ASSISTANT_PROCESS_OWNER,
        )

    gateway = current_app.extensions.get("follow_on_gateway")
    if gateway is None:
        store().update(assessment_id, assistant_active=False)
        return jsonify(error="Assistant is temporarily unavailable."), 503

    def generate():
        chunks = []
        action = "tailor_email" if mode == "tailor_email" else "answer"
        pending_header = mode == "query"
        header = ""
        try:
            for chunk in gateway.stream(
                review=review,
                evidence=evidence,
                history=history,
                message=message,
            ):
                if not isinstance(chunk, str) or not chunk:
                    continue
                if pending_header:
                    header += chunk
                    if "\n" not in header:
                        if len(header) > 128:
                            raise ValueError("Invalid query action.")
                        continue
                    first_line, chunk = header.split("\n", 1)
                    actions = {f"ACTION: {value}": value for value in (
                        "answer", "tailor_email", "correct_review",
                    )}
                    action = actions.get(first_line.strip())
                    if action is None:
                        raise ValueError("Invalid query action.")
                    pending_header = False
                    yield f"event: action\ndata: {json.dumps({'action': action})}\n\n"
                    if not chunk:
                        continue
                chunks.append(chunk)
                yield f"event: chunk\ndata: {json.dumps({'text': chunk})}\n\n"
            response_text = "".join(chunks)
            if pending_header or not response_text.strip():
                raise RuntimeError("Assistant returned an empty response.")
            if action == "tailor_email":
                result = ReviewResult.model_validate(state.payload["result"])
                validate_email_refinement(
                    result, response_text,
                    evidence={key: EvidenceItem.model_validate(item)
                              for key, item in evidence.items()},
                )
                store().update(assessment_id, email_overlay={
                    "text": response_text, "base_run_id": result.metadata.run_id,
                    "updated_at": datetime.now(UTC).isoformat(),
                })
            updated_history = [
                *history,
                {"role": "user", "content": message},
                {"role": "assistant", "content": response_text},
            ][-ASSISTANT_HISTORY_MAX_MESSAGES:]
            store().update(assessment_id, assistant_history=updated_history)
            yield f"event: done\ndata: {json.dumps({'action': action})}\n\n"
        except SessionExpired:
            expired_payload = {
                "error": "This review expired before the response was saved.",
                "retryable": False,
            }
            yield (
                "event: error\ndata: "
                f"{json.dumps(expired_payload)}\n\n"
            )
        except Exception as exc:
            current_app.logger.error(
                "follow_on_assistant_failed error_type=%s", type(exc).__name__
            )
            yield (
                "event: error\ndata: "
                f"{json.dumps({'error': ASSISTANT_RETRY_MESSAGE, 'retryable': True})}\n\n"
            )
        finally:
            try:
                store().update(assessment_id, assistant_active=False)
            except SessionExpired:
                pass

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-store"},
    )


@bp.post("/api/reviews/<assessment_id>/retry-research")
def retry_research(assessment_id):
    try:
        reset = store().reset_failed_research(
            assessment_id,
            RETRYABLE_RESEARCH_CODES,
        )
    except SessionExpired:
        return jsonify(error="Assessment expired."), 410
    if not reset:
        return jsonify(error="Research retry is unavailable."), 409

    current_app.extensions["assessment_queue"].enqueue(assessment_id)

    return (
        jsonify(
            assessment_id=assessment_id,
            event_url=url_for(".review_events", assessment_id=assessment_id),
            result_url=url_for(".review_result", assessment_id=assessment_id),
        ),
        202,
    )


@bp.post("/api/reviews/<assessment_id>/retry-review")
def retry_review(assessment_id):
    # Each retry is a full paid run; allow one per assessment so a failure that
    # recurs cannot be re-run indefinitely from the browser.
    try:
        retries = int(store().get(assessment_id).payload.get("review_retry_count") or 0)
        if retries >= MAX_REVIEW_RETRIES:
            return jsonify(error="retry_limit"), 409
        reset = store().reset_failed_research(
            assessment_id,
            RETRYABLE_REVIEW_CODES,
        )
        if reset:
            store().update(assessment_id, review_retry_count=retries + 1)
    except SessionExpired:
        return jsonify(error="Assessment expired."), 410
    if not reset:
        return jsonify(error="Review retry is unavailable."), 409

    current_app.extensions["assessment_queue"].enqueue(assessment_id)

    return (
        jsonify(
            assessment_id=assessment_id,
            event_url=url_for(".review_events", assessment_id=assessment_id),
            result_url=url_for(".review_result", assessment_id=assessment_id),
        ),
        202,
    )


@bp.post("/api/detect-country")
def detect_country_from_upload():
    cpf = request.files.get("cpf")
    if cpf is None or not cpf.filename:
        return jsonify(error="A readable primary CPF/CEN is required."), 400

    try:
        data = cpf.read(COUNTRY_DETECTION_MAX_UPLOAD_BYTES + 1)
        if len(data) > COUNTRY_DETECTION_MAX_UPLOAD_BYTES:
            raise ValueError("Country detector upload budget exceeded.")
        document = extract_document(
            data,
            cpf.filename,
            max_pdf_pages=COUNTRY_DETECTION_MAX_PDF_PAGES,
            max_segments=COUNTRY_DETECTION_MAX_SEGMENTS,
            max_characters=COUNTRY_DETECTION_MAX_CHARACTERS,
            max_uncompressed_bytes=COUNTRY_DETECTION_MAX_UNCOMPRESSED_BYTES,
            max_archive_members=COUNTRY_DETECTION_MAX_ARCHIVE_MEMBERS,
        )
        require_readable_primary(document)
    except Exception:
        return jsonify(error="A readable primary CPF/CEN is required."), 400

    detection = detect_country(document)
    return jsonify(
        country=detection.country,
        requires_confirmation=detection.confidence != "high",
    )


@bp.post("/api/reviews")
def create_review():
    cpf = request.files.get("cpf")
    if cpf is None or not (cpf.filename or "").strip():
        return jsonify(error="A primary CPF/CEN is required."), 400
    review_stage = request.form.get("review_stage", "").strip()
    if review_stage and review_stage not in STAGE_PROFILES:
        return jsonify(error="Unsupported review stage."), 400
    country = request.form.get("country", "").strip()
    framing_override = request.form.get("framing_override", "").strip()
    if framing_override:
        try:
            ContextFraming(
                category=framing_override, rationale="Coordinator-selected framing.",
                confidence="low", origin="coordinator_override",
            )
        except ValueError:
            return jsonify(error="Unsupported context framing."), 400
    if len(request.files.getlist("previous_comments")) > 10:
        return jsonify(error="Upload at most ten previous-comment documents."), 400
    review_questions = request.form.get("review_questions", "").strip()
    if len(review_questions) > 4000:
        return jsonify(error="Review questions are too long."), 400
    if not country:
        return jsonify(error="Country is required."), 400
    if len(country) > 100 or any(
        unicodedata.category(character).startswith("C") for character in country
    ):
        return jsonify(error="Country is invalid."), 400

    try:
        detail_level = DetailLevel(
            request.form.get("detail_level", DetailLevel.STANDARD)
        )
    except ValueError:
        return jsonify(error="Unsupported detail level."), 400

    def uploaded_files(field_name: str) -> list[dict[str, object]]:
        return [
            {"name": item.filename, "bytes": item.read()}
            for item in request.files.getlist(field_name)
            if item.filename
        ]

    payload = {
        "country": country,
        "review_stage": review_stage,
        "detail_level": detail_level.value,
        "cpf": {"name": cpf.filename, "bytes": cpf.read()},
        "package_documents": uploaded_files("package_documents"),
        "context_documents": uploaded_files("context_documents"),
        "review_focus": request.form.get("review_focus", "").strip()[:4000],
        "review_questions": review_questions,
        "framing_override": framing_override,
        "previous_comments": uploaded_files("previous_comments"),
        "coordinator_review_version": 2,
        "corrections": [],
        "status": "created",
    }
    assessment_id = store().create(payload)

    current_app.extensions["assessment_queue"].enqueue(assessment_id)

    return (
        jsonify(
            assessment_id=assessment_id,
            event_url=url_for(".review_events", assessment_id=assessment_id),
            result_url=url_for(".review_result", assessment_id=assessment_id),
        ),
        201,
    )


@bp.get("/api/reviews/<assessment_id>/events")
def review_events(assessment_id):
    raw_cursor = request.headers.get("Last-Event-ID") or request.args.get("after", "0")
    try:
        initial_cursor = max(0, int(raw_cursor))
    except (TypeError, ValueError):
        initial_cursor = 0

    deadline = monotonic() + current_app.config["EVENT_STREAM_MAX_SECONDS"]

    def generate():
        cursor = initial_cursor
        last_position: int | None = None
        while True:
            try:
                position = _queue_position(assessment_id)
                events = store().read_events(assessment_id, after=cursor)
            except SessionExpired:
                yield "event: expired\ndata: {}\n\n"
                return
            if last_position is None:
                last_position = position
                if position > 0:
                    yield f"event: queue_position\ndata: {json.dumps({'position': position})}\n\n"
            elif position != last_position:
                last_position = position
                yield f"event: queue_position\ndata: {json.dumps({'position': position})}\n\n"
            if events:
                for sequence, event in events:
                    cursor = sequence
                    yield (
                        f"id: {sequence}\nevent: {event['type']}\n"
                        f"data: {json.dumps(event['data'])}\n\n"
                    )
                    if event["type"] in {"run_complete", "run_failed"}:
                        return
            else:
                yield "event: keepalive\ndata: {}\n\n"
                if monotonic() + EVENT_STREAM_KEEPALIVE_SECONDS > deadline:
                    return
                sleep(EVENT_STREAM_KEEPALIVE_SECONDS)

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@bp.get("/api/reviews/<assessment_id>/result")
def review_result(assessment_id):
    try:
        state = store().get(assessment_id)
    except SessionExpired:
        return jsonify(error="Assessment expired."), 410
    result = state.payload.get("result")
    if result is None:
        return jsonify(_status_payload(assessment_id, state.payload.get("status", "created"))), 202
    legacy_response = _reject_legacy_result(result)
    if legacy_response is not None:
        return legacy_response
    try:
        validated_result = ReviewResult.model_validate(result)
    except ValueError:
        return jsonify(error="Review result is invalid."), 409
    if validate_reproducibility_metadata(validated_result.metadata):
        return jsonify(error="Reproducibility metadata is incomplete."), 409
    evidence_payload = state.payload.get("evidence_by_id", {})
    if not isinstance(evidence_payload, dict):
        return jsonify(error="Traceable evidence is invalid."), 409
    try:
        validated_evidence = {
            evidence_id: EvidenceItem.model_validate(item).model_dump(mode="json")
            for evidence_id, item in evidence_payload.items()
        }
        validate_evidence_completeness(
            validated_result,
            {key: EvidenceItem.model_validate(item) for key, item in validated_evidence.items()},
        )
    except ValueError:
        return jsonify(error="Traceable evidence is invalid."), 409
    if any(
        evidence_id != item["evidence_id"]
        for evidence_id, item in validated_evidence.items()
    ):
        return jsonify(error="Traceable evidence is invalid."), 409
    evidence_ids = set(validated_evidence)
    if any(
        evidence_id not in evidence_ids
        for area in validated_result.priority_areas
        for evidence_id in area.evidence_ids
    ):
        return jsonify(error="Traceable evidence is invalid."), 409

    response_payload = validated_result.model_dump(mode="json")
    response_payload["evidence_by_id"] = validated_evidence
    try:
        email = _email_state(state.payload, validated_result)
        report = state.payload.get("prior_comment_report")
        if report is not None:
            report = PriorCommentReport.model_validate(report).model_dump(mode="json")
    except ValueError:
        return jsonify(error="Review drafting state is invalid."), 409
    response_payload.update(email)
    response_payload["prior_comment_report"] = report
    response_payload["prior_comment_error"] = state.payload.get("prior_comment_error")
    return jsonify(response_payload)


@bp.get("/api/reviews/<assessment_id>/export.docx")
def export_review(assessment_id):
    view = request.args.get("view", "detailed")
    if view not in {"detailed", "email"}:
        return jsonify(error="Unknown export view."), 400
    try:
        state = store().get(assessment_id)
    except SessionExpired:
        return jsonify(error="Assessment expired."), 410
    result_payload = state.payload.get("result")
    if result_payload is None:
        return jsonify(status=state.payload.get("status", "created")), 202
    legacy_response = _reject_legacy_result(result_payload)
    if legacy_response is not None:
        return legacy_response
    evidence_payload = state.payload.get("evidence_by_id")
    if not isinstance(evidence_payload, dict):
        return jsonify(error="Traceable evidence is unavailable."), 409

    try:
        result = ReviewResult.model_validate(result_payload)
    except ValueError:
        return jsonify(error="Review result is invalid."), 409
    if validate_reproducibility_metadata(result.metadata):
        return jsonify(error="Reproducibility metadata is incomplete."), 409
    try:
        evidence = {
            evidence_id: EvidenceItem.model_validate(item)
            for evidence_id, item in evidence_payload.items()
        }
        validate_evidence_completeness(result, evidence)
    except ValueError:
        return jsonify(error="Traceable evidence is invalid."), 409
    try:
        if view == "email":
            email = _email_state(state.payload, result)
            if not email["email_text"]:
                return jsonify(error="An email draft is not available."), 409
            data = build_email_docx(
                email["email_text"], created_at=result.metadata.created_at,
                stale=email["email_stale"], fallback=email["email_fallback"],
            )
        else:
            include_email_comments = bool(
                current_app.config.get("ENABLE_PEER_EMAIL_DRAFT", False)
                or state.payload.get("email_overlay")
                or state.payload.get("peer_email")
                or state.payload.get("email_error")
            )
            email = (
                _email_state(state.payload, result)
                if include_email_comments
                else {
                    "peer_email": None,
                    "email_text": "",
                    "email_stale": False,
                    "email_fallback": False,
                }
            )
            data = build_docx(
                result, evidence=evidence, hydrated_referrals=(),
                review_comments=email["email_text"], comments_stale=email["email_stale"],
                review_comment_headings=tuple(
                    comment["heading"]
                    for comment in (email["peer_email"] or {}).get("comments", ())
                ),
                comments_fallback=email["email_fallback"],
                country=str(state.payload.get("country") or ""),
                prior_comment_report=(
                    PriorCommentReport.model_validate(state.payload["prior_comment_report"])
                    if state.payload.get("prior_comment_report") is not None else None
                ),
            )
    except EvidenceCompletenessError:
        return jsonify(error="Traceable evidence is invalid."), 409
    except Exception as exc:
        current_app.logger.error(
            "docx_export_failed assessment_id=%s error_type=%s",
            assessment_id,
            type(exc).__name__,
        )
        return jsonify(error="DOCX export failed."), 500
    return send_file(
        BytesIO(data),
        mimetype=("application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        as_attachment=True,
        download_name=(
            "CPF-FCV-Draft-Review-Comments.docx" if view == "email" else "CPF-FCV-Review.docx"
        ),
    )


def _email_state(payload, result):
    raw_draft = payload.get("peer_email")
    draft = PeerEmailDraft.model_validate(raw_draft) if raw_draft is not None else None
    overlay = payload.get("email_overlay")
    fallback_text = (
        fallback_review_comments(result)
        if draft is None and payload.get("email_error") else ""
    )
    text = render_peer_email(draft) if draft is not None else fallback_text
    stale = False
    if overlay is not None:
        if not isinstance(overlay, dict) or not isinstance(overlay.get("text"), str):
            raise ValueError("Invalid email overlay.")
        if len(overlay["text"]) > 12_000:
            raise ValueError("Email overlay exceeds its budget.")
        text = overlay["text"]
        stale = overlay.get("base_run_id") != result.metadata.run_id
    return {
        "peer_email": draft.model_dump(mode="json") if draft is not None else None,
        "email_text": text, "email_edited": overlay is not None,
        "email_stale": stale, "email_error": payload.get("email_error"),
        "email_fallback": bool(fallback_text) and text == fallback_text,
    }


@bp.put("/api/reviews/<assessment_id>/email")
def save_email_wording(assessment_id):
    try:
        state = store().get(assessment_id)
    except SessionExpired:
        return jsonify(error="Assessment expired."), 410
    if state.payload.get("status") != "complete":
        return jsonify(error="Complete the review before editing the email."), 409
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or set(body) != {"text", "base_run_id"}:
        return jsonify(error="Email wording request is invalid."), 400
    text = body["text"]
    if not isinstance(text, str) or not text.strip() or len(text) > 12_000:
        return jsonify(error="Provide email wording within the allowed length."), 400
    try:
        result = ReviewResult.model_validate(state.payload.get("result"))
    except ValueError:
        return jsonify(error="Review result is invalid."), 409
    if body["base_run_id"] != result.metadata.run_id:
        return jsonify(error="The email belongs to a different assessment."), 409
    store().update(assessment_id, email_overlay={
        "text": text, "base_run_id": result.metadata.run_id,
        "updated_at": datetime.now(UTC).isoformat(),
    })
    return jsonify(saved=True)


@bp.post("/api/reviews/import-session")
def import_session():
    if request.content_length and request.content_length > 15 * 1024 * 1024:
        return jsonify(error="Saved session file is too large."), 413
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Invalid saved session JSON."), 400
    result_payload = body.get("result")
    evidence_payload = body.get("evidence_by_id")
    if not isinstance(result_payload, dict) or not isinstance(evidence_payload, dict):
        return jsonify(error="Saved session is missing review results or evidence."), 400
    legacy_response = _reject_legacy_result(result_payload)
    if legacy_response is not None:
        return legacy_response
    envelope_keys = {
        "evidence_by_id",
        "hydrated_referrals",
        "peer_email",
        "email_text",
        "email_edited",
        "email_stale",
        "email_error",
        "email_fallback",
        "prior_comment_report",
        "prior_comment_error",
        "assistant_history",
    }
    cleaned_result_payload = {
        key: value for key, value in result_payload.items() if key not in envelope_keys
    }
    try:
        validated_result = ReviewResult.model_validate(cleaned_result_payload)
        if validate_reproducibility_metadata(validated_result.metadata):
            return jsonify(error="Saved session metadata is incomplete."), 400
        validated_evidence = {
            str(eid): EvidenceItem.model_validate(item)
            for eid, item in evidence_payload.items()
        }
        if any(eid != item.evidence_id for eid, item in validated_evidence.items()):
            return jsonify(error="Saved session evidence identifiers are inconsistent."), 400
        validate_evidence_completeness(validated_result, validated_evidence)
    except (ValueError, EvidenceCompletenessError):
        return jsonify(error="Saved session could not be validated."), 400

    report_payload = body.get("prior_comment_report")
    validated_report = None
    if report_payload is not None:
        try:
            validated_report = PriorCommentReport.model_validate(report_payload).model_dump(
                mode="json"
            )
        except ValueError:
            return jsonify(error="Saved session prior-comment report is invalid."), 400

    raw_history = body.get("assistant_history", [])
    validated_history: list[dict[str, str]] = []
    if raw_history is not None:
        if not isinstance(raw_history, list):
            return jsonify(error="Saved session assistant history is invalid."), 400
        for item in raw_history[-ASSISTANT_HISTORY_MAX_MESSAGES:]:
            if (
                isinstance(item, dict)
                and item.get("role") in {"user", "assistant"}
                and isinstance(item.get("content"), str)
                and item["content"].strip()
            ):
                validated_history.append(
                    {"role": item["role"], "content": item["content"][:20000]}
                )

    country = str(body.get("country") or "").strip()[:160]
    assessment_id = store().create(
        {
            "status": "complete",
            "country": country,
            "review_stage": validated_result.metadata.review_stage,
            "detail_level": validated_result.metadata.detail_level.value,
            "coordinator_review_version": 2,
            "result": validated_result.model_dump(mode="json"),
            "evidence_by_id": {
                eid: item.model_dump(mode="json")
                for eid, item in validated_evidence.items()
            },
            "prior_comment_report": validated_report,
            "assistant_history": validated_history,
        }
    )
    response_payload = validated_result.model_dump(mode="json")
    response_payload["evidence_by_id"] = {
        eid: item.model_dump(mode="json") for eid, item in validated_evidence.items()
    }
    response_payload["prior_comment_report"] = validated_report
    response_payload["assistant_history"] = validated_history
    return jsonify(
        assessment_id=assessment_id,
        country=country,
        result=response_payload,
    )


@bp.post("/api/reviews/<assessment_id>/corrections")
def add_correction(assessment_id):
    try:
        parent = store().get(assessment_id)
    except SessionExpired:
        return jsonify(error="Assessment expired."), 410

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Correction request is invalid."), 400
    if "affected_finding_id" in body:
        return jsonify(error="Legacy correction fields are not supported."), 400
    framing_override = body.get("framing_override", "")
    if not isinstance(framing_override, str):
        return jsonify(error="Unsupported context framing."), 400
    if framing_override:
        try:
            ContextFraming(
                category=framing_override, rationale="Coordinator-selected framing.",
                confidence="low", origin="coordinator_override",
            )
        except ValueError:
            return jsonify(error="Unsupported context framing."), 400

    text = body.get("text", "")
    if not isinstance(text, str) or not text.strip():
        return jsonify(error="Correction text is required."), 400
    text = text.strip()
    if len(text) > CORRECTION_TEXT_MAX_LENGTH:
        return jsonify(error="Correction text is too long."), 400

    affected_priority_area_id = body.get("affected_priority_area_id")
    rationale = body.get("rationale")
    if affected_priority_area_id is not None and not isinstance(
        affected_priority_area_id, str
    ):
        return jsonify(error="Correction details are invalid."), 400
    if rationale is not None and not isinstance(rationale, str):
        return jsonify(error="Correction details are invalid."), 400
    if (
        isinstance(affected_priority_area_id, str)
        and len(affected_priority_area_id.strip()) > CORRECTION_PRIORITY_AREA_MAX_LENGTH
    ):
        return jsonify(error="Correction details are invalid."), 400
    if isinstance(rationale, str) and len(rationale.strip()) > CORRECTION_RATIONALE_MAX_LENGTH:
        return jsonify(error="Correction details are invalid."), 400
    if isinstance(affected_priority_area_id, str):
        affected_priority_area_id = affected_priority_area_id.strip()
    if isinstance(rationale, str):
        rationale = rationale.strip()

    child_payload = dict(parent.payload)
    child_payload["corrections"] = list(parent.payload.get("corrections", ()))
    child_payload["corrections"].append(
        {
            "correction_id": uuid4().hex,
            "created_at": datetime.now(UTC).isoformat(),
            "label": "User-provided correction",
            "text": text,
            "affected_priority_area_id": affected_priority_area_id,
            "rationale": rationale,
            "independently_supported": False,
        }
    )
    child_payload["parent_assessment_id"] = assessment_id
    child_payload["status"] = "created"
    child_payload["coordinator_review_version"] = 2
    if framing_override:
        child_payload["framing_override"] = framing_override
    for key in (
        "feedback", "peer_email", "email_error", "prior_comment_report", "prior_comment_error",
    ):
        child_payload.pop(key, None)
    child_payload.pop("result", None)
    child_payload.pop("evidence_by_id", None)
    child_payload.pop("assistant_history", None)
    child_payload.pop("assistant_active", None)
    child_payload.pop("assistant_active_owner", None)

    child_id = store().create(child_payload)
    current_app.extensions["assessment_queue"].enqueue(child_id)
    return (
        jsonify(
            assessment_id=child_id,
            parent_assessment_id=assessment_id,
            event_url=url_for(".review_events", assessment_id=child_id),
            result_url=url_for(".review_result", assessment_id=child_id),
        ),
        201,
    )


@bp.delete("/api/reviews/<assessment_id>")
def reset_review(assessment_id):
    store().delete(assessment_id)
    return "", 204


def run_assessment(app, assessment_id):
    terminal_events = []

    def emit(kind, data):
        if kind in {"run_complete", "run_failed"}:
            terminal_events.append((kind, data))
            return
        store().emit(assessment_id, kind, data)

    with app.app_context():
        try:
            state = store().get(assessment_id)
            store().update(assessment_id, status="running")
            orchestrator = current_app.extensions["review_orchestrator"]
            result_context = orchestrator.run(
                {"assessment_id": assessment_id, "payload": state.payload},
                emit,
            )
            evidence_by_id = result_context.get("evidence_by_id")
            if evidence_by_id is None:
                evidence_pack = result_context.get("evidence_pack")
                if evidence_pack is not None:
                    evidence_by_id = {
                        item.evidence_id: item.model_dump(mode="json")
                        for item in evidence_pack.evidence
                    }
                else:
                    evidence_by_id = {}
            store().update(
                assessment_id,
                result=result_context["result"].model_dump(mode="json"),
                evidence_by_id=evidence_by_id,
                status="complete",
                **{
                    key: result_context[key]
                    for key in (
                        "prior_comment_report", "prior_comment_error", "peer_email", "email_error"
                    ) if key in result_context
                },
            )
            for kind, data in terminal_events:
                if kind == "run_complete":
                    store().emit(assessment_id, kind, data)
        except SessionExpired:
            return
        except Exception as exc:
            terminal_events.clear()
            failure_code = safe_failure_code(exc)
            failure_data = safe_failure_data(exc)
            schema_diagnostics = failure_data.get("schema_diagnostics")
            serialized_schema_diagnostics = (
                json.dumps(schema_diagnostics, separators=(",", ":"), sort_keys=True)
                if isinstance(schema_diagnostics, dict)
                else "none"
            )
            status_code = getattr(exc, "status_code", None)
            cause_types = []
            cause = exc.__cause__
            while cause is not None and len(cause_types) < 3:
                cause_types.append(type(cause).__name__)
                cause = cause.__cause__
            current_app.logger.error(
                "review_run_failed error_type=%s status_code=%s cause_chain=%s "
                "failure_code=%s schema_diagnostics=%s",
                type(exc).__name__,
                status_code if isinstance(status_code, int) else "none",
                ">".join(cause_types) or "none",
                failure_code,
                serialized_schema_diagnostics,
            )
            try:
                state = store().get(assessment_id)
                stale_keys = {
                    "result",
                    "evidence_by_id",
                    "validation_issues",
                    *_partial_research_keys(state.payload),
                }
                store().remove_keys(assessment_id, *stale_keys)
                store().update(
                    assessment_id,
                    status="failed",
                    failure_code=failure_code,
                )
                store().emit(
                    assessment_id,
                    "run_failed",
                    failure_data,
                )
            except SessionExpired:
                return
