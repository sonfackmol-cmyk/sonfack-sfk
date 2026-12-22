# Backtest 6 mois — SONFACK SFK

La démo Binance n'a pas 6 mois d'historique. Ce backtest utilise les klines publiques mainnet de `data.binance.vision`, du 1 juin 2026 au 21 décembre 2026, avec les mêmes modules d'agents et des frais de 0,1 % par ordre.

Les carnets d'ordres historiques ne sont pas dans ces archives. En backtest, le spread et la profondeur du FILTRE ne peuvent donc pas être reconstruits. En live, ces deux contrôles restent actifs.

Le PnL net compte une seule fois les frais d'entrée : le notionnel de 20 USDT paie déjà ces frais, la quantité achetée est réduite. L'équité finale = 100 + PnL net.

## Résultats

| Mesure | Valeur |
| --- | --- |
| Trades | 1503 |
| Taux de réussite | 22,36 % |
| PnL net | -80,0004 USDT |
| Drawdown max | 80,02 % |
| Équité finale | 19,9996 USDT |

Capital de départ : 100 USDT. Après les pertes, il ne restait plus assez de cash pour une position de 20 USDT. Plus aucun trade ensuite.

## Rejets comptés pendant le backtest

Ces compteurs additionnent chaque refus d'agent lorsqu'un signal Sniper était évalué. Un même instant peut compter plusieurs agents.

| Agent | Rejets |
| --- | --- |
| SCOUT (signaux) | 255135 |
| FILTRE | 431192 |
| MARCHÉ | 281995 |
| TENDANCE | 332131 |
| SNIPER | 162589 |
| RISQUE | 427820 |
| MAÎTRE | 561775 |
