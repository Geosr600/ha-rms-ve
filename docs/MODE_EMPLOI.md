# Mode d’emploi — Intégration RMS VE

Ce guide explique la configuration de base de l’intégration **RMS VE** dans Home Assistant et le lien avec les actions configurées dans le routeur VE.

## 1. Préparer les actions dans le routeur VE

L’intégration utilise le **numéro d’ordre des actions** affichées dans le routeur VE.

Exemple :

| Action routeur VE | Ordre / numéro d’action | Utilisation dans l’intégration |
|---|---:|---|
| Autorisation | 1 | Action principale du routeur |
| GPIO14 | 2 | Intensité secondaire |
| HC/HP | 3 | Heures creuses / heures pleines |

> Le nom exact de l’action dans le routeur n’a pas d’importance. Ce qui compte est son **ordre d’affichage**.

![Actions du routeur VE](assets/image2.png)

## 2. Configuration initiale de l’intégration

Ces champs sont demandés à l'ajout de l'intégration. Pour les modifier ensuite, ouvrez dans Home Assistant :

```text
Paramètres → Appareils et services → RMS VE → Reconfigurer
```

Renseignez les champs suivants :

| Champ | Rôle |
|---|---|
| Nom de l’équipement | Nom affiché dans Home Assistant |
| Adresse IP | Adresse IP locale du routeur VE |
| Polling | Fréquence d’interrogation du routeur, en secondes |
| Numéro action GPIO14 | Numéro d’ordre de l’action GPIO14 dans le routeur |
| Numéro action GPIO5 HC/HP | Numéro d’ordre de l’action HC/HP dans le routeur |

Exemple :

![Configuration de l’intégration](assets/image1.png)

## 3. Action au débranchement

**Action au débranchement** choisit le mode appliqué quand la voiture est débranchée : Auto, Semi-auto, Manuel, Arrêt ou ne rien faire. Le réglage par défaut est **Arrêt**. Avec **Auto**, la borne est prête pour le branchement suivant, même après une charge en Manuel.

Au branchement, la borne garde son mode.

## 4. SOC véhicule externe

Si une autre intégration fournit le pourcentage de batterie du véhicule, indiquez son entité dans le champ :

```text
Entité SOC véhicule
```

Exemple :

```text
sensor.soc_vehicule_branche
```

Cette valeur permet à RMS VE de connaître l’état de charge du véhicule branché.

## 5. Intensité principale ou secondaire

L’intégration permet de choisir quelle intensité utiliser pour certains comportements :

| Option | Signification |
|---|---|
| Intensité principale | Utilise le réglage normal du routeur |
| Intensité secondaire | Active le GPIO14 pour utiliser le second jeu d’intensité configuré dans le routeur |

L’interrupteur **Utiliser l'intensité secondaire** montre et commande directement cette sortie GPIO14.

Réglages disponibles :

- **Mode Manuel - source intensité**
- **HC/HP - source intensité**

