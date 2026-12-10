"""Take detection: turns a word-level transcript into clean, cut-ready items.

Pipeline per input file:
  words -> phrases (split on pauses) -> remove announcements ("Hook 2", "Drei CTAs")
  -> split into items at announcements (or long gaps) -> drop aborted takes
  (a later phrase repeats them) -> remove in-phrase restarts -> time segments.
"""
import re
from difflib import SequenceMatcher

PHRASE_GAP = 0.6        # s of silence that ends a phrase
ITEM_GAP = 3.0          # fallback: new item after this much silence (no announcements in file)
CUT_GAP = 0.15          # internal pauses longer than this are cut out (refined later on the audio)
PAD_IN, PAD_OUT = 0.04, 0.08
MIN_ITEM = 0.8

CATEGORY = {'hook', 'hooks', 'mainpart', 'mainparts', 'main', 'mein', 'part', 'parts', 'hauptteil',
            'hauptteile', 'teil', 'cta', 'ctas', 'call', 'ende', 'outro', 'mains'}
PLURAL = {'hooks', 'mainparts', 'parts', 'hauptteile', 'ctas', 'mains'}
NUMBER = {'1', '2', '3', '4', '5', '6', '7', '8', '9', 'eins', 'ein', 'eine', 'zwei', 'drei', 'vier', 'fünf',
          'sechs', 'erste', 'erster', 'ersten', 'zweite', 'zweiter', 'dritte', 'dritter', 'vierte', 'vierter',
          'fünfte', 'fünfter', 'nächste', 'nächster', 'letzte', 'letzter', 'nochmal', 'noch', 'mal',
          'one', 'two', 'three', 'four', 'five', 'six', 'first', 'second', 'third', 'fourth', 'fifth', 'next',
          'last', 'another'}
# spontaneous reactions that are not part of the script
EXCLAM = ['meine fresse', 'alter', 'boah', 'krass', 'digga', 'oh mann', 'oh man', 'oh gott', 'scheiße', 'scheisse',
          'verdammt', 'mist', 'sorry', 'warte', 'moment', 'ups', 'hä', 'egal', 'oh nein', 'ach du', 'wow', 'lol',
          'ich hab mich versprochen', 'versprochen', 'nochmal von vorne', 'noch mal von vorne', 'keine ahnung',
          'macht rein', 'mach rein',
          # English
          'should we just stop', 'should we stop', 'okay ill just put this', 'ill just put this', 'let me try again',
          'one more time', 'again', 'wait', 'sorry', 'oh my god', 'oh no', 'my bad', 'damn', 'shit', 'oops',
          'whatever', 'i messed up', 'from the top', 'food for thought']
# words that can be cut off the start of a take ("guys ch guys tap to ...")
LEAD_JUNK = {'guys', 'okay', 'ok', 'um', 'uh', 'ähm', 'äh', 'yeah'}
SHORT_OK = {'i', 'a', 'to', 'so', 'we', 'it', 'is', 'in', 'on', 'my', 'me', 'du', 'er', 'es', 'ja', 'im', 'zu',
            'am', 'an', 'go', 'no', 'or', 'up', 'us', 'be', 'do', 'if', 'of', 'at', 'by', 'he', 'ob', 'um', 'wo',
            '10', '22', '6', '3', '12', 'g', '%'}
FILLER = {'so', 'ähm', 'äh', 'ähh', 'hm', 'ok', 'okay', 'also', 'gut', 'ja', 'ne', 'und', 'jetzt', 'los',
          'um', 'uh', 'guys', 'yeah', 'alright'}


def norm(t):
    t = t.lower().strip()
    t = re.sub(r"[^\wäöüß%]+", '', t)
    return t


def load_words(data, fixes=None):
    """Accepts ElevenLabs Scribe ({words:[{text,type,start,end}]}) or kie/whisper ({words:[{word,start,end}]})."""
    raw = data['words'] if isinstance(data, dict) else data
    out = []
    for w in raw:
        if w.get('type', 'word') != 'word':
            continue
        t = (w.get('text') or w.get('word') or '').strip()
        if not t or t.startswith('['):
            continue
        out.append({'t': t, 's': float(w['start']), 'e': float(w['end'])})
    if fixes:
        out = apply_fixes(out, fixes)
    for i, w in enumerate(out):
        w['i'] = i
        w['n'] = norm(w['t'])
    return out


def apply_fixes(words, fixes):
    """fixes: {"Get Gams": "GetGumz", "Blackwick": "Black Week"} - multi-word keys allowed, punctuation kept."""
    rules = sorted(((k.split(), v) for k, v in fixes.items()), key=lambda r: -len(r[0]))
    out, i = [], 0
    while i < len(words):
        hit = None
        for keys, val in rules:
            seg = words[i:i + len(keys)]
            if len(seg) == len(keys) and all(norm(a['t']) == norm(b) for a, b in zip(seg, keys)):
                hit = (keys, val, seg)
                break
        if hit:
            keys, val, seg = hit
            tail = re.sub(r'^.*?([.,!?:;]*)$', r'\1', seg[-1]['t'])
            out.append({'t': val + tail, 's': seg[0]['s'], 'e': seg[-1]['e']})
            i += len(keys)
        else:
            out.append(dict(words[i]))
            i += 1
    return out


