from unittest.mock import MagicMock

import pytest
import daraja


@pytest.fixture(autouse=True)
def reset_token_cache():
    daraja._TOKEN_CACHE["access_token"] = None
    daraja._TOKEN_CACHE["expires_at"] = 0.0
    yield
    daraja._TOKEN_CACHE["access_token"] = None
    daraja._TOKEN_CACHE["expires_at"] = 0.0


def test_normalize_phone_number():
    assert daraja.normalize_phone_number("0708374149") == "254708374149"
    assert daraja.normalize_phone_number("+254 708 374 149") == "254708374149"
    assert daraja.normalize_phone_number("708374149") == "254708374149"
    assert daraja.normalize_phone_number("254110123456") == "254110123456"

    with pytest.raises(ValueError):
        daraja.normalize_phone_number("12345")


def test_validate_amount_kes():
    assert daraja.validate_amount_kes(150) == 150
    assert daraja.validate_amount_kes("500") == 500
    assert daraja.validate_amount_kes(100.0) == 100

    with pytest.raises(ValueError):
        daraja.validate_amount_kes(100.50)

    with pytest.raises(ValueError):
        daraja.validate_amount_kes(0)


def test_get_access_token_caches_result(monkeypatch):
    monkeypatch.setenv("DARAJA_CONSUMER_KEY", "test_key")
    monkeypatch.setenv("DARAJA_CONSUMER_SECRET", "test_secret")

    mock_response = MagicMock()
    mock_response.json.return_value = {"access_token": "mock_tok_123"}
    mock_response.raise_for_status.return_value = None

    mock_client = MagicMock()
    mock_client.get.return_value = mock_response

    t1 = daraja.get_access_token(client=mock_client)
    t2 = daraja.get_access_token(client=mock_client)

    assert t1 == "mock_tok_123"
    assert t2 == "mock_tok_123"
    assert mock_client.get.call_count == 1  # Cached on second call


def test_initiate_stk_push(monkeypatch):
    monkeypatch.setenv("DARAJA_CONSUMER_KEY", "test_key")
    monkeypatch.setenv("DARAJA_CONSUMER_SECRET", "test_secret")
    monkeypatch.setenv("DARAJA_SHORTCODE", "174379")
    monkeypatch.setenv("DARAJA_PASSKEY", "test_passkey")
    monkeypatch.setenv("DARAJA_CALLBACK_URL", "https://example.com/api/payments/callback")

    get_resp = MagicMock()
    get_resp.json.return_value = {"access_token": "mock_tok_123"}
    get_resp.raise_for_status.return_value = None

    post_resp = MagicMock()
    post_resp.json.return_value = {
        "ResponseCode": "0",
        "CheckoutRequestID": "ws_CO_TEST_12345",
        "CustomerMessage": "Success. Request accepted for processing",
    }
    post_resp.raise_for_status.return_value = None

    mock_client = MagicMock()
    mock_client.get.return_value = get_resp
    mock_client.post.return_value = post_resp

    result = daraja.initiate_stk_push(
        phone="0708374149",
        amount_kes=250,
        client=mock_client,
    )

    assert result["ResponseCode"] == "0"
    assert result["CheckoutRequestID"] == "ws_CO_TEST_12345"
    mock_client.post.assert_called_once()