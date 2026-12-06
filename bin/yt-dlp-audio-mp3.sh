#!/bin/bash

# Check if a URL was provided
if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <YouTube-URL>"
    exit 1
fi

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

# Check if ffmpeg is installed, if not, install it
if ! command -v ffmpeg &> /dev/null
then
    echo "ffmpeg could not be found, installing..."
    brew install ffmpeg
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
DOWNLOAD_FILE_PATH="$DOWNLOAD_DIR/%(title)s.%(ext)s"
python3 -m yt_dlp -f "$BEST_AUDIO_FORMAT" --extract-audio --audio-format opus -o "$DOWNLOAD_FILE_PATH" "$URL"

# Construct the file path from the output template
TITLE=$(python3 -m yt_dlp --get-title "$URL")
OUTPUT_OPUS="$DOWNLOAD_DIR/$TITLE.opus"
OUTPUT_MP3="$DOWNLOAD_DIR/$TITLE.mp3"

# Convert the Opus file to MP3 using ffmpeg
ffmpeg -i "$OUTPUT_OPUS" -codec:a libmp3lame -q:a 0 "$OUTPUT_MP3"

echo "Downloaded and converted best audio format to MP3 in $DOWNLOAD_DIR"

