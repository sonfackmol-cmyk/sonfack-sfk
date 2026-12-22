# SONFACK SFK

Bot de scalping meme coins. Déploiement par défaut : **MODE DÉMO VIRTUEL – 100 USDT**, données Binance publiques, solde virtuel dans Postgres. Le compte démo Binance reste disponible avec `EXECUTION_MODE=DEMO_ACCOUNT`. Le réel est verrouillé.

Voir [GUIDE.md](GUIDE.md) pour le guide simple en français, l'iPhone, Windows et le déploiement Render Francfort.

## Démarrage rapide

```bash
python3 -m pip install -r requirements.txt
export PYTHONPATH=src
export DASHBOARD_PASSWORD='change-me'
export EXECUTION_MODE=PAPER
python3 -m sonfack_sfk.main
```

Le serveur écoute `0.0.0.0:$PORT` (défaut 10000).

## Tests

```bash
PYTHONPATH=src python3 -m pytest -q
```

## Hébergement

Render gratuit, région Francfort, runtime Docker, health check `/healthz`. Variables : `DATABASE_URL` et `DASHBOARD_PASSWORD`. Telegram optionnel. Le bot ping `RENDER_EXTERNAL_URL/healthz` toutes les 5 minutes. Ajouter aussi cron-job.org ou UptimeRobot toutes les 5 minutes.

Le dépôt doit être clonable par Render. Une URL Origin privée ne suffit pas.
