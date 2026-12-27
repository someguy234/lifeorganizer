# Host LifeOrganizer on a Synology NAS (Tailscale)

This guide puts LifeOrganizer on your Synology NAS and lets you open it from your phone over Tailscale. Your existing SQLite database and Instagram cookies move with you.

The container serves the web UI, API, background worker, and automatic backups. Persistent files live in a `data/` folder on the NAS.

Do **not** port-forward `8765` on your router, and do **not** enable Tailscale Funnel. Access stays on your LAN and tailnet.

The Synology `docker` share is mounted in WSL at `/mnt/nas-docker` (`//<nas-lan-ip>/docker`). That is `/volume1/docker` on the NAS. App files are copied from this WSL checkout to `/mnt/nas-docker/lifeorganizer`.

---

## What you need

On the NAS:

- DSM 7.2+ with **Container Manager** (or the older **Docker** package)
- Tailscale already installed and signed in to your tailnet
- SSH enabled: **Control Panel → Terminal & SNMP → Enable SSH service**
- Enough free space for the image build (a few GB) plus your `data/` folder

On your phone:

- The Tailscale app, signed in to the **same** tailnet as the NAS

On this WSL machine:

- This repo at `/path/to/lifeorganizer`
- The NAS `docker` share mounted at `/mnt/nas-docker`
- Your SQLite files, typically:
  - `lifeorganizer.db`
  - `lifeorganizer.db-wal` (if present)
  - `lifeorganizer.db-shm` (if present)
- Your Instagram Netscape `cookies.txt`
- API keys you already use (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, and/or `GOOGLE_API_KEY`, plus any optional keys)

The Docker image uses cloud AI APIs. It does **not** include the `claude` CLI or local Whisper. On the NAS, set `LIFEORG_EXTRACTOR_BACKEND=pydantic_ai` and provide an Anthropic, OpenAI, or Google API key.

Confirm the mount before copying:

```bash
mount | grep nas-docker
ls /mnt/nas-docker
```

If the share is missing:

```bash
sudo mount /mnt/nas-docker
```

---

## 1. Copy the app onto the NAS

Create the project folders if they are not already there:

```bash
mkdir -p /mnt/nas-docker/lifeorganizer/data /mnt/nas-docker/lifeorganizer/secrets
```

From this repo, rsync the source. This leaves NAS `data/`, `secrets/`, and `.env` untouched:

```bash
rsync -av --delete \
  --exclude '.git/' \
  --exclude '.venv/' \
  --exclude 'venv/' \
  --exclude 'node_modules/' \
  --exclude 'frontend/node_modules/' \
  --exclude 'frontend/dist/' \
  --exclude 'data/' \
  --exclude 'secrets/' \
  --exclude '.env' \
  --exclude '.env.local' \
  --exclude '__pycache__/' \
  --exclude '.pytest_cache/' \
  --exclude '.ruff_cache/' \
  --exclude '.cursor/' \
  --exclude '.specify/' \
  /path/to/lifeorganizer/ /mnt/nas-docker/lifeorganizer/
```

`--delete` removes files on the NAS that you deleted locally, but it does **not** delete the excluded `data/`, `secrets/`, or `.env`.

If CIFS complains about permissions or owners, rerun with:

```bash
rsync -rltv --delete --no-perms --no-owner --no-group \
  ...same excludes...
```

You should end up with at least:

```text
/mnt/nas-docker/lifeorganizer/          # WSL
/volume1/docker/lifeorganizer/         # NAS
  Dockerfile
  docker-compose.yml
  pyproject.toml
  uv.lock
  src/
  frontend/
  config/
  data/
  secrets/
```

---

## 2. Copy your database and Instagram cookies

Stop LifeOrganizer on the machine that currently owns the database. SQLite keeps recent writes in the WAL files; copying a live database can drop those writes.

### Checkpoint, then copy (preferred)

On the current machine, from the folder that contains the DB:

```bash
# If the DB is at data/lifeorganizer.db
sqlite3 data/lifeorganizer.db "PRAGMA wal_checkpoint(TRUNCATE);"
```

Then copy the main file onto the mount:

```bash
cp data/lifeorganizer.db /mnt/nas-docker/lifeorganizer/data/lifeorganizer.db
```

If `sqlite3` is not installed, stop the app and copy **all** of these files that exist:

