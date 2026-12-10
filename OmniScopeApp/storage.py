"""Stockage S3/MinIO pour les contenus bruts (optionnel)."""
import logging
import os

logger = logging.getLogger(__name__)

_s3 = None


def s3_enabled():
    return bool(os.environ.get("S3_BUCKET_NAME"))


def _client():
    global _s3
    if _s3 is not None:
        return _s3
    import boto3
    _s3 = boto3.client(
        "s3",
        endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None,
        aws_access_key_id=os.environ.get("S3_ACCESS_KEY") or None,
        aws_secret_access_key=os.environ.get("S3_SECRET_KEY") or None,
        region_name=os.environ.get("S3_REGION", "us-east-1"),
    )
    return _s3


def store_content(content_hash, content):
    """Upload vers S3, retourne la clé. Retourne '' si S3 désactivé ou échec."""
    if not s3_enabled() or not content:
        return ""
    try:
        key = f"omni/sources/{content_hash[:2]}/{content_hash}.txt"
        _client().put_object(
            Bucket=os.environ["S3_BUCKET_NAME"],
            Key=key,
            Body=content.encode("utf-8"),
            ContentType="text/plain; charset=utf-8",
        )
        return key
    except Exception as e:
        logger.warning("S3 upload failed: %s", e)
        return ""


def read_content(raw_ref):
    if not raw_ref or not s3_enabled():
        return ""
    try:
        resp = _client().get_object(
            Bucket=os.environ["S3_BUCKET_NAME"], Key=raw_ref,
        )
        return resp["Body"].read().decode("utf-8", errors="ignore")
    except Exception as e:
        logger.warning("S3 read failed: %s", e)
        return ""
