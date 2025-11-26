# -*- coding: utf-8 -*-

WEBSITE = 'OVERFLIX'

try:
    from resources.lib.ClientScraper import cfscraper, USER_AGENT
except ImportError:
    from ClientScraper import cfscraper, USER_AGENT

import requests
from bs4 import BeautifulSoup
from urllib.parse import quote_plus, urlparse, urljoin
import os
import sys
import re
import difflib
from urllib.parse import urlparse

try:
    from resources.lib.autotranslate import AutoTranslate
    portuguese = AutoTranslate.language('Portuguese')
    english = AutoTranslate.language('English')
    select_option_name = AutoTranslate.language('select_option')
except ImportError:
    portuguese = 'DUBLADO'
    english = 'LEGENDADO'
    select_option_name = 'SELECIONE UMA OPÇÃO ABAIXO:'

try:
    from kodi_helper import myAddon
    addonId = re.search('plugin\://(.+?)/', str(sys.argv[0])).group(1)
    addon = myAddon(addonId)
    select = addon.select
except ImportError:
    local_path = os.path.dirname(os.path.realpath(__file__))
    lib_path = local_path.replace('scrapers', '')
    sys.path.append(lib_path)

try:
    from resources.lib import resolveurl
except ImportError:
    local_path = os.path.dirname(os.path.realpath(__file__))
    lib_path = local_path.replace('scrapers', '')
    sys.path.append(lib_path)
    from resolvers import resolveurl


