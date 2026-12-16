# -*- coding: utf-8 -*-
import hashlib
import json
import os
import sys
import time
import datetime
import urllib.request
from urllib.parse import urlencode, parse_qsl

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

ADDON = xbmcaddon.Addon()
ADDON_NAME = ADDON.getAddonInfo('name')
ADDON_VERSION = ADDON.getAddonInfo('version')
ADDON_PATH = ADDON.getAddonInfo('path')
PROFILE_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))
CACHE_PATH = os.path.join(PROFILE_PATH, 'cache')
RESOURCES_PATH = os.path.join(ADDON_PATH, 'resources')

sys.path.insert(0, os.path.join(RESOURCES_PATH, 'lib'))
import sources  # noqa: E402

HANDLE = int(sys.argv[1])
BASE_URL = sys.argv[0]
ARGS = dict(parse_qsl(sys.argv[2][1:])) if len(sys.argv) > 2 else {}

MAX_LISTS = 5
MAX_AGENDAS = 3
LIST_ICONS = ['canales-deportes.png', 'new-era.png', 'xuperlist.png']
ICON_AGENDA = os.path.join(RESOURCES_PATH, 'agenda.png')
ICON_DONACIONES = os.path.join(RESOURCES_PATH, 'donaciones.png')
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'

COLOR_TIME = "FF87CEEB"
COLOR_SPORT = "FF32CD32"
COLOR_YELLOW = "FFFFFF00"
COLOR_GREEN = "FF00FF00"
COLOR_GREY = "FF9E9E9E"
COLOR_ORANGE = "FFFFA500"

CHANGELOG = {
    "1.3.0": [
        "Las listas de canales y las agendas se configuran ahora en Ajustes (hasta 5 listas y 3 agendas).",
        "Lector nuevo: admite M3U, TXT, JSON y páginas web con enlaces AceStream.",
        "Los canales se agrupan por categoría automáticamente si la lista las trae.",
        "Copia guardada de cada lista: si la fuente falla se usa la última descargada.",
        "Aviso cuando una lista lleva días sin cambios.",
        "Ya no descarga librerías externas al arrancar.",
        "Corregido: el listado se quedaba cargando cuando una fuente fallaba.",
    ]
}


# ------------------------------------------------------------ utilidades
def log(msg, level=xbmc.LOGINFO):
    xbmc.log("[Acestream Channels] %s" % msg, level)


def notify(title, msg, icon=xbmcgui.NOTIFICATION_INFO, ms=3000):
    xbmcgui.Dialog().notification(title, msg, icon, ms)


def setting(key):
    return (ADDON.getSetting(key) or '').strip()


def setting_int(key, default):
    try:
        return int(float(setting(key)))
    except ValueError:
        return default


def build_url(query):
    return BASE_URL + '?' + urlencode(query)


def set_video_info(li, title, plot=None):
    try:  # Kodi 20+
        tag = li.getVideoInfoTag()
        tag.setTitle(title)
        tag.setMediaType('video')
        if plot:
            tag.setPlot(plot)
    except AttributeError:  # Kodi 19
        info = {'title': title, 'mediatype': 'video'}
        if plot:
            info['plot'] = plot
        li.setInfo('video', info)


def fmt_ts(ts):
    return datetime.datetime.fromtimestamp(ts).strftime('%d/%m %H:%M')


# ------------------------------------------------------------ descargas y caché
def _cache_file(url):
    return os.path.join(CACHE_PATH, hashlib.md5(url.encode('utf-8')).hexdigest() + '.json')


