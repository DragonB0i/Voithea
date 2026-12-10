<p align="center">
  <img src="docs/voi.svg" width="420" alt="Voi, the Voithea desk companion">
</p>

<h1 align="center">Voithea</h1>
<h2 align="center">𝙏𝙝𝙚 𝙨𝙚𝙩𝙪𝙥 𝙢𝙞𝙜𝙝𝙩 𝙩𝙖𝙠𝙚 𝙖 𝙛𝙚𝙬 𝙢𝙞𝙣𝙪𝙩𝙚𝙨, 𝙗𝙪𝙩 𝙩𝙧𝙪𝙨𝙩 𝙢𝙚, 𝙞𝙩 𝙬𝙞𝙡𝙡 𝙗𝙚 𝙬𝙤𝙧𝙩𝙝 𝙞𝙩!</h2>
<p align="center"><i>Voi is a voice desk companion for your Android phone. It sits on your desk, announces your emails, plays music, and controls your PC.</i></p>

---

## Features

- **Wake word:** say "Hey Voithea" to talk to Voi.
- **Timers, reminders, and hourly announcements**, handled on the phone with no AI call.
- **Email announcements** for two Gmail accounts. Voi tells you who sent each new email.
- **Music** from YouTube, with a small player under Voi's face.
- **Expressive face:** Voi looks around, blinks, winks, and sleeps after a quiet period. While music plays, the eyes switch to happy arches with floating notes.
- **PC monitor:** "code green" shows CPU, memory, Wi-Fi, and GPU from your Windows PC.
- **Stream dock:** "code yellow" opens a grid of buttons on your phone. Site buttons open in your PC's browser, and buttons for lock, mute, and Task Manager run on the PC.

## Requirements

- An Android phone running Android 8.0 or later
- A Groq API key (free, from [console.groq.com](https://console.groq.com))
- Two Gmail accounts, and a Google account for the Apps Script bridge (it can be one of them)
- Optional: a Windows PC for the host monitor and stream dock

---

## Setup guide

### 1. Get a Groq API key

1. Go to [console.groq.com](https://console.groq.com) and sign in.
2. Create an API key and copy it. You'll paste it into Voi on first launch.

### 2. Install the app

Download the latest APK from the [Releases page](https://github.com/DragonB0i/Voithea/releases/latest/download/voithea.apk) and open it on your phone. If Android asks, allow installs from your browser or file manager.

### 3. Set up the Gmail and YouTube bridge (Apps Script)

Voi reads your Gmail and searches YouTube through a small Google Apps Script that **you** deploy. Each user needs their own copy. Do not use anyone else's link.

Repeat these steps for each Gmail account you want Voi to watch. Use a separate Apps Script project for each one.

**a) Create the project**

1. Sign in to the Gmail account you want to connect, then open [script.google.com](https://script.google.com).
2. Click **New project**, then click the title "Untitled project" and rename it `Voithea-MailBridge`.

**b) Add the code**

1. Open `apps-script/Code.gs` from this repo, copy everything, and paste it over the default code in `Code.gs`.
2. Click **+** next to **Files**, choose **Script**, and name it `YouTube`. Paste the contents of `apps-script/YouTube.gs`.
3. Open **Project Settings** (the gear icon on the left). Tick **Show "appsscript.json" manifest file in editor**.
4. Go back to **Editor**, open `appsscript.json`, and replace its contents with `apps-script/appsscript.json`.
5. In that file, change `"timeZone"` to your own timezone, for example `"Europe/London"` or `"America/New_York"`.

**c) Turn on the services**

Check that **Services** in the left panel lists both **Gmail** and **YouTube**. If either is missing, click **+** next to **Services**, choose **Gmail API** (or **YouTube Data API v3**), and click **Add**.

**d) Set your secret token**

The token is the password Voi uses to talk to your script. Make it long and random. In PowerShell on Windows, `[guid]::NewGuid().ToString("N")` gives a good one.

1. Click **+** next to **Files**, choose **Script**, and name it `Setup`.
2. Paste this, replacing the placeholder with your token:

   ```javascript
   function setupToken() {
     setVoitheaApiToken("PASTE_YOUR_LONG_RANDOM_TOKEN_HERE");
   }
   ```

3. Choose `setupToken` from the function dropdown at the top and click **Run**.
4. The first time, Google asks you to authorize. Click **Review permissions**, pick your account, and click **Advanced → Go to Voithea-MailBridge (unsafe)** → **Allow**. The "unverified app" warning is normal for a personal script.
5. Delete the `Setup` file so the token isn't left in your code.

**e) Deploy as a web app**

