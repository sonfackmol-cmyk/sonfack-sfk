# Audit ligne par ligne — cahier des charges SONFACK SFK

Chaque règle indique le fichier, la fonction, et le test qui la prouve. Les tests se lancent avec `PYTHONPATH=src python3 -m pytest -q`.

## Cadre

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Données de marché : REST et flux publics mainnet (`PublicRest`, `PublicStreams`). Ordres réels verrouillés. Le compte démo n'envoie des ordres que si `EXECUTION_MODE=DEMO_ACCOUNT` et si les deux clés sont présentes | `config.py` `PUBLIC_*`, `execution_mode`, `engine.py` `Engine.__init__` | `tests/test_paper.py`, `tests/test_proof_and_master.py`, `tests/test_config_lock.py::test_demo_endpoints_locked` |
| Trading réel impossible sans accord explicite. Verrou par défaut | `config.py` `LIVE_TRADING_HARD_LOCK`, `ALLOW_LIVE_TRADING`, `assert_demo_only` | `tests/test_config_lock.py::test_live_env_rejected` |
| Capital bot 100 USDT même si le compte démo a plus | `config.py` `BOT_CAPITAL_USDT`, `engine.py` `Engine.__init__` lit `bot_cash` | `tests/test_spec.py::test_capital_and_fee_constants` |
| Achat seul, pas de levier, paires USDT | `ws_api.py` `market_buy_quote` side BUY ; `pairs.py` `verify_against_exchange` garde `quoteAsset == USDT` | `tests/test_spec.py::test_telegram_alerts_are_french_and_orders_stay_on_demo_ws`, `test_meme_list_daily_verification_keeps_only_trading_usdt` |
| Frais 0,1 % par ordre. Backtest : glissement 0,05 % | `config.py` `FEE_RATE = 0.001`, `BACKTEST_SLIPPAGE = 0.0005`, `engine.py` `_finalize_exit`, `backtest.py` | `tests/test_spec.py::test_capital_and_fee_constants` ; backtest `docs/backtest_6_mois.json` |
| Aucune IA dans la décision | modules `agents/*.py`, indicateurs seulement | recherche : aucun appel de modèle dans `src/` |
| Décision sous 200 ms après clôture M1, hors réseau, latence mesurée et affichée | `engine.py` `_try_entry` mesure `t_decision` après les appels réseau ; `maitre.evaluate` refuse `>= 200` ms ; `app.js` affiche `latency_ms` | `tests/test_latency.py::test_decision_under_200ms`, `tests/test_spec.py::test_full_decision_chain_under_200ms`, `test_maitre_freshness_and_latency_budget`. Mesure locale chaîne complète : p50 0,251 ms, p95 0,32 ms, max 0,44 ms |
| Donnée de plus de 3 s : pas d'achat | `maitre.py` `evaluate`, `engine.py` `_try_entry` mesure l'âge avant le rafraîchissement réseau | `tests/test_agents.py::test_maitre_requires_all_yes_and_fresh_data`, `tests/test_spec.py::test_maitre_freshness_and_latency_budget` (3,0 s autorisé, 3,01 s refusé) |
| 8 agents, chacun rend seulement OUI/NON + raison, aucun ne modifie la décision d'un autre | `models.py` `AgentVerdict` ; chaque `agents/*.evaluate` | `tests/test_agents.py` |
| Seul l'agent 8 achète, seul l'agent 7 vend | `engine.py` `_buy` appelé seulement après `maitre` OUI ; ventes via `_market_sell` / OCO de SORTIE | lecture de `engine.py` `_try_entry`, `_manage_exit` ; `ws_api.py` |

## Agent 1 — SCOUT

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Surveille les meme coins USDT de la liste fichier | `data/meme_coins.json`, `pairs.py` `load_meme_list`, `engine.py` `_refresh_universe` | `tests/test_spec.py::test_meme_list_daily_verification_keeps_only_trading_usdt` |
| Liste revérifiée chaque jour contre exchangeInfo | `pairs.py` `needs_daily_check`, `verify_against_exchange` ; `engine.py` `_housekeeping` | même test |
| Signal : bougie M1 clôturée verte | `scout.py` `evaluate`, `Candle.is_green` | `tests/test_agents.py::test_scout_requires_green_and_3x_volume` |
| Volume >= 3× la moyenne des 20 bougies précédentes | `scout.py` `volume_ratio`, `SCOUT_VOLUME_MULT`, `SCOUT_VOLUME_LOOKBACK` | même test : 2,99× refusé, 3,00× accepté |
| Priorité au plus fort ratio | `scout.py` `rank_signals`, `engine.py` `_on_m1_close` | `tests/test_agents.py::test_scout_priority_highest_ratio` |

