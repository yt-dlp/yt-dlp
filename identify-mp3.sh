i#!/bin/bash

# identify-mp3.sh
# AudD primary identification, ACRCloud fallback.
# Compatible with macOS Bash 3.2.

set -u

AUDD_API_URL="https://api.audd.io/"
ACRCLOUD_PATH="/v1/identify"

SAMPLE_DURATION=12
SAMPLE_START=30

YES=0

# Independent remembered decisions:
# ask = prompt when required
# yes = always yes
# no  = always no
REMEMBER_OVERWRITE="ask"
REMEMBER_RENAME="ask"

WORK_DIR=""

# Progress tracking for the input files.
FILE_INDEX=0
FILE_TOTAL=0

# ------------------------------------------------------------
# Helpers
# ------------------------------------------------------------

cleanup() {
    if [ -n "$WORK_DIR" ] && [ -d "$WORK_DIR" ]; then
        rm -rf "$WORK_DIR"
    fi
}

die() {
    echo "ERROR: $*" >&2
    exit 1
}

usage() {
    cat <<'EOF'
Usage:
  ./identify-mp3.sh [options] file1.mp3 [file2.mp3 ...]

Identification:
  AudD is tried first.
  ACRCloud is used if AudD fails or cannot identify the track.
  If neither provider recognizes it, artist/title are parsed from the filename.
  Filename-fallback tracks are marked [m] in the title tag and output filename.

Options:
  -y, --yes          Non-interactive: skip existing destinations;
                     rename and update metadata on other files.

Overwrite decision:
  -o, --overwrite    Always overwrite existing destinations.
      --no-overwrite Never overwrite existing destinations.

Rename/metadata decision:
      --rename       Always rename and update metadata.
      --no-rename    Never rename or update metadata.

Other:
  -h, --help         Show help.

Interactive choices for each decision:
  Y = yes for this file
  n = no for this file
  a = always yes for remaining files
  s = always no for remaining files

Examples:
  ./identify-mp3.sh *.mp3
  ./identify-mp3.sh --overwrite *.mp3
  ./identify-mp3.sh --no-overwrite --rename *.mp3
  ./identify-mp3.sh --no-rename *.mp3
  ./identify-mp3.sh --yes *.mp3
EOF
}

check_dependencies() {
    local missing=""
    local cmd

    local dependencies=(
        curl
        ffmpeg
        jq
        openssl
        sed
        tr
        grep
        date
        wc
        mktemp
        rm
        dirname
        mv
        cat
        chmod
        stat
    )

    for cmd in "${dependencies[@]}"; do
        if ! command -v "$cmd" >/dev/null 2>&1; then
            missing="${missing}
  - ${cmd}"
        fi
    done

    if [ -n "$missing" ]; then
        echo "ERROR: Missing required dependencies:" >&2
        echo "$missing" >&2
        echo >&2
        echo "Please install the missing dependencies and try again." >&2
        exit 1
    fi
}

safe_filename_part() {
    printf '%s' "$1" |
        tr '/:' '--' |
        sed 's/[[:cntrl:]]//g; s/[[:space:]]\+/ /g; s/^ *//; s/ *$//'
}

normalize_language() {
    printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

# ------------------------------------------------------------
# Independent remembered decision handler
# ------------------------------------------------------------

ask_remembered() {
    local question="$1"
    local remembered="$2"
    local setting_name="$3"
    local choice

    if [ "$remembered" = "yes" ]; then
        return 0
    fi

    if [ "$remembered" = "no" ]; then
        return 1
    fi

    if [ "$YES" -eq 1 ]; then
        # Non-interactive default:
        # rename=yes, overwrite=no.
        if [ "$setting_name" = "rename" ]; then
            return 0
        fi
        return 1
    fi

    echo
    echo "$question"
    echo "[Y] Yes"
    echo "[n] No"
    echo "[a] Always yes for remaining files"
    echo "[s] Always no for remaining files"

    while true; do
        read -r -p "Choice [Y/n/a/s]: " choice

        case "$choice" in
            ""|y|Y)
                return 0
                ;;
            n|N)
                return 1
                ;;
            a|A)
                if [ "$setting_name" = "overwrite" ]; then
                    REMEMBER_OVERWRITE="yes"
                else
                    REMEMBER_RENAME="yes"
                fi
                return 0
                ;;
            s|S)
                if [ "$setting_name" = "overwrite" ]; then
                    REMEMBER_OVERWRITE="no"
                else
                    REMEMBER_RENAME="no"
                fi
                return 1
                ;;
            *)
                echo "Please enter Y, n, a, or s."
                ;;
        esac
    done
}

