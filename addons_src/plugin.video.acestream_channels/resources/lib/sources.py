# -*- coding: utf-8 -*-
"""
Lectura genérica de listas de canales.

No depende de Kodi, así que se puede probar con Python normal.
Formatos admitidos (se detectan solos):
  - M3U / M3U8 con #EXTINF (tvg-logo, group-title, #EXTGRP)
  - TXT con un id o acestream:// por línea, con o sin nombre
  - JSON (lista de canales, objetos anidados por grupos, formato w3u)
  - HTML con enlaces acestream://

Cada canal es un dict: {name, id, url, logo, group}
  - id:  content id de AceStream (40 hex) o None
  - url: enlace http(s) directo si no es AceStream, o None
Las sublistas (por ejemplo los "groups" de un w3u que apuntan a otra lista)
se devuelven aparte como carpetas: {name, url, logo}
"""
import json
import re
from html.parser import HTMLParser

ACE_ID_RE = re.compile(r'(?<![0-9a-fA-F])([0-9a-fA-F]{40})(?![0-9a-fA-F])')
ACE_URL_RE = re.compile(r'acestream://([0-9a-fA-F]{40})', re.I)
LIST_EXTENSIONS = ('.m3u', '.w3u', '.json', '.txt')

NAME_KEYS = ('name', 'title', 'nombre', 'channel', 'canal', 'titulo')
LOGO_KEYS = ('logo', 'image', 'icon', 'tvg-logo', 'tvg_logo', 'thumb', 'imagen')
GROUP_KEYS = ('group', 'group-title', 'group_title', 'category', 'categoria', 'grupo')
LINK_KEYS = ('id', 'infohash', 'hash', 'content_id', 'acestream', 'ace', 'url', 'link', 'enlace', 'stream')


def extract_ace_id(text):
    """Devuelve el content id (en minúsculas) que haya en el texto, o None."""
    if not text:
        return None
    text = str(text)
    m = ACE_URL_RE.search(text) or ACE_ID_RE.search(text)
    return m.group(1).lower() if m else None


def _clean(text):
    return re.sub(r'\s+', ' ', text or '').strip()


def _channel(name, ace_id=None, url=None, logo='', group=''):
    return {'name': _clean(name) or 'Canal', 'id': ace_id, 'url': url,
            'logo': logo or '', 'group': _clean(group)}


def detect_format(text):
    s = (text or '').lstrip('﻿').lstrip()
    if s[:1] in ('{', '['):
        try:
            json.loads(s)
            return 'json'
        except ValueError:
            pass
    head = s[:5000]
    if head.upper().startswith('#EXTM3U') or '#EXTINF' in head:
        return 'm3u'
    if re.search(r'<(!doctype|html|body|table|a\s)', head, re.I):
        return 'html'
    return 'txt'


# ---------------------------------------------------------------- M3U
_ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')


def parse_m3u(text):
    channels = []
    info = {}
    extgrp = ''
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.upper().startswith('#EXTINF'):
            attrs = dict((k.lower(), v) for k, v in _ATTR_RE.findall(line))
            # el nombre va tras la primera coma que esté fuera de comillas
            name = ''
            in_quotes = False
            for i, ch in enumerate(line):
                if ch == '"':
                    in_quotes = not in_quotes
                elif ch == ',' and not in_quotes:
                    name = line[i + 1:]
                    break
            info = {'name': name or attrs.get('tvg-name', ''),
                    'logo': attrs.get('tvg-logo', ''),
                    'group': attrs.get('group-title', '')}
            continue
        if line.upper().startswith('#EXTGRP:'):
            extgrp = line.split(':', 1)[1]
            continue
        if line.startswith('#'):
            continue
        ace_id = extract_ace_id(line)
        url = None if ace_id else (line if re.match(r'https?://', line, re.I) else None)
        if not ace_id and not url:
            info = {}
            continue
        channels.append(_channel(info.get('name') or 'Canal %d' % (len(channels) + 1),
                                 ace_id, url, info.get('logo', ''),
                                 info.get('group') or extgrp))
        info = {}
        extgrp = ''
    return channels


