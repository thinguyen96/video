# -*- coding: utf-8 -*-
"""Cắt dựng video tự quay và tự dựng từ một tệp du_an.json.

  python video.py soi  <thư mục quay> [-o soi]      xem nhanh + chép lời mọi cảnh quay
  python video.py dung <du_an.json> [--nhap]        dựng video (--nhap: bản nháp nhỏ, nhanh)
  python video.py kiem <video.mp4>                  đo và làm ảnh tổng để soát
  python video.py giong                             liệt kê giọng đọc

FAKE_TTS=1: thay giọng đọc bằng tiếng bíp để thử nhanh.  WHISPER=small|medium|large-v3
"""
import argparse, difflib, hashlib, json, math, os, re, shutil, subprocess, sys, tempfile, unicodedata
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

DAY = os.path.dirname(os.path.abspath(__file__))
KHO = os.path.join(DAY, '..', 'kho')                            # bản zip mang theo các tệp cần của kho
if not os.path.isdir(KHO): KHO = os.path.join(DAY, '..', '..', '..', '..')
KHO = os.path.abspath(KHO)
PHONG_CHU = os.path.join(KHO, 'engine', 'assets', 'fonts', 'Montserrat.ttf')
SR, FPS = 48000, 30
CO = {'ngang': (1920, 1080), 'doc': (1080, 1920), 'vuong': (1080, 1080)}
DUOI_VIDEO = {'.mp4', '.mov', '.m4v', '.mkv', '.avi', '.webm', '.mts', '.3gp'}
DUOI_ANH = {'.jpg', '.jpeg', '.png', '.webp'}
CANH_BAO = []

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding='utf-8')
    except Exception: pass


def log(*a): print(*a, flush=True)


def bao(s):
    if s not in CANH_BAO:
        CANH_BAO.append(s); log('  CHÚ Ý:', s)


def loi_dung(s): sys.exit('LỖI: ' + s)


def chay(cmd, cwd=None, **k):
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, **k)
    if p.returncode:
        raise RuntimeError('%s hỏng:\n%s' % (cmd[0], p.stderr.decode('utf-8', 'replace')[-1500:]))
    return p


def ff(*a, cwd=None): return chay(['ffmpeg', '-hide_banner', '-nostdin', '-y', *a], cwd=cwd)


