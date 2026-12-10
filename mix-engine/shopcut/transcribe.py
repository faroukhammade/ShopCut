"""Speech-to-text with word timestamps. Uses a given/cached transcript, otherwise the ElevenLabs Scribe API."""
import json, os, uuid, urllib.request
from . import render as R


def transcribe(src, cache_dir, given=None, language='de'):
    if given:
        return json.load(open(given))
    os.makedirs(cache_dir, exist_ok=True)
    cache = os.path.join(cache_dir, os.path.basename(src) + '.json')
    if os.path.exists(cache):
        return json.load(open(cache))
    key = os.environ.get('ELEVENLABS_API_KEY')
    if not key:
        raise SystemExit(f'Kein Transkript für {src} und kein ELEVENLABS_API_KEY gesetzt.')
    audio = R.extract_audio(src, cache + '.mp3')
    data = scribe(audio, key, language)
    json.dump(data, open(cache, 'w'), ensure_ascii=False)
    return data


def scribe(path, key, language):
    b = uuid.uuid4().hex
    fields = {'model_id': 'scribe_v1', 'language_code': language, 'timestamps_granularity': 'word',
              'tag_audio_events': 'false'}
    body = b''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
    body += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.mp3"\r\n'
             f'Content-Type: audio/mpeg\r\n\r\n').encode() + open(path, 'rb').read() + f'\r\n--{b}--\r\n'.encode()
    req = urllib.request.Request('https://api.elevenlabs.io/v1/speech-to-text', data=body, method='POST',
                                 headers={'xi-api-key': key, 'Content-Type': f'multipart/form-data; boundary={b}'})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)
