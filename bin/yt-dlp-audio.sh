#!/bin/bash

# Check if a URL was provided
if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <YouTube-URL>"
    exit 1
fi

#URL=$1
URL="$*"


# Ensure YTDLP_HOME is set
if [ -z "$YTDLP_HOME" ]; then
    echo "YTDLP_HOME is not set. Please set the YTDLP_HOME environment variable."
    exit 1
fi

DOWNLOAD_DIR="$YTDLP_HOME/downloads"

# Check and create download directory
if [ ! -d "$DOWNLOAD_DIR" ]; then
    mkdir -p "$DOWNLOAD_DIR"
fi

# Setting the Python path to use yt_dlp from the specified YTDLP_HOME
export PYTHONPATH="$YTDLP_HOME:$PYTHONPATH"

# Get the best audio format using the yt_dlp module at YTDLP_HOME
BEST_AUDIO_FORMAT=$(python3 -m yt_dlp -F "$URL" | grep 'audio only' | sort -k3,3 -nr | head -n 1 | awk '{print $1}')

if [ -z "$BEST_AUDIO_FORMAT" ]; then
    echo "No audio formats found."
    exit 1
fi

# Download the best audio format using the custom yt_dlp
python3 -m yt_dlp -f "$BEST_AUDIO_FORMAT" --extract-audio --audio-format best -o "$DOWNLOAD_DIR/%(title)s.%(ext)s" "$URL"

echo "Downloaded best audio format to $DOWNLOAD_DIR: $BEST_AUDIO_FORMAT"