def ma(*a): return hashlib.sha1(json.dumps(a, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def dau_tep(p):
    s = os.stat(p); return [os.path.abspath(p), s.st_size, int(s.st_mtime)]


# ---------------------------------------------------------------- đọc tệp
def do_tep(p):
    d = json.loads(chay(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', p]).stdout)
    v = next((s for s in d['streams'] if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')), None)
    a = any(s['codec_type'] == 'audio' for s in d['streams'])
    k = {'dai': float(d['format'].get('duration') or 0), 'tieng': a, 'rong': 0, 'cao': 0, 'hdr': False}
    if v:
        w, h = v['width'], v['height']
        xoay = next((abs(int(float(s['rotation']))) for s in v.get('side_data_list', []) if 'rotation' in s), 0)
        if xoay in (90, 270): w, h = h, w
        k.update(rong=w, cao=h, hdr=v.get('color_transfer') in ('arib-std-b67', 'smpte2084'))
        if float(v.get('duration') or 0) > 0: k['dai'] = min(k['dai'] or 1e9, float(v['duration']))
    return k


def doc_am(p, tu=None, dai=None, loc=None):
    """Tiếng của tệp -> mảng (n, 2) ở SR."""
    c = ['ffmpeg', '-v', 'error', '-nostdin']
    if tu is not None: c += ['-ss', '%.3f' % tu]
    if dai is not None: c += ['-t', '%.3f' % dai]
    c += ['-i', p, '-vn']
    if loc: c += ['-af', loc]
    b = chay(c + ['-ac', '2', '-ar', SR, '-f', 'f32le', '-']).stdout
    return np.frombuffer(b, np.float32).reshape(-1, 2).copy()


def phong(co, dam='Bold'):
    f = ImageFont.truetype(PHONG_CHU, int(co))
    try: f.set_variation_by_name(dam)
    except Exception: pass
    return f


def mmss(t): return '%d:%04.1f' % (t // 60, t % 60)


def anh_tong(p, dai, ra, so=12, cot=4):
    """Một ảnh gồm nhiều khung hình có ghi giây, để xem cả cảnh trong một lần."""
    so = max(1, min(so, int(dai * 2) or 1)); o = []
    with tempfile.TemporaryDirectory() as t:
        for i in range(so):
            s = dai * (i + .5) / so; f = os.path.join(t, '%d.jpg' % i)
            try: ff('-v', 'error', '-ss', '%.2f' % s, '-i', p, '-frames:v', 1, '-vf', 'scale=360:360:force_original_aspect_ratio=decrease', f)
            except RuntimeError: continue
            if os.path.exists(f):
                im = Image.open(f).convert('RGB')
                im = ImageOps.expand(im, (0, 24, 0, 0), (0, 0, 0)); ImageDraw.Draw(im).text((6, 2), mmss(s), font=phong(16), fill=(255, 230, 60)); o.append(im)
    if not o: return None
    w, h = max(i.width for i in o), max(i.height for i in o); cot = min(cot if w >= h else 6, len(o))
    t = Image.new('RGB', (cot * (w + 4), math.ceil(len(o) / cot) * (h + 4)), (25, 25, 25))
    for i, im in enumerate(o): t.paste(im, ((i % cot) * (w + 4), (i // cot) * (h + 4)))
    t.save(ra, quality=85); return ra


# ---------------------------------------------------------------- chép lời
_MAY = {}
# Câu Whisper hay tự bịa ra khi cảnh chỉ có tiếng ồn
BIA = re.compile(r'ghiền mì gõ|la la school', re.I)


def may_nghe():
    if 'm' not in _MAY:
        try: from faster_whisper import WhisperModel
        except ImportError: loi_dung('chưa cài faster-whisper (xem mục Cài đặt trong SKILL.md)')
        ten = os.environ.get('WHISPER', 'small')
        try: _MAY['m'] = WhisperModel(ten, device='cpu', compute_type='int8', local_files_only=True)
        except Exception: _MAY['m'] = WhisperModel(ten, device='cpu', compute_type='int8')
    return _MAY['m']


def am_16k(p):
    """Tự giải mã bằng ffmpeg: PyAV bản mới không hợp với faster-whisper."""
    return np.frombuffer(chay(['ffmpeg', '-v', 'error', '-nostdin', '-i', p, '-vn', '-ac', 1, '-ar', 16000, '-f', 'f32le', '-']).stdout, np.float32).copy()


def chep_loi(p, kho, tieng='vi'):
    """Các câu nói kèm giờ từng chữ. Lưu thành tệp JSON: sửa chữ sai ngay trong đó cũng được."""
    os.makedirs(kho, exist_ok=True)
    f = os.path.join(kho, '%s_%s.json' % (os.path.splitext(os.path.basename(p))[0], ma(dau_tep(p), os.environ.get('WHISPER', 'small'), tieng)[:8]))
    if os.path.exists(f): return json.load(open(f, encoding='utf-8'))
    ds, _ = may_nghe().transcribe(am_16k(p), language=tieng, word_timestamps=True, vad_filter=True, condition_on_previous_text=False)
    ra = []
    for s in ds:
        if BIA.search(s.text): continue
        ra.append({'tu': round(s.start, 2), 'den': round(s.end, 2), 'loi': s.text.strip(), 'ngo': s.no_speech_prob > .6 or s.avg_logprob < -1,
                   'chu': [[round(w.start, 2), round(w.end, 2), w.word.strip()] for w in s.words or [] if w.word.strip()]})
    json.dump(ra, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); return ra


def vung_noi(p, cau, tu, den):
    """Các khoảng có tiếng người trong [tu, den], ghép giữa bộ dò giọng và giờ từng chữ."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    k = [(x['start'] / 16000, x['end'] / 16000) for x in get_speech_timestamps(am_16k(p), VadOptions(min_silence_duration_ms=300, speech_pad_ms=0))]
    k += [(a, b) for c in cau for a, b, _ in c['chu']]
    k = sorted((max(tu, a - .12), min(den, b + .2)) for a, b in k if b > tu and a < den)
    ra = []
    for a, b in k:
        if ra and a - ra[-1][1] < .35: ra[-1][1] = max(ra[-1][1], b)
        elif b - a > .1: ra.append([a, b])
    return ra


# ---------------------------------------------------------------- soi
def lenh_soi(a):
    os.makedirs(a.o, exist_ok=True)
    tep = sorted(os.path.join(g, f) for g, _, fs in os.walk(a.thu_muc) for f in fs if os.path.splitext(f)[1].lower() in DUOI_VIDEO and not f.startswith('.'))
    anh = sorted(os.path.join(g, f) for g, _, fs in os.walk(a.thu_muc) for f in fs if os.path.splitext(f)[1].lower() in DUOI_ANH)
    if not tep and not anh: loi_dung('không thấy video hay ảnh trong ' + a.thu_muc)

    def mot(x):
        i, p = x
        try: k = do_tep(p)
        except RuntimeError: return p, None, None
        return p, k, anh_tong(p, k['dai'], os.path.join(a.o, '%03d_%s.jpg' % (i, os.path.splitext(os.path.basename(p))[0]))) if k['rong'] else None
    with ThreadPoolExecutor(max(1, min(4, os.cpu_count() or 1))) as ex: kq = list(ex.map(mot, enumerate(tep, 1)))
    ra = []
    for p, k, h in kq:
        ra.append('\n## ' + p)
        if not k: ra.append('KHÔNG ĐỌC ĐƯỢC'); continue
        ra.append('dài %.1fs | %dx%d %s%s%s | ảnh: %s' % (k['dai'], k['rong'], k['cao'], 'dọc' if k['cao'] > k['rong'] else 'ngang', ' | HDR' if k['hdr'] else '', '' if k['tieng'] else ' | KHÔNG CÓ TIẾNG', h))
        if k['tieng'] and not a.khong_loi:
            for c in chep_loi(p, os.path.join(a.o, 'loi'), a.tieng): ra.append('  [%.1f-%.1f]%s %s' % (c['tu'], c['den'], ' (nghe chưa chắc)' if c['ngo'] else '', c['loi']))
    if anh: ra += ['\n## Ảnh'] + anh
    f = os.path.join(a.o, 'tom_tat.md'); open(f, 'w', encoding='utf-8').write('\n'.join(['# %d cảnh quay, %d ảnh' % (len(tep), len(anh))] + ra) + '\n')
    log('\n'.join(ra)); log('\nĐã ghi', f)


# ---------------------------------------------------------------- lồng tiếng
def tach_cau(t): return [x.strip() for x in re.split(r'(?<=[.!?…])\s+|\n+', t.strip()) if re.search(r'\w', x)]


_SO = 'không một hai ba bốn năm sáu bảy tám chín'.split()


def so_thanh_chu(n):
    """2500000 -> hai triệu năm trăm nghìn (giọng đọc hay vấp khi gặp số dài)."""
    def ba(x, du):
        a, b, c = x // 100, x // 10 % 10, x % 10; o = []
        if a or du: o += [_SO[a], 'trăm']
        if b == 1: o.append('mười')
        elif b: o += [_SO[b], 'mươi']
        elif c and o: o.append('linh')
        if c: o.append('mốt' if c == 1 and b > 1 else 'lăm' if c == 5 and b else _SO[c])
        return o
    if n == 0: return 'không'
    if n >= 10 ** 9: return (so_thanh_chu(n // 10 ** 9) + ' tỷ ' + (so_thanh_chu(n % 10 ** 9) if n % 10 ** 9 else '')).strip()
    o = []
    for m, ten in ((10 ** 6, 'triệu'), (1000, 'nghìn'), (1, '')):
        x = n // m % 1000
        if x: o += ba(x, bool(o)) + [ten]
    return ' '.join(o).strip()


def doi_so_tien(t):
    """Số có dấu chấm hàng nghìn, và số kèm đơn vị tiền, đổi thành chữ. Năm như 2026 giữ nguyên."""
    t = re.sub(r'(?<![\d.,])\d{1,3}(?:\.\d{3})+(?![\d]|[.,]\d)', lambda m: so_thanh_chu(int(m[0].replace('.', ''))), t)
    t = re.sub(r'(?<![\d.,])(\d{2,3})k(?!\w)', lambda m: so_thanh_chu(int(m[1]) * 1000), t)   # 50k, nhưng không đụng 4k, 8k
    t = re.sub(r'(?<![\d.,])(\d{4,})(?=\s*(?:đ|đồng|vnđ|vnd)(?!\w))', lambda m: so_thanh_chu(int(m[1])), t, flags=re.I)
    dv = '|'.join(_SO + ['mười', 'mươi', 'mốt', 'lăm', 'trăm', 'nghìn', 'triệu', 'tỷ'])
    return re.sub(r'((?:^|\s)(?:%s)|\d)\s*(?:vnđ|vnd|đ)(?!\w)' % dv, r'\1 đồng', t, flags=re.I)


def doc_loi(cau, da, work):
    """Đọc từng câu, Whisper nghe lại, câu chưa rõ thì đọc lại tối đa 2 lần. Trả về {câu: mảng mono}."""
    sys.path.insert(0, os.path.join(KHO, 'ke_chuyen'))
    import dung_phim as dp                                    # dùng chung cách làm sạch lời và bảng phát âm của kho
    from scipy.signal import resample_poly
    kho = os.path.join(work, 'giong'); os.makedirs(kho, exist_ok=True)
    rx, mp = dp.phat_am(); mp.update({k.lower(): v for k, v in (da.get('phat_am') or {}).items()})
    if mp: rx = re.compile(r'(?<!\w)(' + '|'.join(re.escape(k) for k in sorted(mp, key=len, reverse=True)) + r')(?!\w)', re.I)
    gia = bool(os.environ.get('FAKE_TTS')); mau = da.get('giong_mau'); giong = da.get('giong') or 'auto:nu'
    viec = {}
    for c in cau:
        s = dp.sach(doi_so_tien(c), rx, mp); viec[c] = (s, os.path.join(kho, ma(s, giong, dau_tep(mau) if mau else None, gia) + '.wav'))
    can = {f: s for s, f in viec.values() if not os.path.exists(f)}
    if can and gia:
        for f, s in can.items():
            t = np.arange(int(SR * max(.8, len(s.split()) / 4.2))) / SR
            ghi_wav(f, .12 * np.sin(2 * np.pi * 180 * t) * np.abs(np.sin(9 * t)))
    elif can:
        diem = {f: -1 for f in can}; con = list(can)
        for lan in range(3):
            tam = [f[:-4] + '_%d.wav' % lan for f in con]; job = os.path.join(work, 'giong.json')
            json.dump({'texts': [can[f] for f in con], 'outs': tam, 'voice': giong, 'ref_audio': mau}, open(job, 'w', encoding='utf-8'), ensure_ascii=False)
            log('  đọc %d câu%s' % (len(con), ' (đọc lại)' if lan else ''))
            p = subprocess.run([sys.executable, os.path.join(KHO, 'engine', 'vieneu_worker.py'), job], capture_output=True, text=True, encoding='utf-8')
            if p.returncode: loi_dung('VieNeu-TTS hỏng:\n' + p.stderr[-1500:])
            hong = []
            for f, t in zip(con, tam):
                nghe = ' '.join(s.text for s in may_nghe().transcribe(am_16k(t), language='vi', beam_size=3)[0])
                d = difflib.SequenceMatcher(None, dp.so_chu(dp.tron(can[f])), dp.so_chu(dp.tron(doi_so_tien(nghe)))).ratio() if dp.co_tieng(t) else 0
                if d > diem[f]: diem[f] = d; shutil.copyfile(t, f)
                os.remove(t)
                if diem[f] < .85: hong.append(f)
            con = hong
            if not con: break
        for f in con: bao('giọng đọc có thể chưa rõ (%.2f): %s' % (diem[f], can[f]))
    return {c: resample_poly(dp.doc_wav(f), 160, 147).astype(np.float32) for c, (_, f) in viec.items()}


def ghi_wav(f, x):
    import wave
    x = np.asarray(x); k = 1 if x.ndim == 1 else x.shape[1]
    with wave.open(f, 'wb') as w:
        w.setnchannels(k); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())


# ---------------------------------------------------------------- hình
MAU = {'am': 'eq=saturation=1.12:contrast=1.04,colorbalance=rm=.05:bm=-.05', 'lanh': 'eq=saturation=1.02:contrast=1.05,colorbalance=rm=-.04:bm=.05',
       'tuoi': 'eq=saturation=1.25:contrast=1.06:brightness=.01', 'phim': 'eq=saturation=.88:contrast=1.08,colorbalance=rs=-.03:bs=.05:rh=.05:bh=-.04',
       'den_trang': 'hue=s=0,eq=contrast=1.1'}
HIEU_UNG = ('zoom_vao', 'zoom_ra')
CHUYEN = ('cat', 'den', 'trang')


def ve_the(t, W, H, f):
    """Thẻ chữ tự dựng: tiêu đề, bảng thông số, bảng chi phí, chấm điểm."""
    mau = t.get('mau', '#14213d'); nhan = t.get('mau_nhan', '#ffb703'); im = Image.new('RGB', (W, H), mau); d = ImageDraw.Draw(im)
    le = int(W * .08); rong = W - 2 * le; u = min(W, H) / 1080; dong = t.get('dong') or []

    def xuong(s, ph, rg):
        o = ['']
        for w in s.split():
            n = (o[-1] + ' ' + w).strip()
            if o[-1] and d.textlength(n, font=ph) > rg: o.append(w)
            else: o[-1] = n
        return o
    pt = phong((84 if dong else 120) * u, 'ExtraBold'); td = xuong(t.get('tieu_de', ''), pt, rong)
    cd = min(64 * u, (H * .8 - len(td) * pt.size * 1.2) / max(1, len(dong)) / 1.75); pd, pb = phong(cd, 'Medium'), phong(cd, 'Bold')
    if cd < 28 * u: bao('thẻ "%s" quá nhiều dòng, chữ sẽ nhỏ' % t.get('tieu_de', ''))
    y = (H - (len(td) * pt.size * 1.2 + (30 * u + len(dong) * cd * 1.75 if dong else 0))) / 2
    for s in td:
        d.text((le if dong else (W - d.textlength(s, font=pt)) / 2, y), s, font=pt, fill='white'); y += pt.size * 1.2
    if dong:
        d.rectangle((le, y + 6 * u, le + 150 * u, y + 14 * u), fill=nhan); y += 40 * u
    for x in dong:
        a, b = (x + [''])[:2] if isinstance(x, list) else (x, '')
        if d.textlength(str(a), font=pd) + d.textlength(str(b), font=pb) > rong: bao('dòng quá dài trên thẻ: %s %s' % (a, b))
        d.text((le, y), str(a), font=pd, fill='white')
        if b != '': d.text((W - le - d.textlength(str(b), font=pb), y), str(b), font=pb, fill=nhan)
        y += cd * 1.75
    im.save(f)


def khung_loc(c, k, W, H, n, w, h):
    """Chuỗi bộ lọc đưa một đoạn về đúng cỡ, màu, hiệu ứng. W,H: cỡ thiết kế; w,h: cỡ xuất."""
    v = []
    if k.get('hdr'): v.append('zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p')
    if c.get('chong_rung'): v.append('deshake=rx=32:ry=32')
    v.append('setpts=(PTS-STARTPTS)/%s,fps=%d' % (c.get('toc_do', 1), FPS))
    dau = ','.join(v); cheo = abs(math.log((k['rong'] / k['cao']) / (W / H))) > .25
    if c.get('khung', 'mo' if cheo else 'cat') == 'mo':
        g = '[0:v]%s,split[a][b];[a]scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,boxblur=%d:2,eq=brightness=-.12[n];[b]scale=%d:%d:force_original_aspect_ratio=decrease[t];[n][t]overlay=(W-w)/2:(H-h)/2' % (dau, w, h, w, h, max(4, w // 50), w, h)
    else:
        g = '[0:v]%s,scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d:(iw-ow)*%.3f:(ih-oh)*%.3f' % (dau, w, h, w, h, c.get('tam_x', .5), c.get('tam_y', .5))
    v = ['setsar=1']
    if c.get('mau'): v.append(MAU[c['mau']])
    if c.get('hieu_ung') in HIEU_UNG:
        z = '1+.1*on/%d' % n if c['hieu_ung'] == 'zoom_vao' else '1.1-.1*on/%d' % n
        v.append("scale=iw*2:ih*2,zoompan=z='%s':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=%dx%d:fps=%d" % (z, w, h, FPS))
    v.append('tpad=stop_mode=clone:stop_duration=%.2f' % (n / FPS))
    return g + ',' + ','.join(v)


def dung_hinh(d, W, H, nhap, kho):
    """Dựng hình một đoạn đúng d['n'] khung, có lưu lại để lần sau khỏi dựng."""
    c, n = d['canh'], d['n']; w, h = (W // 2, H // 2) if nhap else (W, H)
    k = d['k']; loc = khung_loc(c, k, W, H, n, w, h)
    for g, ten in ((d['vao'], 'in'), (d['ra'], 'out')):
        if g: loc += ',fade=t=%s:st=%.3f:d=0.25:color=%s' % (ten, 0 if ten == 'in' else n / FPS - .25, {'den': 'black', 'trang': 'white'}[g])
    loc += ',format=yuv420p[v]'
    f = os.path.join(kho, ma(dau_tep(d['tep']) if not c.get('the') else c['the'], d['tu'], n, loc) + '.mp4')
    if not os.path.exists(f):
        vao = ['-loop', 1, '-framerate', FPS, '-i', d['tep']] if d['tinh'] else ['-ss', '%.3f' % d['tu'], '-i', d['tep']]
        ff('-v', 'error', *vao, '-filter_complex', loc, '-map', '[v]', '-an', '-frames:v', n, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', 26 if nhap else 14, '-r', FPS, '-video_track_timescale', 15360, f + '.tam.mp4')
        os.replace(f + '.tam.mp4', f)
    return f


# ---------------------------------------------------------------- chữ trên hình
def gio_ass(t):
    c = max(0, round(t * 100)); return '%d:%02d:%02d.%02d' % (c // 360000, c // 6000 % 60, c // 100 % 60, c % 100)


def gio_srt(t):
    c = max(0, round(t * 1000)); return '%02d:%02d:%02d,%03d' % (c // 3600000, c // 60000 % 60, c // 1000 % 60, c % 1000)


def sach_ass(s): return s.replace('\\', '/').replace('{', '(').replace('}', ')').replace('\n', r'\N')


def chia_phu_de(chu, toi_da):
    """[[đầu, cuối, chữ]] -> các dòng ngắn: ngắt ở dấu câu, chỗ nghỉ, rồi chia đều để không lẻ một chữ."""
    cau, o = [], []
    for w in chu:
        if o and w[0] - o[-1][1] > .6: cau.append(o); o = []
        o.append(w)
        if re.search(r'[.!?…]$', w[2]): cau.append(o); o = []
    if o: cau.append(o)
    ra = []
    for c in cau:
        dai = lambda i, j: sum(len(w[2]) + 1 for w in c[i:j]) - 1
        muc = max(1, dai(0, len(c)) / math.ceil(dai(0, len(c)) / toi_da)); tot = [(0, 0)]     # tot[j] = (phạt, chỗ bắt đầu dòng cuối)
        for j in range(1, len(c) + 1):
            x = []
            for i in range(j):
                d = dai(i, j)
                if d > toi_da and j - i > 1: continue
                phat = ((d - muc) / muc) ** 2 + .05 - (.3 if c[j - 1][2][-1] in ',;:' else 0)
                x.append((tot[i][0] + phat, i))
            tot.append(min(x))
        j, dong = len(c), []
        while j: i = tot[j][1]; dong.append(c[i:j]); j = i
        ra += dong[::-1]
    return ra


def lam_ass(f, W, H, phu, chu, kieu, mau_nhan):
    u = min(W, H) / 1080; doc = H > W; r, g, b = (mau_nhan[i:i + 2] for i in (1, 3, 5)); mn = '&H00%s%s%s' % (b, g, r); mt = '&H%s%s%s&' % (b, g, r)
    day = int(H * (.22 if doc else .065)); st = lambda ten, co, mau, vien, bong, can, le, kv=1, mv='&H00141414': 'Style: %s,Montserrat Video,%d,%s,&H00FFFFFF,%s,&H80000000,-1,0,0,0,100,100,0,0,%d,%.1f,%.1f,%d,%d,%d,%d,1' % (ten, co * u, mau, mv, kv, vien * u, bong * u, can, W * .06, W * (.1 if doc else .06), le)
    tr = int(H * (.13 if doc else .07))
    o = ['[Script Info]', 'ScriptType: v4.00+', 'PlayResX: %d' % W, 'PlayResY: %d' % H, 'WrapStyle: 0', 'ScaledBorderAndShadow: yes', '', '[V4+ Styles]',
         'Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding',
         st('phu_de', 68 if doc else 54, '&H00FFFFFF', 4, 1.5, 2, day), st('tieu_de', 118, '&H00FFFFFF', 5, 3, 5, 0), st('dia_danh', 58, '&H00FFFFFF', 14, 0, 7, tr, 3, '&H00202020'),
         st('nhan', 66, '&H00141414', 16, 0, 8, tr, 3, mn), st('dong_ho', 84, mn, 4, 2, 7, tr), st('thong_so', 56, '&H00FFFFFF', 4, 2, 4 if not doc else 5, 0),
         '', '[Events]', 'Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text']
    sk = lambda a, b, s, t, l=0: o.append('Dialogue: %d,%s,%s,%s,,0,0,0,,%s' % (l, gio_ass(a), gio_ass(b), s, t))
    for i, d in enumerate(phu):
        a, e = d[0][0], d[-1][1]; sau = phu[i + 1][0][0] if i + 1 < len(phu) else 1e9; e = min(sau, max(e + .15, a + .7))
        if kieu == 'nhan_tu':
            for j, w in enumerate(d):
                x = a if j == 0 else w[0]; y = d[j + 1][0] if j + 1 < len(d) else e
                if y > x: sk(x, y, 'phu_de', ' '.join(('{\\c%s}%s{\\c&HFFFFFF&}' % (mt, sach_ass(q[2]))) if z == j else sach_ass(q[2]) for z, q in enumerate(d)))
        else: sk(a, e, 'phu_de', ' '.join(sach_ass(q[2]) for q in d))
    for c in chu:
        a, b, s, k = c['tu'], c['den'], c['chu'], c['kieu']
        if k == 'dia_danh': sk(a, b, k, '{\\move(%d,%d,%d,%d,0,350)\\fad(0,250)}%s' % (-W * .5, tr, W * .06, tr, sach_ass(s)), 1)
        elif k == 'thong_so':
            ds = s if isinstance(s, list) else s.split('\n'); cao = 86 * u; y0 = H / 2 - cao * (len(ds) - 1) / 2 - (H * .1 if doc else 0)
            for i, x in enumerate(ds):
                vt = '{\\pos(%d,%d)\\fad(200,200)}' % (W / 2 if doc else W * .06, y0 + i * cao)
                if a + i * .35 >= b: bao('dòng chữ "%s" chưa kịp hiện' % x)
                else: sk(a + i * .35, b, k, vt + sach_ass(x), 1)
        else: sk(a, b, k, '{\\fad(0,200)\\fscx70\\fscy70\\t(0,130,\\fscx106\\fscy106)\\t(130,220,\\fscx100\\fscy100)}' + sach_ass(s), 1)
    open(f, 'w', encoding='utf-8').write('\n'.join(o) + '\n')


KIEU_CHU = ('tieu_de', 'dia_danh', 'nhan', 'dong_ho', 'thong_so')
KHOA_DA = {'ten', 'huong', 'giong', 'giong_mau', 'nhac', 'nhac_to', 'phu_de', 'mau_nhan', 'phat_am', 'sua_chu', 'tieng', 'canh', 'ghi_chu'}
KHOA_CANH = {'file', 'anh', 'the', 'tu', 'den', 'dai', 'loi', 'tieng_goc', 'bo_lang', 'toc_do', 'khung', 'tam_x', 'tam_y', 'mau', 'hieu_ung', 'chong_rung', 'chuyen', 'chu', 'phu_de', 'ghi_chu'}


# ---------------------------------------------------------------- dựng
def doc_du_an(p):
    try: da = json.load(open(p, encoding='utf-8'))
    except ValueError as e: loi_dung('%s không đúng JSON: %s' % (p, e))
    goc = os.path.dirname(os.path.abspath(p)); sai = []
    tim = lambda f: f if os.path.isabs(f) else os.path.join(goc, f)
    sai += ['khóa lạ "%s"' % k for k in set(da) - KHOA_DA]
    con = json.dumps(da, ensure_ascii=False).count('[CẦN ĐIỀN')
    if con: sai.append('còn %d chỗ [CẦN ĐIỀN] chưa có nội dung' % con)
    if da.get('giong_mau'): da['giong_mau'] = tim(da['giong_mau'])
    nhac = da.get('nhac')
    if nhac:
        co_san = os.path.join(KHO, 'engine', 'assets', 'nhac', nhac + '.m4a'); da['nhac'] = co_san if os.path.exists(co_san) else tim(nhac)
    for k in ('nhac', 'giong_mau'):
        if da.get(k) and not os.path.exists(da[k]): sai.append('không thấy tệp %s: %s' % (k, da[k]))
    h = da.get('huong') or ['ngang']; da['huong'] = [h] if isinstance(h, str) else h
    sai += ['huong "%s" phải là một trong %s' % (x, '/'.join(CO)) for x in da['huong'] if x not in CO]
    if da.setdefault('phu_de', 'cau') not in ('cau', 'nhan_tu', 'khong'): sai.append('phu_de phải là cau / nhan_tu / khong')
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', da.setdefault('mau_nhan', '#ffd60a')): sai.append('mau_nhan phải có dạng #rrggbb')
    if not da.get('canh'): sai.append('chưa có cảnh nào trong "canh"')
    for i, c in enumerate(da.get('canh') or [], 1):
        s = lambda x: sai.append('cảnh %d: %s' % (i, x))
        for k in set(c) - KHOA_CANH: s('khóa lạ "%s"' % k)
        ng = [k for k in ('file', 'anh', 'the') if c.get(k)]
        if len(ng) != 1: s('phải có đúng một trong file / anh / the')
        for k in ('file', 'anh'):
            if c.get(k):
                c[k] = tim(c[k])
                if not os.path.exists(c[k]): s('không thấy tệp ' + c[k])
        if c.get('mau') and c['mau'] not in MAU: s('mau phải là ' + '/'.join(MAU))
        if c.get('hieu_ung') and c['hieu_ung'] not in HIEU_UNG: s('hieu_ung phải là ' + '/'.join(HIEU_UNG))
        if c.get('chuyen', 'cat') not in CHUYEN: s('chuyen phải là ' + '/'.join(CHUYEN))
        if c.get('khung', 'mo') not in ('mo', 'cat'): s('khung phải là mo / cat')
        if not .25 <= c.get('toc_do', 1) <= 20: s('toc_do phải từ 0.25 tới 20')
        if c.get('bo_lang') and (c.get('loi') or not c.get('file')): s('bo_lang chỉ dùng cho cảnh quay giữ tiếng nói gốc, không kèm loi')
        if 'den' in c and c['den'] <= c.get('tu', 0): s('den phải lớn hơn tu')
        x = c.get('chu') or []; c['chu'] = [x] if isinstance(x, dict) else x
        for y in c['chu']:
            if y.get('kieu') not in KIEU_CHU: s('chữ: kieu phải là ' + '/'.join(KIEU_CHU))
            if not y.get('chu'): s('chữ: thiếu "chu"')
    if sai: loi_dung('du_an.json có chỗ cần sửa:\n- ' + '\n- '.join(sai))
    da.setdefault('ten', os.path.splitext(os.path.basename(p))[0]); return da, goc



def sua_cau(chu, da):
    """Sửa chữ nghe sai trên cả câu (chỗ sai có thể dài nhiều chữ), giữ nguyên giờ."""
    if not da.get('sua_chu') or not chu: return chu
    for a, b in da['sua_chu'].items():
        x = a.lower().split(); i = 0
        while x and i + len(x) <= len(chu):
            o = chu[i:i + len(x)]
            if [re.sub(r'^\W+|\W+$', '', w[2]).lower() for w in o] == [re.sub(r'^\W+|\W+$', '', w) for w in x]:
                duoi = re.search(r'\W*$', o[-1][2]).group(); chu[i:i + len(x)] = [[o[0][0], o[-1][1], b + duoi]]
            i += 1
    return chu


def lap_dong_thoi_gian(da, work):
    """Đổi danh sách cảnh thành các đoạn hình, tiếng, phụ đề với giờ chính xác tới từng khung."""
    cau = list(dict.fromkeys(s for c in da['canh'] if c.get('loi') for s in tach_cau(c['loi'])))
    giong = doc_loi(cau, da, work) if cau else {}
    doan, am, phu, chu, noi, ke = [], [], [], [], [], []; khung = 0
    for i, c in enumerate(da['canh'], 1):
        t0 = khung / FPS; toc = c.get('toc_do', 1); tinh = not c.get('file'); loi = c.get('loi'); doc = []; dai_doc = 0
        if loi:
            x = .15
            for s in tach_cau(loi):
                g = giong[s]; d = len(g) / SR; am.append((t0 + x, np.repeat(g[:, None], 2, 1), 1.0)); noi.append((t0 + x, t0 + x + d)); doc.append((t0 + x, d, s)); x += d + .22
            dai_doc = x + .15
        if tinh:
            D = max(c.get('dai', 0), dai_doc) or 3.5; khoang = [(0, D)]
            k = {'rong': 16, 'cao': 9, 'tieng': False}
            if c.get('anh'):
                im = ImageOps.exif_transpose(Image.open(c['anh'])); k.update(rong=im.width, cao=im.height)
        else:
            k = do_tep(c['file']); tu = c.get('tu', 0); den = min(c.get('den', k['dai']), k['dai'])
            if tu >= k['dai']: loi_dung('cảnh %d: tu=%s vượt quá độ dài %.1fs của %s' % (i, tu, k['dai'], c['file']))
            if 'den' in c and c['den'] > k['dai'] + .1: bao('cảnh %d: den=%s vượt độ dài %.1fs, cắt tới hết' % (i, c['den'], k['dai']))
            if loi:
                can = dai_doc * toc
                if 'den' not in c or den - tu < can: den = tu + can
                if den > k['dai'] + .05: bao('cảnh %d: lời đọc dài hơn hình %.1fs, hình cuối sẽ đứng yên' % (i, (den - k['dai']) / toc))
            khoang = [(tu, den)]
        to = c.get('tieng_goc', .12 if loi else 1.0); giu_noi = k['tieng'] and not loi and to >= .5 and toc == 1 and c.get('phu_de', True)
        loi_goc = chep_loi(c['file'], os.path.join(work, 'loi'), da.get('tieng', 'vi')) if (giu_noi and da['phu_de'] != 'khong') or c.get('bo_lang') else []
        if c.get('bo_lang') and k['tieng']:
            v = vung_noi(c['file'], loi_goc, *khoang[0])
            if v: khoang = v
            else: bao('cảnh %d: không nghe thấy tiếng nói, giữ nguyên' % i)
        for j, (a, b) in enumerate(khoang):
            n = max(1, round((b - a) / toc * FPS)); dau = khung / FPS
            doan.append({'canh': c, 'tep': c.get('file') or c.get('anh'), 'tinh': tinh, 'k': k, 'tu': a, 'n': n, 'vao': None, 'ra': None, 'so': i, 'dau': j == 0})
            if k['tieng'] and to > 0:
                x = doc_am(c['file'], a, n / FPS * toc, None if toc == 1 else ','.join(he_toc(toc)))[:round(n / FPS * SR)]; m = min(480, len(x) // 2)
                if m: r = np.linspace(0, 1, m)[:, None]; x[:m] *= r; x[-m:] *= r[::-1]
                am.append((dau, x, to))
            for s in loi_goc:
                ch = [[max(0, w[0] - a) + dau, min(b, w[1]) - a + dau, w[2]] for w in s['chu'] if a - .01 <= (w[0] + w[1]) / 2 < b]
                if ch:
                    if giu_noi:
                        phu += [('goc', sua_cau(ch, da))]; noi.append((ch[0][0], ch[-1][1]))
            khung += n
        for a, d, s in doc:
            w = s.split(); L = sum(len(q) + 1 for q in w); x = a; ch = []
            for q in w: e = x + d * (len(q) + 1) / L; ch.append([x, e, q]); x = e
            phu.append(('doc', sua_cau(ch, da)))
        t1 = khung / FPS
        for y in c['chu']:
            a = t0 + y.get('tu', .2); b = min(t1, t0 + y['den'] if 'den' in y else t1)
            if b - a < .3: bao('cảnh %d: chữ "%s" hiện quá ngắn hoặc nằm ngoài cảnh' % (i, y['chu'])); continue
            chu.append({'tu': a, 'den': b, 'chu': y['chu'], 'kieu': y['kieu']})
        ke.append((i, t0, t1, os.path.basename(c.get('file') or c.get('anh') or 'thẻ: ' + str(c['the'].get('tieu_de', ''))), loi or ' '.join(s['loi'] for s in loi_goc)[:70]))
    for x, y in zip(doan, doan[1:]):                          # chuyển cảnh: mờ về đen/trắng rồi sáng lên, không đổi giờ
        g = y['canh'].get('chuyen', 'cat')
        if y['dau'] and g != 'cat':
            if min(x['n'], y['n']) < 12: bao('cảnh %d quá ngắn để chuyển mờ, dùng cắt thẳng' % y['so'])
            else: x['ra'] = y['vao'] = g
    return doan, am, [p[1] for p in phu], chu, noi, khung, ke


def he_toc(t):
    o = []
    while t > 2: o.append('atempo=2'); t /= 2
    while t < .5: o.append('atempo=.5'); t *= 2
    return o + ['atempo=%.4f' % t]


def tron_am(am, noi, khung, da, f):
    n = round(khung / FPS * SR); x = np.zeros((n, 2), np.float32)
    for t, a, to in am:
        i = round(t * SR); a = a[:max(0, n - i)]; x[i:i + len(a)] += a * to
    if da.get('nhac'):
        m = doc_am(da['nhac']); m /= np.sqrt((m ** 2).mean()) + 1e-9; m = np.tile(m, (n // len(m) + 1, 1))[:n]
        h = SR // 20; e = np.ones(n // h + 2)                 # nhạc tự nhỏ lại khi có người nói
        for a, b in noi: e[max(0, int(a * 20) - 4):int(b * 20) + 9] = .32
        e = np.convolve(np.pad(e, 4, 'edge'), np.ones(9) / 9, 'valid'); e = np.interp(np.arange(n), np.arange(len(e)) * h, e)
        q = min(n, SR * 2); e[-q:] *= np.linspace(1, 0, q); x += (m * e[:, None]).astype(np.float32) * .1 * da.get('nhac_to', 1)
    d = np.abs(x).max()
    if d > .98: x *= .98 / d
    ghi_wav(f, x); return d > 1e-4


def lenh_dung(a):
    da, goc = doc_du_an(a.du_an); work = os.path.join(goc, 'tam'); ra = os.path.join(goc, 'ra'); kho = os.path.join(work, 'hinh')
    for d in (kho, ra, os.path.join(work, 'chu')): os.makedirs(d, exist_ok=True)
    shutil.copyfile(os.path.join(DAY, '..', 'chu', 'Montserrat-Bold.ttf'), os.path.join(work, 'chu', 'Montserrat-Bold.ttf'))
    log('1/4 lời và giờ'); doan, am, phu_tho, chu, noi, khung, ke = lap_dong_thoi_gian(da, work)
    log('2/4 tiếng'); co_am = tron_am(am, noi, khung, da, os.path.join(work, 'tieng.wav')); ket = []
    for huong in da['huong']:
        W, H = CO[huong]; log('3/4 hình %s (%d đoạn, %.1fs)' % (huong, len(doan), khung / FPS))
        for i, d in enumerate(doan):
            if d['canh'].get('the'):
                d['tep'] = os.path.join(work, 'the_%s_%d.png' % (huong, i)); ve_the(d['canh']['the'], W, H, d['tep']); d['k'] = {'rong': W, 'cao': H, 'tieng': False}
            elif d['canh'].get('anh'):                        # xoay đúng chiều theo điện thoại và đổi về RGB
                p = os.path.join(work, 'anh_%d.png' % i); im = ImageOps.exif_transpose(Image.open(d['canh']['anh'])).convert('RGB'); im.thumbnail((3840, 3840))
                if not os.path.exists(p) or os.path.getmtime(p) < os.path.getmtime(d['canh']['anh']) or Image.open(p).size != im.size: im.save(p)
                d['tep'] = p
        with ThreadPoolExecutor(max(1, min(3, (os.cpu_count() or 2) // 2))) as ex: tep = list(ex.map(lambda d: dung_hinh(d, W, H, a.nhap, kho), doan))
        open(os.path.join(work, 'noi.txt'), 'w', encoding='utf-8').write(''.join("file 'hinh/%s'\n" % os.path.basename(t) for t in tep))
        phu = [] if da['phu_de'] == 'khong' else [x for c in phu_tho for x in chia_phu_de(c, 26 if H > W else 44)]
        phu.sort(key=lambda d: d[0][0]); lam_ass(os.path.join(work, 'chu.ass'), W, H, phu, chu, da['phu_de'], da['mau_nhan'])
        ten = re.sub(r'[^\w-]+', '_', da['ten']).strip('_') + '_' + huong; f = os.path.join(ra, ten + ('_nhap' if a.nhap else '') + '.mp4')
        log('4/4 ghép ->', f)
        ff('-v', 'error', '-f', 'concat', '-safe', 0, '-i', 'noi.txt', '-i', 'tieng.wav', '-vf', 'ass=chu.ass:fontsdir=chu', *(['-af', 'loudnorm=I=-14:TP=-1.5:LRA=11'] if co_am else []),
           '-c:v', 'libx264', '-preset', 'veryfast' if a.nhap else 'medium', '-crf', 27 if a.nhap else 19, '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
           '-c:a', 'aac', '-b:a', '192k', '-ar', SR, '-movflags', '+faststart', '-t', '%.3f' % (khung / FPS), os.path.abspath(f), cwd=work)
        if phu: open(os.path.join(ra, ten + '.srt'), 'w', encoding='utf-8').write('\n'.join('%d\n%s --> %s\n%s\n' % (i, gio_srt(d[0][0]), gio_srt(d[-1][1]), ' '.join(w[2] for w in d)) for i, d in enumerate(phu, 1)))
        ket.append(f)
    log('\nDòng thời gian:')
    for i, x, y, t, l in ke: log('  %2d  %s-%s  %s%s' % (i, mmss(x), mmss(y), t, '  | ' + l if l else ''))
    for f in ket: kiem(f, khung / FPS, co_am)
    if CANH_BAO: log('\nCần xem lại:\n- ' + '\n- '.join(CANH_BAO))


# ---------------------------------------------------------------- kiểm
def kiem(f, can=None, co_am=True):
    k = do_tep(f); log('\n' + f); log('  %.1fs | %dx%d | %.1f MB' % (k['dai'], k['rong'], k['cao'], os.path.getsize(f) / 1e6))
    if can and abs(k['dai'] - can) > .15: bao('độ dài %.2fs khác dự tính %.2fs' % (k['dai'], can))
    af = ['-af', 'ebur128=peak=true'] if k['tieng'] else []
    s = ff('-i', f, '-vf', 'scale=320:-2,blackdetect=d=.6:pix_th=.06,freezedetect=n=.0005:d=4', *af, '-f', 'null', '-').stderr.decode('utf-8', 'replace')
    for m in re.finditer(r'black_start:([\d.]+) black_end:([\d.]+)', s): bao('màn hình đen %s-%s' % (mmss(float(m[1])), mmss(float(m[2]))))
    for m in re.finditer(r'freeze_start: ([\d.]+)', s): bao('hình đứng yên lâu từ %s' % mmss(float(m[1])))
    m = re.findall(r'I:\s+(-?[\d.]+) LUFS', s)
    if m and co_am:
        log('  độ to %s LUFS (chuẩn mạng xã hội khoảng -14)' % m[-1])
        if abs(float(m[-1]) + 14) > 3: bao('độ to %s LUFS lệch nhiều so với -14' % m[-1])
    elif not co_am: bao('video không có tiếng')
    log('  ảnh soát:', anh_tong(f, k['dai'], os.path.splitext(f)[0] + '_xem.jpg', 16))


def main():
    for t in ('ffmpeg', 'ffprobe'):
        if not shutil.which(t): loi_dung('chưa cài %s' % t)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest='lenh', required=True)
    s = q.add_parser('soi'); s.add_argument('thu_muc'); s.add_argument('-o', default='soi'); s.add_argument('--khong-loi', action='store_true'); s.add_argument('--tieng', default='vi'); s.set_defaults(f=lenh_soi)
    s = q.add_parser('dung'); s.add_argument('du_an'); s.add_argument('--nhap', action='store_true'); s.set_defaults(f=lenh_dung)
    s = q.add_parser('kiem'); s.add_argument('video'); s.set_defaults(f=lambda a: kiem(a.video))
    s = q.add_parser('giong'); s.set_defaults(f=lenh_giong)
    a = p.parse_args(); a.f(a)


def lenh_giong(a):
    with tempfile.TemporaryDirectory() as t:
        f = os.path.join(t, 'j.json'); json.dump({'list': True}, open(f, 'w'))
        p = subprocess.run([sys.executable, os.path.join(KHO, 'engine', 'vieneu_worker.py'), f], capture_output=True, text=True, encoding='utf-8')
        if p.returncode: loi_dung('VieNeu-TTS hỏng:\n' + p.stderr[-800:])
        log('\n'.join(l[6:] for l in p.stdout.splitlines() if l.startswith('VOICE\t')))


if __name__ == '__main__': main()
