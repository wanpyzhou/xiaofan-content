#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描 图案/、小贴士/、提醒文案.txt，生成 App 读取的 manifest.json 和 shapes/ 里的图片。
只用 Python 自带的库（Mac 自带 python3 即可）；缩小图片用 Mac 自带的 sips。
一般不用直接运行它，双击「发布.command」会自动调用。"""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHAPES_SRC = os.path.join(ROOT, '图案')
TIPS_SRC = os.path.join(ROOT, '小贴士')
REMINDERS = os.path.join(ROOT, '提醒文案.txt')
OUT_SHAPES = os.path.join(ROOT, 'shapes')
SOURCE_INDEX = os.path.join(OUT_SHAPES, 'sources.json')
MANIFEST = os.path.join(ROOT, 'manifest.json')
MAX_SIDE = 1000  # 图片长边最多 1000 像素，手机下载快一点

TAGS = {
    '血脂': 'lipids', '血脂偏高': 'lipids',
    '饭局': 'dinners', '饭局多': 'dinners',
    '抽烟': 'smoking', '吸烟': 'smoking',
    '喝酒': 'drinking', '要喝酒': 'drinking', '酒': 'drinking',
    '嗓子': 'talking', '护嗓': 'talking', '说话': 'talking', '说话多': 'talking',
}
COLORS = {'蓝', '绿', '橙', '粉', '紫', '青', '棕', '红'}

errors = []
notes = []


def sha1_file(path):
    with open(path, 'rb') as f:
        return hashlib.sha1(f.read()).hexdigest()


def png_size(path):
    with open(path, 'rb') as f:
        head = f.read(24)
    if len(head) < 24 or head[:8] != b'\x89PNG\r\n\x1a\n':
        return None
    return struct.unpack('>II', head[16:24])


def visible(name):
    return not name.startswith('.') and not name.startswith('_')


def shrink(src, dst):
    size = png_size(src)
    if size and max(size) > MAX_SIDE and shutil.which('sips'):
        subprocess.run(['sips', '-Z', str(MAX_SIDE), src, '--out', dst],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        shutil.copyfile(src, dst)


# ---------- 图案 ----------

def build_shapes():
    os.makedirs(OUT_SHAPES, exist_ok=True)
    try:
        with open(SOURCE_INDEX, encoding='utf-8') as f:
            sources = json.load(f)
    except (OSError, ValueError):
        sources = {}
    new_sources = {}
    shapes = []
    if not os.path.isdir(SHAPES_SRC):
        return shapes, new_sources
    for name in sorted(os.listdir(SHAPES_SRC)):
        folder = os.path.join(SHAPES_SRC, name)
        if not visible(name) or not os.path.isdir(folder):
            continue
        pngs = [f for f in os.listdir(folder) if f.lower().endswith('.png') and visible(f)]
        sil = [f for f in pngs if '剪影' in f or 'silhouette' in f.lower()]
        full = [f for f in pngs if f not in sil]
        if len(full) != 1 or len(sil) != 1:
            errors.append('图案「%s」：文件夹里要正好有 2 张 PNG，一张彩色、一张名字里带“剪影”（现在彩色 %d 张、剪影 %d 张）'
                          % (name, len(full), len(sil)))
            continue
        full_src = os.path.join(folder, full[0])
        sil_src = os.path.join(folder, sil[0])
        fs, ss = png_size(full_src), png_size(sil_src)
        if not fs or not ss:
            errors.append('图案「%s」：图片不是真正的 PNG 文件' % name)
            continue
        if fs != ss:
            errors.append('图案「%s」：彩色图 %dx%d 和剪影 %dx%d 尺寸不一样，要一样大、位置对齐' % (name, fs[0], fs[1], ss[0], ss[1]))
            continue
        sid = 's' + hashlib.sha1(name.encode('utf-8')).hexdigest()[:10]
        out_full = os.path.join(OUT_SHAPES, sid + '-full.png')
        out_sil = os.path.join(OUT_SHAPES, sid + '-silhouette.png')
        src_key = [sha1_file(full_src), sha1_file(sil_src)]
        # 原图没变就不重新缩小，免得手机重复下载
        if sources.get(sid) != src_key or not os.path.exists(out_full) or not os.path.exists(out_sil):
            shrink(full_src, out_full)
            shrink(sil_src, out_sil)
            notes.append('图案「%s」：已处理图片' % name)
        new_sources[sid] = src_key
        intro = ''
        intro_path = os.path.join(folder, '介绍.txt')
        if os.path.exists(intro_path):
            with open(intro_path, encoding='utf-8') as f:
                lines = [l.strip() for l in f.read().splitlines() if l.strip()]
            intro = lines[0] if lines else ''
        shapes.append({
            'id': sid,
            'name': name,
            'intro': intro,
            'full': 'shapes/%s-full.png' % sid,
            'silhouette': 'shapes/%s-silhouette.png' % sid,
            'fullHash': sha1_file(out_full)[:12],
            'silhouetteHash': sha1_file(out_sil)[:12],
        })
    # 删掉已经没有对应文件夹的旧图片（已经下载到他手机上的不受影响）
    keep = set()
    for s in shapes:
        keep.add(os.path.basename(s['full']))
        keep.add(os.path.basename(s['silhouette']))
    for f in os.listdir(OUT_SHAPES):
        if f.endswith('.png') and f not in keep:
            os.remove(os.path.join(OUT_SHAPES, f))
    return shapes, new_sources


# ---------- 小贴士 ----------

def split_kv(line):
    for sep in ('：', ':'):
        if sep in line:
            k, v = line.split(sep, 1)
            return k.strip(), v.strip()
    return None, None


def parse_tip(path, stem):
    with open(path, encoding='utf-8') as f:
        lines = f.read().splitlines()
    tip = {'id': 1000 + int(hashlib.sha1(stem.encode('utf-8')).hexdigest()[:8], 16) % 900000,
           'title': '', 'pages': []}
    page = None
    for raw in lines:
        line = raw.strip()
        if line.startswith('##'):
            page = {'title': line.lstrip('#').strip(), 'body': []}
            tip['pages'].append(page)
            continue
        if page is None:
            k, v = split_kv(line)
            if k == '标题':
                tip['title'] = v
            elif k == '图标' and v:
                tip['symbol'] = v
            elif k == '颜色' and v:
                if v not in COLORS and not (v.lstrip('#') and all(c in '0123456789abcdefABCDEF' for c in v.lstrip('#'))):
                    errors.append('小贴士「%s」：颜色只能写 %s 或 #16a9dd 这种' % (stem, '/'.join(sorted(COLORS))))
                tip['color'] = v
            elif k == '类别' and v:
                tags = []
                for word in v.replace('，', '、').replace(',', '、').replace(' ', '、').split('、'):
                    word = word.strip()
                    if not word:
                        continue
                    if word in TAGS:
                        tags.append(TAGS[word])
                    else:
                        errors.append('小贴士「%s」：不认识的类别「%s」，可以写：血脂、饭局、抽烟、喝酒、嗓子' % (stem, word))
                if tags:
                    tip['tags'] = sorted(set(tags))
        else:
            page['body'].append(line)
    for p in tip['pages']:
        body = '\n'.join(p['body']).strip()
        while '\n\n\n' in body:
            body = body.replace('\n\n\n', '\n\n')
        p['body'] = body
    tip['pages'] = [p for p in tip['pages'] if p['title'] or p['body']]
    if not tip['title']:
        errors.append('小贴士「%s」：第一行要写“标题：……”' % stem)
    if not tip['pages']:
        errors.append('小贴士「%s」：至少要有一页，用“## 页标题”开头' % stem)
    for p in tip['pages']:
        if not p['title'] or not p['body']:
            errors.append('小贴士「%s」：每一页都要有“## 页标题”和下面的内容' % stem)
    return tip


def build_tips():
    tips = []
    if not os.path.isdir(TIPS_SRC):
        return tips
    for f in sorted(os.listdir(TIPS_SRC)):
        if f.endswith('.txt') and visible(f):
            tips.append(parse_tip(os.path.join(TIPS_SRC, f), f[:-4]))
    ids = [t['id'] for t in tips]
    if len(ids) != len(set(ids)):
        errors.append('有两条小贴士编号撞了，请把其中一个文件改个名字')
    return tips


# ---------- 提醒文案 ----------

def build_reminders():
    if not os.path.exists(REMINDERS):
        return []
    with open(REMINDERS, encoding='utf-8') as f:
        return [l.strip() for l in f.read().splitlines() if l.strip() and not l.strip().startswith('#')]


def main():
    shapes, sources = build_shapes()
    tips = build_tips()
    reminders = build_reminders()
    if errors:
        print('有问题，没有生成清单：')
        for e in errors:
            print('  - ' + e)
        sys.exit(1)
    with open(SOURCE_INDEX, 'w', encoding='utf-8') as f:
        json.dump(sources, f, ensure_ascii=False, indent=1, sort_keys=True)
    manifest = {'shapes': shapes, 'tips': tips, 'reminders': reminders}
    try:
        with open(MANIFEST, encoding='utf-8') as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = {}
    old_version = old.pop('version', None)
    old.pop('updated', None)
    if old == manifest and old_version:
        manifest = dict(version=old_version, **manifest)
        changed = False
    else:
        manifest = dict(version=int(time.strftime('%Y%m%d%H%M%S')), **manifest)
        changed = True
    manifest['updated'] = time.strftime('%Y-%m-%d %H:%M')  if changed else old_updated(MANIFEST)
    with open(MANIFEST, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write('\n')
    for n in notes:
        print(n)
    print('清单%s：图案 %d 个，小贴士 %d 条，提醒文案 %d 句。'
          % ('已更新' if changed else '没有变化', len(shapes), len(tips), len(reminders)))


def old_updated(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f).get('updated', '')
    except (OSError, ValueError):
        return ''


if __name__ == '__main__':
    main()