# ------------------------------------------------------------
# AudD identification
# ------------------------------------------------------------

identify_audd() {
    local sample="$1"
    local response="$2"

    if [ -z "${AUDD_API_TOKEN:-}" ]; then
        echo "AudD not configured. Skipping."
        return 1
    fi

    echo "Trying AudD..."

    local http_code

    http_code=$(
        curl --silent --show-error \
            --max-time 45 \
            -o "$response" \
            -w "%{http_code}" \
            -X POST "$AUDD_API_URL" \
            -F "api_token=$AUDD_API_TOKEN" \
            -F "file=@$sample"
    ) || {
        echo "AUDD CONNECTION ERROR: Could not connect."
        echo "Will try ACRCloud."
        return 1
    }

    local error_code
    local error_message

    error_code=$(jq -r '
        .error.error_code //
        .error.code //
        .error_code //
        empty
    ' "$response" 2>/dev/null)

    error_message=$(jq -r '
        if (.error | type) == "string" then
            .error
        else
            .error.error_message //
            .error.message //
            .error_description //
            .message //
            empty
        end
    ' "$response" 2>/dev/null)

    if [ "$http_code" != "200" ]; then
        echo "AUDD API ERROR: HTTP $http_code"

        [ -n "$error_code" ] &&
            echo "AudD error code: $error_code"

        [ -n "$error_message" ] &&
            echo "AudD error message: $error_message"

        if [ -z "$error_message" ]; then
            echo "AudD response: $(cat "$response")"
        fi

        echo "Will try ACRCloud."
        return 1
    fi

    local status
    status=$(jq -r '.status // empty' "$response" 2>/dev/null)

    if [ "$status" != "success" ]; then
        local combined_error
        combined_error="$error_code $error_message"

        if printf '%s' "$combined_error" |
            grep -Eiq 'quota|limit|rate.?limit|credits|too many requests|monthly usage'; then

            echo
            echo "=============================================="
            echo "AUDD QUOTA / API LIMIT REACHED"
            echo "=============================================="
            [ -n "$error_code" ] &&
                echo "Error code: $error_code"
            [ -n "$error_message" ] &&
                echo "AudD message: $error_message"
            echo "AudD usage limit reached."
            echo "Switching to ACRCloud..."
            echo "=============================================="
        else
            echo "AUDD API ERROR: Unsuccessful response."

            [ -n "$error_code" ] &&
                echo "Error code: $error_code"

            if [ -n "$error_message" ]; then
                echo "AudD message: $error_message"
            else
                echo "AudD response: $(cat "$response")"
            fi

            echo "Switching to ACRCloud..."
        fi

        return 1
    fi

    TITLE=$(jq -r '.result.title // empty' "$response")
    ARTIST=$(jq -r '.result.artist // empty' "$response")

    if [ -z "$TITLE" ] || [ -z "$ARTIST" ]; then
        echo "AUDD NO MATCH: No artist/title returned."
        echo "Switching to ACRCloud..."
        return 1
    fi

    SERVICE="AudD"

    ALBUM=$(jq -r '.result.album // empty' "$response")
    RELEASE_DATE=$(jq -r '.result.release_date // empty' "$response")
    SONG_LINK=$(jq -r '.result.song_link // empty' "$response")
    LANGUAGE=$(jq -r '.result.language // .result.lang // empty' "$response")
    INSTRUMENTAL=$(jq -r '.result.instrumental // empty' "$response")

    echo "AudD successfully identified the track."
    return 0
}

# ------------------------------------------------------------
# ACRCloud identification
# ------------------------------------------------------------

identify_acrcloud() {
    local sample="$1"
    local response="$2"

    if [ -z "${ACRCLOUD_HOST:-}" ] ||
       [ -z "${ACRCLOUD_ACCESS_KEY:-}" ] ||
       [ -z "${ACRCLOUD_ACCESS_SECRET:-}" ]; then

        echo "ACRCloud credentials not configured."
        return 1
    fi

    echo "Trying ACRCloud..."

    local timestamp
    timestamp=$(date +%s)

    local string_to_sign
    string_to_sign=$(printf 'POST\n%s\n%s\naudio\n1\n%s' \
        "$ACRCLOUD_PATH" \
        "$ACRCLOUD_ACCESS_KEY" \
        "$timestamp")

    local signature

    signature=$(
        printf '%s' "$string_to_sign" |
            openssl dgst -sha1 \
                -hmac "$ACRCLOUD_ACCESS_SECRET" \
                -binary |
            openssl base64 -A
    ) || {
        echo "Could not create ACRCloud signature."
        return 1
    }

    local sample_bytes
    sample_bytes=$(wc -c < "$sample" | tr -d '[:space:]')

    local http_code

    http_code=$(
        curl --silent --show-error \
            --max-time 60 \
            -o "$response" \
            -w "%{http_code}" \
            -X POST "https://${ACRCLOUD_HOST}${ACRCLOUD_PATH}" \
            -F "sample=@$sample" \
            -F "sample_bytes=$sample_bytes" \
            -F "access_key=$ACRCLOUD_ACCESS_KEY" \
            -F "timestamp=$timestamp" \
            -F "signature=$signature" \
            -F "data_type=audio" \
            -F "signature_version=1"
    ) || {
        echo "ACRCLOUD CONNECTION ERROR."
        return 1
    }

    if [ "$http_code" != "200" ]; then
        echo "ACRCLOUD API ERROR: HTTP $http_code"
        echo "Response: $(cat "$response")"
        return 1
    fi

    local status_code
    status_code=$(jq -r '.status.code // empty' "$response")

    if [ "$status_code" != "0" ]; then
        local message
        message=$(jq -r '.status.msg // empty' "$response")

        echo "ACRCLOUD NO MATCH / API ERROR: ${message:-unknown error}"
        return 1
    fi

    TITLE=$(jq -r '.metadata.music[0].title // empty' "$response")
    ARTIST=$(jq -r '.metadata.music[0].artists[0].name // empty' "$response")

    if [ -z "$TITLE" ] || [ -z "$ARTIST" ]; then
        echo "ACRCLOUD returned no usable artist/title."
        return 1
    fi

    SERVICE="ACRCloud"

    ALBUM=$(jq -r '.metadata.music[0].album.name // empty' "$response")
    RELEASE_DATE=$(jq -r '.metadata.music[0].release_date // empty' "$response")
    LANGUAGE=$(jq -r '.metadata.music[0].language // .metadata.music[0].lang // empty' "$response")
    INSTRUMENTAL=$(jq -r '.metadata.music[0].instrumental // empty' "$response")
    SONG_LINK=""

    echo "ACRCloud successfully identified the track."
    return 0
}

# ------------------------------------------------------------
# Filename-based fallback
# ------------------------------------------------------------

identify_from_filename() {
    local file="$1"
    local base
    local artist_part
    local title_part
    local parsed_artist
    local parsed_title
    local remaining_artist
    local artist_alias

    base=$(basename "$file")
    base=${base%.*}

    # Expected pattern:
    # Artist (English name)&Artist (English name) - 'Song Title' ...
    # Prefer names in parentheses (e.g. 헨리(Henry)&화사(HWASA)).
    artist_part=${base%% - *}
    if [ "$artist_part" = "$base" ]; then
        echo "FILENAME FALLBACK: No ' - ' artist/title separator found."
        return 1
    fi

    parsed_artist=""
    remaining_artist="$artist_part"

    # Extract each parenthesized artist alias in order. Bash parameter
    # expansion avoids greedy-regex problems with multiple parenthesized names.
    while printf '%s' "$remaining_artist" | grep -q '([^()]*)'; do
        artist_alias=${remaining_artist#*\(}
        artist_alias=${artist_alias%%\)*}
        if [ -n "$parsed_artist" ]; then
            parsed_artist="$parsed_artist & $artist_alias"
        else
            parsed_artist="$artist_alias"
        fi
        remaining_artist=${remaining_artist#*\)}
    done

    # If there were no parenthesized aliases, retain the original artist text.
    if [ -z "$parsed_artist" ]; then
        parsed_artist=$(printf '%s' "$artist_part" | sed 's/[[:space:]]*&[[:space:]]*/ \& /g; s/^ *//; s/ *$//')
    fi

    title_part=${base#* - }
    parsed_title=$(printf '%s' "$title_part" | sed -n "s/^[^']*'\([^']*\)'.*/\1/p")

    if [ -z "$parsed_title" ]; then
        echo "FILENAME FALLBACK: No single-quoted song title found."
        return 1
    fi

    if [ -z "$parsed_artist" ]; then
        echo "FILENAME FALLBACK: Could not extract an artist."
        return 1
    fi

    ARTIST="$parsed_artist"
    TITLE="$parsed_title"
    ALBUM=""
    RELEASE_DATE=""
    LANGUAGE=""
    INSTRUMENTAL=""
    SONG_LINK=""
    SERVICE="Filename fallback"

    echo "FILENAME FALLBACK: Parsed artist and title from filename."
    return 0
}

# ------------------------------------------------------------
# Update ID3 metadata
# ------------------------------------------------------------

write_tags() {
    local file="$1"
    local final_title="$TITLE"
    local lower_language=""
    local directory
    local tagged_file
    local original_mode

    if [ "$SERVICE" = "Filename fallback" ]; then
        final_title="[m] $TITLE"

    elif [ -n "$LANGUAGE" ]; then
        lower_language=$(normalize_language "$LANGUAGE")

        case "$lower_language" in
            english) lower_language="en" ;;
            french) lower_language="fr" ;;
            spanish) lower_language="es" ;;
            german) lower_language="de" ;;
            italian) lower_language="it" ;;
            portuguese) lower_language="pt" ;;
            japanese) lower_language="ja" ;;
            korean) lower_language="ko" ;;
            chinese) lower_language="zh" ;;
        esac

        final_title="[$lower_language] $TITLE"

    elif [ "$INSTRUMENTAL" = "true" ] ||
         [ "$INSTRUMENTAL" = "1" ]; then
        final_title="[i] $TITLE"
    fi

    directory=$(dirname "$file")
    tagged_file=$(mktemp "$directory/.identify-mp3.XXXXXX") || {
        echo "ERROR: Could not create temporary file for ID3 update."
        return 1
    }

    # Preserve the original file's permission bits.
    original_mode=$(stat -f '%Lp' "$file") || {
        echo "ERROR: Could not read original file permissions."
        rm -f "$tagged_file"
        return 1
    }

    local ffmpeg_args=(
        -hide_banner
        -loglevel error
        -y
        -i "$file"
        -map 0
        -c copy
        -map_metadata 0
        -id3v2_version 3
        -metadata "artist=$ARTIST"
        -metadata "title=$final_title"
    )

    if [ -n "$ALBUM" ]; then
        ffmpeg_args+=(-metadata "album=$ALBUM")
    fi

    if [ -n "$RELEASE_DATE" ]; then
        ffmpeg_args+=(-metadata "date=$RELEASE_DATE")
    fi

    if ! ffmpeg "${ffmpeg_args[@]}" -f mp3 "$tagged_file"; then
        echo "ERROR: ffmpeg could not update the ID3 metadata."
        rm -f "$tagged_file"
        return 1
    fi

    if ! chmod "$original_mode" "$tagged_file"; then
        echo "ERROR: Could not preserve original file permissions."
        rm -f "$tagged_file"
        return 1
    fi

    if ! mv -f "$tagged_file" "$file"; then
        echo "ERROR: Could not replace the original file with the tagged file."
        rm -f "$tagged_file"
        return 1
    fi

    return 0
}

