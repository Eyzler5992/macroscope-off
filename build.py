#!/usr/bin/env python3
"""Copie allégée d'Open Food Facts pour Macroscope.

Lit l'export complet d'Open Food Facts (products.csv.gz, colonnes séparées par des
tabulations) et garde les produits vendus en France qui ont des valeurs nutritionnelles,
avec seulement les champs dont l'app a besoin.

Deux jeux de fichiers sont publiés :
- la « base » : tous les produits, reconstruite environ une fois par mois ;
- le « delta » : les produits modifiés depuis la base, reconstruit chaque nuit.
Le téléphone ne télécharge donc la base (lourde) qu'une fois par mois, et chaque
jour un petit fichier.

Usage : python3 build.py products.csv.gz dossier_de_sortie
Variables : PAGES_URL (site déjà publié, pour reprendre la base), FORCE_BASE=1.
"""
import gzip
import html
import json
import math
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone

FORMAT = 1
CHUNK = 20000  # produits par fichier
BASE_MAX_AGE_DAYS = 28
DELTA_MAX_RATIO = 0.15  # au-delà, on reconstruit la base

# Ordre des colonnes publiées (repris tel quel par js/offdb.js)
FIELDS = [
    'code', 'name', 'brand', 'quantity', 'servingGrams', 'servingLabel', 'nutriscore', 'image',
    'kcal', 'protein', 'carbs', 'sugars', 'fat', 'satFat', 'fiber', 'salt',
]

IMG_PREFIX = 'https://images.openfoodfacts.org/images/products/'


def log(*a):
    print(*a, flush=True)


def num(v):
    if not v:
        return None
    try:
        x = float(v)
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def fmt(x):
    if x is None:
        return ''
    s = f'{x:.2f}' if abs(x) < 10 else f'{x:.1f}'
    return s.rstrip('0').rstrip('.') if '.' in s else s


def text(v, limit):
    v = html.unescape(v or '')
    v = re.sub(r'\s+', ' ', v).strip()
    return v[:limit]


def product_path(code):
    """Dossier des images d'un produit sur images.openfoodfacts.org (même règle que js/offdb.js)."""
    if len(code) > 8 and code.isdigit():
        return f'{code[0:3]}/{code[3:6]}/{code[6:9]}/{code[9:]}'
    return code


def compact_image(url, code):
    """Raccourcit l'adresse de l'image (souvent plus longue que tout le reste du produit)."""
    if not url.startswith(IMG_PREFIX):
        return url
    rest = url[len(IMG_PREFIX):]
    own = product_path(code) + '/'
    if not rest.startswith(own):
        return '/' + rest
    file = rest[len(own):]
    m = re.fullmatch(r'front_([a-z]{2,3})\.(\d+)\.200\.jpg', file)
    return f'{m[1]}.{m[2]}' if m else '~' + file


def macro(v):
    x = num(v)
    return x if x is not None and 0 <= x <= 100 else None


def read_products(path):
    """Renvoie la liste des produits retenus : (scans, complétude, modifié le, code, ligne)."""
    rows = []
    seen = kept = 0
    with gzip.open(path, 'rt', encoding='utf-8', errors='replace', newline='\n') as f:
        header = f.readline().rstrip('\n').split('\t')
        col = {name: i for i, name in enumerate(header)}
        need = ['code', 'product_name', 'brands', 'quantity', 'serving_size', 'serving_quantity', 'countries_tags',
                'nutriscore_grade', 'energy-kcal_100g', 'energy_100g', 'proteins_100g', 'carbohydrates_100g',
                'sugars_100g', 'fat_100g', 'saturated-fat_100g', 'fiber_100g', 'salt_100g', 'sodium_100g',
                'unique_scans_n', 'completeness', 'last_modified_t', 'image_small_url']
        missing = [n for n in need if n not in col]
        if missing:
            sys.exit(f'Colonnes absentes de l’export : {missing}')
        width = max(col[n] for n in need) + 1
        g = lambda r, n: r[col[n]]

        for line in f:
            seen += 1
            if seen % 500000 == 0:
                log(f'  {seen:,} produits lus, {kept:,} gardés')
            r = line.rstrip('\n').split('\t')
            if len(r) < width:
                continue
            if 'en:france' not in g(r, 'countries_tags').split(','):
                continue
            code = g(r, 'code').strip()
            name = text(g(r, 'product_name'), 120)
            if not code or not name or not re.fullmatch(r'[0-9A-Za-z_-]{1,32}', code):
                continue

            kcal = num(g(r, 'energy-kcal_100g'))
            if kcal is None:
                kj = num(g(r, 'energy_100g'))
                kcal = kj / 4.184 if kj is not None else None
            if kcal is None or not 0 <= kcal <= 950:
                continue
            protein, carbs, fat = macro(g(r, 'proteins_100g')), macro(g(r, 'carbohydrates_100g')), macro(g(r, 'fat_100g'))
            if protein is None and carbs is None and fat is None:
                continue
            salt = macro(g(r, 'salt_100g'))
            if salt is None:
                sodium = macro(g(r, 'sodium_100g'))
                salt = sodium * 2.5 if sodium is not None and sodium * 2.5 <= 100 else None

            serving = num(g(r, 'serving_quantity'))
            serving = serving if serving and 0 < serving <= 2000 else None
            grade = g(r, 'nutriscore_grade').strip().lower()

            out = [
                code,
                name,
                text(g(r, 'brands').split(',')[0], 60),
                text(g(r, 'quantity'), 40),
                fmt(serving),
                text(g(r, 'serving_size'), 40) if serving else '',
                grade if grade in ('a', 'b', 'c', 'd', 'e') else '',
                compact_image(g(r, 'image_small_url').strip(), code),
                fmt(kcal),
                fmt(protein),
                fmt(carbs),
                fmt(macro(g(r, 'sugars_100g'))),
                fmt(fat),
                fmt(macro(g(r, 'saturated-fat_100g'))),
                fmt(macro(g(r, 'fiber_100g'))),
                fmt(salt),
            ]
            scans = int(num(g(r, 'unique_scans_n')) or 0)
            completeness = num(g(r, 'completeness')) or 0
            modified = int(num(g(r, 'last_modified_t')) or 0)
            rows.append((scans, completeness, modified, code, '\t'.join(out)))
            kept += 1

    log(f'{seen:,} produits lus, {kept:,} gardés (France, avec valeurs nutritionnelles)')
    # un même code peut apparaître deux fois : on garde la version la plus récente
    latest = {}
    for row in rows:
        if row[3] not in latest or row[2] > latest[row[3]][2]:
            latest[row[3]] = row
    rows = list(latest.values())
    # les produits les plus scannés d'abord : la recherche sur le téléphone s'arrête dès qu'elle en a assez
    rows.sort(key=lambda x: (-x[0], -x[1], x[3]))
    return rows


