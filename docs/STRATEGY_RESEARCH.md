# Recherche de réglages — setup C inclus

La stratégie live reste celle du cahier des charges, avec le setup C Fibonacci ajouté par décision du propriétaire. Les jeux ci-dessous sont des essais de backtest seulement. Aucun n'est passé en live.

Fenêtres : in-sample du 1 juin 2026 au 30 septembre 2026, hors échantillon du 22 octobre 2026 au 21 décembre 2026. Capital 100 USDT, 20 USDT par trade, frais 0,1 % par ordre.

Sur la période complète de 6 mois, le jeu original avec C fait 1453 trades, 23,19 % de réussite, PnL −80,0262 USDT, drawdown 80,08 %. Par setup : A 624 trades / −35,8751, B 750 / −41,1964, C 79 / −2,9547.

## Comparaison

| Jeu | Fenêtre | Trades | Réussite | PnL net | Drawdown | Profit factor |
| --- | --- | --- | --- | --- | --- | --- |
| original | in-sample | 1453 | 23,19 % | −80,0262 | 80,08 % | 0,304 |
| original | hors échantillon | 1039 | 23,00 % | −51,8803 | 51,91 % | 0,315 |
| tenue 60 min | in-sample | 1412 | 32,93 % | −80,0464 | 80,16 % | 0,482 |
| tenue 60 min | hors échantillon | 688 | 33,72 % | −40,7274 | 40,89 % | 0,446 |
| TP/SL 1 % et 60 min | in-sample | 1570 | 25,80 % | −80,0914 | 80,09 % | 0,393 |
| TP/SL 1 % et 60 min | hors échantillon | 798 | 27,94 % | −44,1221 | 44,31 % | 0,374 |
| signal 5× et 60 min | in-sample | 1489 | 34,18 % | −74,2724 | 74,37 % | 0,538 |
| signal 5× et 60 min | hors échantillon | 483 | 33,95 % | −30,3360 | 31,80 % | 0,421 |
| volume 20 M, TP 1 %, 60 min | in-sample | 1291 | 28,97 % | −59,8412 | 59,88 % | 0,439 |
| volume 20 M, TP 1 %, 60 min | hors échantillon | 521 | 27,26 % | −28,5848 | 28,75 % | 0,381 |

## Par setup, hors échantillon

| Jeu | A trades / PnL | B trades / PnL | C trades / PnL |
| --- | --- | --- | --- |
| original | 413 / −20,8234 | 585 / −27,1121 | 41 / −3,9449 |
| tenue 60 min | 273 / −22,2134 | 379 / −13,5574 | 36 / −4,9566 |
| TP/SL 1 % et 60 min | 338 / −22,0423 | 414 / −19,9156 | 46 / −2,1642 |
| signal 5× et 60 min | 218 / −18,0478 | 236 / −9,7835 | 29 / −2,5047 |
| volume 20 M, TP 1 %, 60 min | 212 / −12,9287 | 281 / −13,8757 | 28 / −1,7804 |

Aucun jeu n'est rentable, ni en échantillon ni hors échantillon. Le moins mauvais hors échantillon est le filtre de volume 20 M USDT avec TP/SL 1 % et tenue 60 min, encore à −28,58 USDT. Le setup C perd moins que A et B, sans devenir positif.