def is_ann_at(words, i):
    n = words[i]['n']
    nx = words[i + 1]['n'] if i + 1 < len(words) else ''
    return n in CATEGORY and nx in NUMBER and n not in ('teil', 'part', 'call', 'ende')


def phrases(words):
    ph, cur = [], []
    for i, w in enumerate(words):
        if cur and (w['s'] - cur[-1]['e'] > PHRASE_GAP or is_ann_at(words, i)):
            ph.append(cur)
            cur = []
        cur.append(w)
    if cur:
        ph.append(cur)
    return ph


def announcement_len(ph):
    """How many leading words of the phrase are an announcement ("Hook 2", "Mein Part 3", "Drei CTAs").
    Returns len(ph) if the whole phrase is meta talk, 0 if none."""
    ns = [w['n'] for w in ph]
    head = ns[:5]
    cat = [i for i, n in enumerate(head) if n in CATEGORY]
    if not cat:
        # "Noch mal ein vierter Hook, falls ..." - category later in a short phrase
        if len(ns) <= 12 and any(n in CATEGORY for n in ns) and any(n in NUMBER for n in ns) \
                and any(n in ('nochmal', 'noch') for n in ns):
            return len(ph)
        return 0
    ci = cat[0]
    # number must sit right before or after the category word
    near = [j for j in (ci - 1, ci + 1, ci + 2) if 0 <= j < len(ns) and ns[j] in NUMBER]
    if not near and not (ci + 1 < len(ns) and ns[ci + 1] in CATEGORY):
        return 0
    end = max([ci] + near) + 1
    # announcement counts ("Drei Hooks GetGumz.") - the whole short phrase is meta
    if len(ns) <= 4 or ph[end - 1]['t'][-1:] in '.:' and len(ns) - end <= 2:
        return len(ph)
    # meta sentence like "noch mal ein vierter hook, falls die anderen zu schlecht sind"
    if any(n in ('nochmal', 'noch', 'falls') for n in ns[:end + 3]) and len(ns) <= 12:
        return len(ph)
    return end


def is_filler(ph):
    return len(ph) <= 2 and all(w['n'] in FILLER for w in ph)


def strip_edges(ph):
    """Cuts junk off a take: a trailing reaction ('... try them Macht rein') and leading
    filler / broken fragments ('guys ch guys tap to the ...')."""
    ws = list(ph)
    for x in sorted(EXCLAM, key=len, reverse=True):
        k = len(x.split())
        if len(ws) > k + 2 and ' '.join(w['n'] for w in ws[-k:]) == x:
            ws = ws[:-k]
            break
    while len(ws) > 3 and (ws[0]['n'] in LEAD_JUNK or (len(ws[0]['n']) <= 2 and ws[0]['n'] not in SHORT_OK)):
        ws = ws[1:]
    return ws


def is_exclamation(ph):
    t = ' '.join(w['n'] for w in ph)
    if len(ph) > 6:
        return False
    return any(t == x or t.startswith(x + ' ') or t.endswith(' ' + x) for x in EXCLAM)


def coverage(a, b):
    """Share of phrase a's words that are said again (in order) in phrase b."""
    ta, tb = [w['n'] for w in a], [w['n'] for w in b]
    m = SequenceMatcher(None, ta, tb, autojunk=False)
    hit = sum(bl.size for bl in m.get_matching_blocks())
    return hit / max(1, len(ta))


def same_start(a, b, n=2):
    ta, tb = [w['n'] for w in a][:n], [w['n'] for w in b][:n]
    return len(ta) == n and ta == tb


def aborted(p, q):
    """Short broken start that the next attempt finishes: 'click the' -> 'click below ...',
    'twelve vit' -> 'twelve vitamins ...'."""
    if len(p) > 4:
        return False
    tp, tq = [w['n'] for w in p], [w['n'] for w in q]
    if len(tq) < len(tp):
        return False
    if all(b.startswith(a) for a, b in zip(tp, tq)):
        return True
    return coverage(p, q) >= .5 and tp[0] == tq[0]


def remove_doubles(ws):
    """'and they and they taste' -> 'and they taste' (immediate repeat of 1-2 words)."""
    out = list(ws)
    i = 0
    while i < len(out):
        done = False
        for k in (2, 1):
            if i + 2 * k <= len(out) and [w['n'] for w in out[i:i + k]] == [w['n'] for w in out[i + k:i + 2 * k]] \
                    and not all(w['n'].isdigit() for w in out[i:i + k]) and out[i]['n'] not in ('fetten', 'viele', 'very', 'so'):
                out = out[:i] + out[i + k:]
                done = True
                break
        if not done:
            i += 1
    return out