def write_set(rows, prefix, out_dir):
    files = []
    for i in range(0, len(rows), CHUNK):
        part = rows[i:i + CHUNK]
        name = f'{prefix}-{i // CHUNK:03d}.tsv.gz'
        data = ('\n'.join(r[4] for r in part) + '\n').encode('utf-8')
        with open(os.path.join(out_dir, name), 'wb') as f:
            with gzip.GzipFile(fileobj=f, mode='wb', compresslevel=9, mtime=0) as gz:
                gz.write(data)
        files.append({'name': name, 'count': len(part), 'bytes': os.path.getsize(os.path.join(out_dir, name))})
    return files


def fetch(url, timeout=120):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 — on réessaie quelle que soit l'erreur réseau
            if attempt == 3:
                raise
            log(f'  nouvel essai ({e})')
            time.sleep(10 * (attempt + 1))


def previous_manifest(pages_url):
    if not pages_url:
        return None
    try:
        return json.loads(fetch(f'{pages_url}/manifest.json?t={int(time.time())}', timeout=60))
    except Exception as e:  # noqa: BLE001 — premier lancement : rien de publié
        log(f'Pas de copie déjà publiée ({e})')
        return None


def main():
    src, out_dir = sys.argv[1], sys.argv[2]
    pages_url = os.environ.get('PAGES_URL', '').rstrip('/')
    os.makedirs(out_dir, exist_ok=True)
    now = datetime.now(timezone.utc)
    stamp = now.strftime('%Y%m%d-%H%M')

    rows = read_products(src)
    if len(rows) < 100000:
        sys.exit(f'Seulement {len(rows)} produits : export incomplet ? Rien n’est publié.')

    old = previous_manifest(pages_url)
    reason = None
    if os.environ.get('FORCE_BASE') == '1':
        reason = 'demandé'
    elif not old or old.get('format') != FORMAT:
        reason = 'aucune base publiée'
    elif (now.timestamp() - old['base']['builtAt']) > BASE_MAX_AGE_DAYS * 86400:
        reason = f'base de plus de {BASE_MAX_AGE_DAYS} jours'

    delta_rows = []
    if not reason:
        delta_rows = [r for r in rows if r[2] > old['base']['cutoff']]
        if len(delta_rows) > DELTA_MAX_RATIO * old['base']['count']:
            reason = f'{len(delta_rows):,} produits modifiés depuis la base'

    cutoff = max(r[2] for r in rows)
    if reason:
        log(f'Nouvelle base ({reason})')
        base = {'id': stamp, 'builtAt': int(now.timestamp()), 'cutoff': cutoff, 'count': len(rows),
                'files': write_set(rows, f'base-{stamp}', out_dir)}
        delta = {'id': stamp, 'count': 0, 'files': []}
    else:
        base = old['base']
        log(f'Base du {base["id"]} conservée, {len(delta_rows):,} produits modifiés depuis')
        for f in base['files']:
            with open(os.path.join(out_dir, f['name']), 'wb') as fh:
                fh.write(fetch(f'{pages_url}/{f["name"]}'))
        delta = {'id': stamp, 'count': len(delta_rows), 'files': write_set(delta_rows, f'delta-{stamp}', out_dir)}

    manifest = {
        'format': FORMAT,
        'generatedAt': now.isoformat(timespec='seconds'),
        'source': 'Open Food Facts — https://world.openfoodfacts.org',
        'license': 'Open Database License (ODbL) 1.0 — https://opendatacommons.org/licenses/odbl/1-0/',
        'fields': FIELDS,
        'base': base,
        'delta': delta,
    }
    with open(os.path.join(out_dir, 'manifest.json'), 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)

    total = sum(x['bytes'] for x in base['files'] + delta['files'])
    log(f'Publié : base {base["count"]:,} produits, delta {delta["count"]:,} produits, '
        f'{total / 1e6:.1f} Mo au total (delta {sum(x["bytes"] for x in delta["files"]) / 1e6:.2f} Mo)')


if __name__ == '__main__':
    main()
