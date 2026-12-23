# Guide simple — SONFACK SFK

Bot de scalping meme coins. Le mode par défaut est **GROK** (`STRATEGY_MODE=GROK`) : un agent externe décide, le bot exécute en papier. `STRATEGY_MODE=V3` remet les entrées automatiques Fibonacci V3. Le déploiement par défaut est `EXECUTION_MODE=PAPER` : solde virtuel de **100 USDT**, fills papier sur le **carnet réel** Binance, données de marché publiques mainnet. Aucun argent réel. Le chemin compte démo reste disponible seulement si `EXECUTION_MODE=DEMO_ACCOUNT` et si les deux clés démo sont présentes. Même dans ce cas, les prix, bougies et carnets viennent du marché réel public, jamais du marché démo. Le trading réel reste verrouillé.

## Ce que fait le bot

- Il surveille les meme coins USDT de la liste `data/meme_coins.json`. BTCUSDT est lu seulement comme contexte, jamais tradé.
- Au démarrage, il charge **200 bougies M1, M5, M15 et H1** par coin.
- Une bougie compte seulement quand elle est clôturée (`k.x = true`). Les indicateurs utilisent uniquement les bougies clôturées.
- Une donnée de plus de 3 secondes : pas d'achat.
- Dès qu'une bougie M1 se clôture, les 8 agents décident tout seuls.
- S'ils disent tous OUI, le Maître achète 20 USDT au marché. La Sortie pose le TP/SL.
- Capital du bot : **100 USDT**, même si le compte démo en a plus. Achat seulement, sans levier.
- Objectif du jour : **+30 USDT net**. Ce n'est pas une obligation. Ensuite, plus d'achat jusqu'à minuit, heure du Koweït.

## Les 8 agents

1. **Scout** — bougie M1 verte, volume ≥ 3× la moyenne des 20 précédentes.
2. **Filtre** — liquidité, spread, profondeur, pas déjà envolé.
3. **Marché** — refuse si plus de la moitié des meme coins surveillés perdent plus de 2 % sur 15 min. Aucun filtre sur le BTC.
4. **Tendance** — M5 EMA9 > EMA21, et dernière clôture M15 au-dessus de l'EMA50.
5. **Fibonacci V3** — H = plus haut depuis la bougie signal, incluse. H est confirmé quand 2 bougies clôturées suivantes ne le dépassent pas. Un nouveau sommet recommence le compte. L = plus bas des 20 bougies avant la bougie de H. Impulsion `(H − L) / L` : refus « impulsion » si elle est sous 2 %. Zone 38,2–61,8 % : le bas d'une bougie après H doit atteindre le niveau 38,2 % ou plus bas. ENTRÉE : bougie M1 clôturée verte, clôture au-dessus du haut de la précédente, clôture ≥ 61,8 % et < H. Annulation : prix sous 78,6 % ; H non confirmé 20 bougies après le signal ; pas d'entrée 20 bougies après H.
6. **Risque** — 20 USDT, 2 positions max, 1 par coin, pauses et arrêt du jour. Ni moyenne à la baisse, ni doublement.
7. **Sortie** — seul agent qui vend. TP +2,7 %, SL −1,5 %, puis règles de suivi.
8. **Maître** — seul agent qui achète, au marché, tout de suite, si Fibonacci dit ENTRÉE et que Filtre, Marché, Tendance et Risque disent OUI. Annule si le prix dépasse de plus de 0,3 % la clôture d'entrée. Pas d'ordre en double.

Chaque coin a un seul état : SIGNAL, ATTENTE H, ATTENTE REPLI, ENTRÉE, EN POSITION, TERMINÉ ou ANNULÉ. Après une annulation ou la fin d'un trade, le coin redevient tout de suite disponible. Le dashboard affiche cet état.

Chaque refus est journalisé avec l'heure, le coin, l'agent, la règle, la valeur et le seuil. Le dashboard montre aussi les compteurs par raison et le journal des trades avec les frais.

## Mode GROK

`STRATEGY_MODE=GROK` est le défaut. Le Maître n'achète plus tout seul. Les données de marché, le dashboard, STOP et l'agent Sortie continuent. L'agent externe appelle l'API avec l'en-tête `X-SFK-Key` égal à `DASHBOARD_PASSWORD`, ou avec le cookie de session.

