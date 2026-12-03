#!/usr/bin/env bash
# Place the restyled written cards (restyle_cards.js) over the original recording's card segments only.
#
#   bash capstone/submission/demo/restyle_video.sh <original.mp4> <cards-dir> <out.mp4>
#
# Every application frame of the original is kept, in place: the output has the same frame count, frame rate and
# timing. The cards cover exactly the original card segments, measured frame by frame on the original
# (docs/verification/final_execution_20261203/video_restyle/VIDEO_RESTYLE_EVIDENCE.md):
#   card 1 frames 0-476, card 2 480-1136, card 3 1137-1793 (application from frame 1794),
#   card 4 15459-16115, card 5 16119-16775, card 6 16776-17252 (the end). Frames 477-479 and 16116-16118 are
#   the page showing for an instant between two cards; the cards cover them.
# Transitions: each later card fades in over 0.4 s on top of the previous (opaque) card, reaching full opacity on
# the frame where the original card changed; the last opening card fades out over 0.5 s on top of the first
# application frames; the first closing card fades in over 0.5 s on top of the last application frames before it.
# The original has no audio track, so neither does the output.
set -euo pipefail
IN=$1; CARDS=$2; OUT=$3

# start frame, end frame (exclusive), fade-in frames, fade-out start (local frame, or -1), fade-out frames
spec=(
  "0 480 0 -1 0"
  "468 1137 12 -1 0"
  "1125 1809 12 669 15"
  "15444 16119 15 -1 0"
  "16107 16776 12 -1 0"
  "16764 17253 12 -1 0"
)

inputs=(); filter=""; prev="0:v"
for i in "${!spec[@]}"; do
  read -r start end fin fout_s fout_n <<<"${spec[$i]}"
  n=$((end - start)); k=$((i + 1))
  inputs+=(-loop 1 -framerate 30 -i "$CARDS/card$k.png")
  f="[$k:v]trim=end_frame=$n,format=rgba"
  [ "$fin" -gt 0 ] && f="$f,fade=t=in:s=0:n=$fin:alpha=1"
  [ "$fout_s" -ge 0 ] && f="$f,fade=t=out:s=$fout_s:n=$fout_n:alpha=1"
  f="$f,setpts=PTS-STARTPTS+$start/(30*TB)[c$k]"
  filter="$filter$f;[$prev][c$k]overlay=eof_action=pass:format=yuv420[v$k];"
  prev="v$k"
done
filter="${filter%;}"

ffmpeg -v error -y -i "$IN" "${inputs[@]}" -filter_complex "$filter" -map "[$prev]" -an \
  -c:v libx264 -preset fast -crf 20 -pix_fmt yuv420p -r 30 -colorspace bt470bg -color_range tv \
  -movflags +faststart "$OUT"
