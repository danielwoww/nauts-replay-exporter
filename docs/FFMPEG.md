# ffmpeg and the in-game encoder

## How the game uses ffmpeg

Everything lives in `<game>\Data\ReplayEncoder\`:

```text
ffmpeg-gpl\ffmpeg_windows.exe     used if it exists (empty in a fresh install)
ffmpeg-lgpl\ffmpeg_windows.exe    shipped with the game: a 2015 build that can only do MPEG-1
customCommand.txt                 optional: encoder flags for the "custom" codec
```

The encoder options map to these flags (the game appends them after `-i -`):

| `--quality` | codec # | flags |
|---|---|---|
| `mpeg-optimal` | 0 | `-vcodec mpeg1video -qscale 4 -bufsize 500KB -maxrate 5000KB` |
| `mpeg-high` | 1 | `-vcodec mpeg1video -qscale 3 -bufsize 500KB -maxrate 5000KB` |
| `mpeg-low` | 2 | `-vcodec mpeg1video -qscale 10` |
| `x264-high` | 3 | `-vcodec libx264 -preset veryfast -y -crf 15 -pix_fmt yuv420p` (→ `.mp4`) |
| `x264-average` | 4 | `-vcodec libx264 -preset veryfast -y -crf 25 -pix_fmt yuv420p` (→ `.mp4`) |
| `custom` | 6 | the contents of `customCommand.txt` |

MPEG-1 options always use `ffmpeg-lgpl`; x264 and custom use `ffmpeg-gpl`. The game only offers x264 if
running **`Data\ReplayEncoder\ffmpeg-gpl\ffmpeg -version`** (note: `ffmpeg`, not `ffmpeg_windows`)
prints `--enable-libx264`; otherwise it shows "This encoder is unavailable. Want to download it now?".

## Replacing ffmpeg (what `ffmpeg install` does)

```text
python -m nautsexport ffmpeg install --ffmpeg C:\tools\ffmpeg\bin\ffmpeg.exe
```

1. copies your ffmpeg to `ffmpeg-gpl\ffmpeg_windows.exe`;
2. creates `ffmpeg-gpl\ffmpeg.exe` as a hard link to it (for the availability check).

By hand: do exactly those two steps. Use a static "full" build (e.g. gyan.dev's `ffmpeg-release-full`,
or `winget install Gyan.FFmpeg`), so there are no extra DLLs to copy. `python -m nautsexport ffmpeg status`
shows what the game will find; `ffmpeg remove` deletes both files again.

## Custom encoder flags

```text
python -m nautsexport ffmpeg custom --flags "-vcodec h264_nvenc -preset p5 -cq 19 -pix_fmt yuv420p"
python -m nautsexport export clips.json --quality custom
python -m nautsexport ffmpeg custom            # remove customCommand.txt again
```

Notes:
* the flags replace only the `-vcodec ...` part; input options and output name are fixed;
* the in-game custom option takes a different code path when it picks the output container — test a
  clip before a big run;
* `h264_nvenc` (NVIDIA), `hevc_nvenc`, `h264_amf` (AMD) or `h264_qsv` (Intel) keep the CPU free.

## Conversion after export

Independent of the in-game encoder, `export --convert nvenc|x264|none` re-encodes every finished file to
H.264 MP4 with the ffmpeg on your PATH (NVENC by default, at below-normal priority, `--crf` controls the
quality). Use `--convert none` together with `--quality x264-high` or a custom NVENC command if you want
the game's output file as-is.
