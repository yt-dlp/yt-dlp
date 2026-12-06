#!/bin/bash

# normalize-mp3.sh
# Add ReplayGain 2.0 loudness tags to MP3 files without re-encoding audio.
# Requires rsgain: https://github.com/complexlogic/rsgain

set -u

TARGET_LOUDNESS="-14"
MAX_PEAK="-1"

usage() {
    cat <<'EOF'
Usage: normalize-mp3.sh [--force] [file-or-directory ...]

Analyze MP3 files and write ReplayGain 2.0 tags. Directories are searched
recursively; multiple individual MP3 files may also be supplied.

Options:
  --force     Recalculate ReplayGain tags even if they already exist.
  -h, --help  Show this help.

If no paths are supplied, the current directory is used.

The script writes track-gain tags only (not album-gain tags), targets
-14 LUFS, enables true-peak clipping protection at -1 dBTP, and does
not re-encode or otherwise alter the audio stream.
EOF
}

force=0
inputs=()

while [ "$#" -gt 0 ]; do
    case "$1" in
        --force)
            force=1
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            while [ "$#" -gt 0 ]; do
                inputs[${#inputs[@]}]="$1"
                shift
            done
            break
            ;;
        -*)
            echo "Error: Unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
        *)
            inputs[${#inputs[@]}]="$1"
            ;;
    esac
    shift
done

# With no paths, process the current directory.
if [ "${#inputs[@]}" -eq 0 ]; then
    inputs[0]="."
fi

if ! command -v rsgain >/dev/null 2>&1; then
    cat >&2 <<'EOF'
Error: rsgain is not installed or is not in PATH.

On macOS with Homebrew, install it with:
  brew install rsgain

Project and installation information:
  https://github.com/complexlogic/rsgain
EOF
    exit 1
fi

# Accept directories and individual MP3 paths, including shell-expanded globs.
files=()
for item in "${inputs[@]}"; do
    if [ -d "$item" ]; then
        while IFS= read -r -d '' file; do
            files[${#files[@]}]="$file"
        done < <(find "$item" -type f \( -iname '*.mp3' \) -print0)
    elif [ -f "$item" ]; then
        case "$item" in
            *.[mM][pP]3)
                files[${#files[@]}]="$item"
                ;;
            *)
                echo "Skipping non-MP3 file: $item"
                ;;
        esac
    else
        echo "Warning: Path not found: $item" >&2
    fi
done

total=${#files[@]}

if [ "$total" -eq 0 ]; then
    echo "No MP3 files found in the supplied path(s)."
    exit 0
fi

echo "Found $total MP3 file(s) to process."
echo "Target loudness: ${TARGET_LOUDNESS} LUFS | True peak limit: ${MAX_PEAK} dBTP"
if [ "$force" -eq 1 ]; then
    echo "Mode: Recalculate existing ReplayGain tags"
else
    echo "Mode: Skip files that already have ReplayGain track-gain tags"
fi
echo

processed=0
succeeded=0
failed=0

i=0
while [ "$i" -lt "$total" ]; do
    file=${files[$i]}
    processed=$((processed + 1))

    echo "[$processed/$total] $file"

    if [ "$force" -eq 1 ]; then
        rsgain custom -s i -l "$TARGET_LOUDNESS" -c a -m "$MAX_PEAK" -t -I 3 -p "$file"
        status=$?
    else
        rsgain custom -S -s i -l "$TARGET_LOUDNESS" -c a -m "$MAX_PEAK" -t -I 3 -p "$file"
        status=$?
    fi

    if [ "$status" -eq 0 ]; then
        succeeded=$((succeeded + 1))
    else
        failed=$((failed + 1))
        echo "  ERROR: rsgain returned status $status"
    fi
    echo

    i=$((i + 1))
done

echo "Finished."
echo "Files attempted: $processed"
echo "Successful:      $succeeded"
echo "Failed:          $failed"

if [ "$failed" -gt 0 ]; then
    exit 1
fi

exit 0