- `GET /api/grok/market` : pour chaque meme suivi, prix, âge, volume 24 h, spread, asks dans 0,5 %, variations 15 min / 1 h / 4 h, EMA9 et EMA21 en M5, EMA20 et EMA50 en M15, RSI14 en M5 et en M15, les 20 dernières bougies M15 clôturées et les 24 dernières bougies H1 clôturées, plus EMA20 et EMA50 en H1. Le bloc `context` donne le dernier prix BTCUSDT et ses variations 15 min / 1 h / 4 h, en lecture seule, et la part des memes en baisse de plus de 2 % sur 15 min et sur 1 h. Le compte indique le cash, les positions, le PnL du jour et les pauses.
- `POST /api/grok/buy` `{symbol, usdt, tp_pct, sl_pct, reason}` : achat papier au ask réel, frais 0,1 %, glissement 0,05 %. Défaut TP **+3 %**, SL **−1,5 %**. À +1,5 %, le SL remonte à +0,3 %. Pas de sortie à 15 min : tenue max 24 h. Refus si donnée de plus de 3 s, STOP, usdt > 20, 2 positions déjà ouvertes, position déjà ouverte sur ce coin, ou stops du jour.
- `POST /api/grok/sell` `{symbol, reason}` : demande à l'agent 7 de vendre au marché.
- `POST /api/grok/note` `{text}` : enregistre une raison de ne pas trader.

Seul l'agent 8 achète. Seul l'agent 7 vend. Chaque décision est dans le journal et dans le panneau GROK du dashboard.

## Hébergement gratuit — Render Francfort

Le déploiement demandé est un service web **Render gratuit**, région **Francfort**, avec **Neon Postgres** pour l'état durable. L'offre gratuite Render s'endort après 15 minutes sans trafic HTTP. Le bot se rappelle lui-même toutes les 5 minutes via `RENDER_EXTERNAL_URL`. Ajoutez aussi un ping externe gratuit.

URL de clone : `https://origin.cursor.com/mol-sonfack/tmp-7203f0f2589b6167.git`

Le dépôt est privé. Il n'a pas besoin d'être public si Render est connecté à **Cursor Origin** (bêta) : Account Settings → Git Deployment Credentials → Cursor Origin. Un administrateur du workspace Cursor doit d'abord installer l'application Render. Si vous utilisez l'option **Public Git Repository**, le dépôt doit alors être public. GitHub, GitLab ou Bitbucket conviennent aussi, dépôt privé compris, dès que ce fournisseur est connecté.

Branche à déployer : `cursor/sonfack-sfk-bot-50ec`. `main` ne contient pas encore le bot.

Le service Render existant `sonfack-desk` ne doit pas être remplacé. Créez un nouveau service nommé `sonfack-sfk`.

### Réglages Render

- Runtime : **Docker** (Dockerfile à la racine)
- Région : **Frankfurt**
- Offre : **Free**
- Health check : `/healthz`
- Branche : `cursor/sonfack-sfk-bot-50ec` tant que `main` ne contient pas encore le bot

Si vous choisissez le runtime Python au lieu de Docker :

- Build : `pip install -r requirements.txt`
- Start : `PYTHONPATH=src python -m sonfack_sfk.main`

### Variables

Obligatoires :

- `DATABASE_URL` : chaîne Neon du projet `sonfack-sfk` (Francfort, `eu-central-1`). La chaîne poolée (`-pooler`) convient.
- `DASHBOARD_PASSWORD`

Optionnelles pour le mode papier :

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Pour le compte démo Binance, en plus :

- `BINANCE_API_KEY`
- `BINANCE_API_SECRET`

Le défaut est le papier sur le marché réel. Les clés seules ne changent pas ce mode. Le compte démo n'envoie des ordres que si `EXECUTION_MODE=DEMO_ACCOUNT` et si les deux clés sont présentes. Le réel reste refusé.

Render fournit tout seul `PORT`, `RENDER`, `RENDER_EXTERNAL_URL` et `RENDER_EXTERNAL_HOSTNAME`. Ne les créez pas à la main.

Optionnelle : `SESSION_SECRET` pour signer le cookie du dashboard. Si elle est absente, le bot en génère une au démarrage.

Sur Render, `DATABASE_URL` est obligatoire : sans elle le processus refuse de démarrer, parce que le disque est éphémère.