- `lifeorganizer.db`
- `lifeorganizer.db-wal`
- `lifeorganizer.db-shm`

They must land in `/mnt/nas-docker/lifeorganizer/data/` with those exact names. The container opens `/data/lifeorganizer.db`.

### Instagram cookies

The container always looks for `/data/instagram_cookies.txt`. Copy your Netscape cookie file there:

```bash
cp /path/to/your/instagram_cookies.txt \
  /mnt/nas-docker/lifeorganizer/data/instagram_cookies.txt
```

The file must be Netscape `cookies.txt` format and include a `sessionid` cookie from a logged-in Instagram browser session.

Copy the database and cookies **before** the first container start. If the container starts with an empty `data/` folder, it creates a new empty database.

If you also use X cookies, copy that file to `data/x_cookies.txt` and add this under `environment:` in `docker-compose.yml`:

```yaml
LIFEORG_X_COOKIES_FILE: /data/x_cookies.txt
```

---

## 3. Create the NAS `.env`

From WSL, on the mounted share:

```bash
cd /mnt/nas-docker/lifeorganizer
cp .env.example .env
```

Edit `.env` and set at least:

```bash
LIFEORG_EXTRACTOR_BACKEND=pydantic_ai
LIFEORG_AI_MODEL=google:gemini-helium   # or google:gemini-3.5-flash-lite / google:gemini-4-neon / anthropic:… / openai:…
GOOGLE_API_KEY=...             # and/or ANTHROPIC_API_KEY / OPENAI_API_KEY
LIFEORG_API_TOKEN=...          # long random password; required for phone login
```

Generate a token:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Optional, same as local use:

- `OPENAI_API_KEY` or `GROQ_API_KEY` for Whisper transcription
- `GITHUB_TOKEN`, `BRAVE_SEARCH_API_KEY` / `TAVILY_API_KEY`
- `NOTION_API_KEY`
- Bluesky handle + app password

Leave these Docker overrides alone; Compose already sets them for the container:

- `LIFEORG_HOST=0.0.0.0`
- `LIFEORG_DB_PATH=/data/lifeorganizer.db`
- `LIFEORG_INSTAGRAM_COOKIES_FILE=/data/instagram_cookies.txt`

`LIFEORG_API_TOKEN` is the web UI password. Phone, laptop, and CLI all use it.

Do not rsync your local `.env` over this file. Later app updates also exclude `.env`.

---

## 4. Start the container

The image is built on the NAS. Copying files through the WSL mount is enough for source; Compose still has to run on the NAS.

### Option A — SSH + Docker Compose (recommended)

```bash
ssh YOUR_DSM_USER@<nas-lan-ip>
cd /volume1/docker/lifeorganizer
sudo docker compose up -d --build
```

The first build downloads Node and Python base images, installs OS packages, and compiles the UI. It can take several minutes. Later rebuilds reuse Docker layers when only app source changed: `apt-get`, `npm ci`, and Python dependency install should show `CACHED`. Watch logs:

```bash
sudo docker compose logs -f
```

Confirm health:

```bash
curl -fsS http://127.0.0.1:8765/api/v1/health
```

You want `"status": "ok"` and `"auth_required": true`.

### Option B — Container Manager UI

1. Open **Container Manager → Project → Create**.
2. Name: `lifeorganizer`.
3. Path: `/docker/lifeorganizer` (the folder that contains `docker-compose.yml`).
4. Source: **Use existing docker-compose.yml**.
5. Leave the Web Station portal off.
6. Finish and start the project.

If the project fails because relative volume paths are rejected, edit `docker-compose.yml` on the NAS and use absolute paths:

```yaml
    volumes:
      - /volume1/docker/lifeorganizer/data:/data
      - /volume1/docker/lifeorganizer/secrets:/run/secrets:ro
```

Create `data/` and `secrets/` before starting. Container Manager does not always create missing bind-mount folders.

If port `8765` is already taken on the NAS, change the host side only:

```yaml
    ports:
      - "8766:8765"
```

Then open `http://NAS:8766` instead of `:8765`.

---

## 5. Reach it from your phone over Tailscale

