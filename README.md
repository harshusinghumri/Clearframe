# Clearframe

Clearframe is a local web app for removing visible watermarks from videos you have permission to edit. Drop in a clip, compare the original and repaired frames, then export an MP4. Your video stays on your computer.

![Clearframe showing the video drop area and three included sample clips](clearframe.png)

## Run locally

Use Python 3.12 and an FFmpeg installation that includes `ffprobe` and the `libx264` encoder. Both `ffmpeg` and `ffprobe` must be on your PATH.

```sh
git clone https://github.com/harshusinghumri/Clearframe.git
cd Clearframe
python -m pip install --target lib -r requirements.txt
python app.py
```

On Windows you can also double-click **Start Clearframe.cmd** after installing the dependencies. If your system uses `python3`, substitute it for `python` in the commands above.

The server opens a browser tab, usually at [127.0.0.1:51748](http://127.0.0.1:51748/). If that port is busy, use the address printed in the terminal. Run `python app.py --no-browser` to start without opening a tab. Press Ctrl+C in the server terminal to stop.

## Try a cleanup

1. Choose a video, or try a six-second sample. The mountain lake and balloon clips have a moving sparkle. The sunset coast clip has a fixed text logo.
2. Clearframe scans eight frames and proposes areas to clean. Scrub the timeline, switch between **Before** and **After**, and use **Inspect** to check details.
3. Remove incorrect selections with **×**. Use **Draw an area** for missed stationary logos. Manual selections apply throughout the clip.
4. Click **Export clean video** and then **Download MP4**. Save the result before choosing **New video**, which discards the current session.

## How it works

- **Gemini sparkles** — OpenCV searches the lower right of each frame at several scales, estimates the position and opacity of the sparkle, and reverses the white overlay where possible.
- **Fixed logos** — The scan looks for persistent high-contrast edges in the corners. Clearframe tries to recover hidden pixels from aligned views in other frames and fills remaining gaps with OpenCV inpainting.
- **Export** — FFmpeg encodes H.264 using NVIDIA NVENC when available on compatible frame sizes, with libx264 for CPU encoding. Compatible audio streams are copied. Other audio is encoded as AAC.

## Limits and privacy

This is a local desktop tool with a browser interface. Keep it bound to the loopback address and use trusted input files. Temporary copies and exports are stored in `.sessions/`. The running server clears inactive sessions after about two hours. Allow enough disk space for both the input copy and the export.

Faint marks and moving logos other than the supported sparkle can be missed. Large opaque areas can look soft because the original detail is hidden. Check several frames before exporting.

Output is 8-bit SDR with even frame dimensions. Variable frame rates are converted to a constant average rate. Convert HDR footage to SDR first. Subtitles and chapters are not included.
