# Demo video: restyled written cards (2026-12-04)

The owner authorized editing the demo video's opening card, interstitial written cards and closing cards (instruction of 2026-12-04, "Task 2"). The original recording's card headings were nearly black on a navy background. This change restyles **only the six written cards**. Every application frame of the recording is kept in place, and the original MP4 is unchanged.

## Files

| File | SHA-256 | Size | Duration | Video |
|---|---|---|---|---|
| `capstone/submission/demo/cii_capstone_demo.mp4` (original, unchanged; the backup) | `9ec4c6dd3c6c454fbe9914a2f24702e5bcdab588e2ee7dbdd32ffe0fcddf74af` | 22,922,381 bytes | 575.1 s (9 min 35 s), 17,253 frames | H.264 High, 1920×1080, 30 fps, yuv420p, BT.601, CRF 20 |
| `capstone/submission/demo/cii_capstone_demo_final.mp4` (**presentation copy**) | `e43cc6d4ffcf634019c284f924e88f91234d6049bfc441e6ac69e66efc557f62` | 22,628,644 bytes | 575.1 s (9 min 35 s), 17,253 frames | H.264 High, 1920×1080, 30 fps, yuv420p, BT.601, CRF 20, `+faststart` |

**Audio:** neither file has an audio track. The original recording was made without sound; no track was added. The video carries its explanations as on-screen captions and cards.

The original was also copied to a scratch backup before any processing, and its SHA-256 was checked (`9ec4c6dd…cf74af`). The in-repository original has the same hash after the work.

## Card segments, measured on the original

Each boundary was measured frame by frame:
* the mean brightness of a region above the bottom captions (cards are dark, application pages are light);
* for two consecutive cards on the same background, the largest frame-to-frame difference.

| Card | Original frames (inclusive) | Time (s) | Content (unchanged) |
|---|---|---|---|
| 1. Title | 0–476 | 0.000–15.900 | IIT Kharagpur · Capstone project · Track B; "Chemical Industries Intelligence (CII)" |
| (page shows between cards) | 477–479 | 15.900–16.000 | 3 frames, covered by the cards' crossfade |
| 2. The problem | 480–1136 | 16.000–37.900 | |
| 3. How it works | 1137–1793 | 37.900–59.800 | |
| application demonstration | 1794–15458 | 59.800–515.300 | **unchanged in content and timing** |
| 4. Evaluation: actual results | 15459–16115 | 515.300–537.200 | includes "6,725 tests pass", true at recording time; not changed |
| (page shows between cards) | 16116–16118 | 537.200–537.300 | 3 frames, covered by the cards' crossfade |
| 5. Responsible AI and limitations | 16119–16775 | 537.300–559.200 | |
| 6. Conclusion | 16776–17252 | 559.200–575.100 | the end |

A frame of each original card was extracted and compared with `record_demo.js`: the visible text matches the script's card text exactly. The new cards are rendered from that same text.

## What changed

1. **Source first.** In `capstone/submission/demo/record_demo.js`, the `#cii-demo-card` CSS is the new style:
   * a deep violet-navy gradient `#0b1026 → #1a1650 → #2b1b6b`, with soft violet and blue radial accents;
   * white headings: 72 px title, 52 px section headings;
   * a light-lavender kicker (`#c4b5fd`) with a thin violet-to-blue accent rule;
   * body text `#e4e6f5` at 28–29 px with a line height of 1.5;
   * 25 px tables;
   * one 1,360 px left-aligned column;
   * a 0.5 s fade-in for future recordings.

   Card text is unchanged.
2. **`capstone/submission/demo/restyle_cards.js`** reads the card text and CSS from `record_demo.js`, the single source, and renders the six cards as 1920×1080 PNGs with Playwright. It fails if a card's content leaves a 40 px safe margin. All six were inside it: content spans y 232–868 px at most.
3. **`capstone/submission/demo/restyle_video.sh`** overlays the PNGs on the original, only over the card segments above. Transitions:
   * each later card fades in over 0.4 s (12 frames) on top of the previous, opaque card, and reaches full opacity on the frame where the original card changed;
   * card 3 fades out over 0.5 s (15 frames, 1794–1808) on top of the first application frames;
   * card 4 fades in over 0.5 s (15 frames, 15444–15458) on top of the last application frames before it.

   So no frame of an old low-contrast card is visible, and the first frame is the new title card. Encoded with libx264, `-preset fast -crf 20`, the original's CRF.

Commands, run from the repository root:

```bash
node capstone/submission/demo/restyle_cards.js <scratch>/cards
bash capstone/submission/demo/restyle_video.sh capstone/submission/demo/cii_capstone_demo.mp4 <scratch>/cards capstone/submission/demo/cii_capstone_demo_final.mp4
```

## Verification

| Check | Result |
|---|---|
| Stream properties (`ffprobe`) | h264 High, 1920×1080, 30/1 fps, yuv420p, bt470bg; **17,253 frames, 575.100 s**, both equal to the original; one video stream, no audio stream (as in the original) |
| Full decode (`ffmpeg -v error -i … -f null -`) | exit 0, **0 errors** |
| Black frames (`blackdetect=d=0.1:pix_th=0.10`) | **0** events |
| Application footage vs original (frames 1815–15439, outside every fade) | **SSIM 0.99794** (Y 0.99801); **PSNR 51.24 dB** average (Y 50.06 dB, minimum 44.59 dB). Re-encoding differences only; content and timing are identical. |
| Card layout | `restyle_cards.js`: 6 of 6 cards inside the safe area, no clipped element |
| Visual inspection | Contact sheet `contact_sheet.png`, 16 frames: first frame, each card, each crossfade, the covered between-card frames 478 and 16117, the fade out of card 3 (1800), footage (1830), the fade into card 4 (15452), last frame (17252). Plus one full frame per card (`card1_frame240.png` … `card6_frame17000.png`). All were looked at: white headings, readable body text, no clipping or overlap, no old card visible, transitions clean. |
| Original unchanged | `cii_capstone_demo.mp4` SHA-256 still `9ec4c6dd…cf74af` |

## Not verified

* Playback was checked by a full decode and by the extracted frames. Nobody has watched it end to end in a desktop player.
* During each 0.4 s crossfade, the two cards' text overlaps for a few frames, as in any crossfade (frames 474 and 1131 on the contact sheet). This is intentional and brief.
