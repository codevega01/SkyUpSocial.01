import os
from datetime import datetime, timedelta, timezone

import httpx

TOKEN_ENDPOINTS = {
    "LinkedIn": "https://www.linkedin.com/oauth/v2/accessToken",
    "X": "https://api.x.com/2/oauth2/token",
    "TikTok": "https://open.tiktokapis.com/v2/oauth/token/",
}


async def refresh_access_token(
    platform: str, refresh_token: str
) -> tuple[str, str | None, datetime]:
    endpoint = TOKEN_ENDPOINTS.get(platform)
    prefix = {"LinkedIn": "LINKEDIN", "X": "X", "TikTok": "TIKTOK"}.get(platform)
    client_id_key = "TIKTOK_CLIENT_KEY" if platform == "TikTok" else f"{prefix}_CLIENT_ID"
    client_id = os.getenv(client_id_key, "")
    client_secret = os.getenv(f"{prefix}_CLIENT_SECRET", "")
    if not endpoint or not client_id or not client_secret:
        raise RuntimeError(f"Reconnect the {platform} account; token refresh is not configured.")

    payload = {"grant_type": "refresh_token", "refresh_token": refresh_token}
    if platform == "X":
        payload["client_id"] = client_id
    elif platform == "TikTok":
        payload["client_key"] = client_id
        payload["client_secret"] = client_secret
    else:
        payload["client_id"] = client_id
        payload["client_secret"] = client_secret
    auth = (client_id, client_secret) if platform == "X" else None
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(endpoint, data=payload, auth=auth)
        if response.is_error:
            raise RuntimeError(f"Reconnect the {platform} account; its refresh token was rejected.")
        result = response.json()
    if platform == "TikTok":
        result = result.get("data", result)
    access_token = result.get("access_token")
    if not access_token:
        raise RuntimeError(
            f"Reconnect the {platform} account; the provider did not renew its token."
        )
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(result.get("expires_in", 3600)))
    return access_token, result.get("refresh_token"), expires_at
