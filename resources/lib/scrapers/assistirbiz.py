# -*- coding: utf-8 -*-

WEBSITE = 'ASSISTIRBIZ'

try:
    from resources.lib.ClientScraper import cfscraper, USER_AGENT
except Exception:
    from ClientScraper import cfscraper, USER_AGENT

import requests
from bs4 import BeautifulSoup
from urllib.parse import quote_plus, urlparse, urljoin, quote
import os
import sys
import re
import difflib
import base64
import json
import unicodedata

try:
    from resources.lib.autotranslate import AutoTranslate
    portuguese = AutoTranslate.language('Portuguese')
    english = AutoTranslate.language('English')
    select_option_name = AutoTranslate.language('select_option')
except Exception:
    portuguese = 'DUBLADO'
    english = 'LEGENDADO'
    select_option_name = 'SELECIONE UMA OPÇÃO ABAIXO:'

try:
    from kodi_helper import myAddon
    addonId = re.search('plugin://(.+?)/', str(sys.argv[0])).group(1)
    addon = myAddon(addonId)
    select = addon.select
except Exception:
    local_path = os.path.dirname(os.path.realpath(__file__))
    lib_path = local_path.replace('scrapers', '')
    sys.path.append(lib_path)

# Import the Resolver from resolver.py
from resources.lib.resolver import Resolver


def remover_acentos(texto):
    return ''.join(c for c in unicodedata.normalize('NFD', texto)
                   if unicodedata.category(c) != 'Mn').lower()


