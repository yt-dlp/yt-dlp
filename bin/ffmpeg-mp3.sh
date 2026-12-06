#!/bin/bash

# Check if an input file was provided
if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <input-opus-file>"
    exit 1
fi

INPUT_FILE=$1
OUTPUT_FILE="${INPUT_FILE%.opus}.mp3"

# Check if the input file exists
if [ ! -f "$INPUT_FILE" ]; then
    echo "File not found: $INPUT_FILE"
    exit 1
fi

# Convert Opus to MP3
ffmpeg -i "$INPUT_FILE" -codec:a libmp3lame -q:a 0 "$OUTPUT_FILE"

echo "Conversion complete: $OUTPUT_FILE"


# Prompt user to delete the original opus file
read -p "Do you want to move the original Opus file to the Trash? (Y/n) " answer

if [[ $answer =~ ^([nN][oO]|[nN])$ ]]; then
    echo "Original file retained: $INPUT_FILE"
else
    # Correct the path for AppleScript
    ABSOLUTE_PATH=$(grealpath "$INPUT_FILE")
    osascript -e "tell application \"Finder\" to delete POSIX file \"$ABSOLUTE_PATH\""
    echo "Moved to Trash: $INPUT_FILE"
fi

