import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
from sqlalchemy import select, update

from app.config import publishing_enabled
from app.models import PlatformAccount, Post, Publication
from app.services.provider_tokens import refresh_access_token
from app.storage import MEDIA_LINK_TTL, MEDIA_TYPES, media_signature, resolve_attachment
from app.token_vault import decrypt_token, encrypt_token
from database.session import SessionLocal

logger = logging.getLogger(__name__)


async def publish_delivery(delivery_id: UUID) -> None:
    if not publishing_enabled():
        return
    with SessionLocal() as db:
        due = select(Post.id).where(
            Post.status == "approved",
            Post.scheduled_at.is_(None) | (Post.scheduled_at <= datetime.now(timezone.utc)),
        )
        claimed = db.execute(
            update(Publication)
            .where(
                Publication.id == delivery_id,
                Publication.status == "queued",
                Publication.post_id.in_(due),
            )
            .values(status="publishing", attempts=Publication.attempts + 1)
        )
        if not claimed.rowcount:
            return
        db.commit()
        delivery = db.get(Publication, delivery_id)
        post = db.get(Post, delivery.post_id) if delivery else None
        if not delivery or not post:
            return
        if delivery.platform == "WhatsApp Business":
            delivery.status = "manual_required"
            delivery.error = "Open WhatsApp on your phone and publish this status manually."
            db.commit()
            return
        account = None
        selected_account_id = (post.platform_options or {}).get(delivery.platform)
        if selected_account_id:
            try:
                account_uuid = UUID(str(selected_account_id))
            except ValueError:
                account_uuid = None
            if account_uuid is not None:
                account = db.scalar(
                    select(PlatformAccount).where(
                        PlatformAccount.id == account_uuid,
                        PlatformAccount.tenant_id == post.tenant_id,
                        PlatformAccount.platform == delivery.platform,
                    )
                )
        if account is None and not selected_account_id:
            account = db.scalar(
                select(PlatformAccount).where(
                    PlatformAccount.tenant_id == post.tenant_id,
                    PlatformAccount.platform == delivery.platform,
                )
            )
        if account is None:
            delivery.status = "failed"
            delivery.error = f"No {delivery.platform} account is connected to this workspace."
            db.commit()
            return
        platform = delivery.platform
        account_id = account.external_id
        caption = post.caption or ""
        if post.kind == "article":
            public_base = os.getenv("PUBLIC_API_BASE_URL", "").rstrip("/")
            if public_base:
                article_url = f"{public_base}/articles/{post.id}"
                if article_url not in caption:
                    caption = f"{caption} {article_url}".strip()
        post_snapshot = {
            "caption": caption,
            "media_name": post.media_name,
            "media_kind": post.media_kind,
            "media_url": post.media_url,
            "tenant_id": str(post.tenant_id),
        }
        try:
            token = decrypt_token(account.access_token_encrypted)
            now = datetime.now(timezone.utc)
            if account.expires_at and account.expires_at <= now + timedelta(minutes=5):
                if not account.refresh_token_encrypted:
                    raise RuntimeError(
                        f"Reconnect the {platform} account; its access token expired."
                    )
                token, refreshed, account.expires_at = await refresh_access_token(
                    platform, decrypt_token(account.refresh_token_encrypted)
                )
                account.access_token_encrypted = encrypt_token(token)
                if refreshed:
                    account.refresh_token_encrypted = encrypt_token(refreshed)
                db.commit()
            status, external_id, note = await _publish(platform, account_id, token, post_snapshot)
            delivery.status = status
            delivery.external_id = external_id[:255] if external_id else None
            delivery.error = note
            if status == "published":
                delivery.published_at = datetime.now(timezone.utc)
            db.commit()
            remaining = db.scalar(
                select(Publication)
                .where(
                    Publication.post_id == post.id,
                    Publication.status != "published",
                )
                .limit(1)
            )
            if remaining is None:
                post.status = "posted"
                db.commit()
        except Exception as error:
            delivery.status = "failed"
            delivery.error = _safe_error(error)
            db.commit()


def _safe_error(error: Exception) -> str:
    if isinstance(error, httpx.HTTPStatusError):
        return f"The platform returned HTTP {error.response.status_code}."
    if isinstance(error, httpx.RequestError):
        return "Could not reach the platform publishing API."
    if isinstance(error, (ValueError, RuntimeError)):
        return str(error)[:1000]
    logger.exception("Unexpected platform publishing error", exc_info=error)
    return "Publishing failed due to an unexpected server error."