def remove_restarts(ph):
    """'also falls ihr das schon immer aus also falls ihr das schon immer ausprobieren ...'
    -> keeps the second attempt. Detects a 3-word sequence that repeats within 15 words."""
    ws = list(ph)
    changed = True
    while changed:
        changed = False
        ns = [w['n'] for w in ws]
        for i in range(len(ns) - 3):
            for j in range(i + 2, min(len(ns) - 2, i + 16)):
                if ns[i:i + 3] == ns[j:j + 3]:
                    ws = ws[:i] + ws[j:]
                    changed = True
                    break
            if changed:
                break
    return ws


def detect(words, category, judge=None):
    """Returns list of items: {kept: [words], dropped: [[words]...], segments: [(s,e)], text}."""
    ph = phrases(words)
    blocks, cur, had_ann = [], [], False
    meta = []
    # item announcements ("Hook 1", "Main two") - everything before the first one is set-up talk
    first_item = None
    for p in ph:
        ns = [w['n'] for w in p[:3]]
        if any(n in CATEGORY and n not in PLURAL for n in ns) and any(n in NUMBER for n in ns) and announcement_len(p):
            first_item = p[0]['s']
            break
    pre = [p for p in ph if first_item is not None and p[0]['s'] < first_item and not announcement_len(p)]
    # short set-up talk before "Hook 1" is dropped; a full take there (an unannounced first item) stays
    if sum(p[-1]['e'] - p[0]['s'] for p in pre) >= 3.0:
        pre = []
    pre_ids = {id(p) for p in pre}
    for p in ph:
        if id(p) in pre_ids:
            meta.append(p)
            continue
        k = announcement_len(p)
        if k:
            had_ann = True
            meta.append(p[:k])
            if cur:
                blocks.append(cur)
            cur = []
            p = p[k:]
            if not p:
                continue
        p = strip_edges(p)
        if is_filler(p):
            meta.append(p)
            continue
        # unannounced next take: long silence after a complete item, followed by a full sentence
        if cur and p[0]['s'] - cur[-1][-1]['e'] > ITEM_GAP and p[-1]['e'] - p[0]['s'] >= 3.0 \
                and sum(q[-1]['e'] - q[0]['s'] for q in cur) >= 4.0 \
                and not any(coverage(q, p) >= .6 or same_start(q, p) for q in cur):
            blocks.append(cur)
            cur = []
        cur.append(p)
    if cur:
        blocks.append(cur)
    if not had_ann:  # fallback: split on long silences
        flat = [p for b in blocks for p in b]
        blocks, cur = [], []
        for p in flat:
            if cur and p[0]['s'] - cur[-1][-1]['e'] > ITEM_GAP and not any(
                    coverage(c, p) >= .6 or same_start(c, p) for c in cur):
                blocks.append(cur)
                cur = []
            cur.append(p)
        if cur:
            blocks.append(cur)

    items = []
    for b in blocks:
        keep, dropped = [], []
        for i, p in enumerate(b):
            later = b[i + 1:]
            if any(coverage(p, q) >= .6 or same_start(p, q) or aborted(p, q) for q in later):
                dropped.append(('Take wiederholt', p))
            elif is_exclamation(p) and len(b) > 1:
                dropped.append(('Ausruf, nicht im Skript', p))
            else:
                keep.append(p)
        if judge and len(keep) > 1:
            k2 = []
            for p in keep:
                why = judge(p)
                if why:
                    dropped.append((why, p))
                else:
                    k2.append(p)
            keep = k2 or keep
        joined = [w for p in keep for w in p]
        kept_words = remove_doubles(remove_restarts(joined))
        if len(kept_words) < len(joined):
            ids = {w['i'] for w in kept_words}
            dropped.append(('Neustart im Satz', [w for w in joined if w['i'] not in ids]))
        if not kept_words:
            continue
        segs = to_segments(kept_words)
        dur = sum(e - s for s, e in segs)
        if dur < MIN_ITEM:
            continue
        items.append({'category': category, 'words': kept_words, 'dropped': dropped, 'segments': segs,
                      'duration': dur, 'text': ' '.join(w['t'] for w in kept_words)})
    return items, meta


def to_segments(ws):
    segs = []
    s = ws[0]['s'] - PAD_IN
    for a, b in zip(ws, ws[1:]):
        if b['i'] != a['i'] + 1 or b['s'] - a['e'] > CUT_GAP:
            segs.append([s, a['e'] + PAD_OUT])
            s = b['s'] - PAD_IN
    segs.append([s, ws[-1]['e'] + PAD_OUT])
    # no overlaps, no negatives
    out = []
    for s, e in segs:
        s = max(0.0, s)
        if out and s < out[-1][1]:
            s = out[-1][1]
        if e - s > 0.05:
            out.append([round(s, 3), round(e, 3)])
    return out
