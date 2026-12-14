import hashlib
import os
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


@lru_cache
def store():
    return boto3.client(
        "s3", endpoint_url=os.environ["AUDIT_S3_ENDPOINT"],
        aws_access_key_id=os.environ["AUDIT_S3_ACCESS_KEY"], aws_secret_access_key=os.environ["AUDIT_S3_SECRET_KEY"],
        region_name="us-east-1", config=Config(s3={"addressing_style": "path"}, connect_timeout=3, read_timeout=8, retries={"max_attempts": 1}),
    )


def bucket():
    return os.environ["AUDIT_S3_BUCKET"]


def ensure_bucket():
    try:
        store().head_bucket(Bucket=bucket())
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in {"404", "NotFound", "NoSuchBucket"}:
            raise
        store().create_bucket(Bucket=bucket())


def png_key(case_id, image):
    return f'{case_id}/{hashlib.sha256(image).hexdigest()}.png'


def remove_png(key):
    store().delete_object(Bucket=bucket(), Key=key)


def put_png(case_id, image):
    digest = hashlib.sha256(image).hexdigest()
    key = png_key(case_id, image)
    store().put_object(Bucket=bucket(), Key=key, Body=image, ContentType="image/png")
    return digest, key


def read_png(material):
    with store().get_object(Bucket=bucket(), Key=material["object_key"])["Body"] as body:
        data = body.read()
    if hashlib.sha256(data).hexdigest() != material["sha256"]:
        raise ValueError("material_digest_mismatch")
    return data