def _media_file(post: dict[str, str | None]) -> tuple[str, bytes, str]:
    path = resolve_attachment(post["tenant_id"] or "", post["media_url"] or "")
    return path.name, path.read_bytes(), MEDIA_TYPES[path.suffix]


def _public_media_url(post: dict[str, str | None]) -> str:
    base = os.getenv("PUBLIC_API_BASE_URL", "").rstrip("/")
    secret = os.getenv("MEDIA_SIGNING_SECRET", "")
    if not base or not secret:
        raise ValueError("Instagram publishing needs PUBLIC_API_BASE_URL and MEDIA_SIGNING_SECRET.")
    tenant_id = post["tenant_id"] or ""
    path = resolve_attachment(tenant_id, post["media_url"] or "")
    expires = int(time.time()) + MEDIA_LINK_TTL
    signature = media_signature(secret, tenant_id, path.name, expires)
    return (
        f"{base}/api/media/public/{tenant_id}/{path.name}?expires={expires}&signature={signature}"
    )


async def _publish(
    platform: str, account_id: str, token: str, post: dict[str, str | None]
) -> tuple[str, str | None, str | None]:
    if platform == "TikTok":
        return await _publish_tiktok(token, post)
    if platform in {"X", "LinkedIn"}:
        if post["media_name"]:
            raise ValueError(f"{platform} publishing currently supports text posts only.")
        return (
            "published",
            await _publish_text(platform, account_id, token, post["caption"] or ""),
            None,
        )
    if platform not in {"Facebook", "Instagram"}:
        raise ValueError(f"Publishing to {platform} is not supported.")
    version = os.getenv("META_GRAPH_API_VERSION", "v27.0")
    base = f"https://graph.facebook.com/{version}"
    async with httpx.AsyncClient(timeout=60) as client:
        if platform == "Facebook":
            external_id = await _publish_facebook(client, base, account_id, token, post)
        else:
            external_id = await _publish_instagram(client, base, account_id, token, post)
    return "published", external_id, None


async def _publish_text(platform: str, account_id: str, token: str, caption: str) -> str:
    async with httpx.AsyncClient(timeout=30) as client:
        if platform == "X":
            response = await client.post(
                "https://api.x.com/2/tweets",
                headers={"Authorization": f"Bearer {token}"},
                json={"text": caption},
            )
            response.raise_for_status()
            return str(response.json()["data"]["id"])
        response = await client.post(
            "https://api.linkedin.com/rest/posts",
            headers={
                "Authorization": f"Bearer {token}",
                "Linkedin-Version": os.getenv("LINKEDIN_API_VERSION", "202612"),
                "X-Restli-Protocol-Version": "2.0.0",
                "Content-Type": "application/json",
            },
            json={
                "author": f"urn:li:person:{account_id}",
                "commentary": caption,
                "visibility": "PUBLIC",
                "distribution": {
                    "feedDistribution": "MAIN_FEED",
                    "targetEntities": [],
                    "thirdPartyDistributionChannels": [],
                },
                "lifecycleState": "PUBLISHED",
                "isReshareDisabledByAuthor": False,
            },
        )
        response.raise_for_status()
        return response.headers.get("x-restli-id", "")


async def _publish_tiktok(token: str, post: dict[str, str | None]) -> tuple[str, str | None, str]:
    if not post["media_name"] or post["media_kind"] != "video":
        raise ValueError("TikTok requires a video upload.")
    filename, media, _ = _media_file(post)
    if not filename.lower().endswith(".mp4"):
        raise ValueError("TikTok inbox uploads require an MP4 video.")
    chunk_size = min(len(media), 10 * 1024 * 1024)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=60) as client:
        init = await client.post(
            "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/",
            headers=headers,
            json={
                "post_info": {"title": post["caption"] or ""},
                "source_info": {
                    "source": "FILE_UPLOAD",
                    "video_size": len(media),
                    "chunk_size": chunk_size,
                    "total_chunk_count": (len(media) + chunk_size - 1) // chunk_size,
                },
            },
        )
        init.raise_for_status()
        data = init.json().get("data", {})
        upload_url, publish_id = data.get("upload_url"), data.get("publish_id")
        if not upload_url or not publish_id:
            raise ValueError("TikTok did not return an upload destination.")
        for start in range(0, len(media), chunk_size):
            chunk = media[start : start + chunk_size]
            end = start + len(chunk) - 1
            response = await client.put(
                upload_url,
                content=chunk,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {start}-{end}/{len(media)}",
                },
            )
            response.raise_for_status()
    return (
        "draft_sent",
        str(publish_id),
        "Video sent to your TikTok inbox. Finish publishing in the TikTok app.",
    )


