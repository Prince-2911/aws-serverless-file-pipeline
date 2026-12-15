import hashlib
import json
import logging
import os
import urllib.parse
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3_client = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")

PROCESSED_BUCKET = os.environ.get("PROCESSED_BUCKET", "processed-output-bucket")
METADATA_TABLE = os.environ.get("METADATA_TABLE", "FileMetadataIndex")
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_EXTENSIONS = {".csv", ".json", ".txt", ".pdf"}


def validate_file(key: str, size: int) -> tuple[bool, str]:
    """Validate file extension and size constraints."""
    _, ext = os.path.splitext(key.lower())
    if ext not in ALLOWED_EXTENSIONS:
        return False, f"Unsupported file extension: {ext or 'none'}"
    if size <= 0:
        return False, "File is empty"
    if size > MAX_FILE_SIZE_BYTES:
        return False, f"File exceeds max limit of {MAX_FILE_SIZE_BYTES} bytes"
    return True, "VALID"


def lambda_handler(event, context):
    table = dynamodb.Table(METADATA_TABLE)
    results = []

    for record in event.get("Records", []):
        source_bucket = record["s3"]["bucket"]["name"]
        raw_key = record["s3"]["object"]["key"]
        object_key = urllib.parse.unquote_plus(raw_key)
        version_id = record["s3"]["object"].get("versionId", "null")
        file_size = record["s3"]["object"].get("size", 0)
        timestamp = datetime.now(timezone.utc).isoformat()

        logger.info(
            "Processing object: s3://%s/%s (version=%s, size=%d)",
            source_bucket,
            object_key,
            version_id,
            file_size,
        )

        is_valid, reason = validate_file(object_key, file_size)

        try:
            if not is_valid:
                status = "REJECTED"
                checksum = "N/A"
                logger.warning("Validation failed for %s: %s", object_key, reason)
            else:
                get_kwargs = {"Bucket": source_bucket, "Key": object_key}
                if version_id != "null":
                    get_kwargs["VersionId"] = version_id

                response = s3_client.get_object(**get_kwargs)
                file_bytes = response["Body"].read()
                checksum = hashlib.sha256(file_bytes).hexdigest()

                # Write validated object to processed bucket with audit metadata
                processed_key = f"validated/{object_key}"
                s3_client.put_object(
                    Bucket=PROCESSED_BUCKET,
                    Key=processed_key,
                    Body=file_bytes,
                    ServerSideEncryption="AES256",
                    Metadata={
                        "source-bucket": source_bucket,
                        "source-version-id": version_id,
                        "sha256-checksum": checksum,
                        "processed-at": timestamp,
                    },
                )
                status = "PROCESSED"
                reason = "File validated and copied to processed bucket"

            # Persist audit record to DynamoDB
            audit_item = {
                "file_key": object_key,
                "version_id": version_id,
                "source_bucket": source_bucket,
                "processed_bucket": PROCESSED_BUCKET if status == "PROCESSED" else "NONE",
                "size_bytes": file_size,
                "sha256_checksum": checksum,
                "status": status,
                "remarks": reason,
                "processed_at": timestamp,
            }
            table.put_item(Item=audit_item)
            results.append(audit_item)

        except ClientError as exc:
            logger.error("AWS ClientError processing %s: %s", object_key, exc)
            raise

    return {
        "statusCode": 200,
        "body": json.dumps({"processed_count": len(results), "results": results}),
    }