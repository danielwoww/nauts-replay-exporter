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
| `custom` | 6 | the contents of `customCommand.txt` (**hung in testing — use `nvenc` / `--encoder-flags` instead**) |
| `nvenc` (exporter) | 3 | the x264-high slot with its flags replaced by the exporter DLL (default: `-vcodec h264_nvenc -preset p4 -rc vbr -cq 21 -b:v 0 -pix_fmt yuv420p`) |

MPEG-1 options always use `ffmpeg-lgpl`; x264 and custom use `ffmpeg-gpl`. The game only offers x264 if
running **`Data\ReplayEncoder\ffmpeg-gpl\ffmpeg -version`** (note: `ffmpeg`, not `ffmpeg_windows`)
prints `--enable-libx264`; otherwise it shows "This encoder is unavailable. Want to download it now?".

## Replacing ffmpeg (what `ffmpeg install` does)

```text
python -m nautsexport ffmpeg download                                     # gyan.dev "essentials" build
python -m nautsexport ffmpeg install --ffmpeg C:\tools\ffmpeg\bin\ffmpeg.exe   # or your own ffmpeg
```

`ffmpeg download` fetches the build (~100 MB) and installs it. `ffmpeg install`:

1. copies your ffmpeg to `ffmpeg-gpl\ffmpeg_windows.exe`;
2. creates `ffmpeg-gpl\ffmpeg.exe` as a hard link to it (for the availability check).

By hand: do exactly those two steps. Use a static "full" build (e.g. gyan.dev's `ffmpeg-release-full`,
or `winget install Gyan.FFmpeg`), so there are no extra DLLs to copy. `python -m nautsexport ffmpeg status`
shows what the game will find; `ffmpeg remove` deletes both files again.

## Native NVENC (default) and your own encoder flags

The game's x264 options run `ffmpeg-gpl\ffmpeg` and write `.mp4`. The exporter DLL can replace the flags
of the *x264 high* slot in memory (the `encoder` job directive), so the game encodes straight to H.264 on
the GPU and no re-encode is needed:

```text
python -m nautsexport export clips.json                          # --quality nvenc is the default
python -m nautsexport export clips.json --cq 18                   # higher quality
python -m nautsexport export clips.json --encoder-flags "-vcodec hevc_nvenc -preset p5 -cq 24 -pix_fmt yuv420p"
python -m nautsexport export clips.json --encoder-flags "-vcodec h264_amf -quality quality -rc cqp -qp_i 20 -qp_p 22"
```

Notes:
* the flags replace only the `-vcodec ...` part; input options (`-r 60 -pix_fmt bgra -s WxH -f rawvideo -i -`)
  and the output name are fixed; the audio goes through the game's own pipeline and is muxed in;
* needs `ffmpeg install` (a full ffmpeg in `ffmpeg-gpl`);
* `h264_nvenc`/`hevc_nvenc` (NVIDIA), `h264_amf` (AMD) or `h264_qsv` (Intel) keep the CPU free;
* the in-game *custom* option (`customCommand.txt`, `ffmpeg custom --flags ...`) hung before the encoder
  started in testing; prefer `--encoder-flags`.

## Conversion after export

`export --convert auto` (default) re-encodes only MPEG-1 output (from the `mpeg-*` qualities) to H.264 MP4
with the ffmpeg on your PATH (NVENC, below-normal priority, `--crf` for the quality); MP4 output from
`nvenc`/`x264-*` is kept as-is. Force it with `--convert nvenc|x264|none`.
