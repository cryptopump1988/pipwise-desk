# Put Pipwise Desk on GitHub (one time, about 10 minutes)

## 1. Upload the files
1. Unzip PipwiseDesk.zip on your Mac and open the `PipwiseDesk` folder in Finder.
2. Press **Cmd + Shift + .** (full stop) so the hidden `.github` folder shows.
3. In your browser, open github.com/<your-username>/pipwise-desk and click **uploading an existing file**
   (or **Add file > Upload files**).
4. Select everything inside the `PipwiseDesk` folder (Cmd + A), including `.github`, and drag it onto the page.
5. Click **Commit changes**.

## 2. Turn on the dashboard website
Settings > Pages > Source: **Deploy from a branch** > Branch: **main**, folder **/docs** > Save.
Your dashboard: https://<your-username>.github.io/pipwise-desk/

## 3. Start the desk
Actions tab > if asked, click **I understand my workflows, enable them** >
**Trading Desk** > **Run workflow**. After that it restarts by itself every 6 hours.

## 4. Get the APK
Actions tab > **Build APK** > **Run workflow** (it also runs by itself after the upload).
When it shows a green tick (about 5 minutes), open the repo's **Releases** (right side of the
repo page) > **Pipwise Desk APK** > tap **PipwiseDesk.apk** on your phone to download and install.
Android will ask to allow installs from your browser: allow it once.

## 5. Telegram alerts (optional)
Settings > Secrets and variables > Actions > New repository secret:
`TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
