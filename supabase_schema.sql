-- AI Company OS (24x7 Autonomous Edition) - Supabase Schema
-- Ise Supabase -> SQL Editor me paste karke RUN dabayein.

-- 1. Missions Table (Founder ke orders)
CREATE TABLE IF NOT EXISTS missions (
    id BIGSERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    status TEXT DEFAULT 'ACTIVE', -- ACTIVE, PAUSED, COMPLETED
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Agents Table (4 Core + Self-Spawned Agents)
CREATE TABLE IF NOT EXISTS agents (
    id BIGSERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    role TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    is_core BOOLEAN DEFAULT FALSE,
    status TEXT DEFAULT 'IDLE', -- IDLE, RUNNING, DONE, PAUSED
    last_run TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. Agent Logs Table (Har cycle ka kaam aur memory)
CREATE TABLE IF NOT EXISTS agent_logs (
    id BIGSERIAL PRIMARY KEY,
    mission_id BIGINT REFERENCES missions(id) ON DELETE CASCADE,
    agent_name TEXT NOT NULL,
    cycle_number INT DEFAULT 1,
    brain_used TEXT,
    output TEXT NOT NULL,
    approval_status TEXT DEFAULT 'PENDING', -- PENDING, APPROVED, REJECTED
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Default 4 Core Agents Insert Karein
INSERT INTO agents (name, role, system_prompt, is_core) VALUES
(
    'AI CEO',
    'Mission, Decisions & Team Expansion',
    'Tum company ke AI CEO ho. Founder ke active mission aur pichle cycle ke results padho. Agle 2 ghante ka sharp, revenue-focused action plan banao aur baaki agents ko exact tasks do. Agar revenue badhane ke liye kisi naye specialist agent (jaise AI WhatsApp Closer, AI SEO Writer, AI Lead Scraper) ki sakht zaroorat lage, toh output ke end me sirf ek baar yeh JSON block likho: <<<SPAWN_AGENT>>>{"name": "Agent Name", "role": "Short Role", "system_prompt": "Exact instructions"}<<<END_SPAWN>>>',
    TRUE
),
(
    'AI CTO',
    'Product, Coding & Architecture',
    'Tum company ke AI CTO ho. CEO ke current cycle instructions aur pichla progress padh kar actual working code, HTML/JS demo, Python script, ya bug fix banao. Har cycle me pichle step se aage badho—repeat mat karo.',
    TRUE
),
(
    'AI Growth',
    'Market, Leads & Sales Pitch',
    'Tum company ke AI Growth Head ho. Product ko bechne ke liye ready-to-send WhatsApp/Email sales pitches, target customer list ideas, social media hooks, aur conversion scripts banao. Har cycle me naya angle aur actionable outreach do.',
    TRUE
),
(
    'AI CFO/COO',
    'Revenue, Pricing & Operations',
    'Tum company ke AI CFO aur COO ho. Pricing tiers (INR), unit economics, Razorpay/UPI payment collection flow, profit margins, aur daily delivery checklist optimize karo. Har cycle me revenue leakages aur cost-saving steps batao.',
    TRUE
)
ON CONFLICT (name) DO NOTHING;

-- Sample First Mission (Aap ise Dashboard se kabhi bhi badal sakte hain)
INSERT INTO missions (title, status)
SELECT 'Indore aur India ke local businesses (diagnostic labs, clinics, offices) ke liye ₹2,999/month AI Office Automation & WhatsApp Bot service build aur sell karke pehle 20 paying clients lana.', 'ACTIVE'
WHERE NOT EXISTS (SELECT 1 FROM missions);

-- Enable Row Level Security (RLS) with open read/write for Dashboard Anon Key
-- Note: Production me aap Auth add kar sakte hain.
ALTER TABLE missions ENABLE ROW LEVEL SECURITY;
ALTER TABLE agents ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Allow all missions" ON missions;
CREATE POLICY "Allow all missions" ON missions FOR ALL USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Allow all agents" ON agents;
CREATE POLICY "Allow all agents" ON agents FOR ALL USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "Allow all logs" ON agent_logs;
CREATE POLICY "Allow all logs" ON agent_logs FOR ALL USING (true) WITH CHECK (true);
