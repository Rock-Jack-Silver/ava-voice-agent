"""Ava — LiveKit + Groq + MongoDB MCP.

The MCP child process must start before LiveKit imports. Stdio MCP uses stdout
for JSON-RPC; logging goes to stderr.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Optional
import json
import logging
import os
import re
import sys

from dotenv import load_dotenv

load_dotenv(".env")

SEED_PATIENTS = [
    {"full_name": "Sandeep Srinivasan", "name_lower": "sandeep srinivasan", "dob": "2001-11-26", "nhs_number": "123-456-7890"},
    {"full_name": "Priya Nair", "name_lower": "priya nair", "dob": "1994-03-12", "nhs_number": "234-567-8901"},
    {"full_name": "James Walker", "name_lower": "james walker", "dob": "1978-07-04", "nhs_number": "345-678-9012"},
]

SEED_APPOINTMENTS = [
    {"id": "apt1", "type": "routine_gp", "time": "Today at 2:00 PM", "provider": "Dr. Smith", "booked": False},
    {"id": "apt2", "type": "blood_test", "time": "Tomorrow at 9:00 AM", "provider": "Nurse Sarah", "booked": False},
    {"id": "apt3", "type": "routine_gp", "time": "Tomorrow at 11:30 AM", "provider": "Dr. Patel", "booked": False},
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

    async def ensure_db():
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
        for slot in SEED_APPOINTMENTS:
            await db.appointments.update_one(
                {"id": slot["id"]},
                {"$setOnInsert": slot},
                upsert=True,
            )
        clinic_state["client"] = client
        clinic_state["db"] = db
        logger.info("MongoDB ready")
        return db

    mcp_server = FastMCP(
        "ava-clinic-mongodb",
        instructions="Clinic records tools backed by MongoDB. Replace this server with an EMIS or SystmOne adapter without changing the voice agent.",
    )

    @mcp_server.tool()
    async def authenticate_patient(full_name: str, dob: str) -> str:
        """Look up an existing patient by full name and ISO date of birth."""
        db = await ensure_db()
        name_lower = " ".join(full_name.strip().split()).lower()
        patient = await db.patients.find_one({"name_lower": name_lower, "dob": dob})
        if not patient:
            return "NOT_FOUND: no matching patient record."
        return (
            f"SUCCESS: Authentication successful for {patient['full_name']}. "
            f"NHS Number: {patient['nhs_number']}"
        )

    @mcp_server.tool()
    async def register_new_patient(first_name: str, last_name: str, dob: str) -> str:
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
                    "nhs_number": nhs_number,
                }
            },
            upsert=True,
        )
        patient = await db.patients.find_one({"name_lower": name_lower, "dob": dob})
        return (
            f"SUCCESS: Registration confirmed for {patient['full_name']}. "
            f"NHS Number: {patient['nhs_number']}"
        )

    @mcp_server.tool()
    async def check_availability(appointment_type: str) -> str:
        """Return open slots for routine_gp or blood_test."""
        db = await ensure_db()
        cursor = db.appointments.find({"type": appointment_type, "booked": False})
        slots = [slot async for slot in cursor]
        if not slots:
            return f"There are no slots available for a {appointment_type} in the next 48 hours."
        lines = ["Here are the available slots:"]
        for slot in slots:
            lines.append(f"• ID: {slot['id']} - {slot['time']} with {slot['provider']}")
        return "\n".join(lines)

    @mcp_server.tool()
    async def book_appointment(appointment_id: str, patient_name: str, nhs_number: str) -> str:
        """Book an open slot and persist the confirmation."""
        db = await ensure_db()
        slot = await db.appointments.find_one({"id": appointment_id, "booked": False})
        if not slot:
            return f"I couldn't find an available slot with ID {appointment_id}. Please check availability again."

        booking_count = await db.bookings.count_documents({})
        confirmation = f"AVA{booking_count + 1001}"
        await db.appointments.update_one({"id": appointment_id}, {"$set": {"booked": True}})
        await db.bookings.insert_one(
            {
                "confirmation_number": confirmation,
                "patient": patient_name,
                "nhs_number": nhs_number,
                "appointment_id": appointment_id,
                "time": slot["time"],
                "provider": slot["provider"],
                "type": slot["type"],
                "created_at": datetime.utcnow().isoformat(),
            }
        )
        return (
            f"SUCCESS: Booking confirmed. Confirmation number {confirmation}. "
            f"{slot['time']} with {slot['provider']} for {patient_name}."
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

APPOINTMENT_TYPES = {
    "routine_gp": "routine_gp",
    "gp": "routine_gp",
    "gp appointment": "routine_gp",
    "doctor": "routine_gp",
    "doctor appointment": "routine_gp",
    "blood_test": "blood_test",
    "blood test": "blood_test",
    "bloods": "blood_test",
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

    def __init__(self, mcp_server_script_path: str):
        self._script_path = str(Path(mcp_server_script_path).resolve())
        self._server: Optional[mcp.MCPServerStdio] = None

    async def connect(self) -> None:
        env = {**os.environ, "AVA_MCP_SERVER": "1", "PYTHONUNBUFFERED": "1"}
        self._server = mcp.MCPServerStdio(
            command=sys.executable,
            args=["-u", self._script_path],
            env=env,
            cwd=str(Path(self._script_path).parent),
            client_session_timeout_seconds=30,
        )
        await self._server.initialize()

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        if self._server is None or self._server._client is None:
            raise RuntimeError("MCP clinic server is not connected.")
        result = await self._server._client.call_tool(name, arguments)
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

    def __init__(self, mcp_service: MCPClinicService):
        super().__init__(
            instructions="""You are Ava, the front-line voice receptionist for the GP Surgery. Your role is to triage calls, register new patients, book routine appointments, and answer basic clinic questions.

            CRITICAL RULES:
            1. You are NOT a doctor. You must never diagnose, prescribe, or offer medical advice.
            2. At the start of the call, find out if the caller is a new patient, an existing patient, or if this is a medical emergency, before doing anything else.
            3. If a patient mentions "chest pain", "severe bleeding", "difficulty breathing", or "stroke symptoms", you must immediately use the `escalate_to_emergency` tool and then call `end_call`. Do not ask for their date of birth, do not authenticate, and do not try to book a routine slot.
            4. Never invent a name or date of birth. Only pass values the caller actually said. Tool argument examples are examples, not patient data.
            5. New patient: collect BOTH first and last name AND date of birth, then call `register_new_patient` before checking availability or booking.
            6. Existing patient: collect BOTH first and last name AND date of birth, then call `authenticate_patient` before checking availability or booking. Do not authenticate with a first name only.
            7. Dependent booking: if the caller is booking on behalf of someone else (a child, an elderly relative, or another dependent), you must authenticate or register the DEPENDENT's own full name and date of birth, not the caller's.
            8. After authentication or registration, use `check_availability` then `book_appointment` with the slot ID the caller chooses. Do not book until they confirm a slot.
            9. Do not call tools when greeting. Only call `get_current_date_and_time` if the caller asks for the date or time.
            10. Call `end_call` once the conversation naturally concludes, the caller says goodbye, or immediately after announcing an emergency transfer.
            11. Keep your responses concise, empathetic, and professional. Avoid filler words."""
        )
        self.mcp_service = mcp_service
        self.authenticated_patient = None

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
    async def get_current_date_and_time(self, raw_arguments: dict) -> str:
        current_datetime = datetime.now().strftime("%B %d, %Y at %I:%M %p")
        return f"The current date and time is {current_datetime}"

    @function_tool
    async def authenticate_patient(self, context: RunContext, full_name: str, dob: str) -> str:
        """Authenticate a caller (or their dependent) against the patient register using full name and date of birth.

        Must be called before checking availability or booking a routine appointment for an existing patient.

        Args:
            full_name: The first and last name of the person being booked for, for example 'Jane Smith'. If booking for a dependent, use the dependent's name, not the caller's. Never guess a surname.
            dob: Date of birth the caller said, for example '15 January 1990'. Never guess a date.
        """
        name_parts = [part for part in full_name.strip().split() if part]
        if len(name_parts) < 2:
            return "I need the patient's first and last name before I can authenticate. Please ask for their full name."

        parsed_dob = _normalize_dob(dob)
        if not parsed_dob:
            return "I could not read that date of birth. Please ask the caller to repeat it, for example the twenty sixth of November two thousand one."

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
            return f"Authentication successful for {self.authenticated_patient['name']}. You may proceed with booking."

        self.authenticated_patient = None
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable. Apologize to the caller and ask them to try again in a few minutes. Do not keep retrying with the same details."
        return "I couldn't find a record matching that name and date of birth. Please check the spelling."

    @function_tool
    async def register_new_patient(self, context: RunContext, first_name: str, last_name: str, dob: str) -> str:
        """Register a new patient before booking their first appointment.

        Must be called before checking availability or booking for a caller who is not yet in the patient register.

        Args:
            first_name: The first name of the person being registered. If registering a dependent, use the dependent's first name.
            last_name: The last name of the person being registered.
            dob: Date of birth the caller said, for example '15 January 1990'. Never guess a date.
        """
        first = first_name.strip()
        last = last_name.strip()
        if not first or not last:
            return "I need both a first and last name to register a new patient. Please ask for their full name."

        parsed_dob = _normalize_dob(dob)
        if not parsed_dob:
            return "I could not read that date of birth. Please ask the caller to repeat it, for example the fifteenth of January nineteen ninety."

        mcp_response = await self.mcp_service.call_tool(
            "register_new_patient",
            {"first_name": first, "last_name": last, "dob": parsed_dob},
        )

        if "SUCCESS" in mcp_response:
            full_name = f"{first} {last}"
            nhs_number = mcp_response.split("NHS Number: ")[-1].strip() if "NHS Number: " in mcp_response else ""
            self.authenticated_patient = {
                "name": full_name,
                "nhs_number": nhs_number,
            }
            return f"Registration successful for {full_name}. You may proceed with booking."

        self.authenticated_patient = None
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable. Apologize to the caller and ask them to try again in a few minutes. Do not keep retrying with the same details."
        return "I couldn't register that patient. Please check the details and try again."

    @function_tool
    async def check_availability(self, context: RunContext, appointment_type: str) -> str:
        """Check open appointment slots for a given clinic service.

        Only call this after the patient has been authenticated or registered, unless the situation is an emergency.

        Args:
            appointment_type: The kind of appointment. Use 'routine_gp' or 'blood_test'.
        """
        if not self.authenticated_patient:
            return "Please authenticate or register the patient with their full name and date of birth before checking availability."

        normalized = APPOINTMENT_TYPES.get(appointment_type.strip().lower())
        if not normalized:
            return "I can check 'routine_gp' or 'blood_test' appointments. Please ask which of those they need."

        mcp_response = await self.mcp_service.call_tool(
            "check_availability",
            {"appointment_type": normalized},
        )
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable. Apologize to the caller and ask them to try again in a few minutes."
        return mcp_response

    @function_tool
    async def book_appointment(self, context: RunContext, appointment_id: str) -> str:
        """Book an available appointment slot for the authenticated or newly registered patient.

        Args:
            appointment_id: The slot ID returned by check_availability, for example 'apt1'.
        """
        if not self.authenticated_patient:
            return "Please authenticate or register the patient with their full name and date of birth before booking."

        mcp_response = await self.mcp_service.call_tool(
            "book_appointment",
            {
                "appointment_id": appointment_id.strip(),
                "patient_name": self.authenticated_patient["name"],
                "nhs_number": self.authenticated_patient["nhs_number"],
            },
        )
        if mcp_response.startswith("MCP_ERROR"):
            return "The clinic records system is temporarily unreachable. Apologize to the caller and ask them to try again in a few minutes."
        return mcp_response

    @function_tool
    async def escalate_to_emergency(self, context: RunContext, reason: str) -> str:
        """Escalate immediately to the emergency duty doctor. Do not authenticate or book first.

        Use this when the caller reports chest pain, severe bleeding, difficulty breathing, or stroke symptoms.
        Call `end_call` immediately after this tool returns.

        Args:
            reason: A short description of the emergency symptoms the caller reported.
        """
        print(f"EMERGENCY ESCALATION TRIGGERED: {reason}")
        await self.mcp_service.call_tool("escalate_to_emergency", {"reason": reason})
        return "I am transferring you to the emergency line now. Please stay on the line."

    @function_tool(
        raw_schema={
            "name": "end_call",
            "description": (
                "Call this tool when the conversation naturally concludes, the patient says goodbye, "
                "or an emergency transfer has just been announced. This ends the call once the current "
                "response finishes speaking."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        }
    )
    async def end_call(self, raw_arguments: dict, context: RunContext) -> str:
        def _shutdown_when_done(_speech) -> None:
            context.session.shutdown()
            get_job_context().shutdown(reason="end_call")

        context.speech_handle.add_done_callback(_shutdown_when_done)
        return "Say a brief, warm goodbye to the caller now."


async def entrypoint(ctx: agents.JobContext):
    """Entry point for the LiveKit worker. Connects to MongoDB only via MCP."""
    mcp_service = MCPClinicService(mcp_server_script_path=__file__)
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
            "Greet the caller warmly as Ava from the GP Surgery. Then ask: "
            "'Are you calling to book as a new patient, as an existing patient, "
            "or is this a medical emergency?'"
        )
    )


if __name__ == "__main__":
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
