# Backtest — stratégie unique : repli Fibonacci

Période des archives : 1 juin 2026 → 21 décembre 2026, klines publiques mainnet. La démo Binance n'a pas cet historique.

Capital 100 USDT, 20 USDT par position, 2 positions max, frais 0,1 % par ordre. Sorties live : TP +2,7 %, SL −1,5 %, stop suivi +0,3 % dès +1,5 %, sortie à 15 min.

Les setups A et B n'existent plus. Seul l'agent FIBONACCI ouvre une entrée, sur les mêmes règles que l'ancien setup C. Les fenêtres de 4 mois et de 2 mois repartent chacune de 100 USDT. Le 1er–21 octobre 2026 est dans les 6 mois, et hors de la fenêtre des 2 derniers mois (22 octobre–21 décembre), comme le découpage déjà utilisé.

Le carnet historique n'existe pas dans les klines. Le spread et la profondeur du FILTRE restent actifs en live, et ne sont pas rejoués ici.

## Résultats

| Fenêtre | Trades | Réussite | PnL net | Drawdown max | Profit factor | Équité finale |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 mois, 1 juin–21 décembre | 556 | 39,93 % | −25,3402 USDT | 25,89 % | 0,638 | 74,6598 |
| 4 mois, 1 juin–30 septembre | 442 | 42,31 % | −17,1704 USDT | 18,10 % | 0,694 | 82,8296 |
| 2 mois, 22 octobre–21 décembre | 86 | 27,91 % | −6,5304 USDT | 6,61 % | 0,384 | 93,4696 |

Aucune fenêtre n'est positive. Le profit factor reste sous 1.

## Sorties

### 6 mois

| Sortie | Trades | PnL net |
| --- | ---: | ---: |
| TIMEOUT 15 min | 334 | −9,3988 |
| SL −1,5 % | 130 | −44,1194 |
| TP +2,7 % | 55 | +27,4417 |
| SL suivi +0,3 % | 37 | +0,7363 |

La perte vient surtout des stops. Les take-profit et le stop suivi sont positifs, sans compenser les stops ni les sorties à 15 min.

### 4 mois

| Sortie | Trades | PnL net |
| --- | ---: | ---: |
| TIMEOUT 15 min | 247 | −3,5660 |
| SL −1,5 % | 114 | −38,6894 |
| TP +2,7 % | 49 | +24,4481 |
| SL suivi +0,3 % | 32 | +0,6368 |

### 2 mois

| Sortie | Trades | PnL net |
| --- | ---: | ---: |
| TIMEOUT 15 min | 65 | −4,6729 |
| SL −1,5 % | 13 | −4,4119 |
| TP +2,7 % | 5 | +2,4947 |
| SL suivi +0,3 % | 3 | +0,0597 |

Les deux derniers mois ont peu de trades (86) et une réussite plus basse (27,91 %). Ce n'est pas un échantillon assez large pour en tirer un nouveau réglage.

Source : `docs/backtest_6_mois.json`.
