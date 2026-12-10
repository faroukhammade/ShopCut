"""Edit decision list: every finished video is described by an editable JSON (`*.edit.json`).
The editor changes this JSON (trim, overlays, captions, layout); `render_edit` turns it into the MP4.

{
  "size": [1080, 1920],
  "clips": [ {"part": "hook", "id": "H1", "src": "<proxy.mp4>",
              "segments": [{"in": 13.08, "out": 13.9, "zoom": 1.0, "on": true}, ...],
              "words": [["Black", 13.1, 13.4], ...] } , ...],             # word times in the SOURCE
  "overlays": [ {"id": "card1", "type": "image", "src": "<png>", "x": 220, "y": 110, "w": 640,
                 "start": 0.0, "end": 4.5} ,
                {"id": "head1", "type": "text", "text": "...", "x": 540, "y": 760, "size": 64,
                 "color": "#0C0C0E", "bg": "#FFFFFF", "start": 0.0, "end": 4.5} ],
  "captions": {"on": true, "font": "MontBlack", "size": 84, "color": "#FFFFFF", "highlight": "#DCE336",
               "outline": 7, "y": 1670, "upper": true, "words_per_line": 3},
  "audio": {"music": null, "music_volume": 0.08, "swoosh": true}
}
"""
import json, os, hashlib
from . import render as R

CAPTION_PRESETS = {
    'gelb':    {'font': 'MontBlack', 'size': 84, 'color': '#FFFFFF', 'highlight': '#DCE336', 'outline': 7, 'upper': True},
    'gruen':   {'font': 'MontBlack', 'size': 84, 'color': '#FFFFFF', 'highlight': '#22C97A', 'outline': 7, 'upper': True},
    'klassik': {'font': 'MontXB', 'size': 72, 'color': '#FFFFFF', 'highlight': '#FFFFFF', 'outline': 6, 'upper': False},
    'box':     {'font': 'MontXB', 'size': 70, 'color': '#0C0C0E', 'highlight': '#0C0C0E', 'outline': 0, 'upper': False,
                'box': '#FFFFFF'},
}


def timeline(edit):
    """Output timeline: list of (clip_index, segment, t_out_start) for active segments."""
    t, out = 0.0, []
    for ci, c in enumerate(edit['clips']):
        for sg in c['segments']:
            if not sg.get('on', True) or sg['out'] - sg['in'] < 0.05:
                continue
            out.append((ci, sg, t))
            t += sg['out'] - sg['in']
    return out, t


def part_marks(edit):
    tl, total = timeline(edit)
    marks, seen = [], set()
    for ci, sg, t in tl:
        if ci not in seen:
            seen.add(ci)
            marks.append(t)
    return marks + [total]


def output_words(edit):
    tl, _ = timeline(edit)
    words = []
    for ci, sg, t in tl:
        for w, s, e in edit['clips'][ci]['words']:
            if s >= sg['in'] - 0.02 and e <= sg['out'] + 0.05:
                words.append([w, t + max(0, s - sg['in']), t + min(e, sg['out']) - sg['in']])
    if words:
        words[0][0] = words[0][0][:1].upper() + words[0][0][1:]
    return words


def build_edit(cmb, proxies, look, cards_xy, heads, captions, audio):
    """Create the default edit for one combination (called by the engine)."""
    L = R.LOOKS[look]
    clips = []
    for pos, it in enumerate(cmb):
        segs = [{'in': s, 'out': e, 'zoom': L['zoom'][(k + pos) % 2], 'on': True}
                for k, (s, e) in enumerate(it['segments'])]
        clips.append({'part': ('hook', 'main', 'cta')[pos], 'id': it['id'], 'src': proxies[it['src']],
                      'segments': segs, 'words': [[w['t'], w['s'], w['e']] for w in it['words']]})
    edit = {'size': [R.W, R.H], 'look': look, 'clips': clips, 'overlays': [], 'captions': captions, 'audio': audio}
    marks = part_marks(edit)
    for i in range(3):
        a, b = marks[i], marks[i + 1]
        if cards_xy[i]:
            edit['overlays'].append({'id': f'card{i + 1}', 'type': 'image', 'src': cards_xy[i],
                                     'x': 220, 'y': 110, 'w': 640, 'start': round(a, 2), 'end': round(b, 2)})
        if heads[i]:
            edit['overlays'].append({'id': f'head{i + 1}', 'type': 'text', 'text': heads[i], 'x': 540, 'y': 790,
                                     'size': 64, 'color': heads_style(look)[0], 'bg': heads_style(look)[1],
                                     'start': round(a, 2), 'end': round(b, 2)})
    return edit


