"""ShopCut Mix-Engine - command line entry point.

    python -m shopcut.engine run examples/getgumz/project.json --out out/getgumz
    python -m shopcut.engine detect examples/getgumz/project.json      # only show what was recognised
"""
import argparse, itertools, json, os, random, sys, time, html
from concurrent.futures import ThreadPoolExecutor

from . import detect as D
from . import render as R
from .transcribe import transcribe
from . import analyse as AN
from . import edl as E

CATS = ('hooks', 'mains', 'ctas')
PREFIX = {'hooks': 'H', 'mains': 'M', 'ctas': 'C'}


def load_project(path):
    p = json.load(open(path))
    base = os.path.dirname(os.path.abspath(path))
    rel = lambda f: f if os.path.isabs(f) else os.path.join(base, f)
    p['_base'] = base
    for c in CATS:
        p['inputs'][c] = [rel(f) for f in p['inputs'].get(c, [])]
    p['transcripts'] = {rel(k): rel(v) for k, v in p.get('transcripts', {}).items()}
    p['product_image'] = rel(p['product_image'])
    for ci in p.get('extra_cards', []):
        ci['path'] = rel(ci['path'])
    return p


def analyse(p, work, log=print):
    """Proxy (SDR) -> transcribe -> detect takes (text + picture) -> tighten cuts on the audio.
    Returns {cat: [items]} with ids H1.., M1.., C1.. and the proxies."""
    items = {c: [] for c in CATS}
    report, proxies = [], {}
    for c in CATS:
        for src in p['inputs'][c]:
            px = R.proxy(src, os.path.join(work, 'proxy'))
            proxies[src] = px
            data = transcribe(src, os.path.join(work, 'transcripts'), p['transcripts'].get(src), p.get('language', 'de'))
            words = D.load_words(data, p.get('word_fixes'))
            judge = None
            if p.get('picture_check', True):
                pic = AN.Picture(px)

                def judge(ph, pic=pic):
                    j = pic.judge(ph[0]['s'], ph[-1]['e'])
                    if j['face'] < 0.8:
                        return f"nicht in die Kamera (Gesicht {int(j['face'] * 100)} %)"
                    if j['motion'] > 1.8:
                        return f"Gestik / unruhig (Bewegung x{j['motion']:.1f})"
                    return None
            found, meta = D.detect(words, c, judge)
            mask = AN.speech_mask(px)
            for it in found:
                it['src'] = src
                it['segments'] = AN.tighten(it['segments'], mask)
                it['duration'] = sum(e - s for s, e in it['segments'])
                items[c].append(it)
            report.append({'file': os.path.basename(src), 'category': c, 'meta': [' '.join(w['t'] for w in m) for m in meta]})
            log(f'  {os.path.basename(src)}: {len(found)} {c} erkannt')
    for c in CATS:
        for i, it in enumerate(items[c]):
            it['id'] = f'{PREFIX[c]}{i + 1}'
    return items, report, proxies


def plan(items, max_videos, seed=7):
    """All combinations, shuffled; round-robin over hooks so even a short list uses every hook."""
    combos = list(itertools.product(items['hooks'], items['mains'], items['ctas']))
    random.Random(seed).shuffle(combos)
    by_h = {}
    for cmb in combos:
        by_h.setdefault(cmb[0]['id'], []).append(cmb)
    picked, n = [], min(max_videos or len(combos), len(combos))
    while len(picked) < n:
        for h in sorted(by_h):
            if by_h[h] and len(picked) < n:
                picked.append(by_h[h].pop(0))
    return picked


def build_cards(p, work):
    cd = os.path.join(work, 'cards')
    os.makedirs(cd, exist_ok=True)
    color = p.get('brand_color', '#22C97A')
    cards = {
        'hero': R.card_product(os.path.join(cd, 'hero.png'), p['product_image'], color, p.get('sticker')),
        'plain': R.card_product(os.path.join(cd, 'plain.png'), p['product_image'], color),
        'cta': R.card_product(os.path.join(cd, 'cta.png'), p['product_image'], color,
                              label=p.get('cta_label', 'Unten links im Warenkorb')),
    }
    extra = [R.card_image(os.path.join(cd, f'extra{i}.png'), e['path'], e.get('crop'))
             for i, e in enumerate(p.get('extra_cards', []))]
    return cards, extra


