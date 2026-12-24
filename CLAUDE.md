# waglis-frame ("Wagli's Frame")

Local folder: `~/Development/waglis-frame` (moved from `~/inky-frame` on 2026-12-20). **Live URL: https://frame.wagli.workers.dev** (since 2026-12-20: Worker renamed to `frame`, account workers.dev subdomain changed to `wagli` by the user in the dashboard; the old `inky-frame` Worker and URL are deleted). **GitHub (public):** https://github.com/bjoern555/waglis-frame. This repo commits with the GitHub noreply email (local git config), so the private email stays hidden; secrets (`pi/frame.env`, `worker/.dev.vars`) are gitignored. Still named `inky-frame` on purpose: the D1 database, the Pi hostname `inky-frame.local`, the Pi folder `~/inky-frame` and the service `inky-frame`.

A digital photo frame on an E-Ink display. Friends upload photos and the frame shows them.

## Hardware & target system

- **Board:** Raspberry Pi Zero 2 W
- **OS:** Raspberry Pi OS Lite (Trixie, 64-bit)
- **Access:** `ssh bjoern@inky-frame.local` (key-based, no password)
- **Display:** Pimoroni Inky Impression 13.3" **Spectra 6**
  - Resolution 1600×1200 (4:3)
  - 6-colour palette (black, white, red, yellow, green, blue)
  - A full refresh is slow (tens of seconds), so don't refresh more often than needed
- **Python env on the Pi:** venv at `~/.virtualenvs/pimoroni` with the Pimoroni `inky` library installed
  - Run scripts with: `~/.virtualenvs/pimoroni/bin/python <script>`
- **Reference examples:** `~/inky/examples/spectra6` on the Pi. `image.py` there works and is the reference for driving the display.

## Workflow

- Develop **locally on the Mac** in this folder.
- Deploy to the Pi with `rsync`/`scp`, e.g.:
  ```sh
  ./deploy-pi.sh   # rsyncs pi/ to ~/inky-frame/ on the Pi
  ```
- Run and test commands on the Pi over SSH, e.g.:
  ```sh
  ssh bjoern@inky-frame.local '~/.virtualenvs/pimoroni/bin/python ~/inky-frame/<script>.py <args>'
  ```
- The Pi Zero 2 W has little RAM and CPU, so keep image processing lean (Pillow and numpy are fine).

## Roadmap

### Step 1: display script (done: `pi/show_image.py`)
Usage: `show_image.py photo.jpg [--portrait] [--saturation 1.4] [--contrast 1.2] [--preview out.png]`.
Pillow isn't installed on the Mac, so test on the Pi with `--preview`. Processing takes about 6 s; a display refresh takes about 30 s.

A Python script on the Pi that:
1. Loads an image and fixes its EXIF orientation.
2. **Crops it to 4:3** (center crop, no distortion), then resizes it to 1600×1200.
3. **Optimizes it for Spectra 6 E-Ink**: boosts contrast and saturation (and possibly brightness or sharpness) so it holds up after dithering to 6 colours.
4. Shows it on the display through the `inky` library (based on `image.py`).

