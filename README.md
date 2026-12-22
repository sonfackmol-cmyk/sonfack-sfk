# SONFACK SFK

Bot de scalping meme coins, Binance Spot **DEMO** uniquement.

Voir [GUIDE.md](GUIDE.md) pour le guide simple en français.

## Démarrage rapide

```bash
python3 -m pip install -r requirements.txt
export PYTHONPATH=src
export DASHBOARD_PASSWORD='change-me'
python3 -m sonfack_sfk.main
```

Le serveur écoute `0.0.0.0:$PORT` (défaut 10000).

## Tests

```bash
PYTHONPATH=src python3 -m pytest -q
```
