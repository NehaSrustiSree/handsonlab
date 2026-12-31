# AI Student Attendance System — AWS Rekognition

A serverless face-recognition attendance system built with AWS Lambda, Rekognition, DynamoDB, S3, and API Gateway.

---

## Architecture

```
Frontend (HTML/JS)
      │
      ▼
API Gateway (REST)
      │
      ├── POST /register    → register_student.py  → S3 + Rekognition IndexFaces + DynamoDB
      ├── POST /recognize   → recognize_faces.py   → S3 + Rekognition SearchFacesByImage + DynamoDB
      ├── GET  /attendance  → get_attendance.py    → DynamoDB query
      └── GET  /students    → get_students.py      → DynamoDB scan
```

---

## Java Hands-on Lab

The standalone Spring Boot Student REST CRUD project for Day 01 is in [Day-01-Spring-REST](Day-01-Spring-REST/README.md).

---

## Step-by-Step Setup

### Step 1 — Create S3 Bucket

1. Go to **S3 → Create bucket**
2. Name: `your-attendance-bucket` (must be globally unique)
3. Region: choose your preferred region (e.g. `us-east-1`)
4. Block all public access: **ON** (Lambda accesses it, not the browser)
5. Enable **CORS** on the bucket (for direct uploads if needed):

```json
[
  {
    "AllowedHeaders": ["*"],
    "AllowedMethods": ["GET", "PUT", "POST"],
    "AllowedOrigins": ["*"],
    "ExposeHeaders": []
  }
]
```

---

### Step 2 — Create Rekognition Collection

Run this once via AWS CLI or a Lambda test:

```bash
aws rekognition create-collection --collection-id students-collection --region us-east-1
```

---

### Step 3 — Create DynamoDB Tables

#### Students Table
- Table name: `Students`
- Partition key: `studentId` (String)
- Billing: On-demand

#### Attendance Table
- Table name: `Attendance`
- Partition key: `attendanceId` (String)
- Billing: On-demand
- Add two GSIs after creation:
  - GSI 1: `date-index` — Partition key: `date` (String)
  - GSI 2: `studentId-index` — Partition key: `studentId` (String)

---

### Step 4 — Create IAM Role for Lambda

1. Go to **IAM → Roles → Create role**
2. Trusted entity: **Lambda**
3. Attach the policy from `infrastructure/iam_policy.json`
   - Replace `YOUR_BUCKET_NAME`, `YOUR_REGION`, `YOUR_ACCOUNT_ID`
4. Also attach: `AWSLambdaBasicExecutionRole` (for CloudWatch logs)
5. Name the role: `AttendanceLambdaRole`

---

### Step 5 — Deploy Lambda Functions

For each file in `lambda/`:

1. Go to **Lambda → Create function**
2. Runtime: **Python 3.11**
3. Execution role: `AttendanceLambdaRole`
4. Paste the code from the respective `.py` file
5. Update the constants at the top of each file:
   - `BUCKET_NAME = "your-attendance-bucket"`
6. Set timeout to **30 seconds** (face recognition can be slow)
7. For `recognize_faces.py` — add a **Lambda Layer** with Pillow:
   - Use the public ARN for your region from: https://github.com/keithrozario/Klayers

| Function File         | Lambda Name              | Method |
|-----------------------|--------------------------|--------|
| register_student.py   | attendance-register      | POST   |
| recognize_faces.py    | attendance-recognize     | POST   |
| get_attendance.py     | attendance-get           | GET    |
| get_students.py       | attendance-get-students  | GET    |

---

### Step 6 — Create API Gateway

1. Go to **API Gateway → Create API → REST API**
2. Name: `AttendanceAPI`
3. Create resources and methods:

| Resource     | Method | Lambda Function          |
|--------------|--------|--------------------------|
| /register    | POST   | attendance-register      |
| /recognize   | POST   | attendance-recognize     |
| /attendance  | GET    | attendance-get           |
| /students    | GET    | attendance-get-students  |

