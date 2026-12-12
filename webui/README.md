# yt-dlp Web UI

    docker compose up -d --build

Open http://localhost:8080, paste links, press Enter. Files land in `./downloads` (override with `DOWNLOAD_DIR=D:/Videos docker compose up -d`).

By default only the host can reach it (no auth). Edit the port mapping in `docker-compose.yml` to expose it on your LAN.

Native (no Docker): `DOWNLOAD_DIR=~/Downloads node webui/server.js` (needs Python + ffmpeg; "Open folder" then opens Explorer).
