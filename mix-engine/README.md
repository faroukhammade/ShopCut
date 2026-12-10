# ShopCut Mix-Engine

Hooks, Hauptteile und CTAs rein, fertige TikTok-Videos raus.

```
python3 -m shopcut.engine detect projekt.json                    # nur prüfen, was erkannt wird
python3 -m shopcut.engine run projekt.json --out ausgabe/        # alles rendern
python3 -m shopcut.engine run projekt.json --out ausgabe/ --max 12
```

Ergebnis in `ausgabe/`:
- `videos/` – fertige MP4s (1080×1920, 30 fps, SDR BT.709) + Vorschaubilder
- `videos/*.edit.json` – das Schnittprojekt jedes Videos (für den Editor, siehe unten)
- `report.html` – Übersicht: alle Videos, was erkannt wurde, was rausgeschnitten wurde
- `manifest.json` – dasselbe maschinenlesbar (für die Web-App)

## Was die Engine macht

1. **Transkription** mit Wort-Zeitstempeln (ElevenLabs Scribe, `ELEVENLABS_API_KEY`), wird zwischengespeichert.
   Fertige Transkripte können im Projekt angegeben werden.
2. **Take-Erkennung** (`shopcut/detect.py`)
   - Ansagen fliegen raus und trennen die Teile: „Drei Hooks“, „Hook 2“, „Mainpart eins“, „CTA 2“,
     „Noch mal ein vierter Hook …“
   - Abgebrochene Takes fliegen raus, der **letzte Take bleibt**: wird ein Satz später noch einmal gesagt,
     zählt nur die spätere Version.
   - Neustarts mitten im Satz („also falls ihr das schon immer aus – also falls ihr das schon immer
     ausprobieren …“) werden erkannt, der zweite Anlauf bleibt.
   - Ausrufe, die nicht zum Skript gehören („Meine Fresse“, „Alter“, „Boah“ …), fliegen raus.
   - Bild-Check: Sätze, bei denen das Gesicht nicht frontal in die Kamera schaut oder viel Gestik am Kopf ist
     (z. B. in den Haaren spielen), werden aussortiert – sofern der Teil noch andere Sätze hat.
   - Enger Schnitt: Anfang/Ende jedes Satzes werden an der echten Sprache im Ton ausgerichtet,
     jede Pause dazwischen wird entfernt – der nächste Satz startet direkt.
   - Ohne Ansagen: neue Teile nach langer Pause.
3. **Kombination**: alle Hooks × Hauptteile × CTAs, gemischt, jeder Hook kommt früh vor.
4. **Rendern** pro Video:
   - iPhone-HDR (HLG/Dolby Vision, BT.2020) wird korrekt in normales SDR BT.709 umgerechnet – kein Grading,
     die Farben bleiben wie aufgenommen (optional `"grade": true` für einen leichten Look)
   - einer von 3 Looks (Zoom-Wechsel, Farbe der Untertitel)
   - Produktkarten, Überschrift pro Teil, Wort-für-Wort-Untertitel
   - Ton in eigenem Durchlauf (Lautheit −15 LUFS, Swoosh an den Übergängen). Musik ist aus,
     eigene Musik über `"music": "datei.mp3"`

## Nachbearbeiten (Editor)

Jedes Video ist ein Schnittprojekt (`*.edit.json`): Clips mit Ein-/Ausstiegspunkten, Bilder/Texte mit
Position, Größe, Start/Ende, Untertitel-Stil, Ton. Der Editor ändert diese Datei, die Engine rendert daraus:

```
python3 -m shopcut.edl video.edit.json --out video.mp4
```

## projekt.json

```json
{
  "name": "GetGumz",
  "language": "de",
  "inputs": { "hooks": ["hooks.mov"], "mains": ["main1.mov", "main2.mov"], "ctas": ["ctas.mov"] },
  "transcripts": { "hooks.mov": "hooks.json" },
  "word_fixes": { "Get Gams": "GetGumz", "Blackwick": "Black Week" },
  "product_image": "packung.png",
  "brand_color": "#DCE336",
  "sticker": { "top": "BLACK WEEK", "big": "-22%" },
  "cta_label": "Unten links im Warenkorb",
  "extra_cards": [ { "path": "werbebild.jpg", "crop": [0, 0, 750, 750] } ],
  "headlines": { "hooks": ["…"], "mains": ["…"], "ctas": ["…"] },
  "music": null,
  "grade": false,
  "picture_check": true,
  "max_videos": 36
}
```

- `transcripts` ist optional. Fehlt es, wird über die API transkribiert.
- `word_fixes` korrigiert Produktnamen, die die Spracherkennung falsch schreibt.
- `headlines` ist optional: Eintrag 1 gehört zu Hook 1 usw.

## Sprachen

Deutsch und Englisch sind getestet (`examples/getgumz`, `examples/getgumz_en`). Die Erkennung versteht
Ansagen in beiden Sprachen („Hook 2“, „Main two“, „CTA three“, „Drei Hooks“, „Three mains“) und entfernt
Vorgespräch vor der ersten Ansage, abgebrochene Anfänge („Twelve vit…“), doppelte Wörter und
englische Ausrufe („Should we just stop?“). Neue Sprachen: Ansage-, Zahl- und Ausruf-Listen oben in
`shopcut/detect.py` ergänzen.

Hinweis: Die Beispielprojekte enthalten absolute Pfade zu den Rohvideos (`inputs`). Die Rohvideos selbst
sind nicht im Paket (mehrere hundert MB); sie liegen auf Faroks Mac unter `ShopCut/videos` (Deutsch) und
`ShopCut/RAW English` (Englisch). Mit den mitgelieferten Transkripten läuft die Erkennung auch ohne API-Schlüssel.

## Voraussetzungen

Python 3.10+, `pip install pillow numpy opencv-python-headless`, ffmpeg mit libass, libx264 und dem colorspace-Filter.

## Für die Web-App

`shopcut.engine.run(project, out, max_videos, workers, log)` direkt als Job im Worker aufrufen.
Fortschritt kommt über `log`, das Ergebnis steht in `manifest.json`.
Rechenzeit auf 2 CPU-Kernen: etwa 25 s pro Video. Auf einem Render-Server läuft das parallel.
