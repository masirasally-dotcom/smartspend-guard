import base64
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import httpx
from dotenv import load_dotenv

load_dotenv()

EAT = timezone(timedelta(hours=3))

# Simple in-memory cache so we don't request a new OAuth token on every STK push
_TOKEN_CACHE: Dict[str, Any] = {
    "access_token": None,
    "expires_at": 0.0,
}


def get_daraja_config() -> Dict[str, str]:
    env = os.getenv("DARAJA_ENV", "sandbox").lower()
    base_url = (
        "https://sandbox.safaricom.co.ke"
        if env == "sandbox"
        else "https://api.safaricom.co.ke"
    )
    return {
        "env": env,
        "base_url": base_url,
        "consumer_key": os.getenv("DARAJA_CONSUMER_KEY", ""),
        "consumer_secret": os.getenv("DARAJA_CONSUMER_SECRET", ""),
        "shortcode": os.getenv("DARAJA_SHORTCODE", "174379"),
        "passkey": os.getenv("DARAJA_PASSKEY", ""),
        "callback_url": os.getenv("DARAJA_CALLBACK_URL", ""),
    }


def normalize_phone_number(phone: str) -> str:
    """Normalize Kenyan phone numbers to 254XXXXXXXXX (12 digits, no + or leading 0)."""
    cleaned = re.sub(r"[\s\-+]", "", phone.strip())
    if cleaned.startswith("0") and len(cleaned) == 10:
        cleaned = "254" + cleaned[1:]
    elif len(cleaned) == 9 and (cleaned.startswith("7") or cleaned.startswith("1")):
        cleaned = "254" + cleaned

    if not re.fullmatch(r"254[71]\d{8}", cleaned):
        raise ValueError(
            "Invalid phone number. Use format 2547XXXXXXXX, 2541XXXXXXXX, or 07XXXXXXXX."
        )
    return cleaned


def validate_amount_kes(amount: Any) -> int:
    """Daraja STK Push requires a positive whole integer amount in KES."""
    if isinstance(amount, bool):
        raise ValueError("Amount must be a positive integer.")
    try:
        numeric = float(amount)
    except (TypeError, ValueError) as exc:
        raise ValueError("Amount must be a valid number.") from exc

    if numeric <= 0 or not numeric.is_integer():
        raise ValueError("Amount must be a positive whole integer in KES.")
    return int(numeric)


def generate_stk_password(
    shortcode: str, passkey: str, timestamp: Optional[str] = None
) -> tuple[str, str]:
    """Generate Base64(ShortCode + Passkey + Timestamp) and return (password, timestamp)."""
    ts = timestamp or datetime.now(EAT).strftime("%Y%m%d%H%M%S")
    raw = f"{shortcode}{passkey}{ts}".encode("utf-8")
    encoded = base64.b64encode(raw).decode("utf-8")
    return encoded, ts


def get_access_token(client: Optional[httpx.Client] = None) -> str:
    """Fetch and cache OAuth2 Bearer token from Daraja (~55 min TTL)."""
    now = time.time()
    if _TOKEN_CACHE["access_token"] and now < _TOKEN_CACHE["expires_at"]:
        return _TOKEN_CACHE["access_token"]

    cfg = get_daraja_config()
    if not cfg["consumer_key"] or not cfg["consumer_secret"]:
        raise RuntimeError("Missing DARAJA_CONSUMER_KEY or DARAJA_CONSUMER_SECRET.")

    url = f"{cfg['base_url']}/oauth/v1/generate?grant_type=client_credentials"
    auth = (cfg["consumer_key"], cfg["consumer_secret"])

    if client is not None:
        resp = client.get(url, auth=auth, timeout=15.0)
    else:
        with httpx.Client() as http_client:
            resp = http_client.get(url, auth=auth, timeout=15.0)

    resp.raise_for_status()
    data = resp.json()
    token = data.get("access_token")
    if not token:
        raise RuntimeError("Daraja OAuth response did not contain access_token.")

    _TOKEN_CACHE["access_token"] = token
    _TOKEN_CACHE["expires_at"] = now + 3300  # 55 minutes
    return token


def initiate_stk_push(
    phone: str,
    amount_kes: int,
    account_reference: str = "SmartSpend",
    transaction_desc: str = "SmartSpend Guard Payment",
    client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    """Send an M-Pesa Express (STK Push) request via Daraja."""
    cfg = get_daraja_config()
    normalized_phone = normalize_phone_number(phone)
    valid_amount = validate_amount_kes(amount_kes)

    token = get_access_token(client=client)
    password, timestamp = generate_stk_password(cfg["shortcode"], cfg["passkey"])

    payload = {
        "BusinessShortCode": cfg["shortcode"],
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": "CustomerPayBillOnline",
        "Amount": valid_amount,
        "PartyA": normalized_phone,
        "PartyB": cfg["shortcode"],
        "PhoneNumber": normalized_phone,
        "CallBackURL": cfg["callback_url"],
        "AccountReference": account_reference[:12],
        "TransactionDesc": transaction_desc[:13],
    }

    url = f"{cfg['base_url']}/mpesa/stkpush/v1/processrequest"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    if client is not None:
        resp = client.post(url, json=payload, headers=headers, timeout=20.0)
    else:
        with httpx.Client() as http_client:
            resp = http_client.post(url, json=payload, headers=headers, timeout=20.0)

    resp.raise_for_status()
    return resp.json()