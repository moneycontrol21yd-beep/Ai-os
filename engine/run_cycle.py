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
import threading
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
HTTP_TIMEOUT = 95

_CACHE_LOCK = threading.Lock()
_DISCOVERED_MODELS: Dict[str, List[str]] = {}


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
# SELF-DISCOVERING LIVE MODELS (ZERO HTTP 404)
# ==========================================
def _discover_groq_models() -> List[str]:
    with _CACHE_LOCK:
        if "groq" in _DISCOVERED_MODELS:
            return _DISCOVERED_MODELS["groq"]

    fallback = [
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "openai/gpt-oss-120b",
        "qwen/qwen3-32b",
    ]
    if not GROQ_API_KEY:
        return fallback

    try:
        resp = requests.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            timeout=20,
        )
        resp.raise_for_status()
        raw = resp.json().get("data") or []
        skip_terms = (
            "whisper",
            "tts",
            "guard",
            "safeguard",
            "embed",
            "moderation",
            "playai",
            "orpheus",
            "audio",
            "speech",
            "prompt-guard",
        )
        live_ids = [
            str(m.get("id", ""))
            for m in raw
            if m.get("id") and not any(t in str(m.get("id", "")).lower() for t in skip_terms)
        ]

        def score(mid: str) -> int:
            low = mid.lower()
            if "llama-4" in low or "70b" in low or "120b" in low:
                return 0
            if "qwen" in low or "kimi" in low or "deepseek" in low:
                return 1
            if "llama" in low:
                return 2
            return 3

        ranked = sorted(live_ids, key=score)
        models = ranked[:4] if ranked else fallback
        if models:
            log_info(f"Live Groq models discovered: {', '.join(models)}")
    except Exception as exc:
        log_info(f"Groq model discovery fallback ({type(exc).__name__})")
        models = fallback

    with _CACHE_LOCK:
        _DISCOVERED_MODELS["groq"] = models
    return models


def _discover_gemini_models() -> List[str]:
    with _CACHE_LOCK:
        if "gemini" in _DISCOVERED_MODELS:
            return _DISCOVERED_MODELS["gemini"]

    fallback = [
        "gemini-2.5-flash",
        "gemini-flash-latest",
        "gemini-2.0-flash",
    ]
    if not GEMINI_API_KEY:
        return fallback

    try:
        resp = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": GEMINI_API_KEY},
            timeout=20,
        )
        resp.raise_for_status()
        raw = resp.json().get("models") or []
        skip_terms = (
            "embed",
            "imagen",
            "veo",
            "tts",
            "audio",
            "image",
            "robotics",
            "aqa",
            "bisheng",
            "computer-use",
            "deep-research",
        )
        live_ids: List[str] = []
        for m in raw:
            methods = m.get("supportedGenerationMethods") or []
            name = str(m.get("name", "")).replace("models/", "")
            low = name.lower()
            if "generateContent" not in methods:
                continue
            if not low.startswith("gemini-"):
                continue
            if any(t in low for t in skip_terms):
                continue
            live_ids.append(name)

        def score(mid: str) -> Tuple[int, str]:
            low = mid.lower()
            if "flash" in low and "lite" not in low and "exp" not in low:
                return (0, mid)
            if "flash" in low:
                return (1, mid)
            if "pro" in low:
                return (2, mid)
            return (3, mid)

        # Prefer newest version numbers inside each tier
        ranked = sorted(live_ids, key=lambda m: (score(m)[0], -len(m), m), reverse=False)
        # Put highest numeric gemini versions first among flash models
        flash_models = sorted(
            [m for m in live_ids if "flash" in m.lower() and "lite" not in m.lower()],
            reverse=True,
        )
        other_models = [m for m in ranked if m not in flash_models]
        models = (flash_models + other_models)[:4] or fallback
        if models:
            log_info(f"Live Gemini models discovered: {', '.join(models)}")
    except Exception as exc:
        log_info(f"Gemini model discovery fallback ({type(exc).__name__})")
        models = fallback

    with _CACHE_LOCK:
        _DISCOVERED_MODELS["gemini"] = models
    return models


