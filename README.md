# ReelMind — Movie Recommendation Showcase

Live demo: https://reelmind-abej.onrender.com

ReelMind is a small portfolio demo made for CS-281-FP, S.Y.B.Sc. Computer Science at Savitribai Phule Pune University. Start directly on the search page; no sign-in or account creation is required.

## Demo flow

- Search for a title; select the correct movie and see related titles.
- Optionally choose three favourite films for recommendations based on those picks.
- Picks are temporary and stored in the current tab's browser session; clear them anytime.
- Posters, metadata, search and recommendations come from TMDB. Related movies use TMDB recommendations, similar movies, and a genre fallback—not a locally trained AI or TF-IDF model.

## Technical structure

The two HTML/CSS/JavaScript pages have no server-side user state. Flask serves them and small public JSON endpoints for movie data. The TMDB API key is read only from the server environment, never sent to the client. There is no account database, login system, or persistent user profile.

## Local run

```sh
pip install -r requirements.txt
# Set TMDB_API_KEY in your local environment
python app.py
```

Visit http://127.0.0.1:5000. The existing Render deployment builds from main and starts with Gunicorn. Free hosting can have a cold start.

This product uses the TMDB API and is not endorsed or certified by TMDB.