### Ping externe de secours

Sur [https://cron-job.org](https://cron-job.org) ou [https://uptimerobot.com](https://uptimerobot.com), créez un contrôle HTTP toutes les 5 minutes vers `https://VOTRE-SERVICE.onrender.com/healthz`.

## Ancien hébergement Oracle

Oracle n'est plus l'hébergement demandé. La procédure ci-dessous reste seulement si vous changez d'avis. La publication Grok Build n'est pas disponible dans cette version.

Limite actuelle documentée par Oracle pour un compte Always Free : **2 OCPU et 12 Go de RAM** au total, pas 4 OCPU / 24 Go. Une machine **2 OCPU / 12 Go** suffit largement. Vérifiez l'étiquette **Always Free-eligible** et un coût estimé à **0**.

Binance bloque certaines régions, dont les États-Unis. Choisissez à l'inscription une région d'accueil hors zone bloquée, par exemple **Allemagne centre (Francfort)** si elle est proposée. La région d'accueil ne se change plus ensuite.

### Ce que vous devez faire vous-même

1. Créer le compte Oracle : [https://www.oracle.com/cloud/free/](https://www.oracle.com/cloud/free/). Une carte peut être demandée pour vérifier l'identité. Ne passez pas à une offre payante. Si Oracle propose Pay As You Go, refusez tant que vous voulez rester à 0.
2. Créer la machine :
   - Compute → Instances → Create instance
   - Image : Canonical Ubuntu 24.04, architecture Arm
   - Shape : Ampere, `VM.Standard.A1.Flex`, **2 OCPU**, **12 Go**
   - Confirmer **Always Free-eligible**
   - Réseau public, adresse IPv4 publique
   - Télécharger la clé SSH privée
3. Dans le réseau de la machine, ouvrir les ports **22**, **80** et **443**.
4. Créer un nom gratuit, par exemple sur [https://www.duckdns.org](https://www.duckdns.org), et le faire pointer vers l'IP publique. HTTPS est obligatoire pour l'iPhone.
5. Copier ce projet sur la machine, puis lancer **une seule commande** :

```bash
sudo bash deploy/oracle/install.sh
```

6. La première exécution crée `/opt/sonfack-sfk/deploy/oracle/.env`. Remplir :

```bash
sudo nano /opt/sonfack-sfk/deploy/oracle/.env
```

- `BINANCE_API_KEY` et `BINANCE_API_SECRET` : clés créées sur [https://demo.binance.com](https://demo.binance.com), trading spot autorisé, **retrait désactivé**
- `TELEGRAM_BOT_TOKEN` et `TELEGRAM_CHAT_ID`
- `DASHBOARD_PASSWORD`
- `DOMAIN` : le nom DuckDNS, sans `https://`
- `HEALTHCHECKS_URL` : l'URL de ping healthchecks.io

7. Relancer la même commande :

```bash
sudo bash /opt/sonfack-sfk/deploy/oracle/install.sh
```

Docker redémarre le bot tout seul. Le service `sonfack-sfk` le relance aussi au démarrage de la machine.

Oracle peut récupérer une machine Always Free restée inactive 7 jours : processeur, réseau et mémoire tous très bas. Le bot laisse les flux WebSocket ouverts en permanence. Vérifiez de temps en temps que l'instance est toujours **Running**.

## Surveillance externe gratuite

Deux contrôles gratuits, avec alerte Telegram :

1. **healthchecks.io** (gratuit) : créez un check, période 1 minute, grâce 5 minutes, collez l'URL de ping dans `HEALTHCHECKS_URL`, puis ajoutez l'intégration Telegram. Si le bot s'arrête, le ping s'arrête et Telegram vous prévient.
2. **UptimeRobot** ou **cron-job.org** (gratuit) : un appel HTTP toutes les 5 minutes sur `https://VOTRE-SERVICE.onrender.com/healthz`. `/healthz` répond 200 dès que le processus et Postgres répondent. Le champ `ok` indique si les données de marché sont fraîches.

Contrôle manuel depuis un autre ordinateur :

```bash
HEALTH_URL=https://VOTRE-DOMAINE TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... python3 scripts/watchdog.py
```

## iPhone — application sans App Store

Une app native App Store exige un compte développeur Apple payant. Ici, l'app est une PWA, gratuite.

1. Ouvrir `https://VOTRE-DOMAINE` dans **Safari**.
2. Saisir le mot de passe.
3. Bouton Partager → **Sur l'écran d'accueil**.
4. Ouvrir l'icône **SFK**. Elle s'affiche en plein écran.
5. Sur iOS 16.4 ou plus, toucher **Alertes iPhone** et autoriser les notifications.

## Windows — installeur

1. Ouvrir sur le PC : [https://gofile.io/d/gCGN4fBn](https://gofile.io/d/gCGN4fBn) puis télécharger `SONFACK SFK Setup 1.0.0.exe`. Le lien Gofile gratuit reste disponible tant que le fichier est téléchargé au moins une fois tous les 10 jours. Windows peut afficher un avertissement SmartScreen, car l'installeur n'est pas signé par un certificat payant. Choisir Informations complémentaires, puis Exécuter quand même.
2. Lancer **SONFACK SFK**.
3. Coller l'adresse `https://VOTRE-DOMAINE`.
4. Saisir le mot de passe du tableau de bord.

L'application ouvre le même terminal, avec le bouton STOP.

## Tableau de bord

- En-tête : **SONFACK SFK**
- Mot de passe : `DASHBOARD_PASSWORD`
- Bouton **STOP** : plus d'achat, et liquidation des positions ouvertes.

## Clés

Pour ce déploiement virtuel, aucune clé Binance n'est nécessaire. Telegram est optionnel.

Pour le compte démo Binance, créer les clés sur [https://demo.binance.com](https://demo.binance.com) :

- trading spot autorisé
- **droit de retrait désactivé**

Le passage en réel est **verrouillé dans le code**. Il est impossible sans votre accord.

## Lancer en local

```bash
python3 -m pip install -r requirements.txt
export PYTHONPATH=src
export DASHBOARD_PASSWORD='votre-mot-de-passe'
export EXECUTION_MODE=PAPER
# export DATABASE_URL='postgresql://...'
python3 -m sonfack_sfk.main
```

Puis ouvrir `http://127.0.0.1:10000`.

## Preuve papier : achat puis vente TEST

En mode papier, `POST /api/proof-trade` achète puis revend **20 USDT** de DOGEUSDT sur le carnet réel. Le trade est enregistré dans le journal avec les frais, les prix et les horodatages. Aucun ordre n'est envoyé à Binance.

```bash
DASHBOARD_PASSWORD='votre-mot-de-passe' PYTHONPATH=src python3 scripts/proof_paper_trade.py
```

## Preuve compte démo, secondaire

Sans clés, la commande refuse et n'envoie aucun ordre :

```bash
PYTHONPATH=src python3 scripts/proof_demo_trade.py
```

Avec les clés démo, elle achète puis revend sur le compte démo et enregistre la preuve dans `data/runtime/proof_trade.json`. Ce chemin reste secondaire.

## Bougies M1

20 bougies M1 clôturées durent 20 minutes. Le comptage ignore une bougie tant que `k.x` n'est pas vrai, et une reconnexion ou un chevauchement REST/WS ne compte pas deux fois la même bougie.

## Backtest

La démo n'a pas l'historique demandé. Le backtest utilise les archives publiques Binance (`data.binance.vision`), frais 0,1 % par ordre et glissement 0,05 %. Fenêtres : 1, 2, 3 et 6 mois, fin le 21 décembre 2026.

Le spread et la profondeur ne sont pas dans les klines historiques. Le backtest ne peut pas les mesurer. Il passe un carnet neutre documenté, et ces deux contrôles restent actifs en live.

```bash
python3 scripts/download_klines.py
PYTHONPATH=src python3 -m sonfack_sfk.backtest
```

Porte de Mol, pour chaque période : gain net > 0, profit factor > 1,2, baisse maximale < 10 %. L'argent réel reste interdit tant que cette porte ne passe pas.

## Sécurité

- Données de marché : REST et flux publics Binance mainnet uniquement. Les endpoints démo restent réservés au chemin d'ordres optionnel, et seulement si `EXECUTION_MODE=DEMO_ACCOUNT` et si les deux clés sont présentes.
- Donnée de plus de 3 secondes : pas d'achat.
- Reconnexion WebSocket automatique.
- Reprise des positions après coupure.
- Secrets dans un fichier `chmod 600`, jamais dans le dépôt.
