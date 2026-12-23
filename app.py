"""ReelMind guest showcase: static-like pages and a server-side TMDB proxy."""
from flask import Flask, render_template, request, jsonify
import os, json, re, time, urllib.request, urllib.error
from functools import lru_cache
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

app = Flask(__name__)
TMDB_KEY = os.environ.get('TMDB_API_KEY', '')
TMDB_BASE = 'https://api.themoviedb.org/3'
IMG_BASE = 'https://image.tmdb.org/t/p/w300'
GENRES = {28, 35, 18, 27, 10749, 878, 53, 16, 12}

class MovieFeedError(Exception):
    pass

@lru_cache(maxsize=256)
def _cached_tmdb(endpoint, params, _bucket):
    # Cache public movie responses only. Failures are never cached.
    if not TMDB_KEY:
        raise MovieFeedError()
    url = TMDB_BASE + endpoint + '?' + urlencode({'api_key': TMDB_KEY, **dict(params)})
    try:
        with urllib.request.urlopen(url, timeout=8) as response:
            data = json.load(response)
            if not isinstance(data, dict):
                raise MovieFeedError()
            return data
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        # Never log the request URL, API key, or upstream response body.
        app.logger.warning('TMDB request failed (HTTP %s)', exc.code)
        raise MovieFeedError() from None
    except (OSError, ValueError):
        app.logger.warning('TMDB temporarily unavailable')
        raise MovieFeedError() from None

