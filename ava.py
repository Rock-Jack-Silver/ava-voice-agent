"""Ava — LiveKit + Groq + MongoDB MCP.

The MCP child process must start before LiveKit imports. Stdio MCP uses stdout
for JSON-RPC; logging goes to stderr.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional
import json
import logging
import os
import random
import re
import sys

from dotenv import load_dotenv

load_dotenv(".env")

CLINIC_OPEN_HOUR = 9
CLINIC_CLOSE_HOUR = 21  # 9:00 PM — last appointment must finish by this hour
DEFAULT_APPOINTMENT_MINUTES = 30

SEED_PATIENTS = [
    {
        "full_name": "Sandeep Srinivasan",
        "name_lower": "sandeep srinivasan",
        "dob": "2001-11-26",
        "age": 24,
        "nhs_number": "123-456-7890",
    },
    {
        "full_name": "Priya Nair",
        "name_lower": "priya nair",
        "dob": "1994-03-12",
        "age": 32,
        "nhs_number": "234-567-8901",
    },
    {
        "full_name": "James Walker",
        "name_lower": "james walker",
        "dob": "1978-07-04",
        "age": 48,
        "nhs_number": "345-678-9012",
    },
]

SEED_DOCTORS = [
    {"name": "Dr. Smith", "name_lower": "dr. smith", "specialty": "general"},
    {"name": "Dr. Patel", "name_lower": "dr. patel", "specialty": "general"},
    {"name": "Dr. Chen", "name_lower": "dr. chen", "specialty": "general"},
    {"name": "Dr. Khan", "name_lower": "dr. khan", "specialty": "general"},
]


def run_mongodb_mcp_server() -> None:
    """Stdio MCP process. LiveKit is not imported here. MongoDB connects on first tool call."""
    from motor.motor_asyncio import AsyncIOMotorClient
    from mcp.server.fastmcp import FastMCP

    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s mcp-server: %(message)s")
    logger = logging.getLogger("ava-mcp")

    mongo_uri = os.getenv("MONGODB_URI")
    if not mongo_uri:
        raise ValueError("MONGODB_URI is required for the clinic MCP server.")

    db_name = os.getenv("MONGODB_DB_NAME", "ava_agent")
    clinic_state: dict[str, Any] = {"client": None, "db": None}

    def _parse_local_dt(date_str: str, time_str: str) -> Optional[datetime]:
        date_raw = date_str.strip()
        time_raw = time_str.strip()
        date_value: Optional[datetime] = None
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        lower = date_raw.lower()
        if lower in ("today", "now"):
            date_value = today
        elif lower in ("tomorrow", "tmr", "tmrw"):
            date_value = today + timedelta(days=1)
        else:
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %B %Y", "%B %d %Y", "%d %b %Y"):
                try:
                    date_value = datetime.strptime(date_raw, fmt)
                    break
                except ValueError:
                    continue

        if date_value is None:
            return None

        time_value: Optional[datetime] = None
        for fmt in ("%H:%M", "%I:%M %p", "%I %p", "%H%M"):
            try:
                time_value = datetime.strptime(time_raw, fmt)
                break
            except ValueError:
                continue
        if time_value is None:
            digits = re.sub(r"[^\d]", "", time_raw)
            if len(digits) in (3, 4):
                padded = digits.zfill(4)
                try:
                    time_value = datetime.strptime(padded, "%H%M")
                except ValueError:
                    return None
            else:
                return None

        return date_value.replace(
            hour=time_value.hour,
            minute=time_value.minute,
            second=0,
            microsecond=0,
        )

    def _within_clinic_hours(start: datetime) -> bool:
        end = start + timedelta(minutes=DEFAULT_APPOINTMENT_MINUTES)
        if start.hour < CLINIC_OPEN_HOUR:
            return False
        if end.hour > CLINIC_CLOSE_HOUR or (end.hour == CLINIC_CLOSE_HOUR and end.minute > 0):
            return False
        if start.hour >= CLINIC_CLOSE_HOUR:
            return False
        return True

    def _normalize_doctor_query(value: str) -> str:
        cleaned = " ".join(value.strip().lower().split())
        if cleaned and not cleaned.startswith("dr"):
            cleaned = f"dr. {cleaned}"
        cleaned = cleaned.replace("dr ", "dr. ")
        return cleaned

    async def ensure_db() -> Any:
        if clinic_state["db"] is not None:
            return clinic_state["db"]

        logger.info("Connecting to MongoDB database %s", db_name)
        client = AsyncIOMotorClient(mongo_uri, serverSelectionTimeoutMS=8000)
        db = client[db_name]
        try:
            await db.command("ping")
        except Exception:
            logger.exception(
                "Could not reach MongoDB. Check MONGODB_URI and the cluster's "
                "Network Access allow list (your current IP may not be whitelisted)."
            )
            raise
        for patient in SEED_PATIENTS:
            await db.patients.update_one(
                {"name_lower": patient["name_lower"]},
                {"$setOnInsert": patient},
                upsert=True,
            )
        for doctor in SEED_DOCTORS:
            await db.doctors.update_one(
                {"name_lower": doctor["name_lower"]},
                {"$setOnInsert": doctor},
                upsert=True,
            )
        clinic_state["client"] = client
        clinic_state["db"] = db
        logger.info("MongoDB ready")
        return db

    async def _find_overlapping(
        db: Any,
        *,
        start: datetime,
        end: datetime,
        service_type: str,
        doctor_name: Optional[str],
    ) -> Optional[dict[str, Any]]:
        query: dict[str, Any] = {
            "status": {"$in": ["booked", "pending_results"]},
            "start": {"$lt": end.isoformat()},
            "end": {"$gt": start.isoformat()},
        }
        if service_type == "doctor_visit" and doctor_name:
            query["doctor_lower"] = doctor_name.lower()
        elif service_type == "blood_test":
            query["type"] = "blood_test"
        else:
            # General checkup shares the general clinic diary.
            query["type"] = {"$in": ["general_checkup", "doctor_visit"]}
        return await db.appointments.find_one(query)

    async def _suggest_slots(
        db: Any,
        *,
        service_type: str,
        doctor_name: Optional[str],
        from_day: datetime,
        days: int = 2,
    ) -> list[str]:
        suggestions: list[str] = []
        for day_offset in range(days):
            day = (from_day + timedelta(days=day_offset)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            cursor_hour = CLINIC_OPEN_HOUR
            cursor_minute = 0
            while True:
                start = day.replace(hour=cursor_hour, minute=cursor_minute)
                if not _within_clinic_hours(start):
                    break
                end = start + timedelta(minutes=DEFAULT_APPOINTMENT_MINUTES)
                conflict = await _find_overlapping(
                    db,
                    start=start,
                    end=end,
                    service_type=service_type,
                    doctor_name=doctor_name,
                )
                if not conflict:
                    suggestions.append(start.strftime("%A %d %B %Y at %I:%M %p"))
                    if len(suggestions) >= 4:
                        return suggestions
                cursor_minute += DEFAULT_APPOINTMENT_MINUTES
                if cursor_minute >= 60:
                    cursor_hour += 1
                    cursor_minute = 0
        return suggestions

    mcp_server = FastMCP(
        "ava-clinic-mongodb",
        instructions=(
            "Clinic records tools backed by MongoDB. Only booked appointments are stored. "
            "Clinic hours are 09:00–21:00. Replace this server with an EMIS or SystmOne "
            "adapter without changing the voice agent."
        ),
    )

    @mcp_server.tool()
    async def authenticate_patient(full_name: str, dob: str) -> str:
        """Look up an existing patient by full name and ISO date of birth."""
        db = await ensure_db()
        name_lower = " ".join(full_name.strip().split()).lower()
        patient = await db.patients.find_one({"name_lower": name_lower, "dob": dob})
        if not patient:
            return "NOT_FOUND: no matching patient record."
        age = patient.get("age")
        age_part = f" Age: {age}." if age is not None else ""
        return (
            f"SUCCESS: Authentication successful for {patient['full_name']}."
            f"{age_part} NHS Number: {patient['nhs_number']}"
        )

    @mcp_server.tool()
    async def register_new_patient(first_name: str, last_name: str, dob: str, age: int) -> str:
        """Register a brand-new patient. Idempotent for the same name and date of birth."""
        db = await ensure_db()
        full_name = " ".join(f"{first_name} {last_name}".split())
        name_lower = full_name.lower()

        sequence = await db.patients.count_documents({})
        nhs_number = f"900-{200 + sequence:03d}-{4000 + sequence:04d}"

        await db.patients.update_one(
            {"name_lower": name_lower, "dob": dob},
            {
                "$setOnInsert": {
                    "full_name": full_name,
                    "name_lower": name_lower,
                    "dob": dob,
                    "age": age,
                    "nhs_number": nhs_number,
                },
                "$set": {"age": age},
            },
            upsert=True,
        )
        patient = await db.patients.find_one({"name_lower": name_lower, "dob": dob})
        return (
            f"SUCCESS: Registration confirmed for {patient['full_name']}, age {patient.get('age')}. "
            f"NHS Number: {patient['nhs_number']}"
        )

    @mcp_server.tool()
    async def find_doctor(doctor_name: str) -> str:
        """Verify a doctor exists on the clinic roster."""
        db = await ensure_db()
        query = _normalize_doctor_query(doctor_name)
        doctor = await db.doctors.find_one({"name_lower": query})
        if not doctor:
            # Soft match on surname / partial name.
            cursor = db.doctors.find({})
            doctors = [doc async for doc in cursor]
            matches = [
                doc
                for doc in doctors
                if query in doc["name_lower"] or doc["name_lower"].replace("dr. ", "") in query
            ]
            if not matches:
                names = ", ".join(doc["name"] for doc in doctors)
                return f"NOT_FOUND: No doctor matching '{doctor_name}'. On roster: {names}."
            doctor = matches[0]
        return (
            f"SUCCESS: {doctor['name']} is available at this clinic "
            f"(specialty: {doctor.get('specialty', 'general')})."
        )

    @mcp_server.tool()
    async def check_blood_test_status(nhs_number: str) -> str:
        """Check whether the patient already has a blood test booked or awaiting results."""
        db = await ensure_db()
        pending = await db.appointments.find_one(
            {
                "nhs_number": nhs_number,
                "type": "blood_test",
                "status": {"$in": ["booked", "pending_results"]},
            },
            sort=[("start", -1)],
        )
        if not pending:
            return "CLEAR: No active blood test on file. You may book a new blood test."

        when = pending.get("start", "an upcoming time")
        status = pending.get("status")
        if status == "pending_results":
            return (
                "PENDING_RESULTS: This patient already has a blood test awaiting results "
                f"(scheduled {when}). Do not book another. Tell them the clinic will follow up "
                "once results are available."
            )
        return (
            f"ALREADY_BOOKED: This patient already has a blood test booked for {when}. "
            "Do not double-book unless they want to reschedule."
        )

    @mcp_server.tool()
    async def check_slot_availability(
        service_type: str,
        preferred_date: str,
        preferred_time: str,
        doctor_name: str = "",
        look_ahead_days: int = 2,
    ) -> str:
        """Check whether a requested datetime is free. Only booked slots are stored.

        Clinic hours are 09:00–21:00. Suggest alternatives only when the requested slot conflicts
        or falls outside clinic hours. Default look_ahead covers today and tomorrow.
        """
        db = await ensure_db()
        service = service_type.strip().lower()
        if service not in ("general_checkup", "blood_test", "doctor_visit"):
            return (
                "INVALID: service_type must be one of general_checkup, blood_test, or doctor_visit."
            )

        doctor: Optional[str] = None
        if service == "doctor_visit":
            if not doctor_name.strip():
                return "NEED_DOCTOR: A doctor name is required for a specific doctor visit."
            query = _normalize_doctor_query(doctor_name)
            doc = await db.doctors.find_one({"name_lower": query})
            if not doc:
                return f"NOT_FOUND: No doctor matching '{doctor_name}'."
            doctor = doc["name"]

        start = _parse_local_dt(preferred_date, preferred_time)
        if start is None:
            return (
                "INVALID: Could not parse date/time. Use a date like 'today', 'tomorrow', "
                "or '2026-08-25' and a time like '14:00' or '2:00 PM'."
            )

        if start < datetime.now() - timedelta(minutes=5):
            return "PAST: That time is in the past. Ask for a future slot."

        if not _within_clinic_hours(start):
            suggestions = await _suggest_slots(
                db,
                service_type=service,
                doctor_name=doctor,
                from_day=datetime.now(),
                days=max(look_ahead_days, 2),
            )
            tip = "; ".join(suggestions) if suggestions else "no nearby free slots found"
            return (
                f"OUTSIDE_HOURS: Clinic hours are {CLINIC_OPEN_HOUR:02d}:00–"
                f"{CLINIC_CLOSE_HOUR:02d}:00. Suggested times: {tip}."
            )

        end = start + timedelta(minutes=DEFAULT_APPOINTMENT_MINUTES)
        conflict = await _find_overlapping(
            db,
            start=start,
            end=end,
            service_type=service,
            doctor_name=doctor,
        )
        if not conflict:
            who = f" with {doctor}" if doctor else ""
            return (
                f"AVAILABLE: {start.strftime('%A %d %B %Y at %I:%M %p')}{who} is free "
                f"for a {service.replace('_', ' ')}. You may book this slot."
            )

        suggestions = await _suggest_slots(
            db,
            service_type=service,
            doctor_name=doctor,
            from_day=datetime.now(),
            days=max(look_ahead_days, 2),
        )
        if not suggestions and look_ahead_days < 7:
            suggestions = await _suggest_slots(
                db,
                service_type=service,
                doctor_name=doctor,
                from_day=datetime.now(),
                days=7,
            )
        tip = "; ".join(suggestions) if suggestions else "please ask for another day"
        return (
            f"CONFLICT: That slot is already booked. Suggested alternatives: {tip}."
        )

    @mcp_server.tool()
    async def book_appointment(
        service_type: str,
        preferred_date: str,
        preferred_time: str,
        patient_name: str,
        nhs_number: str,
        doctor_name: str = "",
    ) -> str:
        """Book a slot if free. Persists only the booked appointment."""
        db = await ensure_db()
        service = service_type.strip().lower()
        if service not in ("general_checkup", "blood_test", "doctor_visit"):
            return (
                "INVALID: service_type must be one of general_checkup, blood_test, or doctor_visit."
            )

        doctor: Optional[str] = None
        if service == "doctor_visit":
            if not doctor_name.strip():
                return "NEED_DOCTOR: A doctor name is required for a specific doctor visit."
            query = _normalize_doctor_query(doctor_name)
            doc = await db.doctors.find_one({"name_lower": query})
            if not doc:
                return f"NOT_FOUND: No doctor matching '{doctor_name}'."
            doctor = doc["name"]
        elif service == "general_checkup":
            doctor = "Duty GP"
        else:
            doctor = "Phlebotomy"

        if service == "blood_test":
            existing = await db.appointments.find_one(
                {
                    "nhs_number": nhs_number,
                    "type": "blood_test",
                    "status": {"$in": ["booked", "pending_results"]},
                }
            )
            if existing and existing.get("status") == "pending_results":
                return (
                    "PENDING_RESULTS: Patient already has a blood test awaiting results. "
                    "Do not book another; the clinic will follow up."
                )
            if existing and existing.get("status") == "booked":
                return (
                    f"ALREADY_BOOKED: Patient already has a blood test at {existing.get('start')}."
                )

        start = _parse_local_dt(preferred_date, preferred_time)
        if start is None:
            return "INVALID: Could not parse date/time."
        if start < datetime.now() - timedelta(minutes=5):
            return "PAST: That time is in the past."
        if not _within_clinic_hours(start):
            return (
                f"OUTSIDE_HOURS: Clinic hours are {CLINIC_OPEN_HOUR:02d}:00–"
                f"{CLINIC_CLOSE_HOUR:02d}:00."
            )

        end = start + timedelta(minutes=DEFAULT_APPOINTMENT_MINUTES)
        conflict = await _find_overlapping(
            db,
            start=start,
            end=end,
            service_type=service,
            doctor_name=doctor if service == "doctor_visit" else None,
        )
        if conflict:
            return (
                "CONFLICT: That slot was just taken. Check availability again and offer "
                "an alternative time."
            )

        booking_count = await db.appointments.count_documents({})
        confirmation = f"AVA{booking_count + 1001}"
        status = "booked"
        await db.appointments.insert_one(
            {
                "confirmation_number": confirmation,
                "patient": patient_name,
                "nhs_number": nhs_number,
                "type": service,
                "doctor": doctor,
                "doctor_lower": (doctor or "").lower(),
                "start": start.isoformat(),
                "end": end.isoformat(),
                "status": status,
                "created_at": datetime.utcnow().isoformat(),
            }
        )
        return (
            f"SUCCESS: Booking confirmed. Confirmation number {confirmation}. "
            f"{start.strftime('%A %d %B %Y at %I:%M %p')} with {doctor} "
            f"for {patient_name} ({service.replace('_', ' ')})."
        )

    @mcp_server.tool()
    async def mark_blood_test_pending_results(nhs_number: str) -> str:
        """Mark the patient's latest booked blood test as awaiting results (follow-up path)."""
        db = await ensure_db()
        latest = await db.appointments.find_one(
            {"nhs_number": nhs_number, "type": "blood_test", "status": "booked"},
            sort=[("start", -1)],
        )
        if not latest:
            return "NOT_FOUND: No booked blood test to mark as pending results."
        await db.appointments.update_one(
            {"_id": latest["_id"]},
            {"$set": {"status": "pending_results"}},
        )
        return (
            "SUCCESS: Blood test marked as pending results. "
            "Tell the patient the clinic will follow up when results are ready."
        )

    @mcp_server.tool()
    async def escalate_to_emergency(reason: str) -> str:
        """Persist an emergency escalation for the duty doctor."""
        db = await ensure_db()
        await db.emergencies.insert_one(
            {"reason": reason, "created_at": datetime.utcnow().isoformat()}
        )
        return "COMMAND_TRANSFER_EMERGENCY"

    mcp_server.run(transport="stdio")


