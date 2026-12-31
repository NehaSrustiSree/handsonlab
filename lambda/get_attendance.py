import json
import boto3
import logging
import os
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)

dynamodb = boto3.resource("dynamodb")
ATTENDANCE_TABLE = os.getenv("ATTENDANCE_TABLE", "Attendence")
STUDENTS_TABLE = "Students"


def lambda_handler(event, context):
    headers = {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type",
        "Content-Type": "application/json",
    }

    try:
        params = event.get("queryStringParameters") or {}
        date = params.get("date")
        student_id = params.get("studentId")

        attendance_table = dynamodb.Table(ATTENDANCE_TABLE)

        if date:
            # Query by date using GSI
            response = attendance_table.query(
                IndexName="date-index",
                KeyConditionExpression=Key("date").eq(date),
            )
            records = response.get("Items", [])
            logger.info(f"Fetched {len(records)} attendance records for date {date}")

        elif student_id:
            # Query by student_id if GSI exists; fallback to scan for compatibility.
            try:
                response = attendance_table.query(
                    IndexName="studentId-index",
                    KeyConditionExpression=Key("studentId").eq(student_id),
                )
                records = response.get("Items", [])
            except Exception:
                response = attendance_table.scan()
                all_records = response.get("Items", [])
                records = [
                    r for r in all_records
                    if (r.get("student_id") or r.get("studentId")) == student_id
                ]
            logger.info(f"Fetched {len(records)} attendance records for student {student_id}")

        else:
            # Scan all records (use sparingly in production)
            response = attendance_table.scan()
            records = response.get("Items", [])
            logger.info(f"Fetched all {len(records)} attendance records")

        # Sort by timestamp descending
        records.sort(key=lambda x: x.get("timestamp", ""), reverse=True)

        # Convert Decimal to float for JSON serialization and normalize keys.
        records = _serialize(records)
        normalized = []
        for r in records:
            normalized.append({
                "attendanceId": r.get("attendance_id") or r.get("attendanceId"),
                "studentId": r.get("student_id") or r.get("studentId"),
                "studentName": r.get("student_name") or r.get("studentName"),
                "date": r.get("date"),
                "timestamp": r.get("timestamp"),
                "confidence": r.get("confidence"),
                "classroomImageKey": r.get("classroomImageKey"),
                "status": r.get("status"),
            })

        return _response(200, {"records": normalized, "count": len(normalized)}, headers)

    except Exception as e:
        logger.error(f"Error fetching attendance: {str(e)}", exc_info=True)
        return _response(500, {"error": "Internal server error", "details": str(e)}, headers)


def _serialize(obj):
    """Recursively convert Decimal to float for JSON serialization."""
    from decimal import Decimal
    if isinstance(obj, list):
        return [_serialize(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return float(obj)
    return obj


def _response(status_code, body, headers):
    return {"statusCode": status_code, "headers": headers, "body": json.dumps(body)}
