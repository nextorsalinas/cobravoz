"""Automated tests for CobraVoz orchestrator, appointments, Pey client, and webhooks."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import normalize_expiration
from app.services.db import CobroRepository
from app.services.parser import parse_orchestrator_with_rules, parse_with_rules
from app.services.pey import PeyClient, verify_webhook_signature


def _test_settings(webhook_secret: str = "whsec_test_123") -> Settings:
    return Settings(
        pey_api_key="sk_test_dummy",
        pey_api_base_url="https://api.pey.mx",
        pey_webhook_secret=webhook_secret,
        gemini_api_key="",
        gemini_live_model="gemini-2.5-flash-native-audio-preview-12-2025",
        gemini_text_model="gemini-2.5-flash",
        gcp_project_id="",
        firestore_collection="cobros",
    )


def _mock_pey_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/codi/qr"
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["expiration"] == 0 or payload["expiration"] >= 360
        return httpx.Response(
            200,
            json={
                "codiQrId": f"01TESTQR{payload['numRef']}",
                "numRef": payload["numRef"],
                "qr": "codi://pay?ref=" + payload["numRef"],
            },
        )

    return httpx.MockTransport(handler)


def test_health_and_index_html() -> None:
    settings = _test_settings()
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["app"] == "CobraVoz"
    assert body["db_backend"] == "memory"
    assert body["categories"] == [
        "Peinados",
        "Cortes",
        "Uñas",
        "Maquillaje",
        "Servicio capilar",
        "Otros",
    ]

    page = client.get("/")
    assert page.status_code == 200
    assert "CobraVoz" in page.text
    for text_item in ("Peinados", "Cortes", "Uñas", "Maquillaje", "Servicio capilar", "Citas", "Adelantos", "Por cobrar"):
        assert text_item in page.text


def test_parser_categories_and_adelanto() -> None:
    p1 = parse_with_rules("Cobra $350 a Sofía por peinado")
    assert p1.amount == 350.0
    assert p1.cliente == "Sofía"
    assert p1.categoria == "Peinados"
    assert p1.tipo == "servicio"

    p2 = parse_with_rules("Cobra $180 a Luis por corte")
    assert p2.categoria == "Cortes"

    p3 = parse_with_rules("Cobra $280 a Carla por gelish en uñas")
    assert p3.categoria == "Uñas"

    p4 = parse_with_rules("Cobra $100 de apartado a Laura para el sábado por maquillaje")
    assert p4.amount == 100.0
    assert p4.cliente == "Laura"
    assert p4.categoria == "Maquillaje"
    assert p4.tipo == "adelanto"
    assert p4.cita_fecha is not None and "sábado" in p4.cita_fecha.lower()

    p4b = parse_with_rules("Cobra $150 de adelanto a Elena por tinte")
    assert p4b.tipo == "adelanto"
    assert p4b.categoria == "Servicio capilar"

    p5 = parse_with_rules("Cobra $250 a Ana por tinte")
    assert p5.categoria == "Servicio capilar"

    p6 = parse_with_rules("Cobra $95 por shampoo")
    assert p6.categoria == "Otros"

    orch_cita = parse_orchestrator_with_rules("Agenda cita a Laura el sábado a las 11 por maquillaje")
    assert orch_cita.intent == "cita"
    assert orch_cita.cliente == "Laura"
    assert orch_cita.categoria == "Maquillaje"
    assert orch_cita.fecha_hora is not None and "sábado" in orch_cita.fecha_hora.lower()

    orch_adelanto = parse_orchestrator_with_rules(
        "Agenda cita a Laura el sábado a las 11 por maquillaje con $100 de adelanto"
    )
    assert orch_adelanto.intent == "cita_con_adelanto"
    assert orch_adelanto.amount == 100.0
    assert orch_adelanto.categoria == "Maquillaje"


def test_expiration_normalization_and_hmac_verification() -> None:
    assert normalize_expiration(300) == 360
    assert normalize_expiration(600) == 600
    assert normalize_expiration(0) == 0

    raw = b'{"type":"codi.qr.payment_received","codiQrId":"qr1"}'
    secret = "my_secret"
    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()

    assert verify_webhook_signature(raw, f"v1,{digest}", secret)
    assert verify_webhook_signature(raw, f"v1={digest}", secret)
    assert not verify_webhook_signature(raw, "v1,deadbeef", secret)


def test_end_to_end_charge_and_idempotent_webhook() -> None:
    secret = "whsec_e2e"
    settings = _test_settings(webhook_secret=secret)
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    created_resp = client.post(
        "/api/cobros/texto",
        json={"text": "Cobra $250 a Ana por tinte", "expiration": 300},
    )
    assert created_resp.status_code == 200
    created = created_resp.json()
    assert created["expiration"] == 360
    assert created["categoria"] == "Servicio capilar"
    assert created["estado"] == "pendiente"
    assert created["qr_image_data_url"].startswith("data:image/png;base64,")

    resumen_before = client.get("/api/resumen-dia").json()
    assert resumen_before["total_pagado"] == 0.0
    assert resumen_before["total_pendiente"] == 250.0
    assert resumen_before["conteo_pendientes"] == 1

    webhook_payload = json.dumps(
        {
            "amount": 250,
            "apiKeyId": "01KEY",
            "codiQrId": created["codi_qr_id"],
            "concept": "tinte",
            "datePaid": 1790724818,
            "numRef": created["num_ref"],
            "transactionId": "01TXN999",
            "type": "codi.qr.payment_received",
        }
    ).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), webhook_payload, hashlib.sha256).hexdigest()

    wh1 = client.post(
        "/webhooks/pey",
        content=webhook_payload,
        headers={"webhook-signature": f"v1,{sig}", "Content-Type": "application/json"},
    )
    assert wh1.status_code == 200
    assert wh1.json()["newly_paid"] is True
    assert wh1.json()["estado"] == "pagado"

    wh2 = client.post(
        "/webhooks/pey",
        content=webhook_payload,
        headers={"webhook-signature": f"v1,{sig}", "Content-Type": "application/json"},
    )
    assert wh2.status_code == 200
    assert wh2.json()["newly_paid"] is False

    resumen_after = client.get("/api/resumen-dia").json()
    assert resumen_after["total_pagado"] == 250.0
    assert resumen_after["total_pendiente"] == 0.0
    assert resumen_after["conteo_pagados"] == 1
    capilar = next(
        c for c in resumen_after["por_categoria"] if c["categoria"] == "Servicio capilar"
    )
    assert capilar["total"] == 250.0
    assert capilar["conteo"] == 1
    assert capilar["porcentaje"] == 100.0


def test_orchestrator_cita_without_adelanto() -> None:
    settings = _test_settings()
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    resp = client.post(
        "/api/orquestar",
        json={"text": "Agenda cita a Sofía el viernes a las 4 pm por peinado"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "cita"
    assert body["cobro"] is None
    assert body["cita"]["cliente"] == "Sofía"
    assert body["cita"]["categoria"] == "Peinados"
    assert body["cita"]["estado"] == "agendada"

    citas = client.get("/api/citas").json()
    assert len(citas) == 1
    assert citas[0]["estado"] == "agendada"


def test_orchestrator_cita_with_adelanto_confirms_on_webhook() -> None:
    secret = "whsec_cita"
    settings = _test_settings(webhook_secret=secret)
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    resp = client.post(
        "/api/orquestar",
        json={"text": "Agenda cita a Laura el sábado a las 11 por maquillaje con $100 de adelanto"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "cita_con_adelanto"
    assert body["cobro"]["tipo"] == "adelanto"
    assert body["cobro"]["amount"] == 100.0
    assert body["cita"]["estado"] == "pendiente_adelanto"
    assert body["cita"]["adelanto_pagado"] is False

    payload = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "codiQrId": body["cobro"]["codi_qr_id"],
            "transactionId": "01TXNCITA",
            "datePaid": 1790724818,
        }
    ).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

    wh = client.post(
        "/webhooks/pey",
        content=payload,
        headers={"webhook-signature": f"v1,{sig}", "Content-Type": "application/json"},
    )
    assert wh.status_code == 200
    assert wh.json()["newly_paid"] is True

    citas = client.get("/api/citas").json()
    assert citas[0]["estado"] == "confirmada"
    assert citas[0]["adelanto_pagado"] is True

    resumen = client.get("/api/resumen-dia").json()
    assert resumen["total_pagado"] == 100.0
    assert resumen["conteo_adelantos"] == 1
    assert resumen["conteo_citas"] == 1


def test_webhook_root_alias_and_wrapped_payload() -> None:
    secret = "whsec_alias"
    settings = _test_settings(webhook_secret=secret)
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    created = client.post("/api/cobros/texto", json={"text": "Cobra $180 a Luis por corte"}).json()
    payload = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "data": {
                "codiQrId": created["codi_qr_id"],
                "transactionId": "01TXNALIAS",
                "datePaid": 1790724818,
            },
        }
    ).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

    resp = client.post(
        "/webhooks",
        content=payload,
        headers={"webhook-signature": f"v1,{sig}", "Content-Type": "application/json"},
    )
    assert resp.status_code == 200
    assert resp.json()["newly_paid"] is True
    assert resp.json()["estado"] == "pagado"


def test_pwa_manifest_and_service_worker() -> None:
    settings = _test_settings()
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    manifest_resp = client.get("/manifest.webmanifest")
    assert manifest_resp.status_code == 200
    manifest = manifest_resp.json()
    assert manifest["short_name"] == "CobraVoz"
    assert manifest["display"] == "standalone"
    assert manifest["theme_color"] == "#0ea5e9"
    assert len(manifest["icons"]) == 2

    sw_resp = client.get("/sw.js")
    assert sw_resp.status_code == 200
    assert sw_resp.headers.get("service-worker-allowed") == "/"

    for icon_path in ("/static/icons/icon-192.png", "/static/icons/icon-512.png", "/static/icons/apple-touch-icon.png"):
        icon_resp = client.get(icon_path)
        assert icon_resp.status_code == 200
        assert icon_resp.content[:4] == b"\x89PNG"
