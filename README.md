<p align="center"><a href="https://github.com/nyxko-dev/monkarr"><img src="https://raw.githubusercontent.com/nyxko-dev/monkarr/main/web/public/brand/icon-192.png" alt="Monkarr logo" width="192" height="192"></a></p>

# Monkarr

<p align="center"><a href="https://github.com/nyxko-dev/monkarr">GitHub</a> · <a href="https://github.com/nyxko-dev/monkarr/pkgs/container/monkarr">Container image</a> · <a href="https://github.com/nyxko-dev/monkarr/releases">Releases</a></p>

Monkarr (*nzb-monkey* + *arr*) is a small self-hosted web app that turns forum information into a Usenet download. Paste a screenshot (local OCR), paste the forum text, or type the few fields yourself: Monkarr prefills the post details, you check them and add the request to the queue. [nzb-monkey-go](https://github.com/Tensai75/nzb-monkey-go) then searches the post live, directly in the Usenet groups of your provider (**direct search**), and Monkarr sends the NZB to **NZBGet** or **SABnzbd** in your Sonarr or Radarr category, with each step and its log visible in the queue.

- One container, one port, no cloud OCR, no telemetry.
- Secrets encrypted at rest, never returned by the API, never logged.
- Meant for local or VPN-only access.
- Interface available in English (default) and French (EN / FR switch).
- Can also act as a **Newznab indexer for Prowlarr**: forum RSS feeds become results, and a grab from Sonarr or Radarr is searched and sent to your download client by Monkarr.

## Screenshots

**New download**: a pasted forum post prefills the post details; what to fix or check comes first.

<p align="center"><img src="https://raw.githubusercontent.com/nyxko-dev/monkarr/main/docs/assets/screenshots/new-download.png" alt="New download page: the post details prefilled from a pasted forum text, next to the source text" width="900"></p>

**Queue**: each entry shows its steps, its download progress (NZBGet or SABnzbd) and its log; an entry can be stopped at any step.

<p align="center"><img src="https://raw.githubusercontent.com/nyxko-dev/monkarr/main/docs/assets/screenshots/queue.png" alt="Queue page: entries searching, downloading, downloaded and in error, one expanded with its steps and download progress" width="900"></p>

**RSS feeds**: forum feeds offered to Prowlarr as a Newznab indexer, with their entries by stage.

<p align="center"><img src="https://raw.githubusercontent.com/nyxko-dev/monkarr/main/docs/assets/screenshots/rss-feeds.png" alt="RSS feeds page: two feeds with their media type, target, entry counters and last check" width="900"></p>

**Settings**: Usenet provider, download client (NZBGet or SABnzbd), categories, search window, parsing and indexer; secrets are write-only.

<p align="center"><img src="https://raw.githubusercontent.com/nyxko-dev/monkarr/main/docs/assets/screenshots/settings.png" alt="Settings page, Usenet provider tab: host, port, SSL, user name, a configured password and the number of connections" width="900"></p>

All names, servers and values in these screenshots are fictitious.

## Run with Docker Compose

The image is published on the [GitHub container registry](https://github.com/nyxko-dev/monkarr/pkgs/container/monkarr) as `ghcr.io/nyxko-dev/monkarr`, next to the source code and the [release notes](https://github.com/nyxko-dev/monkarr/releases). It contains everything Monkarr needs, nzb-monkey-go included (official release, checksum-verified). You also need a Usenet provider account (NNTP over SSL; Monkarr's connections share its quota with your download client) and an NZBGet or SABnzbd that the container can reach.

Create a folder with this `docker-compose.yml`:

```yaml
services:
  monkarr:
    image: ghcr.io/nyxko-dev/monkarr:latest   # or a version tag, e.g. ghcr.io/nyxko-dev/monkarr:<tag>
    container_name: monkarr
    ports:
      - "127.0.0.1:8484:8484"          # local only: reach it through a VPN, never expose it
    environment:
      PUID: "${PUID:-10001}"           # owner of ./data and user the app runs as (never 0)
      PGID: "${PGID:-10001}"
      TZ: "${TZ:-UTC}"                 # logs only; searches always use UTC
      # Mandatory. Fernet key, generated once and kept (without it the saved settings are lost):
      #   openssl rand -base64 32 | tr '+/' '-_'
      MONKARR_SECRET_KEY: "${MONKARR_SECRET_KEY:?Set MONKARR_SECRET_KEY}"
      # Admin account. The password (5 to 300 characters) is only used for the first start;
      # afterwards change it in the account menu > Change password and remove it from the environment.
      MONKARR_ADMIN_USERNAME: "${MONKARR_ADMIN_USERNAME:-admin}"
      MONKARR_ADMIN_PASSWORD: "${MONKARR_ADMIN_PASSWORD:-}"
      # Optional: "auto" (Secure cookie over HTTPS), "true" or "false".
      MONKARR_COOKIE_SECURE: "${MONKARR_COOKIE_SECURE:-auto}"
      # Optional: browser origin(s) when served through an HTTPS reverse proxy,
      # e.g. https://monkarr.example.invalid (comma-separated).
      MONKARR_ALLOWED_ORIGINS: "${MONKARR_ALLOWED_ORIGINS:-}"
      # Optional: maximum duration of one search, in seconds (default 900).
      MONKARR_RUN_TIMEOUT_SECONDS: "${MONKARR_RUN_TIMEOUT_SECONDS:-900}"
    volumes:
      - ./data:/data                   # encrypted settings; given to PUID:PGID at startup
    read_only: true
    tmpfs:
      - /tmp:rw,noexec,nosuid,nodev,size=256m,mode=1777
    restart: unless-stopped
```

Put the values in a `.env` file next to it (read by Compose for the `${...}` substitutions, `chmod 600 .env`):

```dotenv
MONKARR_SECRET_KEY=REPLACE_WITH_GENERATED_SECRET_KEY
MONKARR_ADMIN_USERNAME=admin
MONKARR_ADMIN_PASSWORD=REPLACE_WITH_UNIQUE_INITIAL_PASSWORD
MONKARR_COOKIE_SECURE=auto
MONKARR_ALLOWED_ORIGINS=
PUID=1001
PGID=1001
TZ=Europe/Zurich
```

Then:

```sh
mkdir -m 700 data            # given to PUID:PGID by the container at startup
docker compose pull
docker compose up -d
docker compose ps                      # wait for "healthy" (healthcheck built into the image)
```

Open <http://127.0.0.1:8484> and sign in with the admin user name and the initial password.

To update, run `docker compose pull` then `docker compose up -d`; `data/` is kept as long as `MONKARR_SECRET_KEY` does not change.

## Quick start

In **Settings**, fill in four tabs (**Test connection** checks the saved values):

1. **Usenet provider**: host, port, SSL, credentials and number of connections. Keep the Monkarr + download client total under your subscription limit.
2. **Download client**: choose NZBGet (default) or SABnzbd, then fill its settings as seen from the Monkarr container: host, port, SSL and credentials for NZBGet; host, port, SSL, URL base and the full API key for SABnzbd. Choosing a client in the list makes it the one that receives new downloads. **Test** checks the settings and shows the client version; leave **Client version** on Automatic.
3. **Categories**: the download client categories for Sonarr and Radarr (they must exist in the client), and optional rules that pick one from the forum category.
4. **Parsing**: the forum labels to read (defaults fit French forums) and the words to remove. **Test on a text** previews the result.

Then, in **New download**, paste a screenshot, the forum text or an NZBLNK link, check the fields and click **Add to queue**. Follow it in **Queue**.

## Advanced usage: Newznab indexer for Prowlarr, Sonarr and Radarr

Monkarr can read forum RSS feeds and serve them as a **Newznab indexer**. Sonarr and Radarr then find the releases through Prowlarr; when they grab one, Monkarr receives the request, searches the post on Usenet like a manual request and sends the real NZB to your download client.

1. **Monkarr, Settings > Indexer**: generate the API key (shown once: copy it at once). The **Newznab URL** to give to Prowlarr is displayed there. Set the **Public URL** if Sonarr/Radarr reach Monkarr under another address than Prowlarr.
2. **Monkarr, RSS feeds**: **Add a feed** with its URL and media type (Movies: Newznab category 2000 and Radarr; TV series: 5000 and Sonarr; Console 1000, Audio 3000, PC 4000, XXX 6000, Books 7000 and Other 8000 without target), then **Test / validate feed**. Feeds behind a Cloudflare check can go through Byparr; custom headers are write-only.
3. **Prowlarr**: **Indexers > Add Indexer > Generic Newznab**: **URL** the address under which Prowlarr reaches Monkarr followed by `/newznab` (for example `http://monkarr:8484/newznab` when both containers share a Docker network; the `ports:` line above only publishes Monkarr on the host's loopback), **API Path** `/api`, **API Key** the Monkarr key. Then sync it to Sonarr and Radarr (**Settings > Apps**).
4. **Sonarr / Radarr**: **Settings > Download Clients > Add > Usenet Blackhole**, used only for the grab. Its **Nzb Folder** (for example `/blackhole/nzb`) receives a placeholder NZB: **your download client must never watch this folder** (never NZBGet's `NzbDir` or SABnzbd's Watched Folder), or it would download the placeholder. Its **Watch Folder** plays no role. Keep your download client as it is: Sonarr/Radarr import the real download through their usual **NZBGet** or **SABnzbd** download client (Completed Download Handling), since Monkarr sends the NZB to it in the Sonarr / Radarr category.

### From an RSS item to a Newznab result

In the feed form, **Field mapping** says which element or attribute of each RSS item holds each value. Several sources separated by commas are tried in order; the syntax is `name`, `prefix:name`, `name@attribute` or `name[attribute=value]@attribute` (for example `nzb:subject`, `enclosure@url`, `newznab:attr[name=password]@value`). The **Mapping preview** of **Test / validate feed** shows the value found for each field.

| Field | Default source | Use in Monkarr | In the Newznab result |
|---|---|---|---|
| Subject (required) | `filename` | Subject searched in the Usenet groups | not shown |
| Release (required) | `release`, `title` | Title of the NZB sent to the download client; matched by searches | `<title>` |
| Groups (required) | `group` | Groups searched | `newznab:attr` `group` |
| Password (required source) | `password` | Reference password, stored encrypted | never shown |
| Publication date (required) | `pubDate` | Post time of the search window | `<pubDate>` |
| Display title | `title` | Title of the work; matched by searches | not shown |
| Identifier (guid) | `guid` | Dedup key of the item in its feed | replaced by `monkarr-<id>` |
| Link | `link` | Link to the forum post | `<link>` |
| Category | `category` | Forum category, kept with the item | not shown (the feed's Newznab category is used) |
| Language, Subtitles | `language`, `subtitles` | Kept with the item | not shown |

Each result also carries the feed's **Newznab category** (`<category>` and `newznab:attr` `category`) and an `<enclosure>` link `<public URL>/newznab/trigger/<id>?apikey=<key>`: opening it queues the item and returns the placeholder NZB. The API key is the only protection of this link: keep Monkarr on a private network or behind a VPN.