4. For each method:
   - Integration type: **Lambda Function**
   - Enable **Lambda Proxy Integration** ✅
   - Enable **CORS** on each resource

5. Deploy to a stage named `prod`
6. Copy the **Invoke URL** — it looks like:
   `https://abc123xyz.execute-api.us-east-1.amazonaws.com/prod`

---

### Step 7 — Configure Frontend

Open `frontend/index.html` and update line 1 of the `<script>` section:

```javascript
const API_BASE = "https://YOUR_API_GATEWAY_ID.execute-api.YOUR_REGION.amazonaws.com/prod";
```

Replace with your actual API Gateway Invoke URL.

Open `index.html` in any browser — no server needed.

---

## API Reference

### POST /register

Register a student with their face photo.

**Request:**
```json
{
  "studentId": "STU001",
  "name": "John Doe",
  "email": "john@example.com",
  "image": "<base64-encoded-jpeg>"
}
```

**Response (200):**
```json
{
  "message": "Student 'John Doe' registered successfully.",
  "studentId": "STU001",
  "faceId": "abc123-rekognition-face-id"
}
```

**Response (400):**
```json
{ "error": "No face detected in the image. Please use a clear frontal photo." }
```

---

### POST /recognize

Upload a classroom image to detect and mark attendance.

**Request:**
```json
{
  "image": "<base64-encoded-jpeg>"
}
```

**Response (200):**
```json
{
  "message": "Recognition complete. 3 student(s) identified.",
  "recognized": [
    { "studentId": "STU001", "name": "John Doe", "confidence": 98.5, "alreadyMarked": false },
    { "studentId": "STU002", "name": "Jane Smith", "confidence": 95.2, "alreadyMarked": false }
  ],
  "unrecognized": 1,
  "total": 4,
  "classroomImageKey": "classroom/2024-01-15T09:05:00Z.jpg"
}
```

---

### GET /attendance

Fetch attendance records with optional filters.

**Query Parameters:**
- `date` — filter by date (e.g. `2024-01-15`)
- `studentId` — filter by student (e.g. `STU001`)
- No params — returns all records

**Example:** `GET /attendance?date=2024-01-15`

**Response (200):**
```json
{
  "records": [
    {
      "attendanceId": "ATT-2024-01-15-STU001",
      "studentId": "STU001",
      "studentName": "John Doe",
      "date": "2024-01-15",
      "timestamp": "2024-01-15T09:05:23Z",
      "confidence": "98.5",
      "status": "present"
    }
  ],
  "count": 1
}
```

---

### GET /students

List all registered students.

**Response (200):**
```json
{
  "students": [
    { "studentId": "STU001", "name": "John Doe", "email": "john@example.com", "registeredAt": "2024-01-10T08:00:00Z" }
  ],
  "count": 1
}
```

---

## Project Structure

```
SDC_AWS/
├── frontend/
│   └── index.html              # Single-page dashboard
├── lambda/
│   ├── register_student.py     # POST /register
│   ├── recognize_faces.py      # POST /recognize
│   ├── get_attendance.py       # GET /attendance
│   └── get_students.py         # GET /students
├── infrastructure/
│   ├── dynamodb_schema.json    # Table schemas with sample items
│   └── iam_policy.json         # IAM policy for Lambda role
└── README.md
```

---

## Tips & Troubleshooting

| Issue | Fix |
|-------|-----|
| "No face detected" | Use a well-lit, clear frontal photo |
| CORS errors in browser | Enable CORS on API Gateway and redeploy |
| Pillow import error | Add Klayers Pillow layer to `recognize_faces` Lambda |
| Low confidence matches | Lower `CONFIDENCE_THRESHOLD` from 90 to 80 in `recognize_faces.py` |
| Collection not found | Run `create-collection` CLI command (Step 2) |
| DynamoDB GSI errors | Ensure GSIs are created with exact attribute names `date` and `studentId` |
