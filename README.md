# Wagli's Frame

A digital photo frame on a colour E-Ink display. Friends upload photos from their phones, and every night at 3:00 the frame shows the next one.

**App:** https://frame.wagli.workers.dev (password protected)

## Hardware

- Raspberry Pi Zero 2 W
- Pimoroni Inky Impression 13.3" Spectra 6 (1600×1200, 6 inks)

## How it works

```
phone ──► Cloudflare Worker (upload app, queue, nightly rotation; KV + D1)
                 ▲
                 │ polls every minute
          Raspberry Pi ──► dithers to the panel's 6 measured inks ──► E-Ink display
```

- **App** (`worker/`): upload with a crop editor, several photos at once, a queue you can reorder or shuffle, photos planned for a date (optionally every year), and a preview of how each photo looks in E-Ink.
- **Frame** (`pi/`): `frame_poller.py` fetches the current photo, and `show_image.py` crops it, boosts contrast and colour, and dithers it to the colours the panel really shows.

## Run it yourself

- Worker: `cd worker && npm install && npx wrangler deploy` (secrets: `UPLOAD_PASSWORD`, `FRAME_TOKEN`)
- Pi: copy `pi/` over with `./deploy-pi.sh`, fill in `frame.env` (see `frame.env.example`), install `inky-frame.service`

More details are in [CLAUDE.md](CLAUDE.md).