def _read_cache(url):
    try:
        with open(_cache_file(url), 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def _write_cache(url, entry):
    try:
        if not os.path.isdir(CACHE_PATH):
            os.makedirs(CACHE_PATH)
        with open(_cache_file(url), 'w', encoding='utf-8') as f:
            json.dump(entry, f)
    except Exception as e:
        log("No se pudo guardar la caché: %s" % e, xbmc.LOGWARNING)


def download(url):
    timeout = setting_int('timeout', 15)
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        charset = r.headers.get_content_charset() or 'utf-8'
    return raw.decode(charset, errors='replace')


def fetch(url, force=False):
    """
    Devuelve (texto, entrada_de_cache, desde_cache) o (None, None, False).
    La caché guarda: fetched (última descarga), changed (último cambio real), hash.
    """
    cache = _read_cache(url)
    max_age = setting_int('cache_minutes', 30) * 60
    if cache and not force and time.time() - cache.get('fetched', 0) < max_age:
        return cache['text'], cache, True
    try:
        text = download(url)
        now = time.time()
        digest = hashlib.md5(text.encode('utf-8')).hexdigest()
        changed = cache['changed'] if (cache and cache.get('hash') == digest) else now
        entry = {'text': text, 'fetched': now, 'changed': changed, 'hash': digest}
        _write_cache(url, entry)
        return text, entry, False
    except Exception as e:
        log("Error descargando %s: %s" % (url, e), xbmc.LOGWARNING)
        if cache:
            notify("Sin conexión con la fuente", "Usando copia del %s" % fmt_ts(cache['fetched']),
                   xbmcgui.NOTIFICATION_WARNING, 4000)
            return cache['text'], cache, True
        return None, None, False


# ------------------------------------------------------------ menús
def configured_lists():
    out = []
    for i in range(1, MAX_LISTS + 1):
        url = setting('list%d_url' % i)
        if url:
            name = setting('list%d_name' % i) or 'Lista %d' % i
            icon = os.path.join(RESOURCES_PATH, LIST_ICONS[(i - 1) % len(LIST_ICONS)])
            out.append((name, url, icon))
    return out


def configured_agendas():
    return [u for u in (setting('agenda%d_url' % i) for i in range(1, MAX_AGENDAS + 1)) if u]


def add_folder(label, query, icon='DefaultFolder.png', plot=None):
    li = xbmcgui.ListItem(label=label)
    li.setArt({'icon': icon, 'thumb': icon})
    if plot:
        set_video_info(li, label, plot)
    xbmcplugin.addDirectoryItem(HANDLE, build_url(query), li, isFolder=True)


def add_action(label, query, icon='DefaultAddonService.png'):
    li = xbmcgui.ListItem(label=label)
    li.setArt({'icon': icon, 'thumb': icon})
    xbmcplugin.addDirectoryItem(HANDLE, build_url(query), li, isFolder=False)


def add_channel(ch, label=None):
    if ch['id']:
        url = build_url({'action': 'play_channel', 'id': ch['id']})
    else:
        url = build_url({'action': 'play_direct', 'url': ch['url']})
    title = ch['name']
    li = xbmcgui.ListItem(label=label or title)
    set_video_info(li, title, ch.get('plot'))
    li.setProperty('IsPlayable', 'true')
    logo = ch.get('logo') or 'DefaultVideo.png'
    li.setArt({'icon': logo, 'thumb': logo})
    xbmcplugin.addDirectoryItem(HANDLE, url, li, isFolder=False)


def main_menu():
    check_updates()
    lists = configured_lists()
    agendas = configured_agendas()

    if agendas:
        add_folder("[B]AGENDA DEPORTIVA[/B]", {'action': 'agenda'}, ICON_AGENDA)
    for name, url, icon in lists:
        add_folder("[B]%s[/B]" % name.upper(), {'action': 'list', 'url': url, 'title': name}, icon)

    if not lists and not agendas:
        add_action("[COLOR %s]No hay listas configuradas. Pulsa aquí para añadirlas[/COLOR]" % COLOR_YELLOW,
                   {'action': 'settings'})
    add_action("[COLOR %s]Ajustes[/COLOR]" % COLOR_GREY, {'action': 'settings'})
    add_action("[COLOR %s][B]APOYAR AL PROYECTO[/B][/COLOR]" % COLOR_GREEN, {'action': 'donacion'}, ICON_DONACIONES)
    return True


def status_item(entry, from_cache):
    """Línea informativa con la fecha de la lista y aviso si lleva días sin cambios."""
    if not entry:
        return
    stale_days = setting_int('stale_days', 3)
    text = "Actualizada: %s" % fmt_ts(entry['fetched'])
    if from_cache:
        text += " (copia guardada)"
    days = (time.time() - entry.get('changed', entry['fetched'])) / 86400.0
    color = COLOR_GREY
    if stale_days and days >= stale_days:
        text += "  ·  sin cambios desde %s" % fmt_ts(entry['changed'])
        color = COLOR_ORANGE
    add_action("[COLOR %s][I]%s  ·  pulsa para recargar[/I][/COLOR]" % (color, text),
               {'action': 'refresh', 'url': ARGS.get('url', '')}, 'DefaultAddonsUpdates.png')


def list_source(url, title, group=None):
    text, entry, from_cache = fetch(url)
    if text is None:
        xbmcgui.Dialog().ok("No se pudo cargar la lista",
                            "%s\n\nNo responde y no hay copia guardada.\nRevisa la URL en Ajustes." % title)
        return False

    fmt, channels, folders = sources.parse(text)
    log("%s: formato %s, %d canales, %d sublistas" % (url, fmt, len(channels), len(folders)))
    if not channels and not folders:
        xbmcgui.Dialog().ok("Lista vacía", "%s\n\nNo se ha encontrado ningún canal en esa dirección." % title)
        return False

    xbmcplugin.setContent(HANDLE, 'videos')
    xbmcplugin.setPluginCategory(HANDLE, title if not group else "%s / %s" % (title, group))

    if group is not None:
        for ch in channels:
            if ch['group'] == group:
                add_channel(ch)
        return True

    status_item(entry, from_cache)
    for f in folders:
        add_folder("[B]%s[/B]" % f['name'], {'action': 'list', 'url': f['url'], 'title': f['name']},
                   f['logo'] or 'DefaultFolder.png')

    groups = sources.groups_of(channels)
    if len(groups) > 1:
        for g in groups:
            n = sum(1 for c in channels if c['group'] == g)
            add_folder("%s [COLOR %s](%d)[/COLOR]" % (g, COLOR_GREY, n),
                       {'action': 'list', 'url': url, 'title': title, 'group': g})
        for ch in channels:  # canales sin grupo, al final
            if not ch['group']:
                add_channel(ch)
    else:
        for ch in channels:
            add_channel(ch)
    return True


def list_agenda():
    today_str = datetime.datetime.now().strftime("%d/%m/%Y")
    agendas = configured_agendas()
    for i, url in enumerate(agendas):
        notify("Agenda", "Probando fuente %d de %d..." % (i + 1, len(agendas)), ms=1000)
        text, entry, _ = fetch(url)
        if not text:
            continue
        try:
            events = sources.parse_agenda(text, today_str)
        except Exception as e:
            log("Agenda %s no se pudo leer: %s" % (url, e), xbmc.LOGWARNING)
            continue
        if not events:
            continue

        xbmcplugin.setContent(HANDLE, 'videos')
        for ev in events:
            label = "[COLOR %s][%s][/COLOR] [COLOR %s][%s][/COLOR] %s [I](%s)[/I]" % (
                COLOR_TIME, ev['time'], COLOR_SPORT, ev['sport'], ev['event'], ev['competition'])
            if len(ev['links']) == 1:
                add_channel({'name': ev['event'], 'id': ev['links'][0]['id'], 'url': None,
                             'logo': '', 'plot': ev['competition']}, label)
            else:
                label += " [COLOR %s](%d enlaces)[/COLOR]" % (COLOR_YELLOW, len(ev['links']))
                add_folder(label, {'action': 'event_links', 'links': json.dumps(ev['links']),
                                   'title': ev['event']}, plot=ev['competition'])
        return True

    xbmcgui.Dialog().ok("Agenda no disponible",
                        "No se ha podido leer ninguna de las agendas configuradas.\n"
                        "Puede que la web haya cambiado o no responda. Revisa las URLs en Ajustes.")
    return False


def list_event_links(links_json, title):
    try:
        links = json.loads(links_json)
    except (TypeError, ValueError):
        return False
    xbmcplugin.setContent(HANDLE, 'videos')
    for link in links:
        add_channel({'name': title, 'id': link['id'], 'url': None, 'logo': ''},
                    "[COLOR %s]Ver en:[/COLOR] %s" % (COLOR_GREEN, link['name']))
    return True


# ------------------------------------------------------------ reproducción
def play_channel(ace_id):
    try:
        if setting('use_external_player') == 'true':
            path = "http://127.0.0.1:6878/ace/getstream?id=%s|Connection=keep-alive" % ace_id
            li = xbmcgui.ListItem(path=path)
            set_video_info(li, '')
            li.setProperty('IsLive', 'true')
            li.setMimeType('video/mp2t')
            li.setContentLookup(False)
        else:
            li = xbmcgui.ListItem(path="plugin://script.module.horus/?action=play&id=%s" % ace_id)
        xbmcplugin.setResolvedUrl(HANDLE, True, li)
    except Exception as e:
        log("Error al reproducir %s: %s" % (ace_id, e), xbmc.LOGERROR)
        notify("Error", "Fallo al reproducir: %s" % e, xbmcgui.NOTIFICATION_ERROR)
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())


