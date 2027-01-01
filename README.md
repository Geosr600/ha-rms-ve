<p align="center"><img src="custom_components/ve_router/brand/logo.png" alt="RMS VE" width="140"></p>

# RMS VE F1ATB pour Home Assistant

[![Release](https://img.shields.io/github/v/release/Geosr600/ha-rms-ve)](https://github.com/Geosr600/ha-rms-ve/releases)
[![HACS](https://img.shields.io/badge/HACS-d%C3%A9p%C3%B4t%20personnalis%C3%A9-41BDF5)](https://hacs.xyz)

Intégration Home Assistant pour piloter une borne de recharge **RMS VE** (versions H3rv3 et Pedro) par son API HTTP, en local et sans cloud.

La régulation sur le surplus solaire reste faite par le RMS. L'intégration affiche ses mesures, donne accès à ses réglages et y ajoute quelques automatismes : action au débranchement, limite de batterie du véhicule, choix de l'intensité.

📘 **[Mode d'emploi complet](docs/MODE_EMPLOI.md)**

## Installation

### Avec HACS

Depuis Home Assistant 2026.11, HACS s'appelle **Marketplace**. Les boutons ci-dessous ouvrent la bonne page.

**1. Télécharger l'intégration** (le bouton ouvre votre Home Assistant) :

[![Ouvrir dans HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Geosr600&repository=ha-rms-ve&category=integration)

**2. Redémarrer Home Assistant.**

**3. Ajouter la borne :**

[![Ajouter l'intégration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ve_router)

<details>
<summary>Sans les boutons</summary>

1. Dans HACS, ouvrir le menu ⋮, puis **Dépôts personnalisés**.
2. Ajouter `https://github.com/Geosr600/ha-rms-ve` avec le type **Intégration**.
3. Télécharger **RMS VE**, puis redémarrer Home Assistant.
4. Aller dans **Paramètres → Appareils et services → Ajouter une intégration → RMS VE**.

</details>

### Sans HACS

Copier le dossier `custom_components/ve_router` dans le dossier `custom_components` de Home Assistant, redémarrer, puis ajouter l'intégration **RMS VE**.

## Configuration

| Champ | Rôle |
|---|---|
| Nom de l'équipement | Nom affiché dans Home Assistant |
| Adresse IP | Adresse locale de la borne, de préférence fixe |
| Polling | Intervalle de lecture, de 1 à 60 secondes |
| Numéro action GPIO14 | Numéro de l'action du RMS qui active l'intensité secondaire, 0 si elle n'est pas utilisée |
| Numéro action GPIO5 HC/HP | Numéro de l'action heures creuses du RMS, 0 si elle n'est pas utilisée |

Ces valeurs se changent ensuite avec **Reconfigurer**, dans la fiche de l'intégration. Le [mode d'emploi](docs/MODE_EMPLOI.md#1-préparer-les-actions-dans-le-routeur-ve) explique comment trouver les numéros d'action.

## Ce que l'intégration ajoute

### Commandes

| Entité | Rôle |
|---|---|
| Mode de fonctionnement | Auto, Semi-auto, Manuel ou Arrêt |
| I charge manual | Courant de charge manuel |
| I charge manual 2 | Courant de charge manuel du second jeu d'intensité (GPIO14) |
| GPIO 5 - HC/HP | Force ou arrête l'action heures creuses du RMS |
| Utiliser l'intensité secondaire | Active le second jeu d'intensité du RMS (GPIO14) |
| Wh à ajouter, Date de fin | Énergie à charger et échéance, transmises au RMS |

### Automatismes

| Entité | Rôle |
|---|---|
| Action au débranchement | Mode appliqué quand la voiture est débranchée. **Arrêt** par défaut : choisir **Auto** pour que la borne soit prête au branchement suivant |
| Entité SOC véhicule | Capteur Home Assistant qui donne la batterie du véhicule en % |
| SOC véhicule cible, Utiliser SOC véhicule cible | À la cible, une charge en Manuel ou Semi-auto repasse en Auto, et l'action heures creuses est coupée pendant 8 h |
| Mode Manuel / HC/HP - source intensité | Choix de l'intensité principale ou secondaire en mode Manuel |

En Auto, la borne peut donc continuer sur le surplus solaire une fois la cible atteinte. En quittant le mode Manuel, **I charge manual** revient au courant minimum.

### Mesures

- État de la liaison (pas de véhicule, connecté, en charge, défaut).
- Courant, puissance et temps de charge.
- Plages HC/HP : créneaux ON de l'action HC/HP, lus dans la page **Actions** du RMS toutes les 10 minutes (par exemple `14:00-16:00, 22:00-06:00`).
- Recharge cumulée, utilisable dans le tableau de bord Énergie.
- Diagnostic : version du RMS, dépassements, limites de courant. Certains capteurs sont désactivés par défaut.

> La puissance affichée est une **estimation** (consigne de courant × tension réglée) : le RMS ne mesure pas la charge du véhicule.

### Réglages du RMS

Courants minimum et maximum des deux jeux, tension réseau, puissance d'abonnement, seuil de régulation, bande morte, mode et courant au démarrage, etc. Ils sont lus et enregistrés directement dans le RMS.

### Actions pour vos automatisations

```yaml
- action: ve_router.set_mode
  data:
    mode: Auto          # Auto, Semi-auto, Manuel ou Arrêt

- action: ve_router.set_current
  data:
    current: 16         # ampères
```

Avec plusieurs bornes, ajouter `device_id` pour préciser laquelle.

## Heures creuses

Les heures creuses ne sont pas un mode de la borne. Elles se programment dans la page **Actions** du RMS, avec l'action HC/HP du GPIO5. Pendant la plage, en mode Auto et voiture branchée, le RMS charge au moins au courant manuel, même sans soleil. Avec le programme modifié de la borne (heures creuses internes), réglée sur **HC une fois**, elle ne le fait que si vous l'avez demandé, pour une seule plage. Les détails sont dans le [mode d'emploi](docs/MODE_EMPLOI.md#6-hchp).

## Carte pour le tableau de bord

La carte n'est plus incluse dans l'intégration depuis la version 0.13.0. Elle a son propre dépôt : **[Borne VE Card](https://github.com/Geosr600/borne-ve-card)**.

[![Ouvrir la carte dans HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Geosr600&repository=borne-ve-card&category=plugin)

## En cas de problème

- **Connexion impossible** : vérifier que la page web de la borne s'ouvre depuis le même réseau que Home Assistant.
- **Interrupteur GPIO ou Plages HC/HP indisponible** : le numéro de l'action est resté à 0. Le renseigner avec **Reconfigurer**.
- **La borne ne charge pas au branchement** : vérifier qu'elle n'est pas en mode Arrêt, puis régler **Action au débranchement** sur Auto.

Pour tout autre problème, ouvrir une [issue](https://github.com/Geosr600/ha-rms-ve/issues).

## Le projet RMS VE

- [Documentation du RMS VE](https://acloud9.zaclys.com/index.php/s/73zkjdsWS4FFF32)
- [Présentation et discussion sur le forum F1ATB](https://f1atb.fr/forum_f1atb/thread-1717.html)

## Crédits

- **RMS VE** : André F1ATB, Cmichel, H3rv3, Rakibou
- **Intégration Home Assistant** : GeoSR

Si l'intégration vous est utile, pensez à laisser une ⭐ sur GitHub.