# ---------------------------------------------------------------- TXT
_GROUP_LINE_RE = re.compile(r'^(\[(.+)\]|=+\s*(.+?)\s*=+|-{2,}\s*(.+?)\s*-{2,}|(.+):)$')


def parse_txt(text):
    channels = []
    group = ''
    pending_name = ''
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        ace_id = extract_ace_id(line)
        url = None
        if not ace_id:
            m = re.search(r'https?://\S+', line)
            url = m.group(0) if m else None
        if ace_id or url:
            name = line
            name = ACE_URL_RE.sub('', name)
            name = ACE_ID_RE.sub('', name) if ace_id else name.replace(url, '')
            name = name.strip(' \t-|,;:=>')
            if not name:
                name = pending_name or 'Canal %d' % (len(channels) + 1)
            channels.append(_channel(name, ace_id, url, '', group))
            pending_name = ''
            continue
        m = _GROUP_LINE_RE.match(line)
        if m and not line.startswith('#'):
            group = next(g for g in m.groups()[1:] if g)
            pending_name = ''
        else:
            pending_name = line.lstrip('#').strip()
    return channels


# ---------------------------------------------------------------- JSON
def _first(d, keys):
    lower = dict((str(k).lower(), v) for k, v in d.items())
    for k in keys:
        v = lower.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    return ''


def _looks_like_list(url):
    path = url.split('?', 1)[0].lower()
    return path.endswith(LIST_EXTENSIONS)


def parse_json(text):
    data = json.loads(text.lstrip('﻿'))
    channels, folders = [], []

    def walk(obj, group, parent_key):
        if isinstance(obj, list):
            for item in obj:
                walk(item, group, parent_key)
            return
        if not isinstance(obj, dict):
            if isinstance(obj, str) and extract_ace_id(obj):
                channels.append(_channel('Canal %d' % (len(channels) + 1), extract_ace_id(obj), None, '', group))
            return
        name = _first(obj, NAME_KEYS)
        logo = _first(obj, LOGO_KEYS)
        own_group = _first(obj, GROUP_KEYS) or group
        child_lists = [(k, v) for k, v in obj.items() if isinstance(v, (list, dict))]

        ace_id = None
        http_url = None
        lower = dict((str(k).lower(), v) for k, v in obj.items())
        for k in LINK_KEYS:
            v = lower.get(k)
            if isinstance(v, str):
                ace_id = ace_id or extract_ace_id(v)
                if not http_url and re.match(r'https?://', v, re.I):
                    http_url = v.strip()

        if ace_id:
            channels.append(_channel(name, ace_id, None, logo, own_group))
        elif http_url and (parent_key == 'groups' or _looks_like_list(http_url)) and not child_lists:
            folders.append({'name': _clean(name) or http_url, 'url': http_url, 'logo': logo})
        elif http_url and not child_lists:
            channels.append(_channel(name, None, http_url, logo, own_group))

        # si el objeto tiene nombre y listas dentro, es un grupo
        sub_group = name if (name and child_lists and not ace_id) else own_group
        for k, v in child_lists:
            walk(v, sub_group, str(k).lower())

    walk(data, '', '')
    return channels, folders