def tmdb_get(endpoint, **params):
    return _cached_tmdb(endpoint, tuple(sorted(params.items())), int(time.monotonic() // 300))

def format_movie(movie):
    if not isinstance(movie, dict):
        return None
    mid, title = movie.get('id'), movie.get('title')
    if type(mid) is not int or mid <= 0 or not isinstance(title, str) or not title.strip():
        return None
    path = movie.get('poster_path')
    poster = IMG_BASE + path if isinstance(path, str) and re.fullmatch(r'/[A-Za-z0-9_.-]+', path) else None
    date = str(movie.get('release_date') or '')[:4]
    rating = movie.get('vote_average', 0)
    if type(rating) not in (int, float):
        rating = 0
    return {'id': mid, 'title': title, 'year': date if date.isdigit() else '—',
            'poster': poster, 'rating': round(max(0, min(10, rating)), 1),
            'overview': str(movie.get('overview') or '')}

def movie_list(data, limit=20, exclude=(), posters=False):
    seen = set(exclude)
    result = []
    raw_results = (data or {}).get('results') or []
    if not isinstance(raw_results, list):
        raise MovieFeedError()
    for raw in raw_results:
        movie = format_movie(raw)
        if not movie or movie['id'] in seen or (posters and not movie['poster']):
            continue
        seen.add(movie['id'])
        result.append(movie)
        if len(result) == limit:
            break
    return result

def get_recommendations(movie_id, details):
    result = movie_list(tmdb_get(f'/movie/{movie_id}/recommendations',
                                 language='en-US', page=1), 6, (movie_id,), True)
    if len(result) < 6:
        excluded = [movie_id] + [m['id'] for m in result]
        result.extend(movie_list(tmdb_get(f'/movie/{movie_id}/similar',
                                         language='en-US', page=1), 6-len(result), excluded, True))
    if not result:
        genres = details.get('genres') or []
        if genres and type(genres[0].get('id')) is int:
            result = movie_list(tmdb_get('/discover/movie', with_genres=genres[0]['id'],
                                         sort_by='popularity.desc', page=1), 6, (movie_id,), True)
    return result

@app.errorhandler(MovieFeedError)
def unavailable(_):
    return jsonify({'error': 'The movie feed is temporarily unavailable. Try again in a moment.'}), 503

@app.get('/')
def index():
    # No account or movie lookup is required to render the page.
    response = app.make_response(render_template('index.html'))
    if 'session' in request.cookies:
        response.delete_cookie('session')  # Retire the old account session, never interpret it.
    return response

@app.get('/onboarding')
def onboarding():
    return render_template('onboarding.html')

@app.get('/popular')
def popular():
    data = tmdb_get('/movie/popular', language='en-US', page=1)
    return jsonify(movie_list(data, 12))

@app.get('/onboarding-movies')
def onboarding_movies():
    try:
        genre = int(request.args.get('genre', '28'))
    except ValueError:
        genre = None
    if genre not in GENRES:
        return jsonify({'error': 'Choose one of the available genres.'}), 400
    data = tmdb_get('/discover/movie', with_genres=genre, sort_by='popularity.desc',
                    page=1, **{'vote_count.gte': 500})
    return jsonify(movie_list(data, 20, posters=True))

@app.get('/search')
def search():
    query = request.args.get('q', '').strip()
    if not query or len(query) > 120:
        return jsonify({'error': 'Enter a movie title (1–120 characters).'}), 400
    return jsonify(movie_list(tmdb_get('/search/movie', query=query, language='en-US', page=1), 8))

@app.get('/recommend/<int:movie_id>')
def recommend(movie_id):
    if not 0 < movie_id <= 2147483647:
        return jsonify({'error': 'Invalid movie.'}), 400
    details = tmdb_get(f'/movie/{movie_id}', language='en-US')
    movie = format_movie(details)
    if not movie:
        return jsonify({'error': 'Movie not found.'}), 404
    movie['genres'] = [g.get('name', '') for g in details.get('genres', []) if isinstance(g, dict)]
    movie['runtime'] = details.get('runtime')
    return jsonify({'movie': movie, 'recommendations': get_recommendations(movie_id, details)})


def format_detail(details):
    movie = format_movie(details)
    if not movie:
        return None
    path = details.get('backdrop_path')
    movie['backdrop'] = ('https://image.tmdb.org/t/p/w1280' + path
                         if isinstance(path, str) and re.fullmatch(r'/[A-Za-z0-9_.-]+', path)
                         else None)
    genres = details.get('genres')
    movie['genres'] = [g['name'] for g in (genres if isinstance(genres, list) else [])
                       if isinstance(g, dict) and isinstance(g.get('name'), str) and g['name']]
    runtime = details.get('runtime')
    movie['runtime'] = runtime if type(runtime) is int and 0 < runtime < 10000 else None
    videos = details.get('videos')
    candidates = videos.get('results') if isinstance(videos, dict) else []
    vetted = [v for v in (candidates if isinstance(candidates, list) else [])
              if isinstance(v, dict) and v.get('site') == 'YouTube'
              and v.get('type') == 'Trailer' and v.get('official') is True
              and isinstance(v.get('key'), str)
              and re.fullmatch(r'[A-Za-z0-9_-]{11}', v['key'])]
    vetted.sort(key=lambda v: str(v.get('published_at') or ''), reverse=True)
    movie['trailer'] = ('https://www.youtube.com/watch?v=' + vetted[0]['key']) if vetted else None
    return movie

@app.get('/movie/<int:movie_id>')
def movie_detail(movie_id):
    if not 0 < movie_id <= 2147483647:
        return jsonify({'error': 'Invalid movie.'}), 400
    details = tmdb_get(f'/movie/{movie_id}', language='en-US', append_to_response='videos')
    movie = format_detail(details)
    if not movie:
        return jsonify({'error': 'Movie not found.'}), 404
    return jsonify(movie)



@app.get('/watchlist')
def watchlist_page():
    return render_template('index.html', browse_kind='watchlist')

@app.get('/movie/<int:movie_id>/watch-providers')
def movie_watch_providers(movie_id):
    if not 0 < movie_id <= 2147483647:
        return jsonify({'error': 'Invalid movie.'}), 400
    data = tmdb_get(f'/movie/{movie_id}/watch/providers')
    if data is None:
        return jsonify({'error': 'Movie not found.'}), 404
    regions = data.get('results')
    if not isinstance(regions, dict):
        raise MovieFeedError()
    region = regions.get('IN')
    if not isinstance(region, dict):
        return jsonify({'groups': [], 'link': None, 'region': 'IN'})
    groups = []
    for kind, label in [('flatrate', 'Subscription'), ('free', 'Free'), ('ads', 'With ads'),
                        ('rent', 'Rent'), ('buy', 'Buy')]:
        rows = region.get(kind)
        providers, seen = [], set()
        for row in (rows if isinstance(rows, list) else []):
            if not isinstance(row, dict):
                continue
            name, pid, path = row.get('provider_name'), row.get('provider_id'), row.get('logo_path')
            if not isinstance(name, str) or not name.strip() or name in seen or type(pid) is not int or pid <= 0:
                continue
            seen.add(name)
            logo = ('https://image.tmdb.org/t/p/w92' + path
                    if isinstance(path, str) and re.fullmatch(r'/[A-Za-z0-9_.-]+', path) else None)
            providers.append({'name': name[:100], 'logo': logo})
        if providers:
            groups.append({'kind': kind, 'label': label, 'providers': providers})
    link = region.get('link')
    # Trust only the canonical TMDB film watch page for this exact movie and India.
    if not isinstance(link, str) or not re.fullmatch(
            rf'https://www\.themoviedb\.org/movie/{movie_id}(?:-[A-Za-z0-9%_.-]+)?/watch\?locale=IN', link):
        link = None
    return jsonify({'groups': groups, 'link': link, 'region': 'IN'})


@app.get('/movie-night')
def movie_night():
    # Only predefined choices reach the upstream Discover endpoint.
    raw_genre = request.args.get('genre', 'any')
    raw_runtime = request.args.get('runtime', 'any')
    raw_rating = request.args.get('rating', 'any')
    if (raw_genre not in {'any', *(str(g) for g in GENRES)}
            or raw_runtime not in {'any', '90', '120', '150'}
            or raw_rating not in {'any', '6', '7', '8'}):
        return jsonify({'error': 'Choose an available genre, time budget and rating.'}), 400
    today = datetime.now(timezone.utc).date().isoformat()
    params = {'language': 'en-US', 'page': 1, 'include_adult': 'false',
              'include_video': 'false', 'sort_by': 'popularity.desc',
              'primary_release_date.lte': today, 'vote_count.gte': 100}
    if raw_genre != 'any':
        params['with_genres'] = int(raw_genre)
    if raw_runtime != 'any':
        params['with_runtime.gte'] = 1
        params['with_runtime.lte'] = int(raw_runtime)
    if raw_rating != 'any':
        params['vote_average.gte'] = int(raw_rating)
    data = tmdb_get('/discover/movie', **params)
    raw = (data or {}).get('results') or []
    if not isinstance(raw, list):
        raise MovieFeedError()
    # Discover enforces runtime upstream; additionally enforce the metadata available in its list response.
    filtered = []
    for m in raw:
        if not isinstance(m, dict) or m.get('adult') is True:
            continue
        released = m.get('release_date')
        if not isinstance(released, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', released) or released > today:
            continue
        count = m.get('vote_count', 0)
        score = m.get('vote_average', 0)
        if type(count) is not int or count < 100:
            continue
        if raw_genre != 'any' and (not isinstance(m.get('genre_ids'), list) or int(raw_genre) not in m['genre_ids']):
            continue
        if raw_rating != 'any' and (type(score) not in (int,float) or score < int(raw_rating)):
            continue
        filtered.append(m)
    if raw_runtime == 'any':
        return jsonify(movie_list({'results': filtered}, 6))

    # Discover can occasionally include films whose actual details disagree with
    # the runtime filter. Do not show unverified or over-budget films.
    candidates = movie_list({'results': filtered}, 12)
    maximum = int(raw_runtime)
    def check_runtime(candidate):
        try:
            details = tmdb_get(f'/movie/{candidate["id"]}', language='en-US')
        except MovieFeedError:
            return None, True
        actual = format_movie(details)
        if not actual or actual['id'] != candidate['id']:
            return None, False
        runtime = details.get('runtime')
        if type(runtime) is not int or not 0 < runtime <= maximum:
            return None, False
        released = details.get('release_date')
        if not isinstance(released, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', released) or released > today:
            return None, False
        if raw_genre != 'any':
            genres = details.get('genres')
            if not isinstance(genres, list) or not any(isinstance(g, dict) and g.get('id') == int(raw_genre) for g in genres):
                return None, False
        if raw_rating != 'any':
            score = details.get('vote_average')
            if type(score) not in (int, float) or score < int(raw_rating):
                return None, False
        if details.get('adult') is True:
            return None, False
        actual['runtime'] = runtime
        return actual, False
    # Limit the fanout to 12 cached lookups, at most six concurrent; no extra calls
    # are needed when the visitor selects Any length.
    matches = []
    failed = 0
    if candidates:
        with ThreadPoolExecutor(max_workers=6) as pool:
            for movie, error in pool.map(check_runtime, candidates):
                if error:
                    failed += 1
                if movie and len(matches) < 6:
                    matches.append(movie)
    if failed and not matches:
        raise MovieFeedError()
    return jsonify(matches)


def browse_page_number():
    try:
        page = int(request.args.get('page', '1'))
    except ValueError:
        return None
    return page if 1 <= page <= 500 else None

def paginated_movies(data, page, exclude=()):
    if not isinstance(data, dict):
        raise MovieFeedError()
    total = data.get('total_pages', 1)
    total = min(500, max(0, total)) if type(total) is int else 1
    return {'movies': movie_list(data, 20, exclude), 'page': page, 'total_pages': total}

@app.get('/browse/popular')
def browse_popular():
    return render_template('index.html', browse_kind='popular')

@app.get('/browse-feed/popular')
def browse_popular_feed():
    page = browse_page_number()
    if page is None:
        return jsonify({'error': 'Invalid page.'}), 400
    data = tmdb_get('/movie/popular', language='en-US', page=page)
    result = paginated_movies(data, page)
    result['next'] = {'page': page+1} if page < result['total_pages'] else None
    return jsonify(result)

@app.get('/similar/<int:movie_id>')
def similar_page(movie_id):
    if not 0 < movie_id <= 2147483647:
        return jsonify({'error': 'Invalid movie.'}), 400
    return render_template('index.html', browse_kind='similar', browse_movie_id=movie_id)

@app.get('/similar-feed/<int:movie_id>')
def similar_feed(movie_id):
    page = browse_page_number()
    source = request.args.get('source', 'recommendations')
    if not 0 < movie_id <= 2147483647 or page is None or source not in ('recommendations','similar'):
        return jsonify({'error': 'Invalid movie or page.'}), 400
    details = tmdb_get(f'/movie/{movie_id}', language='en-US')
    movie = format_movie(details)
    if not movie:
        return jsonify({'error': 'Movie not found.'}), 404
    data = tmdb_get(f'/movie/{movie_id}/{source}', language='en-US', page=page)
    result = paginated_movies(data, page, (movie_id,))
    # TMDB's recommendation list can be short; continue into its separate similar-movies list.
    if source == 'recommendations' and page == 1 and not result['movies']:
        source = 'similar'
        data = tmdb_get(f'/movie/{movie_id}/similar', language='en-US', page=1)
        result = paginated_movies(data, 1, (movie_id,))
    if result['page'] < result['total_pages']:
        result['next'] = {'page': result['page']+1, 'source': source}
    elif source == 'recommendations':
        result['next'] = {'page': 1, 'source': 'similar'}
    else:
        result['next'] = None
    result['movie'] = movie
    return jsonify(result)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
