#!/usr/bin/env python3
"""
AI Company OS - 24x7 Autonomous Multi-Agent Engine (Rs 0/month)
---------------------------------------------------------------
Architecture:
1. Brain Auto-Switch: Groq (llama-3.3-70b-versatile)
   -> Gemini (gemini-2.5-flash)
   -> OpenRouter Free (meta-llama/llama-3.3-70b-instruct:free)
2. Phase 1 (AI CEO): Reads Active Mission + Last 3 Cycles memory
   (including Founder APPROVED/REJECTED feedback), prevents repetition,
   assigns concrete tasks to AI CTO, AI Growth, AI CFO/COO + Specialists,
   and can dynamically spawn new specialists (capped at 10 total agents).
3. Phase 2 (Parallel Team Execution): Runs all other ACTIVE agents in parallel
   via ThreadPoolExecutor so they collaborate on technical, growth, and finance work.
4. Phase 3 (Boardroom Synthesis): AI CEO combines all peer outputs from this cycle,
   resolves conflicts, and writes 1 crisp Founder Decision Brief.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

# ==========================================
# CONFIGURATION
# ==========================================
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
MANUAL_FOCUS = os.getenv("MANUAL_FOCUS", "").strip()

MAX_TOTAL_AGENTS = 10
MAX_WORKERS = 4
HTTP_TIMEOUT = 65

GROQ_MODEL = "llama-3.3-70b-versatile"
GEMINI_MODEL = "gemini-2.5-flash"
OPENROUTER_MODEL = "meta-llama/llama-3.3-70b-instruct:free"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_info(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}] {msg}", flush=True)


# ==========================================
# SUPABASE REST CLIENT
# ==========================================
class SupabaseClient:
    def __init__(self, url: str, service_key: str) -> None:
        if not url or not service_key:
            raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY secret.")
        self.base_url = f"{url.rstrip('/')}/rest/v1"
        self.session = requests.Session()
        self.session.headers.update(
            {
                "apikey": service_key,
                "Authorization": f"Bearer {service_key}",
                "Content-Type": "application/json",
            }
        )

    def get(self, path: str, params: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
        resp = self.session.get(f"{self.base_url}/{path}", params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, list) else []

    def post(self, path: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        resp = self.session.post(
            f"{self.base_url}/{path}",
            headers={"Prefer": "return=representation"},
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and data:
            return data[0]
        return data if isinstance(data, dict) else None

    def patch(self, path: str, params: Dict[str, str], payload: Dict[str, Any]) -> None:
        resp = self.session.patch(
            f"{self.base_url}/{path}",
            params=params,
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()


# ==========================================
# BRAIN AUTO-SWITCH (GROQ -> GEMINI -> OPENROUTER)
# ==========================================
def _call_groq(system_prompt: str, user_prompt: str) -> str:
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY not configured")
    resp = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": GROQ_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.45,
            "max_tokens": 1400,
        },
        timeout=HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    content = data["choices"][0]["message"]["content"].strip()
    if not content:
        raise RuntimeError("Groq returned empty content")
    return content


def _call_gemini(system_prompt: str, user_prompt: str) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY not configured")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    resp = requests.post(
        url,
        params={"key": GEMINI_API_KEY},
        headers={"Content-Type": "application/json"},
        json={
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.45,
                "maxOutputTokens": 1600,
            },
        },
        timeout=HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini returned no candidates")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise RuntimeError("Gemini returned empty text")
    return text


def _call_openrouter(system_prompt: str, user_prompt: str) -> str:
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY not configured")
    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/moneycontrol21yd-beep/Ai-os",
            "X-Title": "AI Company OS",
        },
        json={
            "model": OPENROUTER_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.45,
            "max_tokens": 1400,
        },
        timeout=HTTP_TIMEOUT + 15,
    )
    resp.raise_for_status()
    data = resp.json()
    content = data["choices"][0]["message"]["content"].strip()
    if not content:
        raise RuntimeError("OpenRouter returned empty content")
    return content


def call_brain_with_fallback(system_prompt: str, user_prompt: str) -> Tuple[str, str]:
    """Tries Groq -> Gemini -> OpenRouter without crashing if any 1 or 2 keys fail."""
    providers = [
        (f"Groq ({GROQ_MODEL})", _call_groq),
        (f"Gemini ({GEMINI_MODEL})", _call_gemini),
        (f"OpenRouter ({OPENROUTER_MODEL})", _call_openrouter),
    ]
    errors: List[str] = []

    for brain_label, fn in providers:
        try:
            output = fn(system_prompt, user_prompt)
            return output, brain_label
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "HTTP"
            errors.append(f"{brain_label}: HTTP {status}")
            log_info(f"Brain fallback triggered ({brain_label} -> HTTP {status})")
            time.sleep(1)
        except Exception as exc:
            errors.append(f"{brain_label}: {type(exc).__name__}")
            log_info(f"Brain fallback triggered ({brain_label} -> {type(exc).__name__})")
            time.sleep(1)

    raise RuntimeError("All 3 AI brains failed: " + " | ".join(errors))


# ==========================================
# SAFE AGENT SPAWN PARSER
# ==========================================
def parse_spawn_requests(ceo_output: str) -> List[Dict[str, str]]:
    """
    Safely parses <<<SPAWN_AGENT>>> JSON blocks.
    Supports both fenced <<<SPAWN_AGENT>>> ... <<<END_SPAWN_AGENT>>>
    and single-tag <<<SPAWN_AGENT>>> { ... }.
    """
    spawned: List[Dict[str, str]] = []
    marker = "<<<SPAWN_AGENT>>>"
    decoder = json.JSONDecoder()
    search_start = 0

    while True:
        idx = ceo_output.find(marker, search_start)
        if idx == -1:
            break
        after = ceo_output[idx + len(marker) :]
        # Strip optional markdown code fences or whitespace before '{'
        brace_pos = after.find("{")
        if brace_pos == -1:
            break

        try:
            obj, end_offset = decoder.raw_decode(after[brace_pos:])
            search_start = idx + len(marker) + brace_pos + end_offset
            if isinstance(obj, dict):
                name = str(obj.get("name", "")).strip()[:60]
                role = str(obj.get("role", "")).strip()[:120]
                prompt = str(obj.get("system_prompt", "")).strip()[:1500]
                if name and role and prompt:
                    spawned.append(
                        {"name": name, "role": role, "system_prompt": prompt}
                    )
        except json.JSONDecodeError:
            search_start = idx + len(marker)
            continue

    return spawned


def strip_spawn_blocks(text: str) -> str:
    cleaned = re.sub(
        r"<<<SPAWN_AGENT>>>.*?(?:<<<END_SPAWN_AGENT>>>|<<<END_SPAWN>>>)",
        "",
        text,
        flags=re.DOTALL,
    )
    return cleaned.strip()


# ==========================================
# MEMORY & CONTEXT BUILDERS
# ==========================================
def format_recent_memory(logs: List[Dict[str, Any]], max_chars_per_log: int = 550) -> str:
    if not logs:
        return "No previous cycles yet. This is Cycle #1 — establish the baseline plan and concrete first deliverables."

    ordered = list(reversed(logs))
    sections: List[str] = []
    for item in ordered:
        cycle = item.get("cycle_number", "?")
        agent = item.get("agent_name", "Agent")
        approval = item.get("approval_status", "PENDING")
        body = (item.get("output") or "").strip()
        if len(body) > max_chars_per_log:
            body = body[:max_chars_per_log] + "... [truncated]"
        sections.append(
            f"[Cycle #{cycle} | {agent} | Founder Status: {approval}]\n{body}"
        )
    return "\n\n".join(sections)


def format_roster(agents: List[Dict[str, Any]]) -> str:
    lines = []
    for a in agents:
        kind = "CORE" if a.get("is_core") else "SPECIALIST"
        lines.append(f"- {a['name']} ({a['role']}) [{kind} | {a.get('status', 'ACTIVE')}]")
    return "\n".join(lines)


def find_ceo_agent(active_agents: List[Dict[str, Any]]) -> Dict[str, Any]:
    for a in active_agents:
        if "ceo" in (a.get("name") or "").lower():
            return a
    for a in active_agents:
        if a.get("is_core"):
            return a
    return active_agents[0]


# ==========================================
# MAIN AUTONOMOUS CYCLE
# ==========================================
def run_cycle() -> None:
    sb = SupabaseClient(SUPABASE_URL, SUPABASE_SERVICE_KEY)

    # 1. Fetch active mission (fallback to most recent mission)
    missions = sb.get(
        "missions",
        {"status": "eq.ACTIVE", "order": "created_at.desc", "limit": "1"},
    )
    if not missions:
        missions = sb.get("missions", {"order": "created_at.desc", "limit": "1"})
    if not missions:
        log_info("No missions found in Supabase. Stopping cleanly.")
        return

    mission = missions[0]
    mission_id = mission["id"]
    mission_title = mission["title"]
    log_info(f"Active Mission: {mission_title}")

    # 2. Fetch all agents & determine active team (any status except PAUSED)
    all_agents = sb.get("agents", {"order": "is_core.desc,created_at.asc"})
    active_agents = [
        a for a in all_agents if str(a.get("status", "IDLE")).upper() != "PAUSED"
    ]
    if not active_agents:
        log_info("All agents are PAUSED. Skipping cycle cleanly.")
        return

    # 3. Determine cycle number & pull recent memory
    latest_logs = sb.get(
        "agent_logs",
        {
            "mission_id": f"eq.{mission_id}",
            "order": "created_at.desc",
            "limit": "16",
        },
    )
    cycle_number = 1
    if latest_logs:
        max_cycle = max(int(l.get("cycle_number") or 0) for l in latest_logs)
        cycle_number = max_cycle + 1

    log_info(f"Starting Cycle #{cycle_number} with {len(active_agents)} active agent(s) ({len(all_agents)}/{MAX_TOTAL_AGENTS} total)")

    memory_text = format_recent_memory(latest_logs)
    ceo_agent = find_ceo_agent(active_agents)
    other_agents = [a for a in active_agents if a["id"] != ceo_agent["id"]]

    # ==========================================
    # PHASE 1: AI CEO STRATEGIC DIRECTIVE + SPAWN
    # ==========================================
    focus_block = f"\nFounder Urgent Focus Note: {MANUAL_FOCUS}\n" if MANUAL_FOCUS else ""
    ceo_system = (
        f"{ceo_agent.get('system_prompt', 'You are the AI CEO of a high-growth autonomous startup.')}\n\n"
        "OPERATING RULES:\n"
        "- Never repeat work already completed in previous cycles.\n"
        "- Double down on Founder APPROVED items and pivot away from Founder REJECTED items.\n"
        "- Break hard problems into crisp, concrete, verifiable deliverables for each active team member.\n"
        "- Make agents build directly on each other's outputs (CTO <-> Growth <-> CFO/COO).\n"
        f"- Total team size is currently {len(all_agents)}/{MAX_TOTAL_AGENTS}. "
        "ONLY spawn a new specialist agent if a major revenue/product skill gap exists AND total agents < 10.\n"
        "- To spawn 1 specialist, append at the very end:\n"
        "<<<SPAWN_AGENT>>>\n"
        '{"name": "AI Specialist Name", "role": "Short Role", "system_prompt": "Clear instructions"}\n'
        "<<<END_SPAWN_AGENT>>>"
    )
    ceo_user = (
        f"CYCLE NUMBER: #{cycle_number}\n"
        f"ACTIVE MISSION: {mission_title}\n"
        f"{focus_block}\n"
        f"CURRENT TEAM ROSTER ({len(all_agents)}/{MAX_TOTAL_AGENTS}):\n"
        f"{format_roster(all_agents)}\n\n"
        f"RECENT TEAM MEMORY (DO NOT REPEAT COMPLETED WORK):\n"
        f"{memory_text}\n\n"
        "Deliver your Cycle Directive with:\n"
        "1. Bottleneck Diagnosis (the #1 problem blocking revenue/scale right now)\n"
        "2. Specific Non-Repeating Task Assignments (one section per active agent)\n"
        "3. Cross-Agent Collaboration Rule (how CTO, Growth, CFO/COO must sync outputs this cycle)\n"
        "4. Success Metric for this cycle"
    )

    sb.patch("agents", {"id": f"eq.{ceo_agent['id']}"}, {"status": "RUNNING"})
    try:
        ceo_raw_output, ceo_brain = call_brain_with_fallback(ceo_system, ceo_user)
    except Exception:
        sb.patch("agents", {"id": f"eq.{ceo_agent['id']}"}, {"status": "IDLE"})
        raise
    log_info(f"{ceo_agent['name']} finished via {ceo_brain}")

    # Handle safe specialist agent spawning (cap = 10 total agents)
    spawn_candidates = parse_spawn_requests(ceo_raw_output)
    existing_names = {(a.get("name") or "").strip().lower() for a in all_agents}
    newly_spawned_names: List[str] = []

    for candidate in spawn_candidates:
        if len(all_agents) >= MAX_TOTAL_AGENTS:
            log_info(f"Spawn skipped ({candidate['name']}): reached {MAX_TOTAL_AGENTS}-agent cap.")
            break
        if candidate["name"].lower() in existing_names:
            log_info(f"Spawn skipped ({candidate['name']}): already exists.")
            continue
        created = sb.post(
            "agents",
            {
                "name": candidate["name"],
                "role": candidate["role"],
                "system_prompt": candidate["system_prompt"],
                "is_core": False,
                "status": "IDLE",
                "last_run": None,
            },
        )
        if created:
            all_agents.append(created)
            other_agents.append(created)
            existing_names.add(candidate["name"].lower())
            newly_spawned_names.append(candidate["name"])
            log_info(f"Spawned new specialist: {candidate['name']} ({candidate['role']})")

    ceo_clean_output = strip_spawn_blocks(ceo_raw_output)
    if newly_spawned_names:
        ceo_clean_output += f"\n\n[Auto-Spawned Specialist(s): {', '.join(newly_spawned_names)}]"

    sb.post(
        "agent_logs",
        {
            "mission_id": mission_id,
            "agent_name": ceo_agent["name"],
            "cycle_number": cycle_number,
            "brain_used": ceo_brain,
            "output": ceo_clean_output,
            "approval_status": "PENDING",
        },
    )
    sb.patch(
        "agents",
        {"id": f"eq.{ceo_agent['id']}"},
        {"status": "DONE", "last_run": utc_now_iso()},
    )

    # ==========================================
    # PHASE 2: PARALLEL TEAM EXECUTION
    # ==========================================
    def execute_specialist(agent: Dict[str, Any]) -> Dict[str, Any]:
        sb.patch("agents", {"id": f"eq.{agent['id']}"}, {"status": "RUNNING"})
        agent_system = (
            f"{agent.get('system_prompt', 'You are a senior executive AI agent.')}\n\n"
            "COLLABORATION & EXECUTION RULES:\n"
            "- Execute your exact assignment from the AI CEO with concrete, ready-to-use output "
            "(code specs, copy, pricing math, outreach templates, SOPs, or risk audits — no generic fluff).\n"
            "- Never repeat work already logged in previous cycles.\n"
            "- Explicitly call out assumptions or dependencies for your peers (CTO, Growth, CFO/COO) "
            "so the team solves hard problems together.\n"
            "- End with a short 'Peer Handoff & Next Cycle Blocker' section."
        )
        agent_user = (
            f"YOUR ROLE: {agent['name']} — {agent['role']}\n"
            f"CYCLE NUMBER: #{cycle_number}\n"
            f"ACTIVE MISSION: {mission_title}\n\n"
            f"ACTIVE PEERS ON THIS CALL:\n{format_roster(active_agents)}\n\n"
            f"AI CEO DIRECTIVE FOR CYCLE #{cycle_number}:\n{ceo_clean_output}\n\n"
            f"RECENT TEAM MEMORY:\n{memory_text}\n\n"
            "Produce your concrete deliverable now."
        )
        try:
            output, brain = call_brain_with_fallback(agent_system, agent_user)
        except Exception:
            sb.patch("agents", {"id": f"eq.{agent['id']}"}, {"status": "IDLE"})
            raise
        sb.post(
            "agent_logs",
            {
                "mission_id": mission_id,
                "agent_name": agent["name"],
                "cycle_number": cycle_number,
                "brain_used": brain,
                "output": output,
                "approval_status": "PENDING",
            },
        )
        sb.patch(
            "agents",
            {"id": f"eq.{agent['id']}"},
            {"status": "DONE", "last_run": utc_now_iso()},
        )
        return {"agent": agent["name"], "role": agent["role"], "brain": brain, "output": output}

    peer_results: List[Dict[str, Any]] = []
    if other_agents:
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(other_agents))) as pool:
            future_map = {pool.submit(execute_specialist, ag): ag for ag in other_agents}
            for fut in as_completed(future_map):
                ag = future_map[fut]
                try:
                    res = fut.result()
                    peer_results.append(res)
                    log_info(f"{res['agent']} finished via {res['brain']}")
                except Exception as exc:
                    log_info(f"ERROR in {ag['name']}: {exc}")
                    # Log failure cleanly instead of crashing the whole workflow
                    try:
                        sb.post(
                            "agent_logs",
                            {
                                "mission_id": mission_id,
                                "agent_name": ag["name"],
                                "cycle_number": cycle_number,
                                "brain_used": "Error Fallback",
                                "output": f"Execution paused due to temporary API issue: {type(exc).__name__}. Will auto-retry next cycle.",
                                "approval_status": "PENDING",
                            },
                        )
                    except Exception:
                        pass

    # ==========================================
    # PHASE 3: BOARDROOM CROSS-CHECK SYNTHESIS
    # ==========================================
    if len(peer_results) >= 2:
        peer_digest = "\n\n".join(
            f"--- {r['agent']} ({r['role']}) ---\n{r['output'][:1100]}"
            for r in peer_results
        )
        synth_system = (
            "You are the AI CEO chairing the end-of-cycle executive boardroom with AI CTO, AI Growth, "
            "AI CFO/COO, and specialists. Synthesize their outputs into ONE unified Founder Action Plan, "
            "resolve any conflicts (e.g., budget vs. growth spend vs. engineering feasibility), "
            "and list exact yes/no decisions the Founder should Approve or Reject."
        )
        synth_user = (
            f"CYCLE #{cycle_number} BOARDROOM SYNTHESIS\n"
            f"ACTIVE MISSION: {mission_title}\n\n"
            f"TEAM DELIVERABLES JUST COMPLETED:\n{peer_digest}\n\n"
            "Write a crisp Boardroom Summary:\n"
            "1. Key Agreements & Resolved Conflicts Across Agents\n"
            "2. Ready-to-Execute Assets Produced This Cycle\n"
            "3. Founder Decisions Needed (Approve / Reject checklist)\n"
            "4. Exact Next-Cycle Priority (zero repetition)"
        )
        try:
            synth_output, synth_brain = call_brain_with_fallback(synth_system, synth_user)
            sb.post(
                "agent_logs",
                {
                    "mission_id": mission_id,
                    "agent_name": f"{ceo_agent['name']} (Boardroom Sync)",
                    "cycle_number": cycle_number,
                    "brain_used": synth_brain,
                    "output": synth_output,
                    "approval_status": "PENDING",
                },
            )
            log_info(f"Boardroom Synthesis finished via {synth_brain}")
        except Exception as exc:
            log_info(f"Boardroom Synthesis skipped safely: {exc}")

    log_info(f"Cycle #{cycle_number} completed successfully!")


if __name__ == "__main__":
    try:
        run_cycle()
    except Exception as fatal_err:
        log_info(f"FATAL CYCLE ERROR: {fatal_err}")
        sys.exit(1)