# ---------------------------------------------------------------- HTML
class _PageParser(HTMLParser):
    """Recorre una página y guarda tablas, títulos <h2> y enlaces."""

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.tokens = []      # ('h2', texto, clases) | ('table', filas)
        self.links = []       # (href, texto) de toda la página
        self._h2 = None
        self._table = None
        self._row = None
        self._cell = None
        self._link = None
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'h2':
            self._h2 = {'text': '', 'class': a.get('class') or ''}
        elif tag == 'table':
            self._depth += 1
            if self._depth == 1:
                self._table = []
        elif tag == 'tr' and self._table is not None:
            self._row = []
        elif tag in ('td', 'th') and self._row is not None:
            self._cell = {'text': '', 'links': []}
        elif tag == 'a':
            self._link = {'href': a.get('href') or '', 'text': ''}

    def handle_endtag(self, tag):
        if tag == 'h2' and self._h2 is not None:
            self.tokens.append(('h2', _clean(self._h2['text']), self._h2['class']))
            self._h2 = None
        elif tag == 'a' and self._link is not None:
            link = (self._link['href'], _clean(self._link['text']))
            self.links.append(link)
            if self._cell is not None:
                self._cell['links'].append(link)
            self._link = None
        elif tag in ('td', 'th') and self._cell is not None:
            if tag == 'td':
                self._cell['text'] = _clean(self._cell['text'])
                self._row.append(self._cell)
            self._cell = None
        elif tag == 'tr' and self._row is not None:
            if self._row:
                self._table.append(self._row)
            self._row = None
        elif tag == 'table' and self._depth:
            self._depth -= 1
            if self._depth == 0 and self._table is not None:
                self.tokens.append(('table', self._table))
                self._table = None

    def handle_data(self, data):
        if self._h2 is not None:
            self._h2['text'] += data
        if self._cell is not None:
            self._cell['text'] += data
        if self._link is not None:
            self._link['text'] += data


def _parse_page(text):
    p = _PageParser()
    try:
        p.feed(text)
        p.close()
    except Exception:
        pass
    return p


def parse_html(text):
    page = _parse_page(text)
    channels = []
    for href, label in page.links:
        ace_id = extract_ace_id(href)
        if ace_id:
            channels.append(_channel(label.replace('▶', '') or 'Canal %d' % (len(channels) + 1), ace_id))
    if not channels:  # ids sueltos en el texto
        channels = parse_txt(re.sub(r'<[^>]+>', '\n', text))
    return channels


# ---------------------------------------------------------------- API
def dedupe(channels):
    seen, out = set(), []
    for c in channels:
        key = (c['group'], c['id'] or c['url'])
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def parse(text):
    """Devuelve (formato, canales, carpetas)."""
    fmt = detect_format(text)
    folders = []
    if fmt == 'json':
        channels, folders = parse_json(text)
    elif fmt == 'm3u':
        channels = parse_m3u(text)
    elif fmt == 'html':
        channels = parse_html(text)
    else:
        channels = parse_txt(text)
    return fmt, dedupe(channels), folders


def groups_of(channels):
    """Grupos en el orden en que aparecen (sin el grupo vacío)."""
    out = []
    for c in channels:
        if c['group'] and c['group'] not in out:
            out.append(c['group'])
    return out


def parse_agenda(text, today_str):
    """
    Lee una agenda en tabla HTML. Columnas esperadas:
      5: hora | deporte | competición | evento | enlaces
      6+: (algo) | hora | deporte | competición | evento | enlaces
    Si hay títulos <h2 class="fecha">, usa la tabla que sigue al de hoy.
    Devuelve una lista de eventos: {time, sport, competition, event, links:[{name,id}]}
    """
    page = _parse_page(text)
    tables = [t for t in page.tokens if t[0] == 'table']
    if not tables:
        return []
    table = None
    fechas = [i for i, t in enumerate(page.tokens) if t[0] == 'h2' and 'fecha' in t[2]]
    for i in fechas:
        if today_str in page.tokens[i][1]:
            nxt = [t for t in page.tokens[i + 1:] if t[0] == 'table']
            table = nxt[0][1] if nxt else None
            break
    if table is None:
        table = tables[0][1]

    events = []
    for cols in table:
        if len(cols) < 5:
            continue
        off = 0 if len(cols) == 5 else 1
        links = []
        for href, label in cols[4 + off]['links']:
            ace_id = extract_ace_id(href)
            if ace_id:
                links.append({'name': label.replace('▶', '').strip() or 'Enlace %d' % (len(links) + 1), 'id': ace_id})
        if not links:
            continue
        events.append({'time': cols[0 + off]['text'], 'sport': cols[1 + off]['text'],
                       'competition': cols[2 + off]['text'], 'event': cols[3 + off]['text'],
                       'links': links})
    return events