def card_set(cards, extra, look_i):
    """Which card sits over hook / main / cta. Varies per video so the series doesn't look identical."""
    pool = extra or [cards['plain']]
    x = pool[look_i % len(pool)]
    sets = [[cards['hero'], x, cards['cta']],
            [x, cards['hero'], cards['cta']],
            [cards['hero'], pool[(look_i + 1) % len(pool)], cards['cta']]]
    return sets[look_i % 3]


def caption_words(it, offset):
    out = []
    shift, pos = offset, 0.0
    ws = it['words']
    # map original word times into the cut timeline
    for s, e in it['segments']:
        for w in ws:
            if w['s'] >= s - 0.02 and w['e'] <= e + 0.02:
                out.append([w['t'], offset + pos + (w['s'] - s), offset + pos + (w['e'] - s)])
        pos += e - s
    if out:
        out[0][0] = out[0][0][:1].upper() + out[0][0][1:]
    return out


def run(project, out, max_videos=None, workers=2, log=print):
    t0 = time.time()
    p = load_project(project)
    work = os.path.join(out, '_work')
    os.makedirs(work, exist_ok=True)
    log('1/4 Transkription & Take-Erkennung')
    items, rep, proxies = analyse(p, work, log)
    n_all = len(items['hooks']) * len(items['mains']) * len(items['ctas'])
    if not n_all:
        raise SystemExit('Es fehlen Hooks, Hauptteile oder CTAs - nichts zu kombinieren.')
    combos = plan(items, max_videos or p.get('max_videos') or n_all)
    log(f'    {len(items["hooks"])} Hooks x {len(items["mains"])} Hauptteile x {len(items["ctas"])} CTAs = {n_all} Kombinationen, rendere {len(combos)}')

    log('2/4 Karten')
    cards, extra = build_cards(p, work)

    looks = list(R.LOOKS)
    log('4/4 Videos rendern')
    vd = os.path.join(out, 'videos')
    os.makedirs(vd, exist_ok=True)
    heads = p.get('headlines', {})
    manifest = []

    def one(k):
        cmb = combos[k]
        look = looks[k % 3]
        hd = []
        for c, it in zip(CATS, cmb):
            lst = heads.get(c) or []
            hd.append(lst[(int(it['id'][1:]) - 1) % len(lst)] if lst else '')
        cap = dict(E.CAPTION_PRESETS[{'A': 'gelb', 'B': 'gruen', 'C': 'gelb'}[look]], on=True, y=1670, words_per_line=3)
        audio = {'music': p.get('music') or None, 'music_volume': p.get('music_volume', 0.08), 'swoosh': True}
        edit = E.build_edit(cmb, proxies, look, card_set(cards, extra, k), hd, cap, audio)
        name = f'{p.get("name", "video")}_{k + 1:03d}_{"-".join(it["id"] for it in cmb)}'
        path = os.path.join(vd, name + '.mp4')
        json.dump(edit, open(os.path.join(vd, name + '.edit.json'), 'w'), ensure_ascii=False, indent=1)
        E.render_edit(edit, path, os.path.join(work, 'render'))
        R.poster(path, os.path.join(vd, name + '.jpg'))
        dur = E.timeline(edit)[1]
        log(f'    {k + 1}/{len(combos)}  {name}  {dur:.1f}s')
        return {'file': f'videos/{name}.mp4', 'edit': f'videos/{name}.edit.json', 'poster': f'videos/{name}.jpg',
                'combo': [it['id'] for it in cmb], 'look': look, 'duration': round(dur, 2)}
    with ThreadPoolExecutor(workers) as ex:
        manifest = list(ex.map(one, range(len(combos))))

    det = {c: [{'id': it['id'], 'file': os.path.basename(it['src']), 'segments': it['segments'],
                'duration': round(it['duration'], 2), 'text': it['text'],
                'dropped': [{'why': why, 'text': ' '.join(w['t'] for w in d)} for why, d in it['dropped']]}
               for it in items[c]] for c in CATS}
    json.dump({'project': p.get('name'), 'items': det, 'files': rep, 'videos': manifest,
               'combinations_possible': n_all}, open(os.path.join(out, 'manifest.json'), 'w'), ensure_ascii=False, indent=1)
    write_report(out, p, det, rep, manifest, n_all)
    log(f'Fertig in {time.time() - t0:.0f}s -> {out}')
    return manifest