def play_direct(url):
    if "|" not in url:
        url += "|User-Agent=VLC/3.0.18 LibVLC/3.0.18&Connection=keep-alive&verifypeer=false"
    li = xbmcgui.ListItem(path=url)
    set_video_info(li, '')
    xbmcplugin.setResolvedUrl(HANDLE, True, li)


# ------------------------------------------------------------ otros
def check_updates():
    if setting('show_changelog') == 'false':
        return
    if setting('last_run_version') == ADDON_VERSION:
        return
    changes = CHANGELOG.get(ADDON_VERSION)
    if changes:
        text = "[B]Novedades v%s:[/B]\n" % ADDON_VERSION + "\n".join("- %s" % c for c in changes)
        xbmcgui.Dialog().textviewer(ADDON_NAME, text)
    ADDON.setSetting('last_run_version', ADDON_VERSION)


def show_donation():
    msg = ("¿Te gusta el addon? Puedes apoyar su desarrollo invitándome a un café.\n\n"
           "Enlace: [COLOR FF00FF00][B]buymeacoffee.com/gunter257[/B][/COLOR]")
    if xbmcgui.Dialog().yesno("Apoyar al creador", msg, nolabel="Cerrar", yeslabel="Mostrar QR"):
        qr_path = os.path.join(RESOURCES_PATH, 'qr.png')
        if os.path.exists(qr_path):
            xbmc.executebuiltin('ShowPicture("%s")' % qr_path)
        else:
            notify("Error", "Falta qr.png en resources", xbmcgui.NOTIFICATION_ERROR)