class source:
    __site_url__ = ['https://overflixtv.bond/']

    @classmethod
    def find_title(cls, imdb):
        url = f'https://m.imdb.com/pt/title/{imdb}'
        try:
            r = cfscraper.get(url, timeout=12)
            if not r or r.status_code != 200:
                return '', '', ''
            soup = BeautifulSoup(r.text, 'html.parser')
            title_el = soup.find('h1', {'data-testid': 'hero__pageTitle'})
            title = title_el.find('span').get_text(strip=True) if title_el else ''
            orig_el = soup.find('div', class_='sc-cb6a22b2-1')
            original = orig_el.get_text(strip=True).replace('Título original:', '').strip() if orig_el else ''
            year = ''
            for sel in ['a[class*="titleYear"]', 'a[data-testid*="release"]', 'li[data-testid*="releaseyear"]']:
                el = soup.select_one(sel)
                if el:
                    m = re.search(r'\d{4}', el.get_text())
                    if m:
                        year = m.group(0)
                        break
            return title, original, year
        except:
            return '', '', ''

    @classmethod
    def _extract_all_embeds(cls, html, page_url):
        """Extrai DUBLADO + LEGENDADO da mesma página (única melhoria real)"""
        embeds = []
        soup = BeautifulSoup(html, 'html.parser')

        token = 'xief4dkvetrronx'
        m = re.search(r'token\s*=\s*["\']([^"\']+)["\']', html)
        if m:
            token = m.group(1)

        base_match = re.search(r'src="([^"]+?/e/getembed\.php)', html)
        embed_base = base_match.group(1).rsplit('/', 1)[0] if base_match else "https://etv-embed.cfd"

        # IDs legendados do JS NewAudio()
        legendado_ids = {}
        js = re.search(r'function NewAudio\(\)\{([^}]+)\}', html, re.DOTALL)
        if js:
            block = js.group(1)
            for srv in ['filemoon', 'doodstream', 'mixdrop', 'streamtape']:
                m = re.search(fr"id=([0-9]+)&.*?{srv}", block)
                if m:
                    legendado_ids[srv] = m.group(1)

        # IDs visíveis (dublado ou ativo)
        visible_ids = {}
        for div in soup.find_all('div', class_='item', onclick=re.compile(r'GetIframe')):
            m = re.search(r"GetIframe\('(\d+)','(\w+)'\)", div.get('onclick', ''))
            if m:
                vid, srv = m.groups()
                visible_ids[srv] = vid

        # Monta servidores
        servers = {}
        for srv in ['filemoon', 'doodstream', 'mixdrop', 'streamtape']:
            dub = visible_ids.get(srv)
            leg = legendado_ids.get(srv, dub)
            if dub:
                servers[srv] = {'dub': dub, 'leg': leg}

        # Resolve todos
        for srv, ids in servers.items():
            for lang, pid in [('dub', ids['dub']), ('leg', ids['leg'])]:
                if not pid:
                    continue
                label = portuguese if lang == 'dub' else english
                name = f"{srv.upper()} - {label}"
                getembed = f"{embed_base}/e/getembed.php?sv={srv}&id={pid}&site=overflix&token={token}"
                video = cls._get_play_url(page_url, getembed, {'id': pid, 'sv': srv, 'token': token})
                if video:
                    embeds.append((name, video))
        return embeds

    @classmethod
    def _get_play_url(cls, referer_url, getembed_url, meta):
        base = '/'.join(getembed_url.split('/')[:3])
        play_url = f"{base}/e/getplay.php?id={meta['id']}&sv={meta['sv']}"
        headers = {'User-Agent': USER_AGENT, 'Referer': getembed_url}
        try:
            r = requests.get(play_url, headers=headers, allow_redirects=True, timeout=15)
            if r.history:
                return r.url
            for pat in [
                r'window\.location\.href\s*=\s*["\']([^"\']+)["\']',
                r'<iframe[^>]+src=["\']([^"\']+)["\']',
                r'var\s+videoUrl\s*=\s*["\']([^"\']+)["\']'
            ]:
                m = re.search(pat, r.text, re.I)
                if m and any(h in m.group(1) for h in ['filemoon.', 'dood.', 'mixdrop.', 'streamtape.']):
                    return m.group(1)
            return None
        except:
            return None

    @classmethod
    def search_movies(cls, imdb, year):
        title, original_title, imdb_year = cls.find_title(imdb)
        if not title:
            return []

        query = quote_plus(title)
        search_url = cls.__site_url__[-1].rstrip('/') + '/pesquisar/?p=' + query
        r = cfscraper.get(search_url, timeout=15)
        if not r or r.status_code != 200 or "captcha" in r.text.lower():
            return []

        soup = BeautifulSoup(r.text, 'html.parser')
        results = soup.find_all('a', href=re.compile(r'/assistir-.*-\d{4}-[^/]+'))

        movie_urls = {}
        for item in results:
            href = urljoin(cls.__site_url__[-1], item['href'])
            if str(year) not in href:
                continue
            clean = re.sub(r'(?i)\s*(dublado|legendado|hd|4k).*', '', item.get_text()).strip()
            if difflib.SequenceMatcher(None, title.lower(), clean.lower()).ratio() < 0.5:
                continue
            if 'dublado' in href.lower():
                movie_urls['dublado'] = href
            elif 'legendado' in href.lower():
                movie_urls['legendado'] = href

        main_url = movie_urls.get('dublado') or movie_urls.get('legendado')
        if not main_url:
            return []

        if 'area=online' not in main_url:
            main_url += ('&' if '?' in main_url else '?') + 'area=online'

        r = cfscraper.get(main_url, headers={'Referer': cls.__site_url__[-1]})
        if not r or r.status_code != 200:
            return []

        return cls._extract_all_embeds(r.text, main_url)

    @classmethod
    def search_tvshows(cls, imdb, year, season, episode):
        links = []
        title, original_title, imdb_year = cls.find_title(imdb)
        if not title:
            return links

        try:
            season = int(season)
            episode = int(episode)
        except:
            return links

        try:
            query = quote_plus(title)
            search_url = cls.__site_url__[-1].rstrip('/') + '/pesquisar/?p=' + query
            r = cfscraper.get(search_url, timeout=15)
            if not r or r.status_code != 200 or "captcha" in r.text.lower():
                return links

            soup = BeautifulSoup(r.text, 'html.parser')
            results = soup.find_all('a', href=re.compile(r'/assistir-.*-\d{4}-[^/]+'))
            series_urls = {}
            for item in results:
                href = urljoin(cls.__site_url__[-1], item['href'])
                found_title = item.get_text(strip=True)
                found_title_cleaned = re.sub(r'(?i)(dublado|legendado).*', '', found_title).strip()
                if difflib.SequenceMatcher(None, title.lower(), found_title_cleaned.lower()).ratio() < 0.5:
                    continue
                if str(year) not in href:
                    continue
                if 'dublado' in href.lower():
                    series_urls['dublado'] = href
                elif 'legendado' in href.lower():
                    series_urls['legendado'] = href

            if not series_urls:
                return links

            base_url = series_urls.get('dublado') or series_urls.get('legendado')

            # === BUSCA EPISÓDIO (100% COMO O ORIGINAL — FUNCIONA COM 1x1, 01x01, u1, s8, etc.) ===
            r = cfscraper.get(base_url, headers={'Referer': cls.__site_url__[-1]})
            if not r or r.status_code != 200:
                return links

            soup = BeautifulSoup(r.text, 'html.parser')
            episode_links = soup.find_all('a', href=re.compile(r'/assistir-.*-(\d+)x(\d+)-([a-z]+)(?:-[a-z0-9]+)?-\d+/?$'))
            episode_url = None
            for item in episode_links:
                href = urljoin(cls.__site_url__[-1], item['href'])
                ep_match = re.search(r'-(\d+)x(\d+)-([a-z]+)(?:-[a-z0-9]+)?-(\d+)/?$', href, re.I)
                if ep_match:
                    found_season = int(ep_match.group(1))
                    found_episode = int(ep_match.group(2))
                    found_lang = ep_match.group(3).lower()
                    lang_ok = found_lang in ['dub', 'dublado', 'leg', 'legendado']
                    if found_season == season and found_episode == episode and lang_ok:
                        episode_url = href
                        break

            # === SE NÃO ACHOU, TENTA POR TEMPORADA ===
            if not episode_url:
                season_url = f"{base_url.rstrip('/')}?temporada={season}"
                r_season = cfscraper.get(season_url, headers={'Referer': cls.__site_url__[-1]})
                if r_season and r_season.status_code == 200 and "captcha" not in r_season.text.lower():
                    soup_season = BeautifulSoup(r_season.text, 'html.parser')
                    for item in soup_season.find_all('a', href=re.compile(r'/assistir-.*-(\d+)x(\d+)-([a-z]+)(?:-[a-z0-9]+)?-\d+/?$')):
                        href = urljoin(cls.__site_url__[-1], item['href'])
                        ep_match = re.search(r'-(\d+)x(\d+)-([a-z]+)(?:-[a-z0-9]+)?-(\d+)/?$', href, re.I)
                        if ep_match:
                            found_season = int(ep_match.group(1))
                            found_episode = int(ep_match.group(2))
                            if found_season == season and found_episode == episode:
                                episode_url = href
                                break

            if not episode_url:
                return links

            r_ep = cfscraper.get(episode_url, headers={'Referer': cls.__site_url__[-1]})
            if not r_ep or r_ep.status_code != 200 or "captcha" in r_ep.text.lower():
                return links

            return cls._extract_all_embeds(r_ep.text, episode_url)

        except Exception as e:
            return links

    @classmethod
    def resolve_movies(cls, url):
        streams = []
        if not url:
            return streams
        try:
            resolved, sub = resolveurl(url, referer=None)
            if resolved:
                streams.append((resolved, sub or '', USER_AGENT))
        except:
            pass
        return streams

    @classmethod
    def resolve_tvshows(cls, url):
        return cls.resolve_movies(url)