class source:
    __site_url__ = ['https://assistir.biz/']

    @classmethod
    def find_title(cls, imdb):
        url = f'https://m.imdb.com/pt/title/{imdb}'
        try:
            r = cfscraper.get(url, timeout=10)
            if not r or r.status_code != 200:
                return '', '', ''
            soup = BeautifulSoup(r.text, 'html.parser')
            title = ''
            h1 = soup.find('h1', {'data-testid': 'hero__pageTitle'})
            if h1:
                span = h1.find('span')
                title = span.text.strip() if span else h1.text.strip()
            original_title = ''
            original_tag = soup.find(lambda tag: tag.name == 'div' and 'Título original' in tag.get_text())
            if original_tag:
                original_title = original_tag.get_text(strip=True).replace('Título original:', '').strip()
            year = ''
            try:
                year_element = soup.find('a', {'class': re.compile(r'ipc-link.*titleYear')})
                if year_element:
                    ym = re.search(r'\d{4}', year_element.text)
                    if ym:
                        year = ym.group(0)
            except Exception:
                pass
            if not year:
                release_element = soup.find('a', {'data-testid': re.compile(r'release-date-item|title-details-releasedate')})
                if release_element:
                    ym = re.search(r'\d{4}', release_element.text)
                    if ym:
                        year = ym.group(0)
            return title, original_title, year
        except Exception:
            return '', '', ''

    @classmethod
    def _get_video_data(cls, vid_id, vid_token, referer=None):
        if not referer:
            referer = cls.__site_url__[-1]
        headers = {'User-Agent': USER_AGENT, 'Referer': referer, 'X-Requested-With': 'XMLHttpRequest'}
        ajax_url = urljoin(cls.__site_url__[-1], '/getepisodio')
        data = {'id': vid_id, 'token': vid_token}
        try:
            r_ajax = cfscraper.post(ajax_url, data=data, headers=headers, timeout=10)
        except Exception:
            return None
        if not r_ajax or r_ajax.status_code != 200:
            return None
        try:
            json_data = json.loads(r_ajax.text)
            if isinstance(json_data, dict) and json_data.get('error'):
                return None
            return json_data
        except Exception:
            return None

    @classmethod
    def _construct_player_url(cls, json_data):
        if not json_data:
            return None
        hls = str(json_data.get('hls', '0'))
        hd = str(json_data.get('hd', '0'))
        dir_path = json_data.get('dir_path', '') or ''
        serie_ep = json_data.get('serie_ep', '') or ''
        vid_id = str(json_data.get('id', '')) or ''
        token = json_data.get('token', '') or ''
        host = urlparse(cls.__site_url__[-1]).netloc
        if hd == '1' and hls == '0':
            return f"https://{host}/playserie/{vid_id}/{token}"
        try:
            enc_dir = base64.b64encode(dir_path.encode()).decode()
            enc_serie = base64.b64encode(serie_ep.encode()).decode()
            enc_id = base64.b64encode(vid_id.encode()).decode()
            enc_token = base64.b64encode(token.encode()).decode()
        except Exception:
            enc_dir = base64.b64encode(dir_path.encode('utf-8', 'ignore')).decode()
            enc_serie = base64.b64encode(serie_ep.encode('utf-8', 'ignore')).decode()
            enc_id = base64.b64encode(vid_id.encode('utf-8', 'ignore')).decode()
            enc_token = base64.b64encode(token.encode('utf-8', 'ignore')).decode()
        return f"https://{host}/selector?q=hls&dir={enc_dir}&serie={enc_serie}&id={enc_id}&token={enc_token}"

    @classmethod
    def _extract_players_from_page(cls, url):
        headers = {'User-Agent': USER_AGENT, 'Referer': url}
        try:
            r = cfscraper.get(url, headers=headers, timeout=10)
        except Exception:
            return None
        if not r or r.status_code != 200:
            return None
        html = r.text
        patterns = [
            r'<source\s+[^>]*src=[\'"]([^\'"]+)[\'"]',
            r'source:\s*[\'"]([^\'"]+)[\'"]',
            r'player\.src\s*=\s*\{\s*type:\s*[\'"][^\'"]+[\'"]\s*,\s*sources:\s*\[\{\s*src:\s*[\'"]([^\'"]+)[\'"]',
            r'<video\s+[^>]*src=[\'"]([^\'"]+)[\'"]',
            r'loadSource\([\'"]([^\'"]+)[\'"]\)',
            r'Hls\.loadSource\([\'"]([^\'"]+)[\'"]\)',
            r'["\'](https?://cdn[^\s"\']+\.m3u8[^"\']*)["\']',
        ]
        vid_url = None
        for pattern in patterns:
            match = re.search(pattern, html, re.I | re.DOTALL)
            if match:
                vid_url = (match.groups()[-1] or '').strip()
                if vid_url:
                    break
        if not vid_url:
            iframe_match = re.search(r'<iframe[^>]+src=[\'"]([^\'"]+)[\'"]', html, re.I | re.DOTALL)
            if iframe_match:
                iframe_url = iframe_match.group(1)
                iframe_url = iframe_url if iframe_url.startswith('http') else urljoin(url, iframe_url)
                try:
                    r2 = cfscraper.get(iframe_url, headers=headers, timeout=10)
                    if r2 and r2.status_code == 200:
                        for pattern in patterns:
                            m2 = re.search(pattern, r2.text, re.I | re.DOTALL)
                            if m2:
                                vid_url = (m2.groups()[-1] or '').strip()
                                if vid_url:
                                    break
                except Exception:
                    pass
        if not vid_url:
            return None
        if vid_url.startswith('//'):
            vid_url = 'https:' + vid_url
        elif not vid_url.startswith('http'):
            vid_url = urljoin(url, vid_url)
        return vid_url

    @classmethod
    def search_movies(cls, imdb, year):
        links = []
        title, original_title, imdb_year = cls.find_title(imdb)
        if not title and not original_title:
            return links
        try:
            titulo_busca = remover_acentos(title)
            query = quote_plus(titulo_busca)
            search_url = cls.__site_url__[-1].rstrip('/') + f'/busca?q={query}'
            r = cfscraper.get(search_url, timeout=10)
            if not r or r.status_code != 200:
                return links
            soup = BeautifulSoup(r.text, 'html.parser')
            cards = soup.find_all('div', class_='card')
            movie_url = None
            for card in cards:
                a = card.find('a', href=re.compile(r'/filme/'))
                if not a:
                    continue
                href = urljoin(cls.__site_url__[-1], a.get('href'))
                found_title = card.find('h3', class_='card__title').text.strip() if card.find('h3', class_='card__title') else ''
                found_year = card.find('span', class_='span-year').text.strip() if card.find('span', class_='span-year') else ''
                sim = difflib.SequenceMatcher(None, titulo_busca, remover_acentos(found_title)).ratio()
                if sim >= 0.8 and (not imdb_year or found_year == imdb_year):
                    movie_url = href
                    break
            if not movie_url:
                return links
            r_movie = cfscraper.get(movie_url, timeout=10)
            if not r_movie or r_movie.status_code != 200:
                return links
            html = r_movie.text
            soup_movie = BeautifulSoup(html, 'html.parser')
            iframes = soup_movie.find_all('iframe', class_='iframe-fix')
            found_any = False
            for i, iframe in enumerate(iframes):
                iframe_url = iframe.get('src') or ''
                if not iframe_url:
                    continue
                iframe_url = iframe_url if iframe_url.startswith('http') else urljoin(cls.__site_url__[-1], iframe_url)
                vid_url = cls._extract_players_from_page(iframe_url)
                if vid_url:
                    links.append((f"{WEBSITE} - PLAYER {i+1}", vid_url))
                    found_any = True
                else:
                    links.append((f"{WEBSITE} - PLAYER {i+1}", iframe_url))
            if not iframes or not found_any:
                id_match = re.search(r'reloadVideo(?:Serie|Filme)\(\s*[\'"]([^\'"]+)[\'"]\s*,\s*[\'"]([^\'"]+)[\'"]\s*\)', html)
                if id_match:
                    vid_id, vid_token = id_match.groups()
                    json_data = cls._get_video_data(vid_id, vid_token, referer=movie_url)
                    player_url = cls._construct_player_url(json_data)
                    if player_url:
                        vid_url = cls._extract_players_from_page(player_url)
                        if vid_url:
                            links.append((f"{WEBSITE} - {portuguese}", vid_url))
                        else:
                            links.append((f"{WEBSITE} - {portuguese}", player_url))
            return links
        except Exception:
            return links

    @classmethod
    def search_tvshows(cls, imdb, year, season, episode):
        links = []
        title, original_title, imdb_year = cls.find_title(imdb)
        if not title and not original_title:
            return links
        try:
            titulo_busca = remover_acentos(title)
            query = quote_plus(titulo_busca)
            search_url = cls.__site_url__[-1].rstrip('/') + f'/busca?q={query}'
            r = cfscraper.get(search_url, timeout=10)
            if not r or r.status_code != 200:
                return links
            soup = BeautifulSoup(r.text, 'html.parser')
            cards = soup.find_all('div', class_='card')
            series_url = None
            for card in cards:
                a = card.find('a', href=re.compile(r'/serie/'))
                if not a:
                    continue
                href = urljoin(cls.__site_url__[-1], a.get('href'))
                found_title = card.find('h3', class_='card__title').text.strip() if card.find('h3', class_='card__title') else ''
                found_year = card.find('span', class_='span-year').text.strip() if card.find('span', class_='span-year') else ''
                sim = difflib.SequenceMatcher(None, titulo_busca, remover_acentos(found_title)).ratio()
                if sim >= 0.8 and (not imdb_year or found_year == imdb_year):
                    series_url = href
                    break
            if not series_url:
                return links
            season_url = f"{series_url}/temporada-{season}"
            r_season = cfscraper.get(season_url, timeout=10)
            if not r_season or r_season.status_code != 200:
                return links
            soup_season = BeautifulSoup(r_season.text, 'html.parser')
            episode_table = soup_season.find('table', class_='accordion__list')
            if episode_table:
                tbody = episode_table.find('tbody')
                if tbody:
                    rows = tbody.find_all('tr')
                    for row in rows:
                        ths = row.find_all('th')
                        if not ths:
                            continue
                        ep_str = ths[0].get_text(strip=True)
                        try:
                            found_ep = int(re.search(r'\d+', ep_str).group(0))
                        except Exception:
                            continue
                        if found_ep != int(episode):
                            continue
                        onclick = row.get('onclick') or ''
                        id_match = re.search(r'reloadVideoSerie\(\s*[\'"]?([^\'"\)]+)[\'"]?\s*,\s*[\'"]([^\'"]+)[\'"]\s*\)', onclick)
                        if id_match:
                            vid_id, vid_token = id_match.groups()
                            json_data = cls._get_video_data(vid_id, vid_token, referer=season_url)
                            if json_data:
                                player_url = cls._construct_player_url(json_data)
                                if player_url:
                                    links.append((f"{WEBSITE} - {portuguese}", player_url))
                            break
            else:
                html = r_season.text
                id_match = re.search(r'reloadVideoSerie\(\s*[\'"]([^\'"]+)[\'"]\s*,\s*[\'"]([^\'"]+)[\'"]\s*\)', html)
                if id_match:
                    vid_id, vid_token = id_match.groups()
                    json_data = cls._get_video_data(vid_id, vid_token, referer=season_url)
                    if json_data:
                        player_url = cls._construct_player_url(json_data)
                        if player_url:
                            links.append((f"{WEBSITE} - {portuguese}", player_url))
            return links
        except Exception:
            return links

    @classmethod
    def resolve_movies(cls, url):
        streams = []
        if not url:
            return streams
        sub = ''
        try:
            if 'http' in url:
                parts = url.split('http')
                if len(parts) > 2:
                    sub_candidate = 'http' + parts[2].split('&')[0]
                    if sub_candidate.endswith('.srt'):
                        sub = sub_candidate
        except Exception:
            pass
        resolver = Resolver()
        try:
            resolved, sub_from_resolver = resolver.resolverurls(url)
            if resolved:
                streams.append((resolved, sub if sub else sub_from_resolver, USER_AGENT))
        except Exception:
            pass
        return streams

    @classmethod
    def resolve_tvshows(cls, url):
        return cls.resolve_movies(url)
