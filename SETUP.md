# Gmail Receipt Fetcher — Setup Guide

## 1. Install Python

Download Python 3.11+ from https://www.python.org/downloads/macos/

Or via Homebrew:
```bash
brew install python@3.12
```

## 2. Install Dependencies

```bash
cd gmail-receipt-fetcher
pip install -r requirements.txt
```

## 3. Set Up Google API Credentials (one-time)

This app uses Google's OAuth2 to securely access your Gmail. You need to create
a free Google Cloud project and download credentials. This takes about 5 minutes.

### Step-by-step:

1. **Go to** https://console.cloud.google.com/
2. **Create a new project** (or select an existing one)
   - Click the project dropdown at the top → "New Project"
   - Name it anything (e.g., "Receipt Fetcher")
   - Click "Create"
3. **Enable the Gmail API**
   - Go to https://console.cloud.google.com/apis/library/gmail.googleapis.com
   - Make sure your project is selected at the top
   - Click "Enable"
4. **Configure the OAuth consent screen**
   - Go to https://console.cloud.google.com/apis/credentials/consent
   - Choose "External" → click "Create"
   - Fill in required fields: App name, User support email, Developer email
   - Click "Save and Continue" through the remaining steps
   - Under "Test users", add your own Gmail address
5. **Create OAuth credentials**
   - Go to https://console.cloud.google.com/apis/credentials
   - Click "Create Credentials" → "OAuth client ID"
   - Application type: **Desktop app**
   - Name: anything (e.g., "Receipt Fetcher Desktop")
   - Click "Create"
   - Click **"Download JSON"**
6. **Save the file**
   - Rename the downloaded file to `credentials.json`
   - Place it in the app directory (same folder as `app.py`)

## 4. Run the App

```bash
python app.py
```

1. Click "Sign In with Google"
2. Your browser will open — sign in and approve access
3. You'll see a "This app isn't verified" warning:
   - Click "Advanced"
   - Click "Go to [your app name] (unsafe)"
   - This is normal for personal-use apps
4. Grant the app read-only access to your Gmail
5. You're all set! The app will remember your login.

## 5. Building a Standalone App (optional)

To create a `.app` bundle for macOS:

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --name "Gmail Receipt Fetcher" \
  --add-data "credentials.json:." \
  app.py
```

The built app will be in the `dist/` folder.

## Troubleshooting

- **"credentials.json not found"**: Make sure you completed step 3 and placed
  the file in the correct location.
- **"Access blocked" error**: Make sure you added your Gmail address as a test
  user in the OAuth consent screen (step 4.5 above).
- **Token expired**: The app auto-refreshes tokens, but if something goes wrong,
  click "Sign Out" and sign in again.
