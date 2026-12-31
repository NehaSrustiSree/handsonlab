import json
import boto3
import logging
import os

logger = logging.getLogger()
logger.setLevel(logging.INFO)

dynamodb = boto3.resource("dynamodb")
STUDENTS_TABLE = os.getenv("STUDENTS_TABLE", "Students")


def lambda_handler(event, context):
    headers = {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type",
        "Content-Type": "application/json",
    }

    try:
        table = dynamodb.Table(STUDENTS_TABLE)
        response = table.scan(ProjectionExpression="student_id, #n, email, registeredAt",
                              ExpressionAttributeNames={"#n": "name"})
        students = response.get("Items", [])

        # Normalize output contract for frontend.
        normalized = []
        for s in students:
            normalized.append({
                "studentId": s.get("student_id") or s.get("studentId"),
                "name": s.get("name"),
                "email": s.get("email"),
                "registeredAt": s.get("registeredAt"),
            })
        normalized.sort(key=lambda x: x.get("registeredAt", ""), reverse=True)
        logger.info(f"Fetched {len(normalized)} students")
        return _response(200, {"students": normalized, "count": len(normalized)}, headers)

    except Exception as e:
        logger.error(f"Error fetching students: {str(e)}", exc_info=True)
        return _response(500, {"error": "Internal server error", "details": str(e)}, headers)


def _response(status_code, body, headers):
    return {"statusCode": status_code, "headers": headers, "body": json.dumps(body)}
