# AI Company OS — 24x7x365 Free Autonomous Edition (₹0 Cost)

Yeh poora system **₹0 monthly kharche** par 24 ghante, 365 din chalta hai:
- **Brain (Auto-Switch):** Groq API (Fastest Free) -> Gemini 2.5 Flash (Free Backup) -> OpenRouter (Free Backup)
- **24x7 Engine:** GitHub Actions (Public Repo par Unlimited Free Minutes)
- **Live Memory:** Supabase Free Tier (har 2 ghante activity hone se kabhi pause nahi hoga)
- **Live Founder Dashboard:** Vercel ya GitHub Pages (`dashboard/index.html`)

---

## 5-Minute Setup Guide

### Step 1: Supabase Database Ready Karein (₹0)
1. [supabase.com](https://supabase.com) par free project banayein.
2. Left menu me **SQL Editor** kholein, `supabase_schema.sql` ka poora code paste karein aur **Run** dabayein.
3. **Project Settings -> API** me jayein aur yeh 3 cheezein copy kar lein:
   - `Project URL` (`SUPABASE_URL`)
   - `service_role` secret key (`SUPABASE_SERVICE_KEY` — sirf GitHub Secrets ke liye)
   - `anon` public key (Dashboard me dalne ke liye)

### Step 2: Free AI API Keys Lein (₹0)
1. **Groq (Sabse Fast):** [console.groq.com](https://console.groq.com) se free `GROQ_API_KEY` banayein.
2. **Gemini (Backup):** [aistudio.google.com](https://aistudio.google.com) se free `GEMINI_API_KEY` banayein.
3. *(Optional)* **OpenRouter:** [openrouter.ai](https://openrouter.ai) se free `OPENROUTER_API_KEY`.

### Step 3: GitHub par Upload Karein & 24x7 Chalu Karein (₹0)
1. GitHub par ek **Public Repository** banayein (Public repo me GitHub Actions unlimited free hota hai).
2. Is ZIP ki saari files us repo me upload kar dein.
3. Repo ke **Settings -> Secrets and variables -> Actions -> New repository secret** me yeh secrets add karein:
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_KEY`
   - `GROQ_API_KEY`
   - `GEMINI_API_KEY`
   - `OPENROUTER_API_KEY` *(optional)*
4. Repo ke **Actions** tab me jayein -> **AI Company OS - 24x7 Autonomous Runner** -> **Run workflow** dabayein. Ab se yeh har 2 ghante me khud 24x7 chalega!

### Step 4: Founder Dashboard Live Karein (₹0)
1. Repo ke **Settings -> Pages** me jayein (ya Vercel par import karein) aur `dashboard/index.html` ko live kar dein.
2. Dashboard kholein -> **Connect Supabase** button dabayein -> apna `SUPABASE_URL` aur `anon` key daalein.
3. Done! Ab phone par kabhi bhi dekhein ki aapke 4 Core Agents (aur AI CEO dwara banaye gaye naye agents) 24x7 kya kaam kar rahe hain.
