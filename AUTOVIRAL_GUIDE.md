# End-to-End Automated YouTube Channel with Velqore Studio

This guide explains how to run Velqore Studio as a 100% autonomous YouTube Shorts channel:
1. **Auto-Discovery:** Continuously searches YouTube for high-performing viral videos based on your target tags.
2. **AI Clipping:** Detects viral hooks, reframes to 9:16 vertical video with speaker tracking, and adds animated captions.
3. **Auto-Posting:** Uploads rendered Shorts directly to your connected YouTube channel with AI titles, descriptions, and hashtags.

---

## 1. Quick Setup & Configuration

### A. Environment Variables (`.env`)
Copy `.env.example` to `.env` in the Velqore Studio directory:
```bash
cp .env.example .env
```

Set the key settings:
```ini
# --- AI Provider (Gemini is fast and affordable) ---
PEAKCUT_AI_PROVIDER=gemini
PEAKCUT_AI_MODELS=gemini-2.5-flash
PEAKCUT_AI_KEY=your-gemini-api-key

# --- Google OAuth (for Google Sign-in and YouTube Shorts Uploading) ---
GOOGLE_CLIENT_ID=your-google-oauth-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-google-oauth-client-secret

# --- Auto-Viral Discovery Engine ---
PEAKCUT_AUTOVIRAL_ENABLED=1
PEAKCUT_AUTOVIRAL_TAGS=podcast clips,tech news breakdown,finance motivation,ai agents
PEAKCUT_AUTOVIRAL_INTERVAL_HOURS=6
PEAKCUT_AUTOVIRAL_MIN_VIEWS=50000
PEAKCUT_AUTOVIRAL_MIN_DURATION_MIN=10
PEAKCUT_AUTOVIRAL_MAX_DURATION_MIN=90
PEAKCUT_AUTOVIRAL_MAX_AGE_DAYS=14
PEAKCUT_AUTOVIRAL_MAX_VIDEOS=1
```

---

## 2. Setting Up Google & YouTube Channel Connection

To let Velqore Studio upload Shorts directly to your channel:

1. Go to [Google Cloud Console](https://console.cloud.google.com/).
2. Create a Project (or select an existing one).
3. Under **APIs & Services > Library**, search for and enable:
   - **YouTube Data API v3**
4. Under **APIs & Services > OAuth consent screen**:
   - User Type: **External**
   - Add your email address under **Test users** (important while your OAuth app is in testing mode).
5. Under **APIs & Services > Credentials**:
   - Click **Create Credentials > OAuth client ID**.
   - Application type: **Web application**.
   - Authorized redirect URIs:
     - `http://127.0.0.1:8765/oauth/youtube/callback` (for local development)
     - `https://your-domain.com/oauth/youtube/callback` (for production server)
     - `http://127.0.0.1:8765/auth/google/callback` (for Google Sign-in)
     - `https://your-domain.com/auth/google/callback` (for production Google Sign-in)
6. Copy the **Client ID** and **Client Secret** into your `.env` file (or paste them in **Settings > Connected apps > Set up** inside the dashboard).

---

## 3. Configuring Auto-Posting on Your Creator Profile

1. Open the Velqore Studio dashboard (`http://localhost:8765` or your server domain).
2. Go to **Settings > Connected apps** and click **Connect** next to YouTube. Sign in with your YouTube channel account.
3. Click **New creator** on the sidebar (e.g., name it "Viral Shorts Hub").
4. Under the creator's **Setup** tab:
   - Turn **ON** `Post new clips automatically`.
   - Check your connected YouTube account.
   - Set **Daily cap** (e.g., 4 to 6 Shorts per day).
   - Set **Gap between posts** (e.g., 60 to 120 minutes).
   - Set **Minimum score to post** (e.g., 75+ so only top-tier viral hooks get posted).
   - Set **Privacy** to `Public` (or `Unlisted` while testing).
5. Open **Settings > Auto-Viral**:
   - Assign the workspace to this creator.
   - Save settings!

---

## 4. How the Autonomous Loop Works

- Every `PEAKCUT_AUTOVIRAL_INTERVAL_HOURS` (default: 6 hours), the `autoviral` daemon wakes up.
- It searches YouTube using `yt-dlp` (0 API quota cost) for the tags you entered.
- It calculates the **Viral Velocity Score**:
  $$\text{Velocity} = \frac{\text{View Count}}{(\text{Hours Old})^{0.85}}$$
  This prioritizes fresh videos that are exploding right now.
- It checks `autoviral_history.json` so no video is ever clipped twice.
- The top-scoring video is submitted into Velqore Studio's job pipeline.
- Velqore Studio downloads, transcribes, and uses Gemini AI to detect high-retention clips.
- Clips are rendered into 1080x1920 vertical video with stylized animated subtitles.
- Because `autopost` is enabled on your creator workspace, finished clips are automatically queued and published to your YouTube channel as Shorts!

---

## 5. Deployment Options

> **Note on Vercel:** Vercel is a serverless platform with execution timeouts (10-60s) and no persistent disk. It cannot run `ffmpeg`, `yt-dlp`, or the 480MB speech model. Use one of the options below instead:

### Option A: Railway (Easiest Cloud PaaS with Dashboard URL)
1. Fork or push your Velqore Studio repo to your GitHub account.
2. Go to [Railway.app](https://railway.app), click **New Project > Deploy from GitHub repo**.
3. Add a **Persistent Volume** mounted at `/data` (to save models, videos, and database).
4. Add environment variables from `.env`.
5. Railway provides an instant public HTTPS URL where you can open the dashboard from your phone or laptop.

### Option B: Cloud VPS (Hetzner, DigitalOcean, AWS, Linode)
1. Spin up an Ubuntu 22.04 / 24.04 VM (minimum 4 CPU cores, 8GB RAM).
2. Clone repo and run:
   ```bash
   cp .env.example .env
   # fill in PEAKCUT_DOMAIN and POSTGRES_PASSWORD
   docker compose up -d --build
   ```
3. Caddy automatically provisions free SSL/HTTPS certificates for your domain!

### Option C: Run Locally on Your PC / Laptop (100% Free)
1. Run:
   ```bash
   source .venv/bin/activate
   python -m studio.server
   ```
2. Open `http://localhost:8765` in your browser.
3. (Optional) Use Cloudflare Tunnel or ngrok if you need an external HTTPS callback URL for Google OAuth:
   ```bash
   cloudflared tunnel --url http://127.0.0.1:8765
   ```
