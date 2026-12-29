"""Tests for the session used by ecobee API requests."""

import pytest
import requests
import requests_mock as rm_module

from pyecobee import (
    Ecobee,
    EcobeeApiError,
    EcobeeConnectionError,
    ExpiredTokenError,
    InvalidTokenError,
)
from pyecobee.const import (
    ECOBEE_ACCESS_TOKEN,
    ECOBEE_API_KEY,
    ECOBEE_API_VERSION,
    ECOBEE_BASE_URL,
    ECOBEE_DEFAULT_TIMEOUT,
    ECOBEE_ENDPOINT_AUTH,
    ECOBEE_ENDPOINT_THERMOSTAT,
)


@pytest.mark.parametrize(
    "args, kwargs",
    [
        ((), {}),
        (("ecobee.conf",), {}),
        ((None, {}), {}),
        ((), {"config_filename": "ecobee.conf"}),
        ((), {"config": {}}),
        ((), {"config": {}, "session": None}),
    ],
)
def test_default_session_is_per_instance(args: tuple, kwargs: dict) -> None:
    """Existing constructor forms each get their own session, even without config."""
    first = Ecobee(*args, **kwargs)
    second = Ecobee(*args, **kwargs)
    try:
        assert isinstance(first._session, requests.Session)
        assert first._session is not second._session
    finally:
        first._session.close()
        second._session.close()


def test_request_reuses_injected_session(requests_mock: rm_module.Mocker) -> None:
    """Repeated API calls use the injected session and preserve request arguments."""
    url = f"{ECOBEE_BASE_URL}/{ECOBEE_API_VERSION}/{ECOBEE_ENDPOINT_THERMOSTAT}"
    payload = {"status": {"code": 0}}
    requests_mock.post(url, json=payload)
    params = {"format": "json"}
    body = {"selection": {"selectionType": "registered"}}

    with requests.Session() as session:
        session.headers["X-Test-Session"] = "injected"
        ecobee = Ecobee(config={ECOBEE_ACCESS_TOKEN: "test-token"}, session=session)
        for _ in range(2):
            assert ecobee._request(
                "POST", ECOBEE_ENDPOINT_THERMOSTAT, "test request", params, body
            ) == payload

        assert ecobee._session is session

    assert requests_mock.call_count == 2
    for request in requests_mock.request_history:
        assert request.headers["X-Test-Session"] == "injected"
        assert request.headers["Authorization"] == "Bearer test-token"
        assert request.headers["Content-Type"] == "application/json;charset=UTF-8"
        assert request.qs == {"format": ["json"]}
        assert request.json() == body
        assert request.timeout == ECOBEE_DEFAULT_TIMEOUT


def test_request_raises_connection_error_on_timeout(
    requests_mock: rm_module.Mocker,
) -> None:
    """Timeouts raise EcobeeConnectionError instead of returning None."""
    url = f"{ECOBEE_BASE_URL}/{ECOBEE_API_VERSION}/{ECOBEE_ENDPOINT_THERMOSTAT}"
    requests_mock.get(url, exc=requests.exceptions.ConnectTimeout("timed out"))

    ecobee = Ecobee(config={ECOBEE_ACCESS_TOKEN: "test-token"})
    with pytest.raises(EcobeeConnectionError):
        ecobee.get_thermostats()


def test_request_raises_connection_error_on_network_failure(
    requests_mock: rm_module.Mocker,
) -> None:
    """Connection errors raise EcobeeConnectionError."""
    url = f"{ECOBEE_BASE_URL}/{ECOBEE_API_VERSION}/{ECOBEE_ENDPOINT_THERMOSTAT}"
    requests_mock.get(url, exc=requests.exceptions.ConnectionError("dns failed"))

    ecobee = Ecobee(config={ECOBEE_ACCESS_TOKEN: "test-token"})
    with pytest.raises(EcobeeConnectionError):
        ecobee.get_thermostats()


def test_request_raises_api_error_on_http_error(
    requests_mock: rm_module.Mocker,
) -> None:
    """Non-auth HTTP errors raise EcobeeApiError."""
    url = f"{ECOBEE_BASE_URL}/{ECOBEE_API_VERSION}/{ECOBEE_ENDPOINT_THERMOSTAT}"
    requests_mock.get(url, status_code=503, json={"status": {"code": 4, "message": "down"}})

    ecobee = Ecobee(config={ECOBEE_ACCESS_TOKEN: "test-token"})
    with pytest.raises(EcobeeApiError):
        ecobee.get_thermostats()


