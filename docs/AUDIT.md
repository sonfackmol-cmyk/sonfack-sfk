# Audit ligne par ligne — cahier des charges SONFACK SFK

Chaque règle indique le fichier, la fonction, et le test qui la prouve. Les tests se lancent avec `PYTHONPATH=src python3 -m pytest -q`.

## Cadre

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Binance Spot DEMO uniquement. REST `https://demo-api.binance.com/api`, ordres `wss://demo-ws-api.binance.com/ws-api/v3`, flux `wss://demo-stream.binance.com/ws` | `config.py` `DEMO_*`, `assert_demo_only` | `tests/test_config_lock.py::test_demo_endpoints_locked` |
| Trading réel impossible sans accord explicite. Verrou par défaut | `config.py` `LIVE_TRADING_HARD_LOCK`, `ALLOW_LIVE_TRADING`, `assert_demo_only` | `tests/test_config_lock.py::test_live_env_rejected` |
| Capital bot 100 USDT même si le compte démo a plus | `config.py` `BOT_CAPITAL_USDT`, `engine.py` `Engine.__init__` lit `bot_cash` | `tests/test_spec.py::test_capital_and_fee_constants` |
| Achat seul, pas de levier, paires USDT | `ws_api.py` `market_buy_quote` side BUY ; `pairs.py` `verify_against_exchange` garde `quoteAsset == USDT` | `tests/test_spec.py::test_telegram_alerts_are_french_and_orders_stay_on_demo_ws`, `test_meme_list_daily_verification_keeps_only_trading_usdt` |
| Frais 0,1 % par ordre | `config.py` `FEE_RATE = 0.001`, `engine.py` `_finalize_exit`, `backtest.py` | `tests/test_spec.py::test_capital_and_fee_constants` ; backtest `docs/backtest_6_mois.json` |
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
| Refuse si BTC baisse de plus de 0,8 % en 15 min | `marche.py` `evaluate` | `tests/test_agents.py::test_marche_btc_drop_and_ema` ; exactement −0,8 % accepté, au-delà refusé dans `tests/test_spec.py::test_marche_drop_of_exactly_0_8_pct_is_allowed` |
| Refuse si la clôture M15 BTC est sous son EMA50 | `marche.py` `evaluate` | `test_marche_btc_drop_and_ema` |

## Agent 4 — TENDANCE

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| M5 EMA9 > EMA21 | `tendance.py` `evaluate` | `tests/test_agents.py::test_tendance_requires_ema_stack` |
| Prix M15 strictement au-dessus de l'EMA50 | `tendance.py` `evaluate` | `tests/test_spec.py::test_tendance_requires_m15_strictly_above_ema50` |

## Agent 5 — SNIPER

