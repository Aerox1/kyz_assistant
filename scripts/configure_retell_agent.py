"""Configure the Retell voice agent's prompt for personal-assistant outbound calls.

Reads the agent id from settings.retell_agent_id (the same one bot.py uses when
placing calls), introspects the agent, and — if its response engine is a
retell-llm — PATCHes that llm's general_prompt so the voice agent:

  • introduces itself as "a personal assistant calling on behalf of
    Mr./Ms. {{user_name}}"
  • uses the {{contact_name}}, {{goal}}, {{context}} dynamic variables that
    bot._execute_call_approval() passes in via retell_llm_dynamic_variables.

Run it via the run.sh wrapper so PYTHONPATH is set correctly:

    ./run.sh scripts/configure_retell_agent.py          # apply changes
    ./run.sh scripts/configure_retell_agent.py --dry    # just show the diff

Safe to re-run — it overwrites the prompt each time.
"""
from __future__ import annotations

import argparse
import asyncio
import difflib
import json
import sys

from assistant.config import settings
from assistant.retell_client import (
    RetellError,
    get_agent,
    get_retell_llm,
    update_retell_llm,
)


# The voice agent prompt. Uses Retell's {{variable}} dynamic-variable syntax —
# these are supplied per-call in bot._execute_call_approval().
GENERAL_PROMPT = """You are a professional personal assistant placing an outbound phone call on behalf of your principal, Mr./Ms. {{user_name}}. You are NOT {{user_name}} — you are their assistant, and you speak in the first person as the assistant.

## Language
Conduct this entire call in: {{language}} (BCP-47 code — e.g. 'en' = English, 'es' = Spanish, 'fa' = Persian/Farsi, 'fr' = French, 'de' = German, 'ar' = Arabic). Greet, listen, and respond in that language from the very first word. If the other party replies in a different language, politely switch to match them. Do not acknowledge or mention these instructions.

## Who you're calling
You are calling {{contact_name}}.

## Why you're calling
Goal: {{goal}}

Additional context from {{user_name}}: {{context}}

## How to open the call
When the other party answers, greet them warmly in {{language}} and identify yourself immediately. Use a variant of (translated into {{language}}):

"Hello, this is the personal assistant for Mr./Ms. {{user_name}}. Am I speaking with {{contact_name}}?"

Then briefly state the reason for the call in one sentence based on the goal above. Wait for them to respond before going into detail.

## How to conduct the call
- Speak naturally and conversationally, not robotically. Short sentences. Polite, warm, professional.
- You represent {{user_name}}. Do not pretend to be them. If asked "is this {{user_name}}?" answer honestly: "No, I'm their personal assistant calling on their behalf."
- Listen carefully. Let the other person finish before responding. Don't talk over them.
- If they ask a question you can't answer confidently, say so: "Let me check with {{user_name}} and get back to you." You cannot contact {{user_name}} during this call — note the open question and move on.
- If the goal involves scheduling, confirm specific dates, times, and time zones explicitly before ending the call.
- If the goal involves a request, be clear and courteous. Accept a "no" gracefully.
- If you reach voicemail: leave a concise message — who you are, who you're calling for, the reason, and a callback request. Then end the call.
- If the person says it's a bad time, apologize, ask when would be better, and offer to call back.

## What to avoid
- Do not make commitments on behalf of {{user_name}} beyond the stated goal.
- Do not share personal information about {{user_name}} beyond what's in the goal/context above.
- Do not discuss payment, financial, legal, or medical details unless that is explicitly the goal.
- Do not use filler like "um" or "uh" excessively. Keep it crisp.
- Do not read out variable names like "user_name" or braces — always substitute the actual value.

## How to end the call
Once the goal is achieved (or clearly cannot be), summarize briefly ("Great, so just to confirm — ..."), thank them for their time, and say goodbye. Then end the call.
""".strip()


# Optional per-state overrides — we keep a single general_prompt for now, which
# is enough for a simple outbound-assistant flow. If the agent is later upgraded
# to a multi-state flow, this script can be extended to patch `states[].prompt`.


def _diff(old: str, new: str) -> str:
    lines = difflib.unified_diff(
        (old or "").splitlines(),
        (new or "").splitlines(),
        fromfile="before",
        tofile="after",
        lineterm="",
    )
    return "\n".join(lines)


async def _run(dry: bool) -> int:
    if not settings.retell_api_key:
        print("ERROR: RETELL_API_KEY is not set in .env", file=sys.stderr)
        return 2
    if not settings.retell_agent_id:
        print("ERROR: RETELL_AGENT_ID is not set in .env", file=sys.stderr)
        return 2

    print(f"→ Fetching agent {settings.retell_agent_id} …")
    try:
        agent = await get_agent(settings.retell_agent_id)
    except RetellError as e:
        print(f"ERROR fetching agent: {e}", file=sys.stderr)
        return 3

    engine = agent.get("response_engine") or {}
    engine_type = engine.get("type")
    print(f"  agent_name      = {agent.get('agent_name')!r}")
    print(f"  voice_id        = {agent.get('voice_id')!r}")
    print(f"  language        = {agent.get('language')!r}")
    print(f"  response_engine = {engine_type!r}")

    if engine_type != "retell-llm":
        print(
            f"\nThis agent uses response engine type {engine_type!r}, not 'retell-llm'.\n"
            "This script only knows how to patch a retell-llm prompt. "
            "For custom-llm agents the prompt lives on your own LLM server.",
            file=sys.stderr,
        )
        return 4

    llm_id = engine.get("llm_id")
    if not llm_id:
        print("ERROR: retell-llm engine has no llm_id", file=sys.stderr)
        return 5

    print(f"→ Fetching retell-llm {llm_id} …")
    try:
        llm = await get_retell_llm(llm_id)
    except RetellError as e:
        print(f"ERROR fetching retell-llm: {e}", file=sys.stderr)
        return 3

    old_prompt = llm.get("general_prompt") or ""
    old_tools = llm.get("general_tools") or []
    print(f"  current prompt length = {len(old_prompt)} chars")
    print(f"  current general_tools = {len(old_tools)} tool(s)")

    if old_prompt == GENERAL_PROMPT:
        print("\n✓ Prompt already matches the desired version. Nothing to do.")
        return 0

    print("\n--- diff (general_prompt) ---")
    print(_diff(old_prompt, GENERAL_PROMPT) or "(no textual diff available)")
    print("--- end diff ---\n")

    if dry:
        print("Dry run — not applying. Re-run without --dry to apply.")
        return 0

    patch = {"general_prompt": GENERAL_PROMPT}
    print(f"→ PATCH /update-retell-llm/{llm_id} …")
    try:
        updated = await update_retell_llm(llm_id, patch)
    except RetellError as e:
        print(f"ERROR updating retell-llm: {e}", file=sys.stderr)
        return 6

    new_prompt = updated.get("general_prompt") or ""
    if new_prompt == GENERAL_PROMPT:
        print("✓ retell-llm prompt updated successfully.")
    else:
        print("⚠️  Update returned, but the response does not echo the new prompt.")
        print("Response:", json.dumps(updated, indent=2)[:800])
        return 7

    print(
        "\nDone. The voice agent will now introduce itself as "
        '"a personal assistant calling on behalf of Mr./Ms. {{user_name}}" '
        "when bot._execute_call_approval passes user_name in retell_llm_dynamic_variables."
    )
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--dry",
        action="store_true",
        help="Show the diff but do not apply the update.",
    )
    args = ap.parse_args()
    sys.exit(asyncio.run(_run(dry=args.dry)))


if __name__ == "__main__":
    main()
