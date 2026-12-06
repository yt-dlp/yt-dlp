
#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   ./yt-mp3.sh "https://www.youtube.com/watch?v=..."
#
# Requires:
#   yt-dlp
#   identify-mp3.sh
#   AUDD_API_TOKEN environment variable

URL="${1:-}"

if [[ -z "$URL" ]]; then
    echo "Usage: $0 <YouTube URL>"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
IDENTIFY_SCRIPT="$SCRIPT_DIR/identify-mp3.sh"
DOWNLOAD_DIR="$HOME/Downloads"

if [[ ! -f "$IDENTIFY_SCRIPT" ]]; then
    echo "Error: Song identification script not found:"
    echo "  $IDENTIFY_SCRIPT"
    exit 1
fi

if ! command -v yt-dlp >/dev/null 2>&1; then
    echo "Error: yt-dlp is not installed."
    exit 1
fi

if [[ -z "${AUDD_API_TOKEN:-}" ]]; then
    echo "Error: AUDD_API_TOKEN is not set."
    exit 1
fi

mkdir -p "$DOWNLOAD_DIR"

echo "Downloading and converting to MP3..."

DOWNLOADED_FILE="$(
    yt-dlp \
        --no-playlist \
        -x \
        -f bestaudio \
        --audio-format mp3 \
        --audio-quality 0 \
        --abort-on-error \
        -P "$DOWNLOAD_DIR" \
        --sponsorblock-remove music_offtopic,sponsor,intro,outro \
        --no-progress \
        --print after_move:filepath \
        "$URL"
)"

if [[ -z "$DOWNLOADED_FILE" || ! -f "$DOWNLOADED_FILE" ]]; then
    echo "Error: Could not locate downloaded MP3."
    exit 1
fi

echo
echo "Downloaded:"
echo "  $DOWNLOADED_FILE"
echo

echo "Starting song identification..."

# Automatically rename the file and update its metadata.
bash "$IDENTIFY_SCRIPT" --yes "$DOWNLOADED_FILE"

echo
echo "Download and identification complete."



##!/usr/bin/env sh
#url="$1"
#
#yt-dlp -x -f bestaudio -x --audio-format mp3 --audio-quality 0 --abort-on-error -P "$HOME/Downloads" --sponsorblock-remove music_offtopic,sponsor,intro,outro "$url"
