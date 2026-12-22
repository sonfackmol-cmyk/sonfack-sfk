# Backtest — Fibonacci V3

Archives `data.binance.vision`, klines mainnet M1. M5 et M15 sont reconstruites à partir du M1. Frais 0,1 % par ordre. Glissement 0,05 %. Chaque fenêtre repart de 100 USDT et se termine le 21 décembre 2026 inclus.

Le spread et la profondeur ne sont pas dans les klines historiques. Le backtest ne peut donc pas appliquer ces deux contrôles du FILTRE. Il passe un carnet neutre documenté : spread 0,02 % et 4 000 USDT à la vente. Ces deux contrôles restent actifs en live. Le contrôle Maître « plus de 0,3 % au-dessus de la clôture d'entrée » compare le prix de décision à cette clôture ; sur klines, la décision a lieu à la clôture, donc l'écart mesuré est nul.

Les chiffres ci-dessous viennent de `docs/backtest_v3.json`, produit par `PYTHONPATH=src python3 -m sonfack_sfk.backtest`.

| Période | Trades | Win % | Net USDT | Profit factor | Max DD % | Trades / jour | Porte |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 mois, 21 nov–21 déc | 143 | 22,38 | −12,8835 | 0,345 | 12,92 | 4,613 | non |
| 2 mois, 21 oct–21 déc | 212 | 23,11 | −19,8559 | 0,324 | 19,92 | 3,419 | non |
| 3 mois, 21 sept–21 déc | 415 | 29,88 | −32,7304 | 0,400 | 32,77 | 4,511 | non |
| 6 mois, 21 juin–21 déc | 956 | 32,11 | −80,1087 | 0,425 | 80,13 | 5,196 | non |

Porte de Mol : gain net > 0, profit factor > 1,2, baisse maximale < 10 %. Aucune des quatre périodes ne passe. Pas de déploiement, pas d'argent réel.

## Sorties

| Période | TP | SL | SL suivi | 15 min |
| --- | ---: | ---: | ---: | ---: |
| 1 mois | 11 | 28 | 7 | 97 |
| 2 mois | 14 | 41 | 10 | 147 |
| 3 mois | 26 | 81 | 26 | 282 |
| 6 mois | 74 | 255 | 64 | 563 |
