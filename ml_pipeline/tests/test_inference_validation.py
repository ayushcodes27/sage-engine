import asyncio
from pathlib import Path
import sys
import threading

import numpy as np
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "inference_service"))
import main

GatewayTelemetry = main.GatewayTelemetry


@pytest.fixture
def valid_telemetry():
    return {
        "session_id": "validation-test",
        "SAGE_Session_Depth": 25,
        "SAGE_Temporal_Variance": 0.2,
        "SAGE_Request_Velocity": 2,
        "SAGE_Behavioral_Diversity": 1,
        "SAGE_Endpoint_Concentration": 0.4,
        "SAGE_Cart_Ratio": 0.1,
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("SAGE_Request_Velocity", float("nan")),
        ("SAGE_Temporal_Variance", float("inf")),
        ("SAGE_Request_Velocity", -0.1),
        ("SAGE_Cart_Ratio", 1.01),
        ("SAGE_Asset_Skip_Ratio", -0.01),
        ("SAGE_NonStatic_Long_Gap_Ratio", float("inf")),
    ],
)
def test_telemetry_rejects_nonfinite_or_out_of_range_features(valid_telemetry, field, value):
    with pytest.raises(ValidationError):
        GatewayTelemetry(**{**valid_telemetry, field: value})


def test_telemetry_accepts_valid_boundary_ratios(valid_telemetry):
    telemetry = GatewayTelemetry(
        **{
            **valid_telemetry,
            "SAGE_Endpoint_Concentration": 1,
            "SAGE_Cart_Ratio": 0,
            "SAGE_Asset_Skip_Ratio": 1,
            "SAGE_NonStatic_Long_Gap_Ratio": 0,
        }
    )

    assert telemetry.SAGE_Endpoint_Concentration == 1
    assert telemetry.SAGE_Asset_Skip_Ratio == 1


@pytest.mark.asyncio
async def test_prediction_does_not_expose_internal_model_errors(monkeypatch, valid_telemetry):
    class BrokenModel:
        def predict_proba(self, _features):
            raise RuntimeError("private model path")

    monkeypatch.setattr(main, "PROD_MODEL", BrokenModel())
    monkeypatch.setattr(main, "SHADOW_MODEL", None)
    monkeypatch.setattr(main, "EXTRA_SHADOWS", [])

    with pytest.raises(HTTPException) as error:
        await main.predict_anomaly(GatewayTelemetry(**valid_telemetry))

    assert error.value.status_code == 500
    assert error.value.detail == "Inference failed"
    assert "private model path" not in error.value.detail


@pytest.mark.asyncio
async def test_model_inference_does_not_block_the_event_loop(monkeypatch, valid_telemetry):
    started = threading.Event()
    release = threading.Event()

    class BlockingModel:
        def predict_proba(self, _features):
            started.set()
            if not release.wait(timeout=1):
                raise RuntimeError("test timed out waiting for release")
            return np.array([[0.8, 0.2]])

    monkeypatch.setattr(main, "PROD_MODEL", BlockingModel())
    monkeypatch.setattr(main, "SHADOW_MODEL", None)
    monkeypatch.setattr(main, "EXTRA_SHADOWS", [])

    prediction = asyncio.create_task(main.predict_anomaly(GatewayTelemetry(**valid_telemetry)))
    assert await asyncio.to_thread(started.wait, 1)

    try:
        await asyncio.wait_for(asyncio.sleep(0.01), timeout=0.1)
        assert not prediction.done()
    finally:
        release.set()

    result = await prediction
    assert result.bot_probability == 0.2


def test_health_check_reports_degraded_without_model_and_hides_extra_shadow_objects(monkeypatch):
    monkeypatch.setattr(main, "PROD_MODEL", None)
    monkeypatch.setattr(main, "SHADOW_MODEL", None)
    monkeypatch.setattr(main, "EXTRA_SHADOWS", [{"name": "extra-shadow", "model": object(), "threshold": 0.5}])

    payload = main.health_check()

    assert payload["status"] == "degraded"
    assert payload["prod_model_loaded"] is False
    assert payload["shadow_model_loaded"] is False
    assert payload["classes"] == []
    assert payload["extra_shadows"] == [{"name": "extra-shadow", "threshold": 0.5}]
