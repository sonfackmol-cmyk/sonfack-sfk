# Guide simple — SONFACK SFK

Bot de scalping meme coins, **100 % automatique**, uniquement sur **Binance Spot DEMO**.

## Ce que fait le bot

- Il surveille les meme coins USDT de la liste `data/meme_coins.json`.
- Dès qu'une bougie M1 se clôture, les 8 agents décident tout seuls.
- S'ils disent tous OUI, le Maître achète 20 USDT. La Sortie pose le TP/SL.
- Capital du bot : **100 USDT**, même si le compte démo en a plus.
- Objectif du jour : **+30 USDT net**. Ce n'est pas une obligation. Ensuite, plus d'achat jusqu'à minuit, heure du Koweït.

## Les 8 agents

1. **Scout** — bougie M1 verte, volume ≥ 3× la moyenne des 20 précédentes.
2. **Filtre** — liquidité, spread, profondeur, pas déjà envolé.
3. **Marché** — BTC stable.
4. **Tendance** — M5 et M15 haussiers.
5. **Sniper** — cassure-retest ou repli, dans les 10 bougies.
6. **Risque** — 20 USDT, 2 positions max, pauses et arrêt du jour.
7. **Sortie** — seul agent qui vend. TP +2,7 %, SL −1,5 %, puis règles de suivi.
8. **Maître** — seul agent qui achète, tient le journal.

## Tableau de bord

- En-tête : **SONFACK SFK**
- Mot de passe : variable `DASHBOARD_PASSWORD`
- Bouton **STOP** : plus d'achat, et liquidation des positions ouvertes.

Sur iPhone : ouvrir l'URL, saisir le mot de passe.

## Clés

Créer les clés sur [https://demo.binance.com](https://demo.binance.com) :

- trading spot autorisé
- **droit de retrait désactivé**

Renseigner :

- `BINANCE_API_KEY`
- `BINANCE_API_SECRET`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `DASHBOARD_PASSWORD`

Le passage en réel est **verrouillé dans le code**. Il est impossible sans votre accord.

## Lancer en local

```bash
python3 -m pip install -r requirements.txt
export PYTHONPATH=src
export DASHBOARD_PASSWORD='votre-mot-de-passe'
python3 -m sonfack_sfk.main
```

Puis ouvrir `http://127.0.0.1:10000`.

## Backtest

La démo n'a pas 6 mois d'historique. Le backtest utilise les archives publiques Binance (`data.binance.vision`).

```bash
python3 scripts/download_klines.py
PYTHONPATH=src python3 -m sonfack_sfk.backtest
```

## Sécurité

- Endpoints démo uniquement.
- Donnée de plus de 3 secondes : pas d'achat.
- Reconnexion WebSocket automatique.
- Reprise des positions après coupure.
