from __future__ import annotations

import atexit
from hashlib import sha256
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from .background import InProcessAssessmentQueue, PersistentAssessmentWorker
from .config import MAX_UPLOAD_BYTES, build_config
from .export_docx import ADVISORY_NOTE, RECOMMENDATION_NOTE
from .persistent_store import SQLiteSessionStore
from .routes import bp as review_blueprint
from .runtime import build_runtime_services
from .session_store import VolatileSessionStore


def create_app(
    overrides: dict | None = None,
    services: dict | None = None,
    *,
    use_environment: bool = True,
) -> Flask:
    app = Flask(__name__)
    app_config = build_config(overrides, use_environment=use_environment)
    if app_config["SMOKE_MODE"] and not (
        services is not None and services.get("_smoke_mode") is True
    ):
        raise RuntimeError("SMOKE_MODE must be created through create_smoke_app.")
    app.config.update(app_config)
    persistence_path = str(app.config.get("PERSISTENCE_PATH", "")).strip()
    if services is None:
        services = {} if app.testing else build_runtime_services(app.config)
    injected_session_store = (
        services is not None and services.get("session_store") is not None
    )
    if (
        app.config["APP_ENV"] == "production"
        and not app.testing
        and not persistence_path
        and not injected_session_store
        and not app.config["ALLOW_VOLATILE_PROTOTYPE"]
    ):
        raise RuntimeError(
            "Production requires PERSISTENCE_PATH or an explicitly injected session_store."
        )
    app.extensions.update(services)
    if "session_store" not in app.extensions:
        if persistence_path:
            app.extensions["session_store"] = SQLiteSessionStore(
                persistence_path,
                ttl_seconds=app.config["SESSION_TTL_SECONDS"],
            )
        else:
            app.extensions["session_store"] = VolatileSessionStore(
                ttl_seconds=app.config["SESSION_TTL_SECONDS"]
            )
    if "assessment_queue" not in app.extensions:
        session_store = app.extensions["session_store"]
        if (
            getattr(session_store, "storage_mode", None) == "persistent"
            and callable(getattr(session_store, "claim_next", None))
            and app.config["START_BACKGROUND_RUNS"]
        ):
            worker = PersistentAssessmentWorker(
                app,
                session_store,
                poll_seconds=app.config["WORKER_POLL_SECONDS"],
            )
            worker.start()
            atexit.register(worker.stop)
            app.extensions["assessment_queue"] = worker
        else:
            app.extensions["assessment_queue"] = InProcessAssessmentQueue(
                app,
                enabled=app.config["START_BACKGROUND_RUNS"],
            )
    app.register_blueprint(review_blueprint)

    @app.after_request
    def _set_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.path.startswith("/api/"):
            existing_cc = response.headers.get("Cache-Control", "")
            if not existing_cc:
                response.headers["Cache-Control"] = "no-store"
            elif "no-store" not in existing_cc.lower():
                response.headers["Cache-Control"] = f"no-store, {existing_cc}"
        return response

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            advisory_note=ADVISORY_NOTE,
            recommendation_note=RECOMMENDATION_NOTE,
            model_provider=app.config.get("MODEL_PROVIDER", "anthropic"),
        )

    @app.get("/health")
    def health():
        queue = app.extensions["assessment_queue"]
        worker_state = getattr(queue, "worker_state", "not_applicable")
        healthy = worker_state != "stopped"
        health_payload = {
            "status": "ok" if healthy else "degraded",
            "release": app.config["APP_RELEASE"],
            "storage": getattr(
                app.extensions["session_store"], "storage_mode", "volatile"
            ),
            "queue": getattr(queue, "mode", "configured"),
            "worker": worker_state,
        }
        if app.config.get("MODEL_PROVIDER", "anthropic") != "anthropic":
            health_payload["provider"] = app.config["MODEL_PROVIDER"]
            health_payload["research_provider"] = app.config.get(
                "RESEARCH_PROVIDER", "mai_google"
            )
        payload = jsonify(health_payload)
        # A dead worker leaves every later review queued forever, so the health
        # check must fail and let the platform replace the instance.
        return payload if healthy else (payload, 503)

    @app.post("/api/admin/probe-mai")
    def probe_mai():
        if (
            app.config.get("POSIT_ENABLE_PROBE") is not True
            or app.config.get("MODEL_PROVIDER") != "mai_posit"
        ):
            return jsonify(error="Not found."), 404
        gateway = app.extensions.get("mai_gateway")
        if gateway is None:
            return jsonify(error="mAI gateway is unavailable."), 503
        body = request.get_json(silent=True)
        if body is not None and not isinstance(body, dict):
            return jsonify(error="Invalid probe payload."), 400
        body = body or {}
        raw_candidates = body.get("candidates")
        if raw_candidates is None:
            candidates = (app.config["MAI_REVIEW_MODEL_ID"],)
        elif (
            isinstance(raw_candidates, list)
            and 1 <= len(raw_candidates) <= 4
            and all(
                isinstance(item, str)
                and item.strip()
                and item.strip().isascii()
                and all(ord(ch) >= 32 and ord(ch) != 127 for ch in item.strip())
                for item in raw_candidates
            )
        ):
            candidates = tuple(dict.fromkeys(item.strip() for item in raw_candidates))
        else:
            return jsonify(error="Invalid probe model candidates."), 400

        raw_max_tokens = body.get("max_tokens")
        if raw_max_tokens is not None and (
            type(raw_max_tokens) is not int or not (1 <= raw_max_tokens <= 64_000)
        ):
            return jsonify(error="Invalid probe max_tokens."), 400
        sample_query = body.get("sample_query", False)
        if type(sample_query) is not bool:
            return jsonify(error="Invalid probe sample_query."), 400

        models = (
            gateway.probe(candidates, max_tokens=raw_max_tokens)
            if raw_max_tokens is not None
            else gateway.probe(candidates)
        )
        search_result = None
        if body.get("probe_search", True):
            research_gateway = app.extensions.get("mai_research_gateway")
            if research_gateway is not None:
                search_result = (
                    research_gateway.probe_search(sample_query=True)
                    if sample_query
                    else research_gateway.probe_search()
                )
        return jsonify(
            provider="mai_posit",
            models=models,
            search=search_result,
        )

    return app