def heads_style(look):
    return {'A': ('#0C0C0E', '#FFFFFF'), 'B': ('#04140B', '#22C97A'), 'C': ('#DCE336', '#0C0C0E')}[look]


def ass_color(hexc, alpha=0):
    h = hexc.lstrip('#')
    return f'&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}'.upper()


def write_ass(edit, path):
    cap = edit['captions']
    W, H = edit['size']
    border = 3 if cap.get('box') else 1
    outline_col = ass_color(cap['box']) if cap.get('box') else '&H00000000'
    L = ['[Script Info]', 'ScriptType: v4.00+', f'PlayResX: {W}', f'PlayResY: {H}', 'WrapStyle: 0', '',
         '[V4+ Styles]',
         'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
         f'Style: Cap,{cap["font"]},{cap["size"]},{ass_color(cap["color"])},{ass_color(cap["color"])},{outline_col},'
         f'&H80000000,0,0,0,0,100,100,0,0,{border},{cap.get("outline", 7) if not cap.get("box") else 14},3,2,70,70,'
         f'{int(H - cap["y"])},1']
    for o in edit['overlays']:
        if o['type'] == 'text' and o.get('text'):
            L.append(f'Style: {o["id"]},MontXB,{o["size"]},{ass_color(o["color"])},{ass_color(o["color"])},'
                     f'{ass_color(o["bg"])},{ass_color(o["bg"])},0,0,0,0,100,100,0,0,3,14,0,5,40,40,0,1')
    L += ['', '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    for o in edit['overlays']:
        if o['type'] == 'text' and o.get('text'):
            L.append(f'Dialogue: 1,{R.ts(o["start"])},{R.ts(o["end"])},{o["id"]},,0,0,0,,'
                     f'{{\\pos({int(o["x"])},{int(o["y"])})\\fad(120,0)}}{R.esc(o["text"])}')
    if cap.get('on', True):
        hi = ass_color(cap['highlight'])
        base = ass_color(cap['color'])
        n = int(cap.get('words_per_line', 3))
        words = output_words(edit)
        chunks, cur = [], []
        for w in words:
            cur.append(w)
            if len(cur) == n or w[0][-1:] in '.,!?':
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
                    t = R.esc(x[0].rstrip('.,'))
                    t = t.upper() if cap.get('upper', True) else t
                    parts.append(f'{{\\c{hi}\\fscx108\\fscy108}}{t}{{\\c{base}\\fscx100\\fscy100}}' if wj == wi else t)
                L.append(f'Dialogue: 0,{R.ts(a)},{R.ts(b)},Cap,,0,0,0,,{" ".join(parts)}')
    open(path, 'w').write('\n'.join(L) + '\n')


def segment_clip(src, sg, cache):
    key = hashlib.md5(f'{src}:{sg["in"]:.3f}:{sg["out"]:.3f}:{sg.get("zoom", 1)}'.encode()).hexdigest()[:12]
    out = os.path.join(cache, f'seg_{key}.mp4')
    if os.path.exists(out):
        return out
    z = sg.get('zoom', 1.0)
    W, H = R.W, R.H
    vf = f'scale={round(W * z / 2) * 2}:{round(H * z / 2) * 2},crop={W}:{H}:(iw-{W})/2:(ih-{H})*0.35,fps={R.FPS},format=yuv420p'
    d = sg['out'] - sg['in']
    R.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{sg["in"]:.3f}', '-to', f'{sg["out"]:.3f}', '-i', src, '-vf', vf,
           '-af', f'aresample=48000,afade=t=in:d=0.02,afade=t=out:st={max(0, d - 0.03):.3f}:d=0.03', '-ac', '2',
           '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18'] + R.TAGS + ['-c:a', 'aac', '-b:a', '192k',
                                                                               out + '.tmp.mp4'])
    os.replace(out + '.tmp.mp4', out)
    return out