async def _publish_facebook(client, base: str, account_id: str, token: str, post: dict) -> str:
    params = {"access_token": token}
    if not post["media_name"]:
        response = await client.post(
            f"{base}/{account_id}/feed", params=params, data={"message": post["caption"]}
        )
    else:
        filename, media, content_type = _media_file(post)
        endpoint, field = (
            ("photos", "caption") if post["media_kind"] == "photo" else ("videos", "description")
        )
        response = await client.post(
            f"{base}/{account_id}/{endpoint}",
            params=params,
            data={field: post["caption"]},
            files={"source": (filename, media, content_type)},
        )
    result = _graph_result(response)
    return str(result["id"])


async def _publish_instagram(client, base: str, account_id: str, token: str, post: dict) -> str:
    if not post["media_name"]:
        raise ValueError("Instagram posts require a photo or video.")
    media_url = _public_media_url(post)
    params = {"access_token": token, "caption": post["caption"]}
    if post["media_kind"] == "video":
        if not (post["media_name"] or "").lower().endswith(".mp4"):
            raise ValueError("Instagram Reels require an MP4 video.")
        params.update({"media_type": "REELS", "video_url": media_url})
    else:
        params["image_url"] = media_url
    container = _graph_result(await client.post(f"{base}/{account_id}/media", params=params))
    container_id = str(container["id"])

    if post["media_kind"] == "video":
        for _ in range(30):
            status = _graph_result(
                await client.get(
                    f"{base}/{container_id}",
                    params={"fields": "status_code", "access_token": token},
                )
            )
            if status.get("status_code") == "FINISHED":
                break
            if status.get("status_code") in {"ERROR", "EXPIRED"}:
                raise ValueError("Instagram could not process the Reel.")
            await asyncio.sleep(2)
        else:
            raise ValueError("Instagram is still processing the Reel; retry after a few minutes.")

    result = _graph_result(
        await client.post(
            f"{base}/{account_id}/media_publish",
            params={"creation_id": container_id, "access_token": token},
        )
    )
    return str(result["id"])


def _graph_result(response: httpx.Response) -> dict:
    try:
        result = response.json()
    except ValueError as error:
        raise ValueError("Meta returned an unreadable response.") from error
    if response.is_error or result.get("error"):
        detail = result.get("error", {}).get("message", "Meta rejected the post.")
        raise ValueError(detail)
    return result


def run_due_posts() -> int:
    if not publishing_enabled():
        return 0
    with SessionLocal() as db:
        now = datetime.now(timezone.utc)
        db.execute(
            update(Publication)
            .where(
                Publication.status == "publishing",
                Publication.updated_at < now - timedelta(minutes=15),
            )
            .values(
                status="failed",
                error="Worker stopped during this attempt; verify the platform before retrying.",
                updated_at=now,
            )
        )
        db.commit()
        posts = db.scalars(
            select(Post).where(
                Post.status == "approved",
                (Post.scheduled_at.is_(None)) | (Post.scheduled_at <= now),
            )
        ).all()
        delivery_ids = []
        for post in posts:
            for platform in post.platforms:
                existing = db.scalar(
                    select(Publication).where(
                        Publication.post_id == post.id,
                        Publication.platform == platform,
                    )
                )
                if existing is None:
                    delivery = Publication(post_id=post.id, platform=platform)
                    db.add(delivery)
                    delivery_ids.append(delivery)
                elif existing.status == "queued":
                    delivery_ids.append(existing)
        db.commit()
        ids = [delivery.id for delivery in delivery_ids]

    async def publish_batch() -> None:
        semaphore = asyncio.Semaphore(10)

        async def _run_bounded(delivery_id: UUID) -> None:
            async with semaphore:
                await publish_delivery(delivery_id)

        await asyncio.gather(*(_run_bounded(delivery_id) for delivery_id in ids))

    if ids:
        asyncio.run(publish_batch())
    return len(ids)


def run_forever() -> None:
    while True:
        try:
            run_due_posts()
        except Exception:
            logger.exception("Scheduled publishing cycle failed")
        time.sleep(15)
