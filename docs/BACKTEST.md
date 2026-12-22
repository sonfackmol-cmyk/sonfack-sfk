# Backtest 6 mois — SONFACK SFK

La démo Binance n'a pas 6 mois d'historique. Ce backtest utilise les klines publiques mainnet de `data.binance.vision`, du 1 juin 2026 au 21 décembre 2026, avec les mêmes modules d'agents et des frais de 0,1 % par ordre.

Le setup C Fibonacci est inclus. Priorité C, puis A, puis B. Un seul achat par signal.

Les carnets d'ordres historiques ne sont pas dans ces archives. En backtest, le spread et la profondeur du FILTRE ne peuvent donc pas être reconstruits. En live, ces deux contrôles restent actifs.

Le PnL net compte une seule fois les frais d'entrée : le notionnel de 20 USDT paie déjà ces frais, la quantité achetée est réduite. L'équité finale = 100 + PnL net.

## Résultats

| Mesure | Valeur |
| --- | --- |
| Trades | 1453 |
| Taux de réussite | 23,19 % |
| PnL net | -80,0262 USDT |
| Drawdown max | 80,08 % |
| Équité finale | 19,9738 USDT |

Capital de départ : 100 USDT. Après les pertes, il ne restait plus assez de cash pour une position de 20 USDT. Plus aucun trade ensuite.

## Résultats par setup

| Setup | Trades | Taux de réussite | PnL net |
| --- | --- | --- | --- |
| A cassure-retest | 624 | 23,88 % | -35,8751 USDT |
| B repli EMA | 750 | 20,67 % | -41,1964 USDT |
| C Fibonacci | 79 | 41,77 % | -2,9547 USDT |

Le setup C gagne plus souvent que A et B, et perd moins. Il ne rend pas la stratégie rentable sur ces 6 mois. Aucun des trois setups n'est positif après frais.

## Rejets comptés pendant le backtest

Ces compteurs additionnent chaque refus d'agent lorsqu'un signal Sniper était évalué. Un même instant peut compter plusieurs agents.

| Agent | Rejets |
| --- | --- |
| SCOUT (signaux) | 255135 |
| FILTRE | 433826 |
| MARCHÉ | 283805 |
| TENDANCE | 333283 |
| SNIPER | 152397 |
| RISQUE | 440437 |
| MAÎTRE | 566003 |