# ------------------------------------------------------------ router
def router():
    action = ARGS.get('action')
    folder = None  # True/False = listado terminado bien/mal; None = no es un listado

    if action is None:
        folder = main_menu()
    elif action == 'list':
        folder = list_source(ARGS.get('url', ''), ARGS.get('title', 'Lista'), ARGS.get('group'))
    elif action == 'agenda':
        folder = list_agenda()
    elif action == 'event_links':
        folder = list_event_links(ARGS.get('links'), ARGS.get('title', ''))
    elif action == 'play_channel':
        play_channel(ARGS.get('id'))
    elif action == 'play_direct':
        play_direct(ARGS.get('url'))
    elif action == 'refresh':
        if ARGS.get('url'):
            fetch(ARGS['url'], force=True)
        xbmc.executebuiltin('Container.Refresh')
    elif action == 'settings':
        ADDON.openSettings()
        xbmc.executebuiltin('Container.Refresh')
    elif action == 'donacion':
        show_donation()

    if folder is not None:
        xbmcplugin.endOfDirectory(HANDLE, succeeded=bool(folder), cacheToDisc=False)


try:
    router()
except Exception as exc:  # cualquier error imprevisto: cerrar el listado para que Kodi no se cuelgue
    import traceback
    log(traceback.format_exc(), xbmc.LOGERROR)
    notify("Error", str(exc), xbmcgui.NOTIFICATION_ERROR)
    if ARGS.get('action') in (None, 'list', 'agenda', 'event_links'):
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
