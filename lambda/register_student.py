import json
import boto3
import base64
import uuid
import logging
import os
from datetime import datetime, timezone

logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")
rekognition = boto3.client("rekognition")
dynamodb = boto3.resource("dynamodb")

BUCKET_NAME = os.getenv("BUCKET_NAME", "YOUR_BUCKET_NAME")
COLLECTION_ID = "students-collection"
STUDENTS_TABLE = os.getenv("STUDENTS_TABLE", "Students")


def lambda_handler(event, context):
    headers = {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type",
        "Content-Type": "application/json",
    }

    try:
        body = json.loads(event.get("body", "{}"))
        student_id = body.get("studentId", "").strip()
        name = body.get("name", "").strip()
        email = body.get("email", "").strip()
        image_base64 = body.get("image")  # base64-encoded image

        if not all([student_id, name, email, image_base64]):
            return _response(400, {"error": "studentId, name, email, and image are required"}, headers)

        # Decode and upload image to S3
        image_bytes = base64.b64decode(image_base64)
        s3_key = f"students/{student_id}.jpg"
        s3.put_object(Bucket=BUCKET_NAME, Key=s3_key, Body=image_bytes, ContentType="image/jpeg")
        logger.info(f"Uploaded image to S3: {s3_key}")

        # Index face in Rekognition
        rek_response = rekognition.index_faces(
            CollectionId=COLLECTION_ID,
            Image={"S3Object": {"Bucket": BUCKET_NAME, "Name": s3_key}},
            ExternalImageId=student_id,
            DetectionAttributes=[],
            MaxFaces=1,
            QualityFilter="AUTO",
        )

        face_records = rek_response.get("FaceRecords", [])
        if not face_records:
            return _response(400, {"error": "No face detected in the image. Please use a clear frontal photo."}, headers)

        face_id = face_records[0]["Face"]["FaceId"]
        logger.info(f"Indexed face {face_id} for student {student_id}")

        # Save student record to DynamoDB
        table = dynamodb.Table(STUDENTS_TABLE)
        table.put_item(Item={
            # Keep both snake_case and camelCase fields for compatibility.
            "student_id": student_id,
            "studentId": student_id,
            "name": name,
            "email": email,
            "faceId": face_id,
            "s3ImageKey": s3_key,
            "registeredAt": datetime.now(timezone.utc).isoformat(),
        })

        return _response(200, {
            "message": f"Student '{name}' registered successfully.",
            "studentId": student_id,
            "faceId": face_id,
        }, headers)

    except rekognition.exceptions.ResourceNotFoundException:
        # Collection doesn't exist — create it and retry
        logger.warning(f"Collection {COLLECTION_ID} not found. Creating it.")
        rekognition.create_collection(CollectionId=COLLECTION_ID)
        return _response(500, {"error": "Rekognition collection was missing and has been created. Please retry."}, headers)

    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}", exc_info=True)
        return _response(500, {"error": "Internal server error", "details": str(e)}, headers)


def _response(status_code, body, headers):
    return {"statusCode": status_code, "headers": headers, "body": json.dumps(body)}