# ------------------------------------------------------------
# Overwrite decision
# ------------------------------------------------------------

check_overwrite() {
    local output_path="$1"
    local input_path="$2"

    if [ "$output_path" = "$input_path" ] ||
       [ ! -e "$output_path" ]; then
        return 0
    fi

    if ask_remembered \
        "Destination exists. Overwrite? $output_path" \
        "$REMEMBER_OVERWRITE" \
        "overwrite"; then
        return 0
    fi

    echo "Skipping: existing destination preserved."
    return 1
}

# ------------------------------------------------------------
# Process one MP3
# ------------------------------------------------------------

process_file() {
    local input_path="$1"

    if [ ! -f "$input_path" ]; then
        echo "Skipping missing file: $input_path"
        return 1
    fi

    case "$input_path" in
        *.mp3|*.MP3) ;;
        *)
            echo "Skipping non-MP3: $input_path"
            return 1
            ;;
    esac

    printf '\n[%d/%d] Processing: %s\n' "$FILE_INDEX" "$FILE_TOTAL" "$input_path"

    WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/identify-mp3.XXXXXX") ||
        return 1

    local sample="$WORK_DIR/sample.mp3"
    local audd_response="$WORK_DIR/audd.json"
    local acr_response="$WORK_DIR/acrcloud.json"

    if ! ffmpeg -hide_banner -loglevel error \
        -ss "$SAMPLE_START" \
        -i "$input_path" \
        -t "$SAMPLE_DURATION" \
        -vn -ac 2 -ar 44100 -b:a 128k \
        "$sample" -y; then

        echo "Sample extraction at offset failed; trying from beginning."

        if ! ffmpeg -hide_banner -loglevel error \
            -i "$input_path" \
            -t "$SAMPLE_DURATION" \
            -vn -ac 2 -ar 44100 -b:a 128k \
            "$sample" -y; then

            echo "Could not create audio sample."
            cleanup
            WORK_DIR=""
            return 1
        fi
    fi

    # Reset metadata for each file.
    SERVICE=""
    TITLE=""
    ARTIST=""
    ALBUM=""
    RELEASE_DATE=""
    LANGUAGE=""
    INSTRUMENTAL=""
    SONG_LINK=""

    if ! identify_audd "$sample" "$audd_response"; then
        if ! identify_acrcloud "$sample" "$acr_response"; then
            echo "Neither provider recognized the song. Trying filename parsing..."
            if ! identify_from_filename "$input_path"; then
                echo "No usable filename metadata found. Original file unchanged."
                cleanup
                WORK_DIR=""
                return 1
            fi
        fi
    fi

    echo
    echo "Identification service: $SERVICE"
    echo "Artist: $ARTIST"
    echo "Title:  $TITLE"

    [ -n "$ALBUM" ] && echo "Album: $ALBUM"
    [ -n "$LANGUAGE" ] && echo "Language: $LANGUAGE"
    [ -n "$SONG_LINK" ] && echo "Link: $SONG_LINK"

    # Ask independently whether to rename and update metadata.
    if ! ask_remembered \
        "Rename and update metadata?" \
        "$REMEMBER_RENAME" \
        "rename"; then

        echo "Keeping original filename and metadata."
        cleanup
        WORK_DIR=""
        return 0
    fi

    local directory
    directory=$(dirname "$input_path")

    local clean_artist
    clean_artist=$(safe_filename_part "$ARTIST")

    local clean_title
    clean_title=$(safe_filename_part "$TITLE")

    if [ -z "$clean_artist" ] || [ -z "$clean_title" ]; then
        echo "Invalid filename metadata. Skipping."
        cleanup
        WORK_DIR=""
        return 1
    fi

    if [ "$SERVICE" = "Filename fallback" ]; then
        clean_title="[m] $clean_title"
    fi

    local output_path="$directory/${clean_artist} - ${clean_title}.mp3"

    # Check overwrite independently.
    if ! check_overwrite "$output_path" "$input_path"; then
        cleanup
        WORK_DIR=""
        return 1
    fi

    # Update metadata only after the rename/update decision.
    if ! write_tags "$input_path"; then
        echo "Metadata update failed."
        cleanup
        WORK_DIR=""
        return 1
    fi

    if [ "$output_path" != "$input_path" ]; then

        # Remove destination only when overwrite was authorized.
        if [ -e "$output_path" ]; then
            rm -f "$output_path" || {
                echo "Could not remove existing destination."
                cleanup
                WORK_DIR=""
                return 1
            }
        fi

        if mv "$input_path" "$output_path"; then
            echo "Renamed to: $output_path"
        else
            echo "Rename failed. Original file remains if mv failed."
            cleanup
            WORK_DIR=""
            return 1
        fi
    else
        echo "Filename already matches identified metadata."
    fi

    echo "Finished: $output_path"

    cleanup
    WORK_DIR=""

    return 0
}