1. Click **Deploy → New deployment**.
2. Click the gear icon, choose **Web app**.
3. Set **Execute as** to **Me**, and **Who has access** to **Anyone**. The token protects the script, so the phone doesn't need to sign in.
4. Click **Deploy** and copy the **Web app URL**. It ends in `/exec`.

To check it, open the URL in a browser. You should see `"success": true` and `"status": "online"`.

**Later changes:** after you edit the code, go to **Deploy → Manage deployments**, click the pencil icon, choose **New version**, and click **Deploy**. The URL stays the same.

**Quotas:** each music search uses about 100 YouTube API units, and the default daily limit is 10,000. Voi caches results for an hour, so normal use is fine.

### 4. Connect Voi

1. Open Voi and paste your Groq API key.
2. Paste the **Web App URL** and **API token** for Gmail account 1, then tap **Test connection**.
3. Do the same for Gmail account 2. Both must be different accounts.
4. Tap **Continue to Voi**. Allow microphone access when asked.

### 5. (Optional) Set up the PC monitor and stream dock

This works only on Windows, with the PC and phone on the same Wi-Fi network.

1. Download `VoitheaHost.exe` from the [host release](https://github.com/DragonB0i/Voithea/releases/download/host-v1.0.0/VoitheaHost.exe) and run it. It runs in the background with no window and doesn't start on boot.
2. The first run shows the PC address and a token. To see them again, run `VoitheaHost.exe --show-token`.
3. If Windows asks about the firewall, allow access on **Private** networks.
4. In Voi, say **"code green"** to open the monitor, or **"code yellow"** for the stream dock. Voi asks for the address and token the first time. You can skip this and use Voi alone.

**To stop the PC agent**, run this in PowerShell:

```powershell
taskkill /IM VoitheaHost.exe /F
```

---

## Voice commands

Say **"Hey Voithea"**, then:

| Say | What happens |
|---|---|
| "set a 10 minute timer" | Starts a timer |
| "remind me to call mom in 20 minutes" | Sets a reminder |
| "remind me to stretch at 4 pm" | Sets a clock-time reminder |
| "hourly announcements on" / "off" | Turns on or off the hourly time |
| "play some Madonna" | Searches and plays a track |
| "play music" | Plays a random track |
| "code email" | Starts email monitoring for both accounts |
| "code red" | Stops email monitoring |
| "code green" | Opens the PC monitor (or setup) |
| "code yellow" | Opens the stream dock |
| "blink", "wink", "happy", "sleep", "look left" | Changes Voi's face |
| "cancel timer", "cancel reminder about …" | Cancels them |

Speech recognition often mishears short phrases. "Code green" may come out as "cold green", and "code red" as "code read". The parser accepts common mishearings, but if one fails, check the phrase in your logs.

---

## Troubleshooting

- **Email isn't announced.** Say "code email" and wait about a minute. In Apps Script, open **Triggers** (the clock icon) and check that `checkForNewEmails` runs every minute. Check the bridge with the browser test from step 3e.
- **"Unauthorized" from the bridge.** The token in the app doesn't match the token in the script. Run `setupToken` again with the same token.
- **The PC monitor can't connect.** Check that the phone and PC are on the same Wi-Fi, that the firewall allows port 8765 on Private networks, and that the address includes the right IP.
- **Wake word triggers too often or not at all.** This depends on the microphone and room. Voi's sensitivity can be adjusted in `WakeWordDetector.kt`.

## Privacy and security

- Your Groq key, Gmail bridge URLs, and PC token are stored on your phone, encrypted with the Android Keystore.
- Your Apps Script runs under your Google account. Anyone with your Web App URL and token can call it, so keep both private.
- The PC agent uses plain HTTP on your local network. Don't expose its port to the internet.

## Build from source

1. Open the project in Android Studio.
2. Go to **Build → Build App Bundle(s) / APK(s) → Build APK(s)** for a debug build, or **Build → Generate Signed App Bundle / APK** for a release.

## Credits

Made by **Yagneswar**. Voi's name comes from the Greek word for help, *Voithea*.
