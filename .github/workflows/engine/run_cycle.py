import os
import re
import json
import time
import requests
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")

MAX_TOTAL_AGENTS = 10

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_URL aur SUPABASE_SERVICE_KEY GitHub Secrets me set karna zaroori hai!")

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}


def sb_get(table: str, query: str = ""):
    url = f"{SUPABASE_URL}/rest/v1/{table}?{query}"
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.json()


def sb_post(table: str, payload: dict):
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    r = requests.post(url, headers=HEADERS, json=payload, timeout=20)
    r.raise_for_status()
    return r.json()


def sb_patch(table: str, match_query: str, payload: dict):
    url = f"{SUPABASE_URL}/rest/v1/{table}?{match_query}"
    r = requests.patch(url, headers=HEADERS, json=payload, timeout=20)
    r.raise_for_status()
    return r.json()


def call_groq(system_prompt: str, user_prompt: str) -> str:
    if not GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY missing")
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "llama-3.3-70b-versatile",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.6,
        "max_tokens": 1800,
    }
    r = requests.post(url, headers=headers, json=payload, timeout=45)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def call_gemini(system_prompt: str, user_prompt: str) -> str:
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY missing")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.6, "maxOutputTokens": 2048},
    }
    r = requests.post(url, json=payload, timeout=45)
    r.raise_for_status()
    data = r.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]


def call_openrouter(system_prompt: str, user_prompt: str) -> str:
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY missing")
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "meta-llama/llama-3.3-70b-instruct:free",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    r = requests.post(url, headers=headers, json=payload, timeout=45)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def think_with_fallback(system_prompt: str, user_prompt: str):
    brains = [
        ("Groq (Llama-3.3-70B)", call_groq),
        ("Gemini 2.5 Flash", call_gemini),
        ("OpenRouter (Free)", call_openrouter),
    ]
    errors = []
    for brain_name, fn in brains:
        try:
            text = fn(system_prompt, user_prompt)
            if text and text.strip():
                return brain_name, text.strip()
        except Exception as e:
            errors.append(f"{brain_name}: {str(e)[:120]}")
            time.sleep(1)
    raise RuntimeError("Saare AI Brains fail ho gaye: " + " | ".join(errors))


def maybe_spawn_new_agent(ceo_output: str, current_agents_count: int):
    if current_agents_count >= MAX_TOTAL_AGENTS:
        return None
    match = re.search(r"<<<SPAWN_AGENT>>>(.*?)<<<END_SPAWN>>>", ceo_output, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(1).strip())
        name = data.get("name", "").strip()
        role = data.get("role", "").strip()
        sys_p = data.get("system_prompt", "").strip()
        if not name or not role or not sys_p:
            return None
        sb_post("agents", {
            "name": name,
            "role": role,
            "system_prompt": sys_p,
            "is_core": False,
            "status": "IDLE",
        })
        print(f"[SPAWNED] Naya Agent ban gaya: {name} ({role})")
        return name
    except Exception as e:
        print(f"[SPAWN SKIP] Agent spawn nahi ho saka: {e}")
        return None


def execute_agent(agent: dict, mission: dict, cycle_num: int, ceo_plan: str, recent_memory: str):
    name = agent["name"]
    now_iso = datetime.now(timezone.utc).isoformat()
    sb_patch("agents", f"id=eq.{agent['id']}", {"status": "RUNNING"})

    user_prompt = f"""
ACTIVE COMPANY MISSION:
{mission['title']}

CYCLE NUMBER: #{cycle_num}

PREVIOUS MEMORY (Pichle cycle ka summary - ise repeat mat karo, iske aage ka kaam karo):
{recent_memory or "Yeh pehla cycle hai."}

{f"AI CEO ORDERS FOR THIS CYCLE:{chr(10)}{ceo_plan}" if ceo_plan else ""}

Apna output Hinglish/English me crisp, practical aur seedha action-ready do (bullet points + ready code/scripts jahan zaroori ho).
"""
    try:
        brain_used, output = think_with_fallback(agent["system_prompt"], user_prompt)
        sb_post("agent_logs", {
            "mission_id": mission["id"],
            "agent_name": name,
            "cycle_number": cycle_num,
            "brain_used": brain_used,
            "output": output,
            "approval_status": "PENDING",
        })
        sb_patch("agents", f"id=eq.{agent['id']}", {"status": "DONE", "last_run": now_iso})
        print(f"[OK] {name} completed via {brain_used}")
        return name, output
    except Exception as e:
        sb_patch("agents", f"id=eq.{agent['id']}", {"status": "IDLE"})
        print(f"[ERR] {name} failed: {e}")
        return name, f"Error: {e}"


def main():
    print("=== AI Company OS: Autonomous Cycle Starting ===")
    missions = sb_get("missions", "status=eq.ACTIVE&order=id.desc&limit=1")
    if not missions:
        print("Koi ACTIVE mission nahi mila.")
        return

    mission = missions[0]
    agents = sb_get("agents", "status=neq.PAUSED&order=id.asc")
    if not agents:
        print("Koi active agent nahi mila.")
        return

    last_logs = sb_get("agent_logs", f"mission_id=eq.{mission['id']}&order=id.desc&limit=6")
    cycle_num = (last_logs[0]["cycle_number"] + 1) if last_logs else 1
    memory_snippets = []
    for log in reversed(last_logs):
        memory_snippets.append(f"[{log['agent_name']} - Cycle #{log['cycle_number']}]: {log['output'][:350]}...")
    recent_memory = "\n".join(memory_snippets)

    ceo_agent = next((a for a in agents if a["name"].upper() == "AI CEO"), None)
    other_agents = [a for a in agents if not ceo_agent or a["id"] != ceo_agent["id"]]

    ceo_plan = ""
    if ceo_agent:
        _, ceo_plan = execute_agent(ceo_agent, mission, cycle_num, "", recent_memory)
        spawned = maybe_spawn_new_agent(ceo_plan, len(agents))
        if spawned:
            print(f"Agle cycle se {spawned} bhi live kaam karega!")

    if other_agents:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [
                pool.submit(execute_agent, ag, mission, cycle_num, ceo_plan, recent_memory)
                for ag in other_agents
            ]
            for f in as_completed(futures):
                f.result()

    print(f"=== Cycle #{cycle_num} Complete! ===")


if __name__ == "__main__":
    main()