| Règle | Fichier / fonction | Preuve |
| --- | --- | --- |
| Live par défaut : setup C Fibonacci uniquement. A et B restent dans le code, désactivés | `config.py` `SNIPER_SETUP_A_ENABLED`, `SNIPER_SETUP_B_ENABLED`, `SNIPER_SETUP_C_ENABLED` ; `sniper.py` `evaluate` | `tests/test_agents.py::test_sniper_default_is_setup_c_only` |
| Dashboard affiche exactement `Setup actif : C Fibonacci` | `config.py` `sniper_active_setup_label`, `static/index.html`, `static/app.js` | `tests/test_spec.py::test_dashboard_shows_required_french_items` |
| Fenêtre de 10 bougies M1 après le signal, pour A et B s'ils sont réactivés | `sniper.py` `evaluate`, `SNIPER_WINDOW_CANDLES` | `tests/test_agents.py::test_sniper_window_expires` |
| A) bougie signal clôture au-dessus du plus haut des 20 précédentes (N). Code conservé, désactivé par défaut | `sniper.py` `breakout_level`, `_check_breakout_retest` | `tests/test_agents.py::test_sniper_breakout_retest` réactive A |
| A) le prix revient à N ± 0,2 %, puis une bougie verte clôture au-dessus de N | `sniper.py` `_touches_level`, `_check_breakout_retest` | même test |
| B) le prix touche l'EMA21. Code conservé, désactivé par défaut | `sniper.py` `_touches_ema` : l'EMA doit être entre le plus bas et le plus haut | `tests/test_spec.py::test_sniper_pullback_and_ema_touch_must_be_inside_candle` réactive B |
| B) puis bougie verte clôture au-dessus de l'EMA9, RSI14 entre 45 et 70 | `sniper.py` `_check_pullback` | même test |
| Fibonacci toujours actif, calculé sur chaque coin signalé | `sniper.py` `compute_fib`, `evaluate` | `tests/test_sniper_fib.py` |
| C a) creux L = plus bas des 20 bougies avant le sommet | `sniper.py` `compute_fib` | `test_fib_a_low_is_lowest_of_20_before_peak` |
| C b) sommet H confirmé par 2 bougies clôturées qui ne le dépassent pas | `sniper.py` `compute_fib` | `test_fib_b_peak_confirmed_by_two_closed_candles` |
| C c) impulsion (H − L) / L ≥ 2 % | `sniper.py` `compute_fib`, `FIB_MIN_IMPULSE_PCT` | `test_fib_c_impulse_requires_two_percent` |
| C d) niveaux 38,2 / 50 / 61,8 / 78,6 | `sniper.py` `fib_levels` | `test_fib_numeric_example_levels` |
| C e) le prix redescend dans la zone 38,2 % – 61,8 % | `sniper.py` `compute_fib` | `test_fib_e_price_must_reenter_zone`, `test_fib_d_and_example_buy_zone` |
| C f) bougie verte, au-dessus du haut précédent, clôture ≥ 61,8 % | `sniper.py` `_check_fib_entry` | `test_fib_f_entry_green_above_previous_high_and_close_at_least_618` |
| C g) annulation sous 78,6 %, nouveau sommet avant le repli, ou 10 bougies après H | `sniper.py` `compute_fib` | `test_fib_g_cancel_below_786`, `test_fib_g_new_high_before_pullback_recalculates`, `test_fib_g_expires_10_candles_after_peak` |
| Exemple L=1,00 H=1,10 : zone 1,0618–1,0382, annulation sous 1,0214 | `sniper.py` `fib_levels` | `test_fib_numeric_example_levels`, `test_fib_g_cancel_below_786` |
| Priorité C puis A puis B, seulement si A ou B sont réactivés | `sniper.py` `evaluate` | `test_priority_c_over_a_and_b` |
| Un seul achat par signal | `sniper.py` `evaluate`, `engine.py` `_try_entry` | `test_one_buy_per_signal` |
| Setup A, B ou C noté sur chaque trade | `journal.py` colonne `setup`, dashboard, `backtest.py` `par_setup` | `tests/test_journal_sqlite.py` |
| Agents 2 à 4 réévalués en continu pendant le suivi SNIPER | `engine.py` `_track_signal` | suivi tick `bookTicker` / `aggTrade` |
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
| Achète seulement si le signal est valide et les agents 2 à 6 disent OUI | `maitre.py` `evaluate` | `tests/test_agents.py::test_maitre_requires_all_yes_and_fresh_data` |
| Vérifie le solde bot et le solde démo | `maitre.py` `evaluate` | `tests/test_spec.py::test_maitre_freshness_and_latency_budget` |
| Empêche les doublons | `maitre.py` `evaluate`, `engine.py` `_buy` | `test_maitre_requires_all_yes_and_fresh_data` |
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
| Reconnexion WebSocket | `binance/streams.py` `DemoStreams._run` | lecture du code : boucle de reconnexion |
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

## Non prouvé en conditions réelles de démo

- Un achat et une vente démo avec identifiants d'ordre : les clés ne sont pas fournies, et cet hôte reçoit HTTP 451 de Binance.
- Le spread et la profondeur historiques dans le backtest.
