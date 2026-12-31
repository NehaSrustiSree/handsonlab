import json
import boto3
import base64
import logging
import os
from datetime import datetime, timezone
from boto3.dynamodb.conditions import Attr

logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")
rekognition = boto3.client("rekognition")
dynamodb = boto3.resource("dynamodb")

BUCKET_NAME = os.getenv("BUCKET_NAME", "YOUR_BUCKET_NAME")
COLLECTION_ID = os.getenv("COLLECTION_ID", "students-collection")
STUDENTS_TABLE = os.getenv("STUDENTS_TABLE", "Students")
ATTENDANCE_TABLE = os.getenv("ATTENDANCE_TABLE", "Attendence")
CONFIDENCE_THRESHOLD = 90.0  # Minimum match confidence %


def lambda_handler(event, context):
    headers = {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type",
        "Content-Type": "application/json",
    }

    try:
        body = json.loads(event.get("body", "{}"))
        image_base64 = body.get("image")

        if not image_base64:
            return _response(400, {"error": "image (base64) is required"}, headers)

        # Decode base64 image
        if "," in image_base64:
            image_base64 = image_base64.split(",", 1)[1]
        image_bytes = base64.b64decode(image_base64)

        # Upload classroom image to S3
        timestamp = datetime.now(timezone.utc).isoformat()
        s3_key = f"classroom/{timestamp}.jpg"
        s3.put_object(Bucket=BUCKET_NAME, Key=s3_key, Body=image_bytes, ContentType="image/jpeg")
        logger.info(f"Uploaded classroom image: {s3_key}")

        # Detect all faces in the image using Rekognition
        try:
            detect_response = rekognition.detect_faces(
                Image={"S3Object": {"Bucket": BUCKET_NAME, "Name": s3_key}},
                Attributes=["DEFAULT"],
            )
        except rekognition.exceptions.InvalidImageFormatException:
            return _response(400, {"error": "Invalid image format. Please upload a clear JPEG/PNG image."}, headers)
        face_details = detect_response.get("FaceDetails", [])
        logger.info(f"Detected {len(face_details)} face(s) in classroom image")

        if not face_details:
            return _response(200, {"message": "No faces detected in the image.", "recognized": [], "total": 0}, headers)

        students_table = dynamodb.Table(STUDENTS_TABLE)
        attendance_table = dynamodb.Table(ATTENDANCE_TABLE)
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        recognized = []

        # Compare each registered student's face image against the classroom image.
        # This is more reliable for multi-face classroom photos than search_faces_by_image.
        try:
            students_resp = students_table.scan(
                ProjectionExpression="student_id, studentId, #n, s3ImageKey",
                ExpressionAttributeNames={"#n": "name"},
            )
            students = students_resp.get("Items", [])
            logger.info(f"Loaded {len(students)} registered student(s) for comparison")
        except Exception as e:
            logger.error(f"Error loading students: {str(e)}", exc_info=True)
            return _response(500, {"error": "Failed to load students", "details": str(e)}, headers)

        for student in students:
            student_id = student.get("student_id") or student.get("studentId")
            student_name = student.get("name", "Unknown")
            source_key = student.get("s3ImageKey")

            if not student_id or not source_key:
                continue

            try:
                compare_response = rekognition.compare_faces(
                    SourceImage={"S3Object": {"Bucket": BUCKET_NAME, "Name": source_key}},
                    TargetImage={"S3Object": {"Bucket": BUCKET_NAME, "Name": s3_key}},
                    SimilarityThreshold=80,
                )
                face_matches = compare_response.get("FaceMatches", [])
            except rekognition.exceptions.InvalidParameterException:
                # Source image might be poor quality or have no clear face.
                continue
            except rekognition.exceptions.AccessDeniedException:
                logger.error("Missing IAM permission: rekognition:CompareFaces")
                return _response(
                    500,
                    {
                        "error": "Lambda role missing permission: rekognition:CompareFaces",
                        "details": "Add rekognition:CompareFaces to recognize_faces Lambda IAM role and retry.",
                    },
                    headers,
                )
            except Exception as e:
                logger.warning(f"Compare failed for {student_id}: {str(e)}")
                continue

            if not face_matches:
                continue

            confidence = round(max(m["Similarity"] for m in face_matches), 2)

            # Avoid duplicate attendance for same student on same day.
            # Use scan-based check to work even if table key schema is not attendance_id.
            attendance_id = f"ATT-{today}-{student_id}"
            existing_items = []
            try:
                existing_scan = attendance_table.scan(
                    FilterExpression=Attr("student_id").eq(student_id) & Attr("date").eq(today),
                    ProjectionExpression="attendance_id",
                    Limit=1,
                )
                existing_items = existing_scan.get("Items", [])
            except Exception as e:
                logger.warning(f"Could not check existing attendance via scan: {str(e)}")

            if existing_items:
                logger.info(f"Attendance already marked for {student_id} on {today}")
                recognized.append({
                    "studentId": student_id,
                    "name": student_name,
                    "confidence": confidence,
                    "alreadyMarked": True,
                })
                continue

            # Mark attendance
            attendance_table.put_item(Item={
                "attendence_id": attendance_id,
                "attendance_id": attendance_id,
                "attendenceId": attendance_id,
                "attendanceId": attendance_id,
                "student_id": student_id,
                "studentId": student_id,
                "student_name": student_name,
                "studentName": student_name,
                "date": today,
                "timestamp": timestamp,
                "confidence": str(confidence),
                "classroomImageKey": s3_key,
                "status": "present",
            })
            logger.info(f"Marked attendance for {student_id} ({student_name}) with {confidence}% confidence")

            recognized.append({
                "studentId": student_id,
                "name": student_name,
                "confidence": confidence,
                "alreadyMarked": False,
            })

        return _response(200, {
            "message": f"Recognition complete. {len(recognized)} student(s) identified.",
            "recognized": recognized,
            "unrecognized": max(0, len(face_details) - len(recognized)),
            "total": len(face_details),
            "classroomImageKey": s3_key,
        }, headers)

    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}", exc_info=True)
        return _response(500, {"error": "Internal server error", "details": str(e)}, headers)


def _response(status_code, body, headers):
    return {"statusCode": status_code, "headers": headers, "body": json.dumps(body)}