## Agent 2 — FILTRE

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Refuse si volume 24h < 5 000 000 USDT | `filtre.py` `evaluate` | `tests/test_agents.py::test_filtre_thresholds` ; borne 5 000 000 acceptée dans `tests/test_spec.py::test_filtre_boundaries_are_inclusive_except_strict_rejects` |
| Refuse si spread > 0,15 % | `filtre.py` `evaluate` | `test_filtre_thresholds` (0,151 % refusé) ; 0,15 % accepté dans le test de bornes |
| Refuse si moins de 2 000 USDT de ventes dans les 0,5 % au-dessus du prix | `filtre.py` `ask_liquidity_usdt` | `test_filtre_thresholds` (1 999 refusé) ; hors +0,5 % ignoré dans le test de bornes |
| Refuse si hausse > 8 % en 15 min | `filtre.py` `evaluate` | `test_filtre_thresholds` ; 8,00 % accepté, 8,01 % refusé dans le test de bornes |
| Refuse paire suspendue ou retirée | `filtre.py` `evaluate` status != TRADING | `test_filtre_thresholds` status HALT |

## Agent 3 — MARCHÉ

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Aucun trade ni filtre sur le BTC | `marche.py`, `engine.py`, `backtest.py` | `tests/test_agents.py::test_marche_refuses_when_more_than_half_drop_more_than_2_pct` |
| Refuse si plus de la moitié des meme coins surveillés perdent plus de 2 % sur 15 min | `marche.py` `evaluate` ; « plus de la moitié » est strict, −2 % exactement ne compte pas | même test ; bornes dans `tests/test_spec.py::test_marche_exactly_half_or_exactly_minus_2_pct_is_allowed` |

## Agent 4 — TENDANCE

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| M5 EMA9 > EMA21 | `tendance.py` `evaluate` | `tests/test_agents.py::test_tendance_requires_ema_stack` |
| Dernière clôture M15 strictement au-dessus de l'EMA50. Le prix courant n'est pas utilisé | `tendance.py` `evaluate` | `tests/test_spec.py::test_tendance_requires_m15_strictly_above_ema50` |

## Agent 5 — FIBONACCI

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Stratégie unique : repli Fibonacci V3. V1, V2 et setups A/B/C absents | `agents/fibonacci.py`, `config.py` | `tests/test_agents.py::test_setups_a_and_b_are_gone` |
| Au démarrage : 200 bougies M1, M5 et M15. Une bougie compte seulement clôturée | `engine.py` `_bootstrap_history`, `candles.py`, `rest.py` `_parse_kline` | `tests/test_candles.py` |
| H = plus haut depuis la bougie signal, incluse. Confirmé par 2 bougies suivantes. Nouveau sommet : le compte recommence | `fibonacci.py` `compute_fib` | `test_fib_h_counts_from_the_signal_candle_inclusive`, `test_fib_b_peak_confirmed_by_two_closed_candles` |
| L = plus bas des 20 bougies avant la bougie de H | `fibonacci.py` `compute_fib` | `test_fib_a_low_is_lowest_of_20_before_peak` |
| Impulsion (H − L) / L. Refus « impulsion » si < 2 % | `fibonacci.py` `compute_fib` | `test_fib_c_impulse_requires_two_percent` |
| Zone 38,2–61,8 %. Le bas d'une bougie après H doit atteindre le niveau 38,2 % ou plus bas | `fibonacci.py` `compute_fib`, `zone_bounds` | `test_fib_d_zone_requires_low_to_reach_382`, `test_fib_e_low_above_382_is_not_a_pullback` |
| ENTRÉE : bougie M1 clôturée verte, clôture au-dessus du haut précédent, ≥ 61,8 % et < H | `fibonacci.py` `_check_entry` | `test_fib_f_entry_green_above_previous_high_and_close_at_least_618`, `test_fib_unclosed_candle_does_not_confirm_or_enter` |
| Annulation : prix sous 78,6 % ; H non confirmé 20 bougies après le signal ; pas d'entrée 20 bougies après H | `fibonacci.py` `compute_fib` | `test_fib_g_cancel_below_786`, `test_fib_expires_after_20_candles_without_entry`, `test_fib_cancel_if_no_confirmed_high_20_candles_after_signal` |
| Un coin a un seul état : SIGNAL, ATTENTE H, ATTENTE REPLI, ENTRÉE, EN POSITION, TERMINÉ ou ANNULÉ. Après annulation ou fin de trade, le coin est tout de suite disponible | `coin_state.py` `CoinBook` ; `engine.py` | `tests/test_coin_state.py` |
| Dashboard affiche « Stratégie unique : repli Fibonacci V3 » et la zone 38,2–61,8 % | `static/index.html`, `config.py` `zone_label` | `tests/test_spec.py::test_dashboard_shows_required_french_items` |
| Agents 2 à 4 réévalués pendant l'attente du repli | `engine.py` `_track_signal` | suivi tick |
| Niveaux Fibonacci affichés sur le graphique du coin suivi | `engine.py` `snapshot`, `static/app.js` | graphique dashboard |

