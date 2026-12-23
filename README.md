# SONFACK SFK

Bot de scalping meme coins. Défaut : `STRATEGY_MODE=GROK` et **MODE DÉMO VIRTUEL – 100 USDT**, fills papier sur le carnet réel Binance. En GROK, l'achat papier par défaut vise TP +3 % et SL −1,5 %. BTCUSDT sert seulement de contexte. `STRATEGY_MODE=V3` réactive les entrées automatiques Fibonacci V3. Le compte Spot DEMO n'envoie des ordres que si `EXECUTION_MODE=DEMO_ACCOUNT` et si les clés démo sont présentes. Les données de marché restent publiques et réelles. Le réel est verrouillé.

Voir [GUIDE.md](GUIDE.md) pour le guide simple en français, l'iPhone, Windows et le déploiement Render Francfort.

## Démarrage rapide

```bash
python3 -m pip install -r requirements.txt
export PYTHONPATH=src
export DASHBOARD_PASSWORD='change-me'
export EXECUTION_MODE=PAPER
export STRATEGY_MODE=GROK
python3 -m sonfack_sfk.main
```

Le serveur écoute `0.0.0.0:$PORT` (défaut 10000).

## Tests

```bash
PYTHONPATH=src python3 -m pytest -q
```

## Hébergement

Render gratuit, région Francfort, runtime Docker, health check `/healthz`. Variables obligatoires en mode papier : `DATABASE_URL` et `DASHBOARD_PASSWORD`. Telegram optionnel. Pour le compte démo Binance : `EXECUTION_MODE=DEMO_ACCOUNT`, `BINANCE_API_KEY`, `BINANCE_API_SECRET`. Le bot ping `RENDER_EXTERNAL_URL/healthz` toutes les 5 minutes. Ajouter aussi cron-job.org ou UptimeRobot toutes les 5 minutes.

URL de clone : `https://origin.cursor.com/mol-sonfack/tmp-7203f0f2589b6167.git`, branche `cursor/sonfack-sfk-bot-50ec`. Le dépôt est privé. Il peut rester privé si Render est connecté à Cursor Origin. L'option Public Git Repository exige un dépôt public.