The NAS and phone must both show as connected in the [Tailscale admin console](https://login.tailscale.com/admin/machines).

1. On the phone, open Tailscale and turn the VPN **on**.
2. In the Tailscale admin console, enable **MagicDNS** under **DNS** if it is off.
3. In the phone Tailscale app, leave **Use Tailscale DNS** on so MagicDNS names resolve.
4. Find the NAS Tailscale IPv4 address (`100.x.x.x`) and MagicDNS name on the Machines page.

From the phone browser, with Tailscale connected, open one of:

```text
http://<nas-magicdns-name>:8765
http://<nas-tailscale-ip>:8765
```

Sign in with `LIFEORG_API_TOKEN`. The login cookie lasts `LIFEORG_SESSION_DAYS` (default 30).

Use the Tailscale name or `100.x` address. The NAS LAN address (`<nas-lan-ip>`) only works while the phone is on home Wi-Fi, unless you have separately set up Tailscale subnet routing.

HTTP is enough here: Tailscale already encrypts traffic between the phone and the NAS. The app sets a `Secure` login cookie only when the request is HTTPS.

### HTTPS with Tailscale Serve

Android share-sheet support needs HTTPS. A home-screen shortcut without typing `:8765` also uses this. Proxy the app with Tailscale Serve. On the NAS over SSH:

```bash
sudo /var/packages/Tailscale/target/bin/tailscale serve --bg 8765
sudo /var/packages/Tailscale/target/bin/tailscale serve status
```

Then open `https://<nas-magicdns-name>` from the phone. HTTPS certificates must be enabled for the tailnet if Serve asks for them. This still stays inside Tailscale; it does not publish the app to the public internet.

### Save links from the Android share sheet

Chrome on Android can send a shared link straight into LifeOrganizer, but only after the site is installed as an app over HTTPS. Plain `http://…:8765` is not enough.

1. Enable Tailscale Serve as above and open `https://<nas-magicdns-name>` in Chrome on the phone.
2. Sign in with `LIFEORG_API_TOKEN`.
3. Chrome menu → **Install app** or **Add to Home screen**. Open the installed LifeOrganizer icon once so Chrome registers it.
4. In another app, tap **Share** and choose **LifeOrganizer**. The shared URL is queued the same way as pasting it into the site.

If LifeOrganizer does not appear in the share sheet, confirm you opened the HTTPS address, installed the app, and launched it at least once. The phone still needs Tailscale connected.

To undo Serve later:

```bash
sudo /var/packages/Tailscale/target/bin/tailscale serve reset
```

### Synology firewall

The DSM firewall is off by default. If you turned it on, allow the Tailscale subnet or the phone will not reach port `8765`:

- Source IP: `100.64.0.0`
- Subnet mask: `255.192.0.0` (`100.64.0.0/10`)
- Port: `8765` (or the host port you chose)
- Action: allow

LifeOrganizer fetches YouTube, Instagram, and AI APIs through the NAS’s normal internet connection. You do **not** need Tailscale outbound TUN for this app.

---

## 6. Check that your old data loaded

1. Open the UI and confirm collections / knowledge items from the copied database are there.
2. Open **Ingestion Queue** and confirm old jobs are listed.
3. Paste a login-walled Instagram URL. If cookies are missing or expired, the job fails with an auth / cookies error; re-export `cookies.txt` and replace `data/instagram_cookies.txt`, then retry the job.
4. From a laptop on the tailnet:

```bash
curl -H "Authorization: Bearer $LIFEORG_API_TOKEN" \
  http://<nas-magicdns-name>:8765/api/v1/health
```

`/api/v1/health` stays unauthenticated so Docker health checks work. Every other API route needs the login cookie or `Authorization: Bearer …` when `LIFEORG_API_TOKEN` is set.

Keep using the NAS as the only live copy. Running the old local server against a second copy of the same database will split your library.

---

## Day-to-day operations

Update the app after local code changes: rsync again from WSL, then rebuild on the NAS. Do not pass `--no-cache` or `--pull` unless you intentionally want a full rebuild. A source-only change should reuse the `apt-get`, `npm ci`, and `uv sync --no-install-project` layers.

```bash
rsync -av --delete \
  --exclude '.git/' \
  --exclude '.venv/' \
  --exclude 'venv/' \
  --exclude 'node_modules/' \
  --exclude 'frontend/node_modules/' \
  --exclude 'frontend/dist/' \
  --exclude 'data/' \
  --exclude 'secrets/' \
  --exclude '.env' \
  --exclude '.env.local' \
  --exclude '__pycache__/' \
  --exclude '.pytest_cache/' \
  --exclude '.ruff_cache/' \
  --exclude '.cursor/' \
  --exclude '.specify/' \
  /path/to/lifeorganizer/ /mnt/nas-docker/lifeorganizer/

ssh YOUR_DSM_USER@<nas-lan-ip> \
  'cd /volume1/docker/lifeorganizer && sudo docker compose up -d --build'
```

On the NAS:

```bash
cd /volume1/docker/lifeorganizer

sudo docker compose ps
sudo docker compose logs -f
sudo docker compose restart
sudo docker compose down
```

Refresh Instagram cookies when Instagram logs the session out: copy a new file to `/mnt/nas-docker/lifeorganizer/data/instagram_cookies.txt` and retry failed jobs. A container restart is not required; the next fetch reads the file again.

Manual backup:

```bash
sudo docker compose exec lifeorganizer uv run lifeorg backup --json
```

Archives land in `data/backups/`. Docker enables the backup scheduler by default (`LIFEORG_BACKUP_ENABLED=true`). From WSL they appear under `/mnt/nas-docker/lifeorganizer/data/backups/`.

### Restore

1. `sudo docker compose down`
2. Extract `lifeorganizer.db` from a `lifeorganizer-backup-*.tar.gz` into `data/`
3. If the archive contains `cookies/instagram_cookies.txt`, copy that back to `data/instagram_cookies.txt`
4. `sudo docker compose up -d`

### Optional Google Drive backups

See the README section **Automatic offsite backup to Google Drive**. Put the Drive settings in the NAS `.env`, then `sudo docker compose up -d`. If you already sync a NAS folder with Cloud Sync, you can instead set `LIFEORG_BACKUP_MIRROR_DIR` to that folder.

---

## Troubleshooting

| Symptom | What to check |
|---|---|
| `/mnt/nas-docker` is empty or missing | `sudo mount /mnt/nas-docker`; confirm `//<nas-lan-ip>/docker` is reachable on the LAN |
| rsync permission errors | Retry with `-rltv --no-perms --no-owner --no-group` |
| Phone cannot open the page | Tailscale is on for **both** NAS and phone; you used the `100.x` or MagicDNS address, not QuickConnect or the LAN IP; DSM firewall allows `100.64.0.0/10` |
| Page loads on home Wi-Fi only | Phone is using `<nas-lan-ip>`. Switch to the Tailscale address |
| Login fails | `LIFEORG_API_TOKEN` in the NAS `.env`; restart after changing `.env` (`docker compose up -d`) |
| Empty library after start | Container started before the DB was copied, so it created a new file. Stop the container, put your real `lifeorganizer.db` (and WAL/SHM if you did not checkpoint) in `data/`, start again |
| Instagram jobs fail with auth/cookies | File is at `data/instagram_cookies.txt`, Netscape format, contains `sessionid`; re-export from a logged-in browser |
| Build fails on the NAS | Confirm rsync copied `Dockerfile`, `src/`, `frontend/`, `pyproject.toml`, and `uv.lock`; check Container Manager / `docker compose` logs; low-RAM models may need more swap or a build on a PC |
| Port already allocated | Change the host port in `docker-compose.yml` (`"8766:8765"`) |
| Health check failing | `sudo docker compose logs`; confirm `data/` is writable |

Build on a PC and load the image on the NAS only if the NAS cannot build:

```bash
# On the PC, from this repo
docker build -t lifeorganizer:local .
docker save lifeorganizer:local | gzip > lifeorganizer-local.tar.gz

# Copy the tarball to the NAS, then:
sudo docker load < lifeorganizer-local.tar.gz
```

Then start Compose **without** `--build`, or change the NAS `docker-compose.yml` to `image: lifeorganizer:local` and remove `build: .`.

---

## Security notes

- Keep `LIFEORG_API_TOKEN` set. Tailscale limits who can reach the NAS, but anyone on your tailnet or LAN could otherwise open the UI.
- Do not commit `.env`, `data/`, or cookie files. They are gitignored.
- Do not expose port `8765` with router port forwarding, Synology QuickConnect application rules, or Tailscale Funnel.
- Treat `instagram_cookies.txt` like a password. Anyone with that file can use the Instagram session.