### Colour handling
- The panel only has 6 inks (black, white, yellow, red, blue, green). Everything else comes from dithering.
- We **dither ourselves** (`show_image.dither`, Floyd–Steinberg in RGB) against `MEASURED_INKS`, which were sampled from a photo of the panel, then pass the driver a "P" image with the ideal colours so it doesn't dither again. The driver's built-in palette (`saturation=0.5`) made violet look light blue and turned light colours white.
- Real inks: blue is fairly bright; green is dark and greyish; red is brick red; yellow is bright. Green was measured from 2 photos, and the first reading was too dark.
- Gamut mapping (3D LUT that moves colours into the inks' range before dithering) was tried with several lightness weights and rejected (2026-12-18): it fixes cyan and pink, but turns greens yellow/olive.
- `pi/test_pattern.py` shows the inks, hue/pastel sweeps, a grey ramp and named test colours. `--preview` saves a simulation.
- Tried dithering in Lab space: cyan/pink/violet got better, but greens became yellow/white and red became orange, so it was rejected (2026-12-18).
- Known limitations: violet and cyan are outside the panel's colour range and come out as solid blue.

### Text overlay (experiment, `pi/text_overlay.py`)
- Text is drawn **after** dithering, as pure black/white ink, so it stays crisp.
- Fonts in `pi/fonts/` (OFL): `Inter.ttf` (sans, bold), `PlaywriteDELA.ttf` (cursive, closest to the Swiss Schnürlischrift; Playwrite has no CH variant), plus a built-in 5×7 **dot-matrix** font (`_G` table, round dots, ÄÖÜ supported).
- Colour is chosen automatically from the photo's brightness under each letter (cursive: per word, to keep the joins). Best result: **per letter + 3 px outline** in the opposite colour. Per-line colouring failed on mixed backgrounds.
- Cursive joins need Pillow's raqm layout, which needs the system package **`libfribidi0`** on the Pi (`sudo apt install libfribidi0`). Without it, letters such as "s c" don't connect.
- Per-glyph masks are small cut-outs. Full-canvas masks took 27 s or more on the Pi; now the whole demo takes about 6 s.

### Step 2: upload, queue, rotation (live since 2026-12-18)
- **All user-facing text is in Swiss German** (upload page and the Worker's error messages). Keep new UI text in Swiss German too.
- **Live:** https://frame.wagli.workers.dev (service `inky-frame` running on the Pi since 2026-12-18).
- `worker/`: Cloudflare Worker (`src/index.js`, page in `src/page.html`) with **Workers KV** binding `STORE` (namespace id in `wrangler.jsonc`).
  - KV instead of R2: R2 needs a credit card on the account, and the user chose not to add one. KV free tier: 1 GB, 1k writes/day, eventually consistent (~60 s).
  - **D1** database `inky-frame` (binding `DB`, schema in `worker/migrations/`) holds `images` (id → KV key + thumbnail key), `queue` (image_id, pos), `plans` (image_id, date, yearly) and `state` (`current` JSON, `last_rotation`). KV only stores the image bytes: `images/<id>.jpg` (1600×1200) and `thumbs/<id>.jpg` (400×300, made in the browser).
  - **Login:** the page first asks for the password (`UPLOAD_PASSWORD`). `/api/login` sets an HttpOnly cookie (HMAC of a label, keyed with the password; changing the password logs everyone out). After login everything is allowed; there's no admin, and deleting asks for confirmation.
  - **Upload modes:** `queue` = front of the queue (shown next night; limit **100**, upload refused when full); `now` = shown immediately, **not** added to the queue; `date` = planned for a date, optionally **yearly**, never added to the queue. Only one plan per date (the page asks "ersetze?"). A plan for today is shown right away.
  - **Rotation:** cron `5 * * * *`. `rotateIfDue()` runs once per Zurich day at/after 3:00: today's plan (one-off plans are deleted afterwards), else the queue's first photo, which then moves to the end. Empty queue → keep the current photo.
  - **Garbage collection:** images not in the queue, not planned and not current are deleted (KV + DB).
  - Page APIs (cookie): `/api/state`, `/api/upload`, `PUT /api/queue`, `/api/show`, `DELETE /api/queue/<id>`, `DELETE /api/plans/<id>`, `/img/<id>[?thumb=1]`. Pi APIs (Bearer `FRAME_TOKEN`), unchanged: `/api/latest` → `{key}` of the current image, `/api/image/<key>`.
  - **UI ("Wagli's Frame", since 2026-12-18):** white wall, no dark mode. **Typewriter style on all pages** (user's choice): font "American Typewriter" (iOS/macOS) with fallback Courier Prime (`worker/src/fonts/`, OFL, served at `/fonts/typewriter.ttf`, Wrangler `Data` rule for `*.ttf`); all text black (only errors and the delete confirm stay red); square corners everywhere; primary buttons solid black with white text, other buttons white with a thin black border; delete is "✕". The theme is the last block of the `<style>` in page.html. Views via the URL hash: login, **wall** (home, `""`), upload (`#ufelade`), queue (`#warteschlange`), so the back gesture works.
    - The **wall** shows the current photo in a frame (no nail or cord, and no "tap the photo" hint, at the user's request). Tap → upload, with the photo picker opening right away. Below it, the 2 next nightly changes as small frames, labelled only "Morn" and "Übermorn" (user's choice; no heading, no "planet" tag), computed server-side in `state().upcoming` with the same logic as `rotate()`. Tap → queue page.
    - **E-Ink look:** all wall frames are rendered in the browser like the Pi does it (autocontrast 0.5 %, contrast ×1.2, colour ×1.4, Floyd–Steinberg to `MEASURED_INKS`). **Keep `INKS` in page.html in sync with `MEASURED_INKS` in pi/show_image.py.**
    - The **login** is the same wall with an empty frame ("Hoi!") and a password plaque. A tiny "add to home screen" hint (iOS/other wording) is shown only on the login page and only when not opened as an app.
    - PWA: `/manifest.webmanifest`, icons `/icon-192.png`, `/icon-512.png`, `/apple-touch-icon.png`, `/favicon.png` (from `worker/src/icons/`, a black "W" in Courier Prime Bold on white, Hinge-style, rendered with Pillow on the Pi). Wrangler rule `Data` for `*.png`. Home-screen apps on iOS have their own cookies, so you log in once inside the app.
    - After "Schicke": back to the wall with the success message (or to the queue page if you came from its "+" buttons).
  - Local test: `npx wrangler d1 migrations apply inky-frame --local`, `npx wrangler dev --test-scheduled`, trigger the rotation via `curl 'localhost:8787/__scheduled?cron=5+*+*+*+*'`. The UI is tested in headless Chrome over CDP. **Note: the Bash tool runs zsh**, so `set -- $VAR` doesn't word-split; use `bash <<'EOF'` for such scripts.
  - **Editor on the upload page:** drag to move, pinch/wheel/slider to zoom, 90° rotate buttons, a straighten slider (±20°), and a "Zrugsetze" (reset) button. A ✕ on the photo removes it (back to the picker; its pointerdown stops propagation so the stage drag doesn't swallow the click). The upload options and the "Schicke" button only appear once a photo is chosen. After sending, the upload tab resets (empty picker, mode "queue") and shows the success message. Confirmations use our own `<dialog id="ask">` via `ask(text, okLabel, danger)`. Don't use the browser's `confirm()`: on iPhone it shows the domain and "OK/Abbrechen" in standard German. The photo **always covers the whole frame**: `constrain()` clamps zoom and offset (with tilt it zooms in automatically) and keeps a 1 px margin. There's no "fit with white bars", at the user's request. The browser renders exactly what's shown into a **1600×1200 JPEG**, so the Pi's crop is a no-op for new uploads. The editor is fixed at 4:3 landscape; it would need a 3:4 mode if the frame is ever mounted upright (`PORTRAIT=1`).
  - **Online light:** every `/api/latest` poll writes `state.frame_seen` (D1; ~1440 writes/day, fine for D1 but would exceed KV's 1k/day). `state().frame` = `{seen, online}` (online = seen within 3 min). The wall shows a retro LED on the main frame's lower bezel, green/red, no text (aria-label only); it refreshes every 60 s and when the tab becomes visible.
  - **"⤮ Mische"** on the queue page (shown from 2 photos): after asking, shuffles the queue once in the browser (Fisher–Yates) and saves it via `PUT /api/queue`. The rotation itself stays in fixed order.
  - **Several photos at once** (picker has `multiple`): up to 20; each is centre-cropped like the editor's start view (`autoCrop`) and shown in a grid with ✕. Tapping a preview opens the normal editor for that photo (`editItem`); "Fertig" saves its view (tile gets a ✓), and ✕ in the editor drops that photo. Then and only "I d Warteschlange" is offered. Sent one by one through the normal `/api/upload`, in reverse, so they land at the front in the picked order; the free queue slots are checked first. "+ Foto plane" allows only one photo.
  - **Capture date:** the page reads EXIF DateTimeOriginal in the browser (`exifDate`) and sends it as `taken` (column `images.taken`, migration 0002). In the date mode, a button "Am Ufnahmetag (…)" sets the next anniversary + yearly. The wall caption shows "Hüt vor X Jahr ufgnoh" when the current photo's capture day is today. Photos uploaded before 2026-12-19 have no `taken`.
  - Only the cropped 1600×1200 is stored, not the original, so photos in the queue can't be re-cropped later (open idea: also store a ~1 MB original).
  - Editor tested in headless Chrome via CDP (`DOM.setFileInputFiles` + mouse events); pinch is only tested on real phones.
  - Local dev: `cd worker && npx wrangler dev` (secrets in `worker/.dev.vars`). Deploy: `npx wrangler deploy`.
- `pi/`: lives in `~/inky-frame/` on the Pi. `frame_poller.py` polls `/api/latest`, downloads new images and shows them via `show_image.prepare/show`.
  - Config: `~/inky-frame/frame.env` (see `frame.env.example`). State: `~/.local/state/inky-frame/`.
  - Service: `inky-frame.service`, installed to `/etc/systemd/system/`. Logs: `journalctl -u inky-frame -f`.
- **Wi-Fi on the Pi** (NetworkManager, 2.4 GHz only): changing networks needs `sudo nmcli` (user runs it). If the Pi is somewhere it knows no Wi-Fi, use the **hotspot trick**: name the iPhone hotspot like a network the Pi knows (same password, "Maximize Compatibility" on, keep the hotspot page open), connect the Mac to it, then add the new network with `sudo nmcli connection add type wifi ... connection.autoconnect-priority 10`. Watch out: iPhone/Mac keyboards turn `"` into “ ” and they end up inside the name/password; fix with `nmcli connection modify <UUID> ...` and type quotes in Terminal.
- **Display fault (2026-12-24):** after the frame was moved through the cold, the panel stopped answering (every `busy_wait` times out, refresh wait hits 65 s; first only one half updated). Pi, header and board detection are fine. Plan: let it warm up/dry at room temperature, then one test; a healthy refresh takes ~30 s without warnings. If it stays silent → Pimoroni warranty.
- `sudo` on the Pi **asks for a password**, so Claude can't run it over SSH; the user runs sudo commands in their own Pi terminal.
- Deploy the Pi code with `./deploy-pi.sh` (rsync `pi/` → `~/inky-frame/` + restart the service).
- To test the poller against local `wrangler dev`: `ssh -R 8787:localhost:8787 ...` and set `FRAME_URL=http://localhost:8787`.

## Ideas backlog (discussed 2026-12-18, not built yet; the user decides what to build)
Use case: frame hangs in the living room or kitchen and mostly shows a nice photo of "us".
- **Daily rotation at 3:00**: rotation list; upload option "Jetzt zeige" (until next 3:00) vs "In d Rotation". The Worker decides what should be shown (cron, Europe/Zurich); the Pi just displays it. Open: order (fixed/shuffle/shuffle-no-repeat), do new photos go first, late-override rule.
- **Rotation page**: thumbnail grid (thumbnail made in the browser at upload), delete/reorder/show now/pause. Suggested: friends' password (upload only) and admin password (manage). Optional approval inbox. Storage cap (KV 1 GB).
- **Morning info 5–10 am**: date (Swiss German weekday), weather (Open-Meteo, no key), maybe time via partial refresh (`inky.set_region`, see `~/inky/examples/spectra6/partial_refresh_basic.py`; untested on 13.3"). Layout: strip over the photo or a separate morning screen. Extras: birthdays, waste collection, public transport (transport.opendata.ch).
- **Hardware buttons A–D work** (tested 2026-12-18 with `pi/button_test.py`): BCM GPIO A=5, B=6, **C=25** (13.3" model, not 16), D=24; pull-up, falling edge, 30 ms debounce, no bouncing seen.
- **Other ideas**: use buttons A–D for next/previous/back to rotation/info, small caption from the uploader (uses `text_overlay.py`), "Hüt vor X Jahr" via capture date, special days with a pinned photo, no refreshes at night, "currently on the frame" + online status on the page, E-Ink preview in the editor, Telegram bot or email-to-frame for uploads.