def _discover_openrouter_models() -> List[str]:
    with _CACHE_LOCK:
        if "openrouter" in _DISCOVERED_MODELS:
            return _DISCOVERED_MODELS["openrouter"]

    models: List[str] = ["openrouter/free"]
    try:
        resp = requests.get("https://openrouter.ai/api/v1/models", timeout=20)
        resp.raise_for_status()
        raw = resp.json().get("data") or []
        free_ids = [
            str(m.get("id", ""))
            for m in raw
            if str(m.get("id", "")).endswith(":free")
            and "vision" not in str(m.get("id", "")).lower()
            and "-vl" not in str(m.get("id", "")).lower()
        ]
        # Prefer strong general instruct free models
        preferred = [
            m
            for m in free_ids
            if any(k in m.lower() for k in ("gemma", "llama", "qwen", "nemotron", "deepseek"))
        ]
        ordered = preferred + [m for m in free_ids if m not in preferred]
        for mid in ordered[:3]:
            if mid not in models:
                models.append(mid)
        log_info(f"Live OpenRouter free models discovered: {', '.join(models)}")
    except Exception as exc:
        log_info(f"OpenRouter model discovery fallback ({type(exc).__name__})")

    with _CACHE_LOCK:
        _DISCOVERED_MODELS["openrouter"] = models
    return models


# ==========================================
# BRAIN AUTO-SWITCH (GROQ -> GEMINI -> OPENROUTER)
# ==========================================
def _call_groq_model(model: str, system_prompt: str, user_prompt: str) -> str:
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY not configured")
    resp = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.45,
            "max_tokens": 4096,
        },
        timeout=HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    content = (data["choices"][0]["message"].get("content") or "").strip()
    if not content:
        raise RuntimeError("Groq returned empty content")
    return content


def _call_gemini_model(model: str, system_prompt: str, user_prompt: str) -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY not configured")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    resp = requests.post(
        url,
        params={"key": GEMINI_API_KEY},
        headers={"Content-Type": "application/json"},
        json={
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.45,
                "maxOutputTokens": 4096,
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


def _call_openrouter_model(model: str, system_prompt: str, user_prompt: str) -> str:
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
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.45,
            "max_tokens": 4096,
        },
        timeout=HTTP_TIMEOUT + 15,
    )
    resp.raise_for_status()
    data = resp.json()
    content = (data["choices"][0]["message"].get("content") or "").strip()
    if not content:
        raise RuntimeError("OpenRouter returned empty content")
    return content


def call_brain_with_fallback(system_prompt: str, user_prompt: str) -> Tuple[str, str]:
    """Self-discovering 3-brain auto-switch: Groq -> Gemini -> OpenRouter Free."""
    provider_groups = [
        ("Groq", _discover_groq_models(), _call_groq_model),
        ("Gemini", _discover_gemini_models(), _call_gemini_model),
        ("OpenRouter", _discover_openrouter_models(), _call_openrouter_model),
    ]
    errors: List[str] = []

    for provider_name, models, fn in provider_groups:
        for model in models:
            label = f"{provider_name} ({model})"
            try:
                output = fn(model, system_prompt, user_prompt)
                return output, label
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else "HTTP"
                snippet = ""
                if exc.response is not None:
                    snippet = (exc.response.text or "")[:120].replace("\n", " ")
                errors.append(f"{label}: HTTP {status}")
                log_info(f"Brain fallback ({label} -> HTTP {status}: {snippet})")
                # If key is invalid (401/403), skip remaining models for this provider immediately
                if status in (401, 403):
                    break
                time.sleep(0.8)
            except Exception as exc:
                errors.append(f"{label}: {type(exc).__name__}")
                log_info(f"Brain fallback ({label} -> {type(exc).__name__}: {str(exc)[:100]})")
                if "not configured" in str(exc).lower():
                    break
                time.sleep(0.5)

    raise RuntimeError("All 3 AI brains failed: " + " | ".join(errors[:8]))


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
def format_recent_memory(logs: List[Dict[str, Any]], max_chars_per_log: int = 900) -> str:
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


