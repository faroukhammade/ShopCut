# ShopCut

ShopCut is a mobile web app for TikTok Shop creators. You record a few **hooks**, **main parts** and **calls-to-action** once. ShopCut then combines them into many ready-to-post 9:16 videos (Hook × Main × CTA).

> **The binding specification is the Developer Briefing:** [`docs/ShopCut_Developer_Briefing_FINAL.pdf`](docs/ShopCut_Developer_Briefing_FINAL.pdf).
> If anything in this repository contradicts the briefing, the briefing wins.

## Repository structure

| Folder | Contents |
|---|---|
| `web-app/` | Mobile web app (PWA), the main product: projects, new project, Sicherheits-Score, recording (circles 1–5), results, posting planner, recommended products, credits, invite friends, profile |
| `web-app/editor/` | Editor with 3 tools: Kürzen (trim), Text, Bilder (images). ShopCut uses no music. Reads `edits.json` (EDL format of the Mix Engine) |
| `website/` | Public landing page (desktop + mobile) and the brands page with request form |
| `mix-engine/` | Python engine: transcription, take detection, tight cuts, combinations, rendering at 1080×1920 |
| `docs/` | Developer briefing (final, binding), **developer overview of the latest version** (`ShopCut_Developer_Overview.html`) and technical handover |
| `brand/` | Logo and icon (SVG + PNG). Brand colours: `#0C0C0E` background · `#17171A` surface · `#22C97A` green · `#6EC1FF` blue · `#C9A7FF` purple · `#F4F4F5` text. Typeface: DM Sans |

## Run the app

The prototype is plain HTML/CSS/JS. You don't need a build step.

```bash
python3 -m http.server 8000
# open http://localhost:8000
```

You can also open `index.html` directly. In that case the editor needs a local server because it loads `edits.json` with `fetch`, and the camera needs `https` or `localhost`.

### Install on the phone (PWA)

`web-app/` contains a `manifest.webmanifest`, a service worker (`sw.js`) and app icons. Open the hosted web app on the phone:

- **iPhone (Safari):** Share → *Add to Home Screen*
- **Android (Chrome):** menu → *Install app*

The app then starts full-screen from the home screen and opens offline (app shell cached).

### GitHub Pages

The workflow `.github/workflows/pages.yml` publishes `index.html`, `web-app/`, `website/` and `brand/` on every push to `main`.
One-time setup: **Settings → Pages → Source: GitHub Actions**.
After that the app is available at `https://<user>.github.io/<repo>/`.

## Mix Engine

```bash
cd mix-engine
pip install -r requirements.txt      # plus ffmpeg on the system
python3 -m shopcut.engine detect examples/getgumz/project.json
python3 -m shopcut.engine run examples/getgumz/project.json --out out/ --max 12
```

Output: finished MP4s (1080×1920, 30 fps, SDR BT.709), one `*.edit.json` per video for the editor, `report.html` and `manifest.json`.
Transcription uses ElevenLabs Scribe (`ELEVENLABS_API_KEY`). Example transcripts are included, so the examples run without a key.
See [`mix-engine/README.md`](mix-engine/README.md) for details (German).

## Status

- **Editor:** follows the final briefing (3 tools, no timeline with tracks; no music anywhere in the app).
- **Web app:** clickable prototype. The flow is being aligned with the briefing (clip review, quick preview, share → TikTok with auto-copied description incl. `#shopycut`, admin area, legal pages via HSTRY).
- **Not planned for now** (per briefing): additional languages (prepared technically only), AI voiceover, native apps, streaks/levels.
