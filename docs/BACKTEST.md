# Backtest — Fibonacci V2

Période des archives : 1 juin 2026 → 21 décembre 2026, klines publiques mainnet. La démo Binance n'a pas cet historique.

Capital 100 USDT, 20 USDT par position, 2 positions max, frais 0,1 % par ordre, glissement 0,05 % à l'achat et à la vente. Sorties : TP +2,7 %, SL −1,5 %, stop suivi +0,3 % dès +1,5 %, sortie à 15 min.

Aucun filtre BTC. MARCHÉ refuse si plus de la moitié des meme coins surveillés perdent plus de 2 % sur 15 min. TENDANCE lit la dernière clôture M15.

Le carnet historique n'existe pas dans les klines. Le spread et la profondeur du FILTRE restent actifs en live, et ne sont pas rejoués ici.

## Choix de zone

Critère annoncé : PnL net des 4 premiers mois (1 juin–30 septembre 2026). En cas d'égalité, V1. Les deux fenêtres repartent de 100 USDT.

| Zone | Trades | Réussite | PnL net | Profit factor | Baisse max | Équité finale |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| V1, 38,2–61,8 % | 513 | 32,75 % | −44,6558 USDT | 0,432 | 44,94 % | 55,3442 |
| V2, 50–61,8 % | 303 | 34,98 % | −22,2205 USDT | 0,514 | 22,47 % | 77,7795 |

V2 a le PnL net le moins négatif. Elle est retenue. Aucun paramètre n'est modifié ensuite.

## Validation, 22 octobre–21 décembre 2026

| Fenêtre | Trades | Réussite | PnL net | Profit factor | Baisse max | Équité finale |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| V2 choisie, 2 mois | 75 | 20,00 % | −9,2182 USDT | 0,288 | 9,34 % | 90,7818 |
| V1, information seulement | 121 | 23,97 % | −12,5648 USDT | 0,334 | 12,61 % | 87,4352 |

Porte de déploiement, sur la validation V2 : gain net positif = non (−9,2182). Profit factor > 1,2 = non (0,288). Baisse maximale < 10 % = oui (9,34 %). La porte ne passe pas. Pas de déploiement.

## Six mois, zone V2, pour information

| Fenêtre | Trades | Réussite | PnL net | Profit factor | Baisse max | Équité finale |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 juin–21 décembre, V2 | 398 | 31,91 % | −33,4829 USDT | 0,453 | 33,60 % | 66,5171 |

Le 1er–21 octobre est dans les 6 mois et hors de la fenêtre des 2 derniers mois.

## Sorties, validation V2

| Sortie | Trades | PnL net |
| --- | ---: | ---: |
| TIMEOUT 15 min | 42 | −3,7990 |
| SL −1,5 % | 24 | −8,3811 |
| TP +2,7 % | 6 | +2,9321 |
| SL suivi +0,3 % | 3 | +0,0297 |

Source : `docs/backtest_6_mois.json`.
