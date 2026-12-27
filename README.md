# Clearframe

Clearframe removes visible watermarks from images and videos on your computer. Compare the repair with the original, then save a full-resolution PNG or an MP4. Only edit files you have permission to modify.

![Clearframe with two sample videos and a sample image](clearframe.png)

## Run locally

Use Python 3.12. For video processing, install FFmpeg with `ffprobe` and the `libx264` encoder. Both `ffmpeg` and `ffprobe` must be on your PATH.

```sh
git clone https://github.com/harshusinghumri/Clearframe.git
cd Clearframe
python -m pip install --target lib -r requirements.txt
python download_model.py
python app.py
```

The one-time model setup downloads [LaMa](https://huggingface.co/Carve/LaMa-ONNX) from Hugging Face (208 MB) and verifies its SHA-256 checksum. Run it again if the download was interrupted. For offline installation, copy the verified `lama.onnx` next to `app.py`. Video cleanup does not require the model. See [third-party credits](THIRD-PARTY.txt).

On Windows you can also double-click **Start Clearframe.cmd** after installing the dependencies. If your system uses `python3`, substitute it for `python` in the commands above.

The server opens a browser tab, usually at [127.0.0.1:27812](http://127.0.0.1:27812/). If Windows reserves that port or another app uses it, Clearframe picks an available port and remembers it. Rerun the launcher to reopen the running instance, or use the address printed in the terminal. Run `python app.py --no-browser` to start without opening a tab. Press Ctrl+C in the server terminal to stop.

## Clean an image

1. Choose a JPG, PNG or WebP, or click the balloon image. **Auto** checks all four corners for Gemini sparkles and preserves visible detail where possible. Uncheck any false detections.
2. If a sparkle leaves an outline, choose **Rebuild**. Clearframe uses local LaMa reconstruction for complex marks, including overlapping logos. The first repair can take several seconds.
3. Use **Brush** or **Box** for another logo. For lettering, enable **Target text only** with the box tool. Refine the selection with **Eraser** or **Undo**.
4. Zoom in and compare **Before** and **After**. Choose **Download image** to save an 8-bit PNG with the original dimensions and transparency. Orientation is applied and EXIF metadata is omitted.

Still images can be up to 100 MB, 32 megapixels and 16,384 pixels per side. Animated images are unsupported. Reconstruction estimates hidden detail and may differ from the original.

## Clean a video

1. Choose a video, or try a six-second sample. The mountain lake and balloon clips have a moving sparkle. The sunset coast clip has a fixed text logo.
2. Clearframe scans eight frames and proposes areas to clean. Scrub the timeline, switch between **Before** and **After**, and use **Inspect** to check details.
3. Remove incorrect selections with **×**. Use **Draw an area** for missed stationary logos. Manual selections apply throughout the clip.
4. Click **Export clean video** and then **Download MP4**. Save the result before choosing **New video**, which discards the current session.

## How video cleanup works

- **Gemini sparkles** — OpenCV searches the lower right of each frame at several scales, estimates the position and opacity of the sparkle, and reverses the white overlay where possible.
- **Fixed logos** — The scan looks for persistent high-contrast edges in the corners. Clearframe tries to recover hidden pixels from aligned views in other frames and fills remaining gaps with OpenCV inpainting.
- **Export** — FFmpeg encodes H.264 using NVIDIA NVENC when available on compatible frame sizes, with libx264 for CPU encoding. Compatible audio streams are copied. Other audio is encoded as AAC.

## Limits and privacy

This is a local desktop tool with a browser interface. Keep it bound to the loopback address and use trusted input files. Temporary copies and exports are stored in `.sessions/`. The running server clears inactive sessions after about two hours. Allow enough disk space for both the input copy and the export.

Faint marks and moving logos other than the supported sparkle can be missed. Large opaque areas can look soft because the original detail is hidden. Check several frames before exporting.

Output is 8-bit SDR with even frame dimensions. Variable frame rates are converted to a constant average rate. Convert HDR footage to SDR first. Subtitles and chapters are not included.
