"""Rendering: proxies, product cards, captions (ASS), per-item clips, final videos."""
import os, subprocess, json, hashlib
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(os.path.dirname(HERE), 'assets')
FONTS = os.path.join(ASSETS, 'fonts')
W, H, FPS = 1080, 1920, 30


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(' '.join(cmd[:6]) + ' ...\n' + r.stderr[-2000:])
    return r


def duration(path):
    r = run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path])
    return float(r.stdout.strip())


# ---------------------------------------------------------------- proxies
TAGS = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']


def color_info(src):
    r = run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
             'stream=color_transfer,color_primaries', '-of', 'default=nw=1', src]).stdout
    return dict(l.split('=', 1) for l in r.split() if '=' in l)


def sdr_filter(src):
    """iPhone records HDR (HLG / Dolby Vision, BT.2020). Convert to normal SDR BT.709 before anything else,
    otherwise players show wrong, washed-out or over-saturated colours."""
    c = color_info(src)
    trc, prim = c.get('color_transfer', ''), c.get('color_primaries', '')
    if trc == 'smpte2084':  # PQ / HDR10: real tone mapping
        return ('zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,'
                'zscale=t=bt709:m=bt709:r=tv,')
    if trc == 'arib-std-b67' or prim == 'bt2020':  # HLG is SDR-compatible: convert matrix + primaries only
        return 'format=yuv420p10le,colorspace=all=bt709:iall=bt2020:itrc=bt2020-10,'
    return ''


def proxy(src, cache):
    """1080x1920 / 30 fps / H.264 / SDR BT.709 working copy."""
    os.makedirs(cache, exist_ok=True)
    key = hashlib.md5(f'v2:{os.path.abspath(src)}:{os.path.getsize(src)}'.encode()).hexdigest()[:10]
    out = os.path.join(cache, f'proxy_{key}.mp4')
    if not os.path.exists(out):
        tmp = out + '.tmp.mp4'
        vf = (f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},{sdr_filter(src)}'
              f'fps={FPS},format=yuv420p')
        run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vf', vf, '-c:v', 'libx264', '-preset', 'veryfast',
             '-crf', '17'] + TAGS + ['-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-ac', '2', tmp])
        os.replace(tmp, out)
    return out


def extract_audio(src, out):
    run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vn', '-ac', '1', '-ar', '16000', '-b:a', '64k', out])
    return out


# ---------------------------------------------------------------- cards
def font(name, size):
    return ImageFont.truetype(os.path.join(FONTS, f'{name}.ttf'), size)


def hex2rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rounded(img, r):
    mask = Image.new('L', img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, img.width - 1, img.height - 1], r, fill=255)
    out = img.convert('RGBA')
    out.putalpha(mask)
    return out


