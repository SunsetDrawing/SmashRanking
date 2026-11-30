# SmashRanking web prototype

This static prototype calls the deployed FastAPI service at:

- `https://smashranking-api.onrender.com`

## Current behavior

- Searches the configured server-side roster through `GET /api/players?q=<tag>`.
- Displays the Start.gg user/player IDs and Supermajor player ID returned by the API.
- Adds the displayed player to a browser-session roster.
- Shows loading, no-result, and API-unavailable states.

## Current limitations

- Search is limited to entries in `config/players.json`; it is not an unrestricted Start.gg search.
- Roster changes are held in browser memory and disappear when the page is reloaded.
- The API service may sleep on Render's free tier; the first request after inactivity can be slow.
- The Start.gg token remains server-side and must never be embedded in this static frontend.

## Local smoke test

Open `index.html` through a local static web server or GitHub Pages. Search for `SUNSET` and confirm the response is loaded from the API.
