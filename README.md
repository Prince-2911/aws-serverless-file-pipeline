# AWS Serverless File Processing & Metadata Indexing Pipeline

An event-driven serverless workflow built on AWS that automatically validates uploaded documents, computes SHA-256 integrity checksums, archives processed files with server-side encryption, and indexes audit metadata in Amazon DynamoDB.

## Architecture

```text
[User / App Upload]
        │
        ▼
[Amazon S3: raw-ingestion-bucket]  (Versioning + SSE-S3 Enabled)
        │  S3 ObjectCreated Event
        ▼
[AWS Lambda: lambda_function.py]   (Python 3.12 + Boto3 + Least-Privilege IAM)
        ├───────────────────────────────────────────┐
        ▼                                           ▼
[Amazon S3: processed-output-bucket]    [Amazon DynamoDB: FileMetadataIndex]
        │
        ▼
[Amazon CloudWatch Logs & Error Alarms]