def write_report(out, p, det, rep, videos, n_all):
    e = html.escape
    lab = {'hooks': 'Hooks', 'mains': 'Hauptteile', 'ctas': 'CTAs'}
    col = {'hooks': '#22C97A', 'mains': '#6EC1FF', 'ctas': '#C9A7FF'}
    rows = ''
    for c in CATS:
        rows += f'<h2 style="color:{col[c]}">{lab[c]} ({len(det[c])})</h2>'
        for it in det[c]:
            drops = ''.join(f'<div class="dr"><s>{e(d["text"])}</s> <i>– {e(d["why"])}</i></div>' for d in it['dropped'])
            segs = ' · '.join(f'{s:.1f}–{t:.1f}s' for s, t in it['segments'])
            rows += (f'<div class="it"><b style="color:{col[c]}">{it["id"]}</b> <span class="m">{e(it["file"])} · '
                     f'{segs} · {it["duration"]:.1f}s</span><div>{e(it["text"])}</div>{drops}</div>')
    meta = ''.join(f'<div class="m">{e(r["file"])}: Ansagen entfernt – {e(" | ".join(r["meta"]) or "keine")}</div>' for r in rep)
    grid = ''.join(f'<a href="{v["file"]}"><img src="{v["poster"]}"><span>{"·".join(v["combo"])} · {v["duration"]:.0f}s</span></a>' for v in videos)
    doc = f'''<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ShopCut Mix-Engine – {e(p.get("name", ""))}</title><style>
body{{margin:0;background:#0C0C0E;color:#F4F4F5;font-family:-apple-system,Segoe UI,sans-serif;padding:32px;max-width:1200px}}
h1{{margin:0 0 4px}} h1 span{{color:#22C97A}} .m{{color:#8A8A94;font-size:13px}}
.it{{background:#17171A;border:1px solid #2A2A2F;border-radius:14px;padding:12px 16px;margin:8px 0;line-height:1.45}}
.dr{{color:#FF8A8D;font-size:13px}} .dr i{{color:#8A8A94}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:12px;margin-top:12px}}
.g a{{color:#A3A3AD;font-size:12px;text-decoration:none}} .g img{{width:100%;border-radius:12px;display:block;margin-bottom:4px}}
</style></head><body><h1>Shop<span>Cut</span> Mix-Engine · {e(p.get("name", ""))}</h1>
<div class="m">{len(det["hooks"])} Hooks × {len(det["mains"])} Hauptteile × {len(det["ctas"])} CTAs = {n_all} mögliche Videos · {len(videos)} gerendert</div>
<h2>Fertige Videos</h2><div class="g">{grid}</div><h2>Erkannt</h2>{meta}{rows}</body></html>'''
    open(os.path.join(out, 'report.html'), 'w').write(doc)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='shopcut')
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('run', help='alles: erkennen, schneiden, kombinieren, rendern')
    a.add_argument('project')
    a.add_argument('--out', required=True)
    a.add_argument('--max', type=int, default=None, help='höchstens so viele Videos')
    a.add_argument('--workers', type=int, default=2)
    b = sub.add_parser('detect', help='nur zeigen, was erkannt wird')
    b.add_argument('project')
    b.add_argument('--out', default='/tmp/shopcut_detect')
    args = ap.parse_args(argv)
    if args.cmd == 'run':
        run(args.project, args.out, args.max, args.workers)
    else:
        p = load_project(args.project)
        items, rep, _ = analyse(p, args.out)
        for c in CATS:
            for it in items[c]:
                print(f'{it["id"]:4} {it["duration"]:5.1f}s  {it["text"]}')
                for why, d in it['dropped']:
                    print(f'         ✂ {" ".join(w["t"] for w in d)}   [{why}]')


if __name__ == '__main__':
    main()
