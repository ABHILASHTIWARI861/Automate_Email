# Telegram Channel Internship Automator

This script acts as your personal Telegram Userbot. It monitors a specific channel for messages about internships for your batch (e.g., "2027"), automatically drafts a personalized email using Gemini AI, and sends it via your Gmail account. It then notifies you in your "Saved Messages".

## Setup Instructions

### 1. Telegram API ID and Hash
Since this script logs in as YOU to read channels you've joined, you need Developer API credentials:
1. Go to [https://my.telegram.org](https://my.telegram.org) and log in with your phone number.
2. Click on **API development tools**.
3. Create a new application (you can put anything for App title and Short name).
4. Copy the **App api_id** and **App api_hash**. Keep these very safe.

### 2. Gemini API Key Setup
1. Go to [Google AI Studio](https://aistudio.google.com/app/apikey).
2. Create a new API Key and save it.

### 3. Gmail App Password Setup
1. Go to your [Google Account Manage page](https://myaccount.google.com/).
2. Navigate to **Security**.
3. Ensure **2-Step Verification** is turned on.
4. Go to **2-Step Verification** -> **App Passwords**.
5. Create a new App Password (e.g., "Telegram Bot"). Save the 16-character password.

### 4. Project Configuration
1. Rename `.env.example` to `.env`.
2. Open `.env` and fill in all the details:
   - `TELEGRAM_API_ID` & `TELEGRAM_API_HASH`: From step 1.
   - `TARGET_CHANNEL`: The exact username of the channel (e.g., `@internship_updates`). If it's a private channel, you might need its numerical ID (like `-100123456789`).
   - `TARGET_BATCH`: The keyword to look for (e.g., `2027`).
   - `USER_PROFILE`: A summary of your skills and who you are. The AI uses this to write your resume email.
   - `GEMINI_API_KEY`, `EMAIL_ADDRESS`, and `EMAIL_PASSWORD`.

### 5. Running the Bot
1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Start the bot:
   ```bash
   python main.py
   ```
   **IMPORTANT:** The first time you run this, the terminal will ask for your Telegram phone number (include country code, e.g., +91...) and an OTP sent to your Telegram app. This creates a secure `userbot_session.session` file locally.

### 6. How it works
- The script runs in the background.
- Whenever a new message in the `TARGET_CHANNEL` contains `TARGET_BATCH`, the AI reads it.
- If it finds an email, it writes and sends an application.
- You will receive a message in your Telegram **Saved Messages** with the copy of the email sent!

### 7. CI/CD Pipeline (GitHub Actions & Render)
This repository includes an automated **GitHub Actions CI/CD workflow** (`.github/workflows/ci-cd.yml`).

- **Continuous Integration (CI):** On every `push` or `pull request`, GitHub Actions checks Python syntax and verifies dependencies.
- **Continuous Deployment (CD):** On pushing to `main` or `master`, it automatically triggers a deployment on Render.

#### Setting up Render Auto-Deploy:
1. Go to your **Render Dashboard** -> Select your Web Service/Background Worker.
2. Navigate to **Settings** -> Scroll down to **Deploy Hook**.
3. Copy the **Deploy Hook URL**.
4. Go to your **GitHub Repository** -> **Settings** -> **Secrets and variables** -> **Actions**.
5. Click **New repository secret**:
   - **Name:** `RENDER_DEPLOY_HOOK_URL`
   - **Secret:** Paste your Render Deploy Hook URL.
6. Click **Add secret**. Future pushes to `main` will now automatically trigger build & deployment on Render!

### 8. Running with Docker & Docker Compose

You can containerize and run this bot seamlessly using Docker:

#### Prerequisites:
Make sure your `.env` file and `userbot_session.session` file exist in the project directory before starting Docker.

#### Option A: Using Docker Compose (Recommended)
```bash
# Build and start container in background (detached mode)
docker compose up -d

# View live logs
docker compose logs -f

# Stop the container
docker compose down
```

#### Option B: Using Docker Commands directly
```bash
# Build Docker image
docker build -t automate-mail .

# Run container with mounted session and env file
docker run -d --name automate_mail_bot --env-file .env -v $(pwd)/userbot_session.session:/app/userbot_session.session automate-mail
```

### 9. Troubleshooting & Common Errors Guide

| Error / Issue | Probable Cause | Resolution / Fix |
| :--- | :--- | :--- |
| `SMTPAuthenticationError: (535, ...)` | Invalid Email or Password | Ensure **2-Step Verification** is ON in Google Account, then generate and use a **16-character App Password** instead of your primary Gmail password. |
| `GROQ_API_KEY missing / 401 Unauthorized` | Invalid or missing Groq API Key | Verify `GROQ_API_KEY` is set in `.env` or Render Environment Variables. Get a free key at [console.groq.com](https://console.groq.com). |
| `TELEGRAM_SESSION_STRING unauthorized` | Expired or invalid session string | Re-run `python generate_session.py` locally and update `TELEGRAM_SESSION_STRING` in your environment. |
| `No Recipient Email Found` | Post did not contain HR email | The bot automatically detects if a post lacks a direct application email address and logs a warning without crashing. |
| `Render Free Web Service Exiting` | Render requires port binding | The code includes an embedded `aiohttp` web server bound to `PORT` (`0.0.0.0:${PORT}`) to prevent Render from killing the service. |



