# Backtest 6 mois — SONFACK SFK

La démo Binance n'a pas 6 mois d'historique. Ce backtest utilise les klines publiques mainnet de `data.binance.vision`, du 1 juin 2026 au 21 décembre 2026, avec les mêmes modules d'agents et des frais de 0,1 % par ordre.

Les carnets d'ordres historiques ne sont pas dans ces archives. En backtest, le spread et la profondeur du FILTRE ne peuvent donc pas être reconstruits. En live, ces deux contrôles restent actifs.

## Résultats

| Mesure | Valeur |
| --- | --- |
| Trades | 1531 |
| Taux de réussite | 16,46 % |
| PnL net | -110,63 USDT |
| Drawdown max | 80,01 % |
| Équité finale | 19,99 USDT |

Le capital bot de 100 USDT a été consommé par les pertes. Ensuite, plus assez de cash pour une position de 20 USDT.

## Rejets comptés pendant le backtest

Ces compteurs additionnent chaque refus d'agent lorsqu'un signal Sniper était évalué. Un même instant peut compter plusieurs agents.

| Agent | Rejets |
| --- | --- |
| SCOUT (signaux) | 255135 |
| FILTRE | 474845 |
| MARCHÉ | 311276 |
| TENDANCE | 371465 |
| SNIPER | 162557 |
| RISQUE | 462550 |
| MAÎTRE | 612109 |