def render_edit(edit, out, work):
    os.makedirs(work, exist_ok=True)
    cache = os.path.join(work, 'segcache')
    os.makedirs(cache, exist_ok=True)
    tl, total = timeline(edit)
    parts = [segment_clip(edit['clips'][ci]['src'], sg, cache) for ci, sg, t in tl]
    name = os.path.basename(out)
    base = os.path.join(work, name + '.base.mp4')
    lst = base + '.txt'
    open(lst, 'w').write(''.join(f"file '{os.path.abspath(p)}'\n" for p in parts))
    R.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', base])
    ass = os.path.join(work, name + '.ass')
    write_ass(edit, ass)

    au = edit.get('audio', {})
    marks = part_marks(edit)
    wav = os.path.join(work, name + '.wav')
    ins, fa, mix = ['-i', base], [f'[0:a]aresample=48000,loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000,apad=whole_dur={total:.3f}[vo]'], ['[vo]']
    k = 1
    if au.get('swoosh', True):
        ins += ['-i', os.path.join(R.ASSETS, 'audio', 'swoosh.mp3')]
        fa.append(f'[{k}:a]aresample=48000,volume=0.35,asplit={max(1, len(marks) - 2)}' +
                  ''.join(f'[s{i}]' for i in range(max(1, len(marks) - 2))))
        for i, m in enumerate(marks[1:-1]):
            d = max(0, int(m * 1000) - 150)
            fa.append(f'[s{i}]adelay={d}|{d}[w{i}]')
            mix.append(f'[w{i}]')
        k += 1
    if au.get('music'):
        ins += ['-stream_loop', '-1', '-i', au['music']]
        fa.append(f'[{k}:a]aresample=48000,atrim=0:{total:.3f},volume={au.get("music_volume", 0.08)},'
                  f'afade=t=out:st={max(0, total - 1):.3f}:d=1[mus]')
        mix.append('[mus]')
    fa.append(f'{"".join(mix)}amix=inputs={len(mix)}:normalize=0:duration=first,atrim=0:{total:.3f}[a]')
    R.run(['ffmpeg', '-v', 'error', '-y'] + ins + ['-filter_complex', ';'.join(fa), '-map', '[a]', '-ar', '48000',
                                                    '-ac', '2', wav])

    vin, fc, prev, idx = ['-i', base], [], '[0:v]', 1
    for o in edit['overlays']:
        if o['type'] != 'image':
            continue
        vin += ['-loop', '1', '-i', o['src']]
        w = int(o['w'])
        fc.append(f'[{idx}:v]format=rgba,scale={w}:-1,fade=t=in:st={o["start"]:.3f}:d=0.18:alpha=1[o{idx}]')
        fc.append(f"{prev}[o{idx}]overlay=x={int(o['x'])}:y={int(o['y'])}:"
                  f"enable='between(t,{o['start']:.3f},{o['end']:.3f})':shortest=1[v{idx}]")
        prev = f'[v{idx}]'
        idx += 1
    fc.append(f'{prev}ass={ass}:fontsdir={R.FONTS}[vout]')
    R.run(['ffmpeg', '-v', 'error', '-y'] + vin + ['-i', wav, '-filter_complex', ';'.join(fc), '-map', '[vout]',
                                                    '-map', f'{idx}:a', '-t', f'{total:.3f}', '-c:v', 'libx264',
                                                    '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p'] +
          R.TAGS + ['-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', out + '.tmp.mp4'])
    os.replace(out + '.tmp.mp4', out)
    for f in (base, lst, ass, wav):
        try:
            os.remove(f)
        except OSError:
            pass
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser(prog='shopcut-render-edit')
    ap.add_argument('edit')
    ap.add_argument('--out', required=True)
    ap.add_argument('--work', default='/tmp/shopcut_edit')
    a = ap.parse_args()
    render_edit(json.load(open(a.edit)), a.out, a.work)
    print('ok', a.out)


if __name__ == '__main__':
    main()
