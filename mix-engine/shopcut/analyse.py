"""Signal analysis on the proxy: speech energy (tight cuts) and picture (face / gestures)."""
import os, subprocess
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(os.path.dirname(HERE), 'assets', 'models')

# ------------------------------------------------------------------ audio: where is actually speech?
HOP = 0.01  # 10 ms frames


def speech_mask(path):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'],
                         capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
    n = int(16000 * HOP)
    frames = x[:len(x) // n * n].reshape(-1, n)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    loud = np.percentile(db, 95)
    thr = max(-48.0, loud - 30)          # relative to the speaker's level, never below -48 dBFS
    return db > thr


def tighten(segs, mask, pre=0.03, post=0.07, min_run=0.08, merge_gap=0.1):
    """Shrink each segment to the voiced part and cut every silence inside it.
    Result: the next sentence starts right after the last one ends."""
    out = []
    for s, e in segs:
        a, b = max(0, int((s - 0.05) / HOP)), min(len(mask), int((e + 0.05) / HOP))
        m = mask[a:b]
        runs, i = [], 0
        while i < len(m):
            if m[i]:
                j = i
                while j < len(m) and m[j]:
                    j += 1
                runs.append([(a + i) * HOP - pre, (a + j) * HOP + post])
                i = j
            else:
                i += 1
        merged = []
        for r in runs:
            if merged and r[0] - merged[-1][1] < merge_gap:
                merged[-1][1] = r[1]
            else:
                merged.append(r)
        merged = [r for r in merged if r[1] - r[0] >= min_run]
        if not merged:  # nothing voiced found - keep the word-based cut
            merged = [[s, e]]
        # never extend beyond the word-based limits by more than the padding
        merged[0][0] = max(merged[0][0], s - pre)
        merged[-1][1] = min(merged[-1][1], e + post)
        out += merged
    clean = []
    for s, e in out:
        s = max(0.0, s)
        if clean and s < clean[-1][1]:
            s = clean[-1][1]
        if e - s > 0.05:
            clean.append([round(s, 3), round(e, 3)])
    return clean


# ------------------------------------------------------------------ picture: talking to the camera?
class Picture:
    """Samples the proxy at 10 fps in low resolution: face visible (frontal) + motion around the head."""
    FPS = 10

    def __init__(self, path):
        import cv2
        self.cv2 = cv2
        self.face = cv2.CascadeClassifier(os.path.join(MODELS, 'haarcascade_frontalface_default.xml'))
        w, h = 180, 320
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf', f'fps={self.FPS},scale={w}:{h},format=gray',
                              '-f', 'rawvideo', '-'], capture_output=True).stdout
        self.frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, h, w)
        head = self.frames[:, 40:180, 20:160].astype(np.float32)
        mot = np.abs(np.diff(head, axis=0)).mean(axis=(1, 2))
        self.motion = np.concatenate([[mot[0] if len(mot) else 0], mot])
        self.base = float(np.median(self.motion)) if len(self.motion) else 1.0
        self._faces = {}

    def has_face(self, k):
        if k not in self._faces:
            f = self.cv2.resize(self.frames[k], (360, 640))
            self._faces[k] = len(self.face.detectMultiScale(f, 1.1, 5, minSize=(60, 60))) > 0
        return self._faces[k]

    def judge(self, s, e):
        a, b = int(s * self.FPS), min(len(self.frames), int(e * self.FPS) + 1)
        if b - a < 2:
            return {'face': 1.0, 'motion': 1.0}
        face = float(np.mean([self.has_face(k) for k in range(a, b, 2)]))
        motion = float(np.mean(self.motion[a:b]) / max(self.base, 1e-3))
        return {'face': round(face, 2), 'motion': round(motion, 2)}