# ------------------------------------------------------------
# Main
# ------------------------------------------------------------

main() {
    check_dependencies

    local files=()

    while [ "$#" -gt 0 ]; do
        case "$1" in
            -h|--help)
                usage
                exit 0
                ;;

            -y|--yes)
                YES=1
                shift
                ;;

            -o|--overwrite)
                REMEMBER_OVERWRITE="yes"
                shift
                ;;

            --no-overwrite)
                REMEMBER_OVERWRITE="no"
                shift
                ;;

            --rename)
                REMEMBER_RENAME="yes"
                shift
                ;;

            --no-rename)
                REMEMBER_RENAME="no"
                shift
                ;;

            --)
                shift
                while [ "$#" -gt 0 ]; do
                    files+=("$1")
                    shift
                done
                ;;

            -*)
                die "Unknown option: $1"
                ;;

            *)
                files+=("$1")
                shift
                ;;
        esac
    done

    if [ "${#files[@]}" -eq 0 ]; then
        usage
        exit 1
    fi

    if [ -z "${AUDD_API_TOKEN:-}" ] &&
       { [ -z "${ACRCLOUD_HOST:-}" ] ||
         [ -z "${ACRCLOUD_ACCESS_KEY:-}" ] ||
         [ -z "${ACRCLOUD_ACCESS_SECRET:-}" ]; }; then
        die "Configure AudD credentials, ACRCloud credentials, or both."
    fi

    local file

    FILE_TOTAL=${#files[@]}
    FILE_INDEX=0

    printf 'Found %d file(s) to check.\n' "$FILE_TOTAL"

    for file in "${files[@]}"; do
        FILE_INDEX=$((FILE_INDEX + 1))
        process_file "$file"
    done

    printf '\nCompleted. Checked %d of %d file(s).\n' "$FILE_INDEX" "$FILE_TOTAL"
}

main "$@"
