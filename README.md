# Papiers

Les documents administratifs de la famille (CI, Vitale, mutuelle…), un espace par personne, avec le statut
**À jour / Bientôt expiré (≤ 90 j) / Expiré / Sans échéance**. Aussi : les infos personnelles de chacun (téléphone, adresse…)
et les codes d'accès du foyer (glisser une ligne vers la gauche pour la modifier ou la supprimer).

- Adresse (téléphone avec Tailscale actif) : `https://<machine>.<tailnet>.ts.net:8443` (HTTPS par `sudo tailscale serve --bg --https=8443 http://localhost:8090`, nécessaire au bouton Partager) — « Sur l'écran d'accueil » pour l'icône.
- Sur ce PC : http://localhost:8090
- Pas d'authentification : ne jamais l'exposer sur internet, seulement via Tailscale (comme Immich).

## Où sont les fichiers

```
data/                      ← D:\claude\nas\data
  Alice/                     un dossier par membre
    documents.json           type, date d'expiration, note de chaque document
    infos.json               nom, prénom, date de naissance, téléphone, adresse, email
    carte-d-identite-3fa2c1.pdf
  Bob/  Charlie/
  codes.json                 codes d'accès (local vélo, poubelles…), en clair
  .corbeille/                les documents supprimés depuis l'app (récupérables à la main)
```

Sauvegarder = copier le dossier `data`.

## Exploitation (depuis WSL)

```bash
cd /mnt/d/claude/nas
docker compose up -d --build     # lancer / mettre à jour après une modif
docker compose logs -f           # logs
docker exec papiers python test_app.py   # self-check
```

Membres et seuil « bientôt » : copier `.env.example` en `.env` (`MEMBERS`, `SOON_DAYS`).