STRICT_OUTPUT_FORMAT_RULES = (
    "STRICT 2-PART OUTPUT ORDER (MANDATORY — NEVER SKIP OR REORDER):\n"
    "PART 1 (SABSE UPAR — FIRST 5-6 LINES ONLY):\n"
    "### FOUNDER APPROVAL (HINDI MEIN)\n"
    "Write in simple, everyday Hindi (or easy Hinglish):\n"
    "- Maine is cycle me exact kya banaya: (1-2 crisp lines)\n"
    "- Isse clients ya revenue (₹) par kya asar padega: (1 line)\n"
    "- Kya isme koi kharcha ya risk hai: (1 line)\n"
    "- Approval Question: (1 seedha YES/NO sawaal)\n\n"
    "PART 2 (NEECHE):\n"
    "### WORK & DELIVERABLE (PROFESSIONAL ENGLISH)\n"
    "Write crisp, complete, action-ready English work + full working code (zero truncation, finish every code block/file cleanly, no unnecessary filler tables)."
)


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
        f"{STRICT_OUTPUT_FORMAT_RULES}\n\n"
        "OPERATING RULES:\n"
        "- Never repeat work already completed in previous cycles.\n"
        "- Double down on Founder APPROVED items and pivot away from Founder REJECTED items.\n"
        "- Break hard problems into crisp, concrete, verifiable deliverables for each active team member.\n"
        "- Make agents build directly on each other's outputs (CTO <-> Growth <-> CFO/COO).\n"
        f"- Total team size is currently {len(all_agents)}/{MAX_TOTAL_AGENTS}. "
        "ONLY spawn a new specialist agent if a major revenue/product skill gap exists AND total agents < 10.\n"
        "- If spawning 1 specialist, place this block at the very end of PART 2:\n"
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
        "Start immediately with '### FOUNDER APPROVAL (HINDI MEIN)' (5-6 lines), then write '### WORK & DELIVERABLE (PROFESSIONAL ENGLISH)' containing:\n"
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
            f"{STRICT_OUTPUT_FORMAT_RULES}\n\n"
            "COLLABORATION & EXECUTION RULES:\n"
            "- Execute your exact assignment from the AI CEO with concrete, complete, ready-to-use output "
            "(complete working code, ready-to-send outreach scripts, pricing math, SOPs, or risk audits — no generic fluff or filler tables).\n"
            "- Never repeat work already logged in previous cycles.\n"
            "- Explicitly call out assumptions or dependencies for your peers (CTO, Growth, CFO/COO) "
            "so the team solves hard problems together.\n"
            "- End PART 2 with a concise 'Peer Handoff & Next Cycle Blocker' section."
        )
        agent_user = (
            f"YOUR ROLE: {agent['name']} — {agent['role']}\n"
            f"CYCLE NUMBER: #{cycle_number}\n"
            f"ACTIVE MISSION: {mission_title}\n\n"
            f"ACTIVE PEERS ON THIS CALL:\n{format_roster(active_agents)}\n\n"
            f"AI CEO DIRECTIVE FOR CYCLE #{cycle_number}:\n{ceo_clean_output}\n\n"
            f"RECENT TEAM MEMORY:\n{memory_text}\n\n"
            "Start immediately with '### FOUNDER APPROVAL (HINDI MEIN)' (first 5-6 lines), then write '### WORK & DELIVERABLE (PROFESSIONAL ENGLISH)' with your complete, uncut deliverable now."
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
            f"--- {r['agent']} ({r['role']}) ---\n{r['output'][:2400]}"
            for r in peer_results
        )
        synth_system = (
            "You are the AI CEO chairing the end-of-cycle executive boardroom with AI CTO, AI Growth, "
            "AI CFO/COO, and specialists. Synthesize their outputs into ONE unified Founder Action Plan, "
            "resolve any conflicts (e.g., budget vs. growth spend vs. engineering feasibility), "
            "and list exact yes/no decisions the Founder should Approve or Reject.\n\n"
            f"{STRICT_OUTPUT_FORMAT_RULES}"
        )
        synth_user = (
            f"CYCLE #{cycle_number} BOARDROOM SYNTHESIS\n"
            f"ACTIVE MISSION: {mission_title}\n\n"
            f"TEAM DELIVERABLES JUST COMPLETED:\n{peer_digest}\n\n"
            "Start immediately with '### FOUNDER APPROVAL (HINDI MEIN)' (first 5-6 lines), then write '### WORK & DELIVERABLE (PROFESSIONAL ENGLISH)' with:\n"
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
