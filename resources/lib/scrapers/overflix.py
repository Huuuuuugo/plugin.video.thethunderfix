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
            r = cfscraper.get(url)
            if not r or r.status_code != 200:
                return '', '', ''
            soup = BeautifulSoup(r.text, 'html.parser')
            title = soup.find('h1', {'data-testid': 'hero__pageTitle'})
            title_text = title.find('span').text if title else ''
            original_title = ''
            original_title_element = soup.find('div', class_=re.compile(r'sc-cb6a22b2-1'))
            if original_title_element:
                original_title_text = original_title_element.get_text(strip=True)
                original_title = original_title_text.replace('Título original:', '').strip()
            year = ''
            year_element = soup.find('a', {'class': re.compile(r'ipc-link.*titleYear')})
            if year_element:
                year_match = re.search(r'\d{4}', year_element.text)
                if year_match:
                    year = year_match.group(0)
            if not year:
                release_element = soup.find('a', {'data-testid': re.compile(r'release-date-item|title-details-releasedate')})
                if release_element:
                    year_match = re.search(r'\d{4}', release_element.text)
                    if year_match:
                        year = year_match.group(0)
            if not year:
                meta_elements = soup.find_all('li', {'data-testid': re.compile(r'title-details-releaseyear|title-techspec_release')})
                for elem in meta_elements:
                    year_match = re.search(r'\d{4}', elem.text)
                    if year_match:
                        year = year_match.group(0)
                        break
            if not year:
                release_date = soup.find('span', class_=re.compile(r'sc-1f719d57-1'))
                if release_date:
                    year_match = re.search(r'\d{4}', release_date.text)
                    if year_match:
                        year = year_match.group(0)
            return title_text, original_title, year
        except:
            return '', '', ''

    @classmethod
    def _extract_all_embeds(cls, html, page_url):
        soup = BeautifulSoup(html, 'html.parser')

        token = 'xief4dkvetrronx'
        m = re.search(r'token\s*=\s*["\']([^"\']+)["\']', html)
        if m:
            token = m.group(1)

        base_match = re.search(r'src="([^"]+?/e/getembed\.php)', html)
        embed_base = base_match.group(1).rsplit('/', 1)[0] if base_match else "https://etv-embed.cfd"

        legendado_ids = {}
        js = re.search(r'function NewAudio\(\)\{([^}]+)\}', html, re.DOTALL)
        if js:
            block = js.group(1)
            for srv in ['filemoon', 'doodstream', 'mixdrop', 'streamtape']:
                m = re.search(fr"id=([0-9]+)&.*?{srv}", block)
                if m:
                    legendado_ids[srv] = m.group(1)

        visible_ids = {}
        for div in soup.find_all('div', class_='item', onclick=re.compile(r'GetIframe')):
            m = re.search(r"GetIframe\('(\d+)','(\w+)'\)", div.get('onclick', ''))
            if m:
                vid, srv = m.groups()
                visible_ids[srv] = vid

        servers = {}
        for srv in ['filemoon', 'doodstream', 'mixdrop', 'streamtape']:
            dub = visible_ids.get(srv)
            leg = legendado_ids.get(srv, dub)
            if dub:
                servers[srv] = {'dub': dub, 'leg': leg}

        dublado = []
        legendado = []

        for srv, ids in servers.items():

            pid = ids.get('dub')
            if pid:
                name = f"{srv.upper()} - {portuguese}"
                getembed = f"{embed_base}/e/getembed.php?sv={srv}&id={pid}&site=overflix&token={token}"
                video = cls._get_play_url(page_url, getembed, {'id': pid, 'sv': srv, 'token': token})
                if video:
                    dublado.append((name, video))

            pid = ids.get('leg')
            if pid:
                name = f"{srv.upper()} - {english}"
                getembed = f"{embed_base}/e/getembed.php?sv={srv}&id={pid}&site=overflix&token={token}"
                video = cls._get_play_url(page_url, getembed, {'id': pid, 'sv': srv, 'token': token})
                if video:
                    legendado.append((name, video))

        return dublado + legendado

    @classmethod
    def _get_play_url(cls, referer_url, getembed_url, meta):
        base = '/'.join(getembed_url.split('/')[:3])
        play_url = f"{base}/e/getplay.php?id={meta['id']}&sv={meta['sv']}"
        headers = {'User-Agent': USER_AGENT, 'Referer': getembed_url}
        try:
            r = requests.get(play_url, headers=headers, allow_redirects=True)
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
        links = []
        title, original_title, imdb_year = cls.find_title(imdb)
        if not title and not original_title:
            return links
        try:
            query = quote_plus(title)
            search_url = cls.__site_url__[-1].rstrip('/') + '/pesquisar/?p=' + query
            r = cfscraper.get(search_url)
            if not r or r.status_code != 200 or "captcha" in r.text.lower():
                return links

            soup = BeautifulSoup(r.text, 'html.parser')
            results = soup.find_all('a', href=re.compile(r'/assistir-.*-\d{4}-[^/]+'))
            movie_urls = {}
            for item in results:
                href = urljoin(cls.__site_url__[-1], item['href'])
                found_title = None
                caption_div = item.find('div', class_='caption')
                if caption_div:
                    found_title = caption_div.find(text=True, recursive=False)
                    if found_title:
                        found_title = found_title.strip()
                if not found_title:
                    for tag in ['span', 'h2', 'div', 'p']:
                        title_element = item.find(tag, class_=re.compile(r'title|name|movie-title|text', re.I))
                        if title_element:
                            found_title = title_element.get_text(strip=True)
                            break
                if not found_title:
                    found_title = item.get_text(strip=True)
                found_title_cleaned = re.sub(r'(?i)(dublado|legendado|\d{4}\d+min$)', '', found_title).strip()

                y_match = re.search(r'-(\d{4})-([^/]+)/?$', href)
                found_year = y_match.group(1) if y_match else None

                title_similarity = difflib.SequenceMatcher(None, title, found_title_cleaned).ratio() * 100
                original_title_similarity = difflib.SequenceMatcher(None, original_title, found_title_cleaned).ratio() * 100 if original_title else 0
                max_similarity = max(title_similarity, original_title_similarity)

                if max_similarity >= 50 and found_year and int(year) == int(found_year):
                    if not imdb_year or (imdb_year and found_year == imdb_year):
                        if 'dublado' in href.lower():
                            movie_urls['dublado'] = href
                        elif 'legendado' in href.lower():
                            movie_urls['legendado'] = href
                        else:
                            movie_urls.setdefault('dublado', href)

            if not movie_urls:
                return links

            main_url = movie_urls.get('dublado', movie_urls.get('legendado'))
            if not main_url:
                return links
            if 'area=online' not in main_url:
                main_url += ('&' if '?' in main_url else '?') + 'area=online'

            r = cfscraper.get(main_url, headers={'Referer': cls.__site_url__[-1]})
            if not r or r.status_code != 200 or "captcha" in r.text.lower():
                return links

            embeds = cls._extract_all_embeds(r.text, main_url)
            return embeds if embeds else links
        except:
            return links

    @classmethod
    def search_tvshows(cls, imdb, year, season, episode):
        links = []
        try:
            season = int(season)
            episode = int(episode)
        except:
            return links

        title, original_title, imdb_year = cls.find_title(imdb)
        if not title:
            return links
        try:
            query = quote_plus(title)
            search_url = cls.__site_url__[-1].rstrip('/') + '/pesquisar/?p=' + query
            r = cfscraper.get(search_url)
            if not r or r.status_code != 200 or "captcha" in r.text.lower():
                return links

            soup = BeautifulSoup(r.text, 'html.parser')
            results = soup.find_all('a', href=re.compile(r'/assistir-.*-\d{4}-[^/]+'))
            series_urls = {}
            for item in results:
                href = urljoin(cls.__site_url__[-1], item['href'])
                found_title = None
                caption_div = item.find('div', class_='caption')
                if caption_div:
                    found_title = caption_div.find(text=True, recursive=False)
                    if found_title:
                        found_title = found_title.strip()
                if not found_title:
                    for tag in ['span', 'h2', 'div', 'p']:
                        title_element = item.find(tag, class_=re.compile(r'title|name|movie-title|text', re.I))
                        if title_element:
                            found_title = title_element.get_text(strip=True)
                            break
                if not found_title:
                    found_title = item.get_text(strip=True)
                found_title_cleaned = re.sub(r'(?i)(dublado|legendado|\d{4}\d+min$)', '', found_title).strip()

                y_match = re.search(r'-(\d{4})-([^/]+)/?$', href)
                found_year = y_match.group(1) if y_match else None

                title_similarity = difflib.SequenceMatcher(None, title, found_title_cleaned).ratio() * 100
                original_title_similarity = difflib.SequenceMatcher(None, original_title, found_title_cleaned).ratio() * 100 if original_title else 0
                max_similarity = max(title_similarity, original_title_similarity)

                if max_similarity >= 50 and found_year:
                    if not imdb_year or (imdb_year and found_year == imdb_year):
                        if 'dublado' in href.lower():
                            series_urls['dublado'] = href
                        elif 'legendado' in href.lower():
                            series_urls['legendado'] = href
                        else:
                            series_urls.setdefault('dublado', href)

            if not series_urls:
                return links

            base_url = series_urls.get('dublado') or series_urls.get('legendado')
            if not base_url:
                return links

            r = cfscraper.get(base_url, headers={'Referer': cls.__site_url__[-1]})
            if not r or r.status_code != 200 or "captcha" in r.text.lower():
                return links

            soup = BeautifulSoup(r.text, 'html.parser')
            ep_links = soup.find_all('a', href=re.compile(r'/assistir-.*-(\d+)x(\d+)-'))

            episode_url = None
            for item in ep_links:
                href = urljoin(cls.__site_url__[-1], item['href'])
                m = re.search(r'-(\d+)x(\d+)-', href)
                if m and int(m.group(1)) == season and int(m.group(2)) == episode:
                    episode_url = href
                    break

            if not episode_url:
                season_url = f"{base_url.rstrip('/')}?temporada={season}"
                r2 = cfscraper.get(season_url, headers={'Referer': cls.__site_url__[-1]})
                if r2 and r2.status_code == 200 and "captcha" not in r2.text.lower():
                    soup2 = BeautifulSoup(r2.text, 'html.parser')
                    for item in soup2.find_all('a', href=re.compile(r'/assistir-.*-(\d+)x(\d+)-')):
                        href = urljoin(cls.__site_url__[-1], item['href'])
                        m = re.search(r'-(\d+)x(\d+)-', href)
                        if m and int(m.group(1)) == season and int(m.group(2)) == episode:
                            episode_url = href
                            break

            if not episode_url:
                return links

            r_ep = cfscraper.get(episode_url, headers={'Referer': cls.__site_url__[-1]})
            if not r_ep or r_ep.status_code != 200 or "captcha" in r_ep.text.lower():
                return links

            embeds = cls._extract_all_embeds(r_ep.text, episode_url)
            return embeds if embeds else links
        except:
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
