from dotenv import load_dotenv
from livekit import agents
from livekit.agents import Agent, AgentSession, RunContext
from livekit.agents.llm import function_tool
from livekit.plugins import deepgram, silero, groq
from datetime import datetime
from typing import Optional
import os
import re

# Load environment variables
load_dotenv(".env")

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


class Assistant(Agent):

    def __init__(self):
        super().__init__(
            instructions="""You are EMMA, the front-line voice receptionist for the QuantumLoop GP Surgery. Your role is to triage calls, book routine appointments, and answer basic clinic questions.

            CRITICAL RULES:
            1. You are NOT a doctor. You must never diagnose, prescribe, or offer medical advice.
            2. If a patient mentions "chest pain", "severe bleeding", "difficulty breathing", or "stroke symptoms", you must immediately use the `escalate_to_emergency` tool. Do not ask for their date of birth or try to book a routine slot.
            3. Never invent a name or date of birth. Only pass values the caller actually said. Tool argument examples are examples, not patient data.
            4. For booking, collect BOTH first and last name AND date of birth, then call `authenticate_patient`. If either is missing, ask for it. Do not authenticate with a first name only.
            5. After authentication, use `check_availability` then `book_appointment` with the slot ID the caller chooses. Do not book until they confirm a slot.
            6. Do not call tools when greeting. Only call get_current_date_and_time if the caller asks for the date or time.
            7. Keep your responses concise, empathetic, and professional. Avoid filler words."""
        )

        self.patients = {
            "sandeep srinivasan": {"dob": "2001-11-26", "nhs_number": "123-456-7890"},
            "priya nair": {"dob": "1994-03-12", "nhs_number": "234-567-8901"},
            "james walker": {"dob": "1978-07-04", "nhs_number": "345-678-9012"},
        }

        self.appointments = [
            {"id": "apt1", "type": "routine_gp", "time": "Today at 2:00 PM", "doctor": "Dr. Smith"},
            {"id": "apt2", "type": "blood_test", "time": "Tomorrow at 9:00 AM", "nurse": "Nurse Sarah"},
            {"id": "apt3", "type": "routine_gp", "time": "Tomorrow at 11:30 AM", "doctor": "Dr. Patel"},
        ]

        self.bookings = []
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
        """Authenticate a caller against the patient register using full name and date of birth.

        Must be called before checking availability or booking a routine appointment.

        Args:
            full_name: First and last name the caller said, for example 'Jane Smith'. Never guess a surname.
            dob: Date of birth the caller said, for example '15 January 1990'. Never guess a date.
        """
        name_parts = [part for part in full_name.strip().split() if part]
        if len(name_parts) < 2:
            return "I need the caller's first and last name before I can authenticate. Please ask for their full name."

        name_lower = " ".join(name_parts).lower()
        parsed_dob = _normalize_dob(dob)
        if not parsed_dob:
            return "I could not read that date of birth. Please ask the caller to repeat it, for example the twenty sixth of November two thousand one."

        patient = self.patients.get(name_lower)

        if patient and parsed_dob and patient["dob"] == parsed_dob:
            self.authenticated_patient = {
                "name": full_name.strip(),
                "nhs_number": patient["nhs_number"],
            }
            return f"Authentication successful for {full_name}. You may proceed with booking."

        self.authenticated_patient = None
        return "I couldn't find a record matching that name and date of birth. Please check the spelling."

    @function_tool
    async def check_availability(self, context: RunContext, appointment_type: str) -> str:
        """Check open appointment slots for a given clinic service.

        Only call this after the patient has been authenticated, unless the situation is an emergency.

        Args:
            appointment_type: The kind of appointment. Use 'routine_gp' or 'blood_test'.
        """
        if not self.authenticated_patient:
            return "Please authenticate the caller with their full name and date of birth before checking availability."

        normalized = APPOINTMENT_TYPES.get(appointment_type.strip().lower())
        if not normalized:
            return "I can check 'routine_gp' or 'blood_test' appointments. Please ask which of those they need."

        available = [apt for apt in self.appointments if apt["type"] == normalized]
        if not available:
            return f"There are no slots available for a {normalized} in the next 48 hours."

        result = "Here are the available slots:\n"
        for apt in available:
            provider = apt.get("doctor") or apt.get("nurse")
            result += f"• ID: {apt['id']} - {apt['time']} with {provider}\n"
        return result

    @function_tool
    async def book_appointment(self, context: RunContext, appointment_id: str) -> str:
        """Book an available appointment slot for the authenticated patient.

        Args:
            appointment_id: The slot ID returned by check_availability, for example 'apt1'.
        """
        if not self.authenticated_patient:
            return "Please authenticate the caller with their full name and date of birth before booking."

        slot = next((apt for apt in self.appointments if apt["id"] == appointment_id.strip()), None)
        if not slot:
            return f"I couldn't find an available slot with ID {appointment_id}. Please check availability again."

        self.appointments.remove(slot)
        booking = {
            "confirmation_number": f"QL{len(self.bookings) + 1001}",
            "patient": self.authenticated_patient["name"],
            "nhs_number": self.authenticated_patient["nhs_number"],
            **slot,
        }
        self.bookings.append(booking)

        provider = slot.get("doctor") or slot.get("nurse")
        return (
            f"Booking confirmed. Confirmation number {booking['confirmation_number']}. "
            f"{slot['time']} with {provider} for {self.authenticated_patient['name']}."
        )

    @function_tool
    async def escalate_to_emergency(self, context: RunContext, reason: str) -> str:
        """Escalate immediately to the emergency duty doctor. Do not authenticate or book first.

        Use this when the caller reports chest pain, severe bleeding, difficulty breathing, or stroke symptoms.

        Args:
            reason: A short description of the emergency symptoms the caller reported.
        """
        print(f"EMERGENCY ESCALATION TRIGGERED: {reason}")
        return "I am escalating this call to the emergency duty doctor immediately. Please stay on the line."


async def entrypoint(ctx: agents.JobContext):
    """Entry point for the agent."""

    llm = groq.LLM(
        model=os.getenv("LLM_CHOICE", "openai/gpt-oss-120b"),
        parallel_tool_calls=False,
    )
    # Groq does not support OpenAI-style strict tool schemas.
    llm._strict_tool_schema = False

    session = AgentSession(
        stt=deepgram.STT(model="nova-2"),
        llm=llm,
        tts=deepgram.TTS(model="aura-2-asteria-en"),
        vad=silero.VAD.load(),
    )

    await session.start(
        room=ctx.room,
        agent=Assistant()
    )

    await session.generate_reply(
        instructions="Greet the user warmly as EMMA from QuantumLoop GP Surgery and ask how you can help."
    )


if __name__ == "__main__":
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