Si **Intensité secondaire** est sélectionnée, l’intégration active automatiquement le GPIO14 en mode Manuel (pour **HC/HP**, en mode Manuel avec l'action HC/HP active). En mode Auto, c'est la programmation du GPIO14 dans le RMS qui s'applique.

![Configuration SOC et intensité secondaire](assets/image4.png)

## 6. HC/HP

Pour utiliser la fonction heures creuses :

1. Configurez l’action HC/HP dans le routeur VE.
2. Renseignez son numéro dans l’intégration :

```text
Numéro action GPIO5 HC/HP
```

3. Programmez les heures creuses dans la page **Actions** du RMS : action HC/HP sur ON pendant la plage, sur OFF le reste du temps.
4. Pour charger avec l'intensité secondaire (**I charge manual 2**), programmez aussi l'action GPIO14 sur ON pendant la même plage.

Pendant la plage, voiture branchée et borne en mode **Auto**, le RMS charge au moins à **I charge manual** (ou **I charge manual 2** si le GPIO14 est ON). En mode **Arrêt**, il ne charge pas.

L'interrupteur **GPIO 5 - HC/HP** permet de forcer l'action :

- **ON** : heures creuses forcées pendant 24 h ;
- **OFF** : retire le forçage. Si la plage programmée est en cours, l'action est forcée à OFF pendant 8 h.

Si **Utiliser SOC véhicule cible** est actif, l'action HC/HP est aussi forcée à OFF pendant 8 h quand la cible est atteinte.

### HC/HP standard ou HC une fois

Ces réglages n'apparaissent qu'avec le programme modifié de la borne, qui gère aussi un bouton et des LEDs sur le connecteur J7. Après l'avoir installé sur la borne, rechargez l'intégration.

Avec les versions du programme terminées par `.hc`, le réglage **Charge en heures creuses** (aussi dans la page **Paramètres** de la borne) propose :

| Choix | Effet |
|---|---|
| HC/HP standard | Fonctionnement d'origine : en mode Auto, la borne charge à chaque plage HC/HP |
| HC une fois (par défaut) | La borne ne charge que pendant la prochaine plage, si vous l'avez demandé |

En **HC une fois**, la borne gère tout elle-même, sans automatisation Home Assistant :

- la demande se fait par le bouton, par la page d'accueil de la borne ou par l'interrupteur **HC une fois demandé** ;
- au début de la plage, la borne passe en Auto et charge au courant manuel ;
- à la fin de la plage, la demande s'efface ;
- passer la borne en Arrêt pendant cette charge annule la demande ;
- si **Utiliser SOC véhicule cible** est actif, la demande est annulée quand la cible est atteinte.

En **HC/HP standard**, il n'y a rien à demander : l'interrupteur est indisponible, l'action correspondante du bouton et sa LED sont sans effet.

Le capteur **Charge HC en cours** indique que les heures creuses sont actives dans la borne.

Les versions `.nuit` ne connaissent que HC une fois. Avec la version `.btn`, la borne ne lance pas la charge elle-même : c'est à une automatisation de le faire.

### Bouton et LED sur les GPIO 32 et 33

Ces réglages sont aussi dans la page **Paramètres** de la borne, avec les versions `.nuit` et `.hc`. **GPIO 32 - fonction** et **GPIO 33 - fonction** choisissent ce qui est branché sur le connecteur J7 :

| Choix | Effet |
|---|---|
| Rien | GPIO non utilisé (par défaut) |
| Bouton tactile TTP223 | Appui court et appui long (2 s), module alimenté en 3,3 V |
| Bouton poussoir (contact au GND) | Appui court et appui long (2 s), simple contact entre le GPIO et GND (à partir de la version `.hc6`) |
| LED - HC une fois demandé | Allumée quand HC une fois est demandé |
| LED - voiture en charge | Allumée quand la voiture charge |
| LED - voiture branchée | Allumée quand une voiture est branchée (versions `.nuit` et `.hc`) |
| LED - erreur | Allumée quand la borne est en défaut (versions `.nuit` et `.hc`) |

Pour un bouton, **appui court** et **appui long** ont chacun leur action : **Couper la charge** (défaut de l'appui court, seulement si une voiture est branchée), **Passer au mode suivant**, **Demander ou annuler HC une fois** (défaut de l'appui long) ou **Home Assistant seulement**.

Dans tous les cas, l'entité **Bouton GPIO 32** ou **Bouton GPIO 33** signale les appuis à Home Assistant (`appui_court` ou `appui_long`), à la lecture suivante de la borne. L'attribut `nombre` compte les appuis reçus depuis la lecture précédente :

```yaml
triggers:
  - trigger: event.received
    target:
      entity_id: event.borne_de_recharge_bouton_gpio_33
    options:
      event_type:
        - appui_long
```

Le RMS garde ces réglages en mémoire. Ils sont indisponibles s'il utilise déjà ces GPIO (source UxI, sonde, écran). Faites le câblage avant de choisir la fonction, et ne réglez jamais sur LED un GPIO relié à un bouton.

## 7. Réglages au redémarrage du RMS

| Entité | Rôle |
|---|---|
| Mode au démarrage du RMS | Mode repris après un redémarrage : Auto, Semi-auto ou Manuel |
| Courant manuel au démarrage | Courant repris après un redémarrage, 0 = courant minimum |
| Bande morte | Zone sans correction du courant autour de l'équilibre, 0 = désactivée |
| Facteur de correction I charge | Correction de la consigne de courant, 0 = désactivé |

La **puissance de charge** affichée est une estimation (consigne de courant × tension réglée) : le RMS ne mesure pas la charge du véhicule.

La limitation liée à **P abonnement réseau** ne commence qu'à 110 % de la valeur réglée.

## 8. Résumé rapide

Avant de tester, vérifiez :

- l’adresse IP du routeur VE est correcte ;
- les numéros d’action correspondent bien à l’ordre d’affichage dans le routeur ;
- GPIO14 est configuré dans le routeur si vous utilisez l’intensité secondaire ;
- GPIO5 / HC/HP est configuré si vous utilisez les heures creuses ;
- l’entité SOC véhicule est correcte si vous utilisez la charge jusqu’à un pourcentage cible.