def create_smoke_app(
    *,
    start_background_runs: bool = True,
    enable_peer_email_draft: bool = False,
) -> Flask:
    """Create the explicit, provider-free development smoke application."""
    root = Path(__file__).resolve().parents[2]
    registry = root / "tests" / "fixtures" / "registry_bundle.synthetic.json"
    registry_hash = sha256(registry.read_bytes()).hexdigest()
    config = {
        "APP_RELEASE": "deterministic-smoke",
        "APP_ENV": "development",
        "SMOKE_MODE": True,
        "ENABLE_PEER_EMAIL_DRAFT": enable_peer_email_draft,
        "START_BACKGROUND_RUNS": start_background_runs,
        "REGISTRY_BUNDLE_PATH": str(registry),
        "REGISTRY_BUNDLE_SHA256": registry_hash,
        "ALLOW_SYNTHETIC_REGISTRY": True,
        "ANTHROPIC_API_KEY": "",
        "ANTHROPIC_MODEL_ID": "deterministic-smoke",
        "ANTHROPIC_REVIEW_MODEL_ID": "deterministic-smoke",
        "MAX_CONTENT_LENGTH": MAX_UPLOAD_BYTES,
        "RESEARCH_MAX_ATTEMPTS": 1,
        "RESEARCH_ATTEMPT_TIMEOUT_SECONDS": 5.0,
        "RESEARCH_TOTAL_BUDGET_SECONDS": 15.0,
        "RESEARCH_MINIMUM_CLAIMS": 4,
        "RESEARCH_MINIMUM_PUBLISHERS": 2,
        "RESEARCH_RETRY_BACKOFF_SECONDS": 0.0,
        "RESEARCH_RECOVERY_TIMEOUT_SECONDS": 1.0,
        "RESEARCH_RECOVERY_MAX_BYTES": 500_000,
        "RELIEFWEB_APP_NAME": "",
        "SESSION_TTL_SECONDS": 3_600,
        "TESTING": False,
    }
    from .smoke import build_smoke_services

    config = build_config(config, use_environment=False)
    services = build_smoke_services(config)
    services["_smoke_mode"] = True
    return create_app(config, services=services, use_environment=False)