def test_request_raises_token_errors_on_status_codes(
    requests_mock: rm_module.Mocker,
) -> None:
    """Ecobee 500 status code 14 raises ExpiredTokenError and 1/16 raise InvalidTokenError."""
    url = f"{ECOBEE_BASE_URL}/{ECOBEE_API_VERSION}/{ECOBEE_ENDPOINT_THERMOSTAT}"
    ecobee = Ecobee(config={ECOBEE_ACCESS_TOKEN: "test-token"})

    requests_mock.get(url, status_code=500, json={"status": {"code": 14}})
    with pytest.raises(ExpiredTokenError):
        ecobee._request("GET", ECOBEE_ENDPOINT_THERMOSTAT, "test")

    requests_mock.get(url, status_code=500, json={"status": {"code": 16}})
    with pytest.raises(InvalidTokenError):
        ecobee._request("GET", ECOBEE_ENDPOINT_THERMOSTAT, "test")


def test_request_pin_returns_false_on_api_error(
    requests_mock: rm_module.Mocker,
) -> None:
    """request_pin continues to return False on HTTP/network errors."""
    url = f"{ECOBEE_BASE_URL}/{ECOBEE_ENDPOINT_AUTH}"
    requests_mock.get(url, status_code=500, json={"error": "server_error"})

    ecobee = Ecobee(config={ECOBEE_API_KEY: "bad-key"})
    assert ecobee.request_pin() is False


def test_update_climate_sensors_does_not_mutate_cache_on_failure(
    requests_mock: rm_module.Mocker,
) -> None:
    """Failed update_climate_sensors POST leaves cached program untouched."""
    url = f"{ECOBEE_BASE_URL}/{ECOBEE_API_VERSION}/{ECOBEE_ENDPOINT_THERMOSTAT}"
    requests_mock.post(url, exc=requests.exceptions.ConnectTimeout("timed out"))

    ecobee = Ecobee(config={ECOBEE_ACCESS_TOKEN: "test-token"})
    ecobee.thermostats = [
        {
            "identifier": "12345",
            "program": {
                "currentClimateRef": "home",
                "climates": [
                    {
                        "name": "Home",
                        "sensors": [{"id": "ei:0:1", "name": "Thermostat"}],
                    }
                ],
            },
            "remoteSensors": [
                {"id": "ei:0", "name": "Thermostat"},
                {"id": "rs:100", "name": "Bedroom"},
            ],
        }
    ]

    with pytest.raises(EcobeeConnectionError):
        ecobee.update_climate_sensors(0, "Home", sensor_ids=["rs:100"])

    assert ecobee.thermostats[0]["program"]["currentClimateRef"] == "home"
    assert ecobee.thermostats[0]["program"]["climates"][0]["sensors"] == [
        {"id": "ei:0:1", "name": "Thermostat"}
    ]

    requests_mock.post(url, json={"status": {"code": 0}})
    ecobee.update_climate_sensors(0, "Home", sensor_ids=["rs:100"])
    assert ecobee.thermostats[0]["program"]["currentClimateRef"] == "home"
    assert ecobee.thermostats[0]["program"]["climates"][0]["sensors"] == [
        {"id": "rs:100:1", "name": "Bedroom"}
    ]




def test_set_fan_mode_keeps_hold_temp_decimals(
    requests_mock: rm_module.Mocker,
) -> None:
    """set_fan_mode sends hold temperatures in tenths without dropping decimals."""
    url = f"{ECOBEE_BASE_URL}/{ECOBEE_API_VERSION}/{ECOBEE_ENDPOINT_THERMOSTAT}"
    requests_mock.post(url, json={"status": {"code": 0}})

    ecobee = Ecobee(config={ECOBEE_ACCESS_TOKEN: "test-token"})
    ecobee.thermostats = [{"identifier": "12345"}]

    ecobee.set_fan_mode(
        0, "on", "nextTransition", coolHoldTemp=74.5, heatHoldTemp=70.7
    )

    params = requests_mock.last_request.json()["functions"][0]["params"]
    assert params["coolHoldTemp"] == 745
    assert params["heatHoldTemp"] == 707