def with_shadow(card, pad=40):
    sh = Image.new('RGBA', (card.width + pad * 2, card.height + pad * 2), (0, 0, 0, 0))
    m = Image.new('L', sh.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([pad, pad + 12, pad + card.width, pad + card.height + 12], 40, fill=150)
    sh.putalpha(m.filter(ImageFilter.GaussianBlur(18)))
    sh.alpha_composite(card, (pad, pad))
    return sh


def luminance(rgb):
    r, g, b = rgb
    return 0.299 * r + 0.587 * g + 0.114 * b


def card_product(out, image, color, sticker=None, label=None, size=560):
    c = Image.new('RGBA', (size, size), hex2rgb(color) + (255,))
    p = Image.open(image).convert('RGBA')
    bb = p.getbbox()
    if bb:
        p = p.crop(bb)
    s = min(470 / p.height, 440 / p.width)
    p = p.resize((round(p.width * s), round(p.height * s)), Image.LANCZOS)
    c.alpha_composite(p, ((size - p.width) // 2 - (30 if sticker else 0), (size - p.height) // 2 + 10))
    d = ImageDraw.Draw(c)
    if sticker:
        cx, cy, r = 440, 130, 92
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(12, 12, 14))
        big, top = sticker.get('big', ''), sticker.get('top', '')
        fb = font('MontBlack', int(r * (0.62 if len(big) <= 4 else 0.46)))
        d.text((cx, cy + r * 0.12), big, font=fb, fill=(255, 255, 255), anchor='mm')
        if top:
            d.text((cx, cy - r * 0.45), top, font=font('MontXB', int(r * 0.2)), fill=(255, 255, 255), anchor='mm')
    if label:
        f = font('MontXB', 30)
        tw = d.textlength(label, font=f)
        d.rounded_rectangle([size - tw - 70, size - 82, size - 22, size - 26], 28, fill=(12, 12, 14))
        d.text((size - tw - 46, size - 54), label, font=f, fill=(255, 255, 255), anchor='lm')
    with_shadow(rounded(c, 40)).save(out)
    return out


def card_image(out, image, crop=None, size=560):
    im = Image.open(image).convert('RGB')
    if crop:
        im = im.crop(tuple(crop))
    else:  # centre square
        s = min(im.size)
        im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    im = im.resize((size, size), Image.LANCZOS)
    with_shadow(rounded(im, 40)).save(out)
    return out


# ---------------------------------------------------------------- looks
# Looks change zoom rhythm + caption colours. No grading by default (the creator's own colours stay);
# an optional light grade can be switched on per project ("grade": true). Cards are never graded.
GRADE = {'A': 'eq=contrast=1.03:saturation=1.06', 'B': 'eq=contrast=1.04:saturation=1.08',
         'C': 'eq=contrast=1.05:saturation=1.04'}
LOOKS = {
    'A': dict(grade='eq=contrast=1.03:saturation=1.08', zoom=(1.0, 1.12),
              box='&H00FFFFFF', txt='&H000E0C0C', hi='&H0036E3DC', cap='&H00FFFFFF'),
    'B': dict(grade='eq=contrast=1.05:saturation=1.12:brightness=0.01', zoom=(1.06, 1.16),
              box='&H007AC922', txt='&H000B1404', hi='&H007AC922', cap='&H00FFFFFF'),
    'C': dict(grade='eq=contrast=1.07:saturation=1.05', zoom=(1.12, 1.0),
              box='&H000E0C0C', txt='&H0036E3DC', hi='&H0036E3DC', cap='&H00FFFFFF'),
}


def item_clip(proxy_path, item, look, pos, out, grade=False):
    """Cut one item (its kept segments) into a single clip with the look's grade and alternating zoom."""
    if os.path.exists(out):
        return out
    L = LOOKS[look]
    parts = []
    for k, (s, e) in enumerate(item['segments']):
        z = L['zoom'][(k + pos) % 2]
        g = (GRADE[look] + ',') if grade else ''
        vf = (f'scale={round(W * z / 2) * 2}:{round(H * z / 2) * 2},crop={W}:{H}:(iw-{W})/2:(ih-{H})*0.35,'
              f'{g}fps={FPS},format=yuv420p')
        p = f'{out}.{k}.mp4'
        run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{s:.3f}', '-to', f'{e:.3f}', '-i', proxy_path, '-vf', vf,
             '-af', f'aresample=48000,afade=t=in:d=0.03,afade=t=out:st={max(0, e - s - 0.04):.3f}:d=0.04',
             '-ac', '2', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18'] + TAGS + ['-c:a', 'aac', '-b:a', '192k', p])
        parts.append(p)
    lst = out + '.txt'
    open(lst, 'w').write(''.join(f"file '{os.path.abspath(p)}'\n" for p in parts))
    run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', out])
    for p in parts:
        os.remove(p)
    os.remove(lst)
    return out


# ---------------------------------------------------------------- captions
def ts(t):
    t = max(0, t)
    return f'{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}'


def esc(t):
    return t.replace('{', '(').replace('}', ')').replace('\\', '/')


def make_ass(path, look, heads, words):
    st = LOOKS[look]
    L = ['[Script Info]', 'ScriptType: v4.00+', f'PlayResX: {W}', f'PlayResY: {H}', 'WrapStyle: 0', '',
         '[V4+ Styles]',
         'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
         f'Style: Head,MontXB,64,{st["txt"]},{st["txt"]},{st["box"]},{st["box"]},0,0,0,0,100,100,0,0,3,14,0,8,90,90,800,1',
         f'Style: Cap,MontBlack,84,{st["cap"]},{st["cap"]},&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,7,3,2,70,70,250,1',
         '', '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    for a, b, text in heads:
        if text:
            L.append(f'Dialogue: 1,{ts(a)},{ts(b)},Head,,0,0,0,,{{\\fad(120,0)}}{esc(text)}')
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) == 3 or w[0][-1:] in '.,!?':
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    for ci, ch in enumerate(chunks):
        end = ch[-1][2] + 0.25
        if ci + 1 < len(chunks):
            end = min(end, chunks[ci + 1][0][1])
        for wi, w in enumerate(ch):
            a, b = w[1], (ch[wi + 1][1] if wi + 1 < len(ch) else end)
            if b <= a:
                continue
            parts = []
            for wj, x in enumerate(ch):
                t = esc(x[0].rstrip('.,')).upper()
                parts.append(f'{{\\c{st["hi"]}\\fscx108\\fscy108}}{t}{{\\c{st["cap"]}\\fscx100\\fscy100}}'
                             if wj == wi else t)
            pop = '{\\t(0,80,\\fscx104\\fscy104)\\t(80,160,\\fscx100\\fscy100)}' if wi == 0 else ''
            L.append(f'Dialogue: 0,{ts(a)},{ts(b)},Cap,,0,0,0,,{pop}{" ".join(parts)}')
    open(path, 'w').write('\n'.join(L) + '\n')


# ---------------------------------------------------------------- one finished video
def render_video(out, clips, marks, words, heads, cards, look, tmp, music=None, music_volume=0.08):
    total = marks[-1]
    base = os.path.join(tmp, os.path.basename(out) + '.base.mp4')
    lst = base + '.txt'
    open(lst, 'w').write(''.join(f"file '{os.path.abspath(c)}'\n" for c in clips))
    run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', base])
    ass = os.path.join(tmp, os.path.basename(out) + '.ass')
    make_ass(ass, look, heads, words)

    # audio in its own pass (loudnorm needs to flush completely, otherwise the end goes silent)
    wav = os.path.join(tmp, os.path.basename(out) + '.wav')
    sw = os.path.join(ASSETS, 'audio', 'swoosh.mp3')
    d1, d2 = int(marks[1] * 1000), int(marks[2] * 1000)
    fa = [f'[1:a]aresample=48000,volume=0.35,asplit=2[s1][s2]',
          f'[s1]adelay={max(0, d1 - 150)}|{max(0, d1 - 150)}[w1]',
          f'[s2]adelay={max(0, d2 - 150)}|{max(0, d2 - 150)}[w2]',
          f'[0:a]aresample=48000,loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000,apad=whole_dur={total:.3f}[vo]']
    ins = ['-i', base, '-i', sw]
    if music:
        ins += ['-stream_loop', '-1', '-i', music]
        fa.append(f'[2:a]aresample=48000,atrim=0:{total:.3f},volume={music_volume},afade=t=out:st={max(0, total - 1):.3f}:d=1[mus]')
        fa.append(f'[vo][w1][w2][mus]amix=inputs=4:normalize=0:duration=first,atrim=0:{total:.3f}[a]')
    else:
        fa.append(f'[vo][w1][w2]amix=inputs=3:normalize=0:duration=first,atrim=0:{total:.3f}[a]')
    run(['ffmpeg', '-v', 'error', '-y'] + ins + ['-filter_complex', ';'.join(fa), '-map', '[a]', '-ar', '48000',
                                                  '-ac', '2', wav])

    # video: cards per section (never graded), captions on top
    vin, fc, prev = ['-i', base], [], '[0:v]'
    for i, c in enumerate(cards):
        if not c:
            continue
        vin += ['-loop', '1', '-i', c]
    idx = 1
    for i, c in enumerate(cards):
        if not c:
            continue
        a, b = marks[i], marks[i + 1]
        fc.append(f'[{idx}:v]format=rgba,fade=t=in:st={a:.3f}:d=0.18:alpha=1[c{i}]')
        fc.append(f"{prev}[c{i}]overlay=x=(W-w)/2:y=110:enable='between(t,{a:.3f},{b:.3f})':shortest=1[v{i}]")
        prev = f'[v{i}]'
        idx += 1
    fc.append(f"{prev}ass={ass}:fontsdir={FONTS}[vout]")
    tmpv = out + '.tmp.mp4'
    run(['ffmpeg', '-v', 'error', '-y'] + vin + ['-i', wav, '-filter_complex', ';'.join(fc), '-map', '[vout]',
                                                  '-map', f'{idx}:a', '-t', f'{total:.3f}', '-c:v', 'libx264',
                                                  '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p'] + TAGS + [
                                                  '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
                                                  '-movflags', '+faststart', tmpv])
    os.replace(tmpv, out)
    for f in (base, lst, ass, wav):
        try:
            os.remove(f)
        except OSError:
            pass
    return out


def poster(video, out, t=1.2):
    run(['ffmpeg', '-v', 'error', '-y', '-ss', str(t), '-i', video, '-frames:v', '1', '-vf', 'scale=360:640',
         '-q:v', '4', out])
    return out