## Agent 6 — RISQUE

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| 20 USDT par position | `config.py` `POSITION_SIZE_USDT`, `risque.py` `evaluate` | `tests/test_agents.py::test_risque_rules` mise 40 refusée |
| 2 positions max, 1 par paire | `risque.py` `evaluate` | `test_risque_rules` |
| 2 pertes de suite : pause 15 min | `risque.py` `pause_after_close`, `evaluate` | `test_risque_rules` ; pause active bloquée dans `tests/test_spec.py::test_risk_pause_blocks_buys_during_the_pause` |
| Perte du jour −5 USDT : pause 60 min | `risque.py` `pause_after_close` | `test_risque_rules` |
| Perte du jour −10 USDT : arrêt jusqu'au lendemain | `risque.py` `evaluate`, `pause_after_close` ; reset `engine.py` `_reset_day_if_needed` | `test_risque_rules` |
| Jamais de moyenne à la baisse ni de mise doublée | `risque.py` `evaluate` | `test_risque_rules` |

## Agent 7 — SORTIE

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Juste après l'achat, OCO TP +2,7 % et SL −1,5 % | `sortie.py` `tp_price`, `sl_price`, `plan_exit` ; `engine.py` `_buy` puis `_place_oco` ; `ws_api.py` `place_oco_sell` | `tests/test_agents.py::test_sortie_levels_and_timeout` |
| À +1,5 %, SL remonté à +0,3 % | `sortie.py` `plan_exit` MOVE_SL ; `engine.py` `_manage_exit` | même test |
| Après 15 min, vente au marché | `sortie.py` `plan_exit` ; `engine.py` `_housekeeping` chaque seconde | même test |
| Si la pose du SL échoue, vente immédiate | `engine.py` `_buy`, `_manage_exit` | `test_sortie_levels_and_timeout` action EMERGENCY_SELL |
| Exécutions partielles | `engine.py` `_on_user` PARTIALLY_FILLED, `_buy` retire la commission en monnaie de base, `_market_sell` revend le reste | `tests/test_spec.py::test_sortie_uses_remaining_quantity_after_partial_fill` |

