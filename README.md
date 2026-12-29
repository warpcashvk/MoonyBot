# MoonyBot

Bot Discord de la guilde Moonasty (Python, discord.py).

- `bot.py` : lancement
- `maj.py` : mise à jour depuis ce dépôt à chaque démarrage, voir `MISE-A-JOUR.txt`
- `core/` : configuration, base de données, textes, visuels
- `cogs/` : fonctions du bot
- `dash/` : tableau de bord web, voir `TABLEAU-DE-BORD.txt`

Installation : `pip install -r requirements.txt`, copier `.env.example` en `.env`, le remplir, puis `python bot.py`.

Ne lance jamais une deuxième copie avec le même jeton Discord pendant que celle du VPS tourne.

Le `.env`, `data/` (données des joueurs) et `logs/` ne vont jamais dans ce dépôt.
