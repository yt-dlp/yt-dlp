FROM node:22-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# Dependencies first (cached layer); yt-dlp itself runs from the copied source.
RUN pip install --no-cache-dir --break-system-packages brotli certifi mutagen pycryptodomex \
    "requests>=2.32.2,<3" "urllib3>=2.0.2,<3" "websockets>=13.0" "yt-dlp-ejs==0.9.0" "curl-cffi>=0.5.10,<0.18"
WORKDIR /app
COPY yt_dlp ./yt_dlp
COPY webui ./webui
ENV DOWNLOAD_DIR=/downloads PORT=8080
EXPOSE 8080
CMD ["node", "webui/server.js"]