## Agent 8 — MAÎTRE

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Achète seulement si FIBONACCI dit ENTRÉE et si les agents 2, 3, 4 et 6 disent OUI | `maitre.py` `evaluate` | `tests/test_agents.py::test_maitre_requires_all_yes_and_fresh_data` |
| Vérifie le solde bot et le solde démo | `maitre.py` `evaluate` | `tests/test_spec.py::test_maitre_freshness_and_latency_budget` |
| Empêche les doublons | `maitre.py` `evaluate`, `engine.py` `_buy` | `test_maitre_requires_all_yes_and_fresh_data` |
| Annule si le prix dépasse de plus de 0,3 % la clôture d'entrée | `maitre.py` `evaluate`, `engine.py` `_try_entry` | `tests/test_proof_and_master.py` |
| Chaque refus : heure, coin, agent, règle, valeur, seuil. Compteurs par raison. Trades avec frais | `journal.py`, `engine.py` `snapshot`, dashboard | `tests/test_journal_sqlite.py` |
| Défaut `EXECUTION_MODE=PAPER` : 100 USDT virtuels, fills sur le carnet réel, aucun ordre Binance. Les clés seules ne quittent pas le papier. Preuve papier : achat puis vente de 20 USDT DOGEUSDT, journalisée avec les frais. Preuve compte démo refusée sans clés | `config.py` `execution_mode`, `engine.py` `proof_trade`, `scripts/proof_paper_trade.py`, `scripts/proof_demo_trade.py`, `POST /api/proof-trade` | `tests/test_paper.py`, `tests/test_proof_and_master.py` |
| Tient le journal | `journal.py`, `engine.py` `open_trade` / `close_trade` / `log_rejection` | journal SQLite utilisé par le moteur |

## Objectif du jour et horloge

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Objectif +30 USDT net : plus d'achat jusqu'à 00:00 heure du Koweït | `risque.py` `evaluate`, `engine.py` `_finalize_exit` | `test_risque_rules` daily_pnl 30 refusé |
| Reset quotidien à 00:00 Asia/Kuwait | `clock.py` `kuwait_day_key`, `engine.py` `_reset_day_if_needed` | `tests/test_spec.py::test_kuwait_day_resets_at_midnight_kuwait` |
| Plafond, pas une obligation | le bot continue tant que l'objectif n'est pas atteint | `risque.py` |

## Serveur, tableau de bord, alertes

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Reconnexion WebSocket | `binance/streams.py` `PublicStreams._run` | lecture du code : boucle de reconnexion, bascule vers le miroir public |
| Reprise des positions après coupure | `engine.py` `_recover_positions` | lecture du code |
| Tableau de bord : en-tête SONFACK SFK, solde, PnL du jour, positions, trades, refus, état des agents, STOP | `static/index.html`, `main.py` `/api/state`, `/api/stop` | `tests/test_spec.py::test_dashboard_shows_required_french_items` ; vérification navigateur précédente |
| Mot de passe | `main.py` `_authed`, `login` | même test, page de connexion |
| STOP arrête les achats et peut liquider | `engine.py` `halt_and_flatten`, `main.py` `/api/stop` | lecture du code |
| Alertes Telegram en français | `telegram.py`, messages dans `engine.py` | `tests/test_spec.py::test_telegram_alerts_are_french_and_orders_stay_on_demo_ws` |
| Clés dans un fichier protégé, sans droit de retrait côté compte | `config.py` `load_secret` refuse un fichier lisible par d'autres | lecture de `load_secret` |

## Écarts corrigés pendant cet audit

- Le backtest retranchait deux fois les frais d'entrée. Le PnL net est maintenant aligné sur l'équité.
- Le SNIPER considérait comme touche EMA21 une bougie entièrement sous l'EMA. La touche exige maintenant que l'EMA soit dans la bougie.
- L'âge des données était remis à zéro par le rafraîchissement du carnet. Il est mesuré avant l'appel réseau.
- La latence affichée incluait le réseau. Elle mesure maintenant la décision seule, et le MAÎTRE refuse une décision de 200 ms ou plus.
- La vente au marché pouvait prendre tout le solde libre du compte démo. Elle est limitée à la quantité du bot.
- Les bornes exactes 0,15 %, 8 % et 0,8 % pouvaient être refusées à cause des flottants. Elles sont maintenant acceptées, conformément à « > ».

## Preuve papier et limites

- Preuve papier exécutée le 22 décembre 2026 sur le carnet réel DOGEUSDT : achat puis vente de 20 USDT, trade `PREUVE` clôturé, frais journalisés. Aucun ordre envoyé à Binance.
- Un achat et une vente sur le compte démo : les clés ne sont pas fournies. Ce chemin reste secondaire.
- Le spread et la profondeur historiques dans le backtest.