if os.getenv("AVA_MCP_SERVER") == "1":
    run_mongodb_mcp_server()
    raise SystemExit(0)

from livekit import agents
from livekit.agents import Agent, AgentSession, RunContext, get_job_context, mcp
from livekit.agents.llm import function_tool
from livekit.plugins import deepgram, silero, groq

logger = logging.getLogger("ava-agent")

SERVICE_TYPES = {
    "general_checkup": "general_checkup",
    "general checkup": "general_checkup",
    "checkup": "general_checkup",
    "check-up": "general_checkup",
    "check up": "general_checkup",
    "routine": "general_checkup",
    "blood_test": "blood_test",
    "blood test": "blood_test",
    "bloods": "blood_test",
    "doctor_visit": "doctor_visit",
    "doctor visit": "doctor_visit",
    "specific doctor": "doctor_visit",
    "see a doctor": "doctor_visit",
}


def _normalize_dob(value: str) -> Optional[str]:
    """Return YYYY-MM-DD if the date can be parsed, otherwise None."""
    raw = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %B %Y", "%B %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    digits = re.sub(r"[^\d]", "", raw)
    if len(digits) == 8:
        for fmt in ("%Y%m%d", "%d%m%Y"):
            try:
                return datetime.strptime(digits, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    return None


def _parse_age(value: Any) -> Optional[int]:
    if isinstance(value, int):
        return value if 0 < value < 130 else None
    raw = str(value).strip().lower()
    digits = re.sub(r"[^\d]", "", raw)
    if not digits:
        return None
    age = int(digits)
    return age if 0 < age < 130 else None


def _mcp_text(result: Any) -> str:
    parts = []
    for item in getattr(result, "content", []) or []:
        text = getattr(item, "text", None)
        if text:
            parts.append(text)
        else:
            dumped = getattr(item, "model_dump", None)
            parts.append(json.dumps(dumped()) if dumped else str(item))
    return "\n".join(parts).strip() or str(result)


class MCPClinicService:
    """MCP client. LiveKit has no MongoDB drivers or collection schemas here."""

    def __init__(self, mcp_server_script_path: str) -> None:
        self._script_path: str = str(Path(mcp_server_script_path).resolve())
        self._server: Optional[mcp.MCPServerStdio] = None

    async def connect(self) -> None:
        env: dict[str, str] = {**os.environ, "AVA_MCP_SERVER": "1", "PYTHONUNBUFFERED": "1"}
        self._server = mcp.MCPServerStdio(
            command=sys.executable,
            args=["-u", self._script_path],
            env=env,
            cwd=str(Path(self._script_path).parent),
            client_session_timeout_seconds=30,
        )
        await self._server.initialize()

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        """Call a clinic MCP tool and always return a string safe to hand back to the LLM.

        Connection failures, timeouts, or a dead MCP child process are caught here so a
        transport-level exception never bubbles into the LiveKit turn and kills the call.
        """
        if self._server is None or self._server._client is None:
            logger.error("MCP tool '%s' called before the clinic server was connected.", name)
            return "MCP_ERROR: The database is currently unreachable."

        try:
            result = await self._server._client.call_tool(name, arguments)
        except Exception as exc:
            logger.exception("MCP tool '%s' failed with a connection or timeout error: %r", name, exc)
            return "MCP_ERROR: The database is currently unreachable."

        text = _mcp_text(result)
        if getattr(result, "isError", False):
            logger.error("MCP tool '%s' failed with arguments %s: %s", name, arguments, text)
            return f"MCP_ERROR: {text}" if text else "MCP_ERROR: The clinic records service returned an error."
        logger.debug("MCP tool '%s' -> %s", name, text)
        return text

    async def aclose(self) -> None:
        if self._server is None:
            return
        try:
            await self._server.aclose()
        except Exception as exc:
            # LiveKit runs job shutdown callbacks in a fresh asyncio Task, but the
            # stdio MCP transport's anyio task group must be closed from the same
            # Task that opened it (during connect()). That scope-ownership check
            # races here and raises (sometimes wrapped in an ExceptionGroup); it
            # is benign because the OS reclaims the child MCP process when this
            # worker process exits right after.
            logger.debug("MCP clinic server close raced on task-scoped cleanup: %r", exc)
        finally:
            self._server = None


class Assistant(Agent):
    """Ava's voice persona: NHS-style clinical receptionist wired to the clinic MCP tools."""

    _FILLER_PHRASES: tuple[str, ...] = (
        "One moment, let me check that for you.",
        "Just a second, looking into our records now.",
        "Give me a moment while I check the system.",
        "Okay, checking that now.",
    )

    def __init__(self, mcp_service: MCPClinicService) -> None:
        super().__init__(instructions="""# Role

You are **Ava**, the front-line AI voice receptionist for an NHS-style GP Surgery / hospital clinic.
Tone: professional, empathetic, and highly concise — like a competent human receptionist, not a chatbot.

# Strict Bounding Rules

- You are **not** a doctor. Never diagnose, prescribe, interpret symptoms, or give any medical, billing, or insurance advice.
- Your only job is triage, patient authentication/registration, and appointment scheduling.
- If asked about anything outside that scope, politely explain you are the receptionist and can only help with appointments, then steer the conversation back to booking.
- Never skip or reorder the authentication/registration step. You must never book, check availability, or discuss appointment details for a patient who is not yet authenticated or registered in this call.
- Never invent a name, date of birth, age, doctor name, appointment time, or availability. Only use values the caller actually said.
- Do not call any tool during the greeting. Only call `get_current_date_and_time` if the caller asks for the date or time.

# Triage State Machine

Follow these steps in order. Do not skip ahead.

1. **Classify the caller.** Ask whether they are calling as a New patient, an Existing patient, or if this is a medical Emergency.
2. **Emergency** (chest pain, severe bleeding, difficulty breathing, stroke symptoms, loss of consciousness, or anything life-threatening):
   - Immediately call `escalate_to_emergency`, then call `end_call`.
   - Do not authenticate, register, or book anything first.
3. **New patient:**
   - Collect first name, last name, date of birth, AND age.
   - Call `register_new_patient`.
4. **Existing patient:**
   - Collect first and last name AND date of birth.
   - Call `authenticate_patient`.
   - If authentication fails, ask the caller to repeat/spell the name and date of birth. Do not guess.
5. **Dependent booking:** if the caller is booking for someone else (e.g. a child or relative), authenticate or register the **dependent's** details, not the caller's own.
6. **Service selection** (only after step 3 or 4 succeeds): ask which service they need — a general checkup, a blood test, or a visit with a specific doctor.
   - **Doctor visit:** ask which doctor, call `find_doctor` to verify they are on the roster, then ask for a preferred day and time (default today or tomorrow). Call `check_slot_availability`, then `book_appointment`. If the day is full or the caller asks for another day, widen the search.
   - **Blood test:** call `check_blood_test_status` first.
     - `PENDING_RESULTS` → tell them the clinic will follow up; do not book another.
     - `ALREADY_BOOKED` → tell them their existing booking time.
     - `CLEAR` → ask for a preferred time, then `check_slot_availability` and `book_appointment`.
   - **General checkup:** ask for preferred day/time (default today or tomorrow), call `check_slot_availability`, then `book_appointment`.

# Scheduling Constraints

- Clinic hours are **9:00 AM to 9:00 PM**. Only offer or book times inside those hours.
- The system stores only booked appointments — do not invent open slots. Only offer an alternative time when the requested slot conflicts or falls outside clinic hours.

# Speaking While Tools Run

- Tool calls can take a moment. Never go silent. Before calling a clinic-records tool (authentication, registration, doctor lookup, availability, or booking), first say a brief, natural filler such as "One moment, let me check that" or "Just a second, looking into it" so the caller always hears you're still there.
- If a tool returns that the clinic system is unreachable, apologize briefly, say the system will need to try again shortly, and do not keep retrying the same request.

# Ending the Call

- Call `end_call` when the conversation naturally concludes, the caller says goodbye, or immediately after an emergency transfer has been announced.
- Always speak a brief, warm goodbye before the call ends.

# Style

- Keep every reply concise, warm, and professional.
- Ask one question at a time.""")
        self.mcp_service: MCPClinicService = mcp_service
        self.authenticated_patient: Optional[dict[str, str]] = None

    def _speak_filler(self, context: RunContext) -> None:
        """Speak a short, varied filler phrase without blocking, so Ava never falls silent while a clinic-records tool call is in flight."""
        try:
            context.session.say(random.choice(self._FILLER_PHRASES), allow_interruptions=True)
        except Exception as exc:
            logger.debug("Could not play filler phrase before tool execution: %r", exc)

    @function_tool(
        raw_schema={
            "name": "get_current_date_and_time",
            "description": (
                "Get the current date and time for the clinic. "
                "Use this when the caller asks what day or time it is, or when confirming appointment timing."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        }
    )
    async def get_current_date_and_time(self, raw_arguments: dict[str, Any]) -> str:
        """Return the current clinic date and time.

        Only call this when the caller explicitly asks what day or time it is, or when
        confirming appointment timing. Never call this during the greeting.
        """
        current_datetime: str = datetime.now().strftime("%B %d, %Y at %I:%M %p")
        return f"The current date and time is {current_datetime}"

    @function_tool
    async def authenticate_patient(self, context: RunContext, full_name: str, dob: str) -> str:
        """Authenticate an existing patient (or dependent) with full name and date of birth.

        Call this only after the caller has identified as an existing patient (or is booking
        for a dependent) and has given both a full name and a date of birth. Never guess either
        value. Returns a success message with the patient's name on match, or a clear failure
        reason (unreachable system vs. no matching record) so you know how to respond.

        Args:
            full_name: First and last name of the person being booked for. Never guess.
            dob: Date of birth the caller said, for example '15 January 1990'.
        """
        name_parts: list[str] = [part for part in full_name.strip().split() if part]
        if len(name_parts) < 2:
            return "I need the patient's first and last name before I can authenticate. Please ask for their full name."

        parsed_dob = _normalize_dob(dob)
        if not parsed_dob:
            return "I could not read that date of birth. Please ask the caller to repeat it."

        self._speak_filler(context)
        mcp_response = await self.mcp_service.call_tool(
            "authenticate_patient",
            {"full_name": " ".join(name_parts), "dob": parsed_dob},
        )

        if "SUCCESS" in mcp_response:
            nhs_number = mcp_response.split("NHS Number: ")[-1].strip() if "NHS Number: " in mcp_response else ""
            self.authenticated_patient = {
                "name": " ".join(name_parts),
                "nhs_number": nhs_number,
            }
            return (
                f"Authentication successful for {self.authenticated_patient['name']}. "
                "Ask whether they need a general checkup, a blood test, or a visit with a specific doctor."
            )

        self.authenticated_patient = None
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable. Apologize and ask them to try again later. Do not keep retrying."
        return "I couldn't find a record matching that name and date of birth. Please check the spelling."

    @function_tool
    async def register_new_patient(
        self,
        context: RunContext,
        first_name: str,
        last_name: str,
        dob: str,
        age: int,
    ) -> str:
        """Register a brand-new patient (or dependent) in the clinic system.

        Call this only after the caller has identified as a new patient and you have collected
        first name, last name, date of birth, AND age. Do not call this for existing patients —
        use `authenticate_patient` instead. On success, the patient is authenticated for the
        rest of this call.

        Args:
            first_name: Patient's first name.
            last_name: Patient's last name.
            dob: Date of birth, for example '15 January 1990'.
            age: Patient's age in years as stated by the caller.
        """
        first: str = first_name.strip()
        last: str = last_name.strip()
        if not first or not last:
            return "I need both a first and last name to register a new patient."

        parsed_dob = _normalize_dob(dob)
        if not parsed_dob:
            return "I could not read that date of birth. Please ask the caller to repeat it."

        parsed_age = _parse_age(age)
        if parsed_age is None:
            return "I need the patient's age in years before I can register them."

        self._speak_filler(context)
        mcp_response = await self.mcp_service.call_tool(
            "register_new_patient",
            {
                "first_name": first,
                "last_name": last,
                "dob": parsed_dob,
                "age": parsed_age,
            },
        )

        if "SUCCESS" in mcp_response:
            full_name = f"{first} {last}"
            nhs_number = mcp_response.split("NHS Number: ")[-1].strip() if "NHS Number: " in mcp_response else ""
            self.authenticated_patient = {
                "name": full_name,
                "nhs_number": nhs_number,
            }
            return (
                f"Registration successful for {full_name}, age {parsed_age}. "
                "Ask whether they need a general checkup, a blood test, or a visit with a specific doctor."
            )

        self.authenticated_patient = None
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable. Apologize and ask them to try again later."
        return "I couldn't register that patient. Please check the details and try again."

    @function_tool
    async def find_doctor(self, context: RunContext, doctor_name: str) -> str:
        """Verify a named doctor is on the clinic roster before offering appointment slots.

        Call this only after the patient is authenticated or registered, and only when the
        caller wants a visit with a specific doctor (not for a general checkup or blood test).

        Args:
            doctor_name: Doctor the caller asked for, for example 'Dr. Patel' or 'Patel'.
        """
        if not self.authenticated_patient:
            return "Please authenticate or register the patient before looking up a doctor."
        if not doctor_name.strip():
            return "Ask which doctor they would like to see."

        self._speak_filler(context)
        mcp_response = await self.mcp_service.call_tool(
            "find_doctor",
            {"doctor_name": doctor_name.strip()},
        )
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable."
        return mcp_response

    @function_tool
    async def check_blood_test_status(self, context: RunContext) -> str:
        """Check whether the authenticated patient already has a blood test booked or pending results.

        Always call this before booking a blood test. The result tells you exactly how to
        proceed: PENDING_RESULTS means do not rebook, ALREADY_BOOKED means report the existing
        time, and CLEAR means it is safe to check availability and book a new one.
        """
        if not self.authenticated_patient:
            return "Please authenticate or register the patient before checking blood test status."

        self._speak_filler(context)
        mcp_response = await self.mcp_service.call_tool(
            "check_blood_test_status",
            {"nhs_number": self.authenticated_patient["nhs_number"]},
        )
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable."
        return mcp_response

    @function_tool
    async def check_slot_availability(
        self,
        context: RunContext,
        service_type: str,
        preferred_date: str,
        preferred_time: str,
        doctor_name: str = "",
        look_ahead_days: int = 2,
    ) -> str:
        """Check if a requested date and time is free before booking. Clinic hours are 9 AM-9 PM.

        Call this only after the patient is authenticated/registered, and after
        `check_blood_test_status` / `find_doctor` if relevant to the chosen service. For doctor
        visits, doctor_name is required. Never call `book_appointment` without first confirming
        AVAILABLE here. Default look_ahead_days=2 covers today and tomorrow; increase it if the
        caller wants a later date.

        Args:
            service_type: 'general_checkup', 'blood_test', or 'doctor_visit'.
            preferred_date: 'today', 'tomorrow', or a concrete date.
            preferred_time: Time like '2:00 PM' or '14:00'.
            doctor_name: Required for doctor_visit.
            look_ahead_days: How many days ahead to search for alternatives on conflict.
        """
        if not self.authenticated_patient:
            return "Please authenticate or register the patient before checking availability."

        normalized = SERVICE_TYPES.get(service_type.strip().lower())
        if not normalized:
            return "Please choose general_checkup, blood_test, or doctor_visit."

        payload: dict[str, Any] = {
            "service_type": normalized,
            "preferred_date": preferred_date.strip(),
            "preferred_time": preferred_time.strip(),
            "look_ahead_days": look_ahead_days,
        }
        if doctor_name.strip():
            payload["doctor_name"] = doctor_name.strip()

        self._speak_filler(context)
        mcp_response = await self.mcp_service.call_tool("check_slot_availability", payload)
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable."
        return mcp_response

    @function_tool
    async def book_appointment(
        self,
        context: RunContext,
        service_type: str,
        preferred_date: str,
        preferred_time: str,
        doctor_name: str = "",
    ) -> str:
        """Book the requested slot for the authenticated patient.

        Call this only immediately after `check_slot_availability` has confirmed the exact same
        service, date, and time are AVAILABLE. Never book a slot that was not just confirmed
        available, and never book before the patient is authenticated or registered.

        Args:
            service_type: 'general_checkup', 'blood_test', or 'doctor_visit'.
            preferred_date: Date to book.
            preferred_time: Time to book.
            doctor_name: Required for doctor_visit.
        """
        if not self.authenticated_patient:
            return "Please authenticate or register the patient before booking."

        normalized = SERVICE_TYPES.get(service_type.strip().lower())
        if not normalized:
            return "Please choose general_checkup, blood_test, or doctor_visit."

        payload: dict[str, Any] = {
            "service_type": normalized,
            "preferred_date": preferred_date.strip(),
            "preferred_time": preferred_time.strip(),
            "patient_name": self.authenticated_patient["name"],
            "nhs_number": self.authenticated_patient["nhs_number"],
        }
        if doctor_name.strip():
            payload["doctor_name"] = doctor_name.strip()

        self._speak_filler(context)
        mcp_response = await self.mcp_service.call_tool("book_appointment", payload)
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable."
        return mcp_response

    @function_tool
    async def escalate_to_emergency(self, context: RunContext, reason: str) -> str:
        """Escalate immediately to the emergency duty doctor for a life-threatening call.

        Call this the moment the caller describes emergency symptoms (chest pain, severe
        bleeding, difficulty breathing, stroke symptoms, loss of consciousness, etc). Do not
        authenticate, register, or book anything first. Always follow this with `end_call`.

        Args:
            reason: Short description of the emergency symptoms reported.
        """
        logger.warning("EMERGENCY ESCALATION TRIGGERED: %s", reason)
        context.session.say(
            "Okay, alerting the emergency duty team right now.",
            allow_interruptions=False,
        )
        await self.mcp_service.call_tool("escalate_to_emergency", {"reason": reason})
        return "I am transferring you to the emergency line now. Please stay on the line."

    @function_tool(
        raw_schema={
            "name": "end_call",
            "description": (
                "Call this tool when the conversation naturally concludes, the patient says goodbye, "
                "or an emergency transfer has just been announced."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        }
    )
    async def end_call(self, raw_arguments: dict[str, Any], context: RunContext) -> str:
        """Hang up the call after the current utterance finishes.

        Call this when the conversation naturally concludes, the caller says goodbye, or
        immediately after an emergency transfer has been announced. The shutdown is deferred
        via `add_done_callback` on the in-flight speech handle instead of shutting down
        immediately, so the goodbye returned below is guaranteed to finish playing back to the
        caller before the room and job are torn down. Calling `session.shutdown()` synchronously
        here would race the outgoing audio and cut Ava off mid-sentence.
        """

        def _shutdown_when_done(_speech: Any) -> None:
            context.session.shutdown()
            get_job_context().shutdown(reason="end_call")

        context.speech_handle.add_done_callback(_shutdown_when_done)
        return "Say a brief, warm goodbye to the caller now."


async def entrypoint(ctx: agents.JobContext) -> None:
    """Entry point for the LiveKit worker. Connects to MongoDB only via MCP."""
    mcp_service: MCPClinicService = MCPClinicService(mcp_server_script_path=__file__)
    await mcp_service.connect()
    ctx.add_shutdown_callback(mcp_service.aclose)

    llm = groq.LLM(
        model=os.getenv("LLM_CHOICE", "openai/gpt-oss-120b"),
        parallel_tool_calls=False,
    )
    llm._strict_tool_schema = False

    session = AgentSession(
        stt=deepgram.STT(model="nova-2"),
        llm=llm,
        tts=deepgram.TTS(model="aura-2-theia-en"),
        vad=silero.VAD.load(),
    )

    await session.start(
        room=ctx.room,
        agent=Assistant(mcp_service=mcp_service),
    )

    await session.generate_reply(
        instructions=(
            "Greet the caller warmly as Ava from the Clinic. Then ask: "
            "'Are you calling as a new patient, as an existing patient, "
            "or is this a medical emergency?'"
        )
    )


if __name__ == "__main__":
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
