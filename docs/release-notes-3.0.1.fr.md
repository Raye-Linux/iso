# Raye Linux 3.0.1

20 décembre 2026

Raye Linux 3.0.1 est une mise à jour corrective qui améliore la fiabilité de l'installation sur les PC UEFI et BIOS hérité.

Vous utilisez déjà Raye Linux 3.0 ? Inutile de réinstaller. Ouvrez **Paramètres → Raye Update → Rechercher des mises à jour** pour garder votre système à jour.

Pour une nouvelle installation, [téléchargez l'image](https://www.rayelinux.com/telecharger/) et écrivez-la sur une clé USB de 8 Go ou plus.

## Nouveautés de la version 3.0.1

- **Secours NVRAM en mode UEFI :** Si le micrologiciel du PC refuse d'enregistrer une nouvelle entrée de démarrage UEFI (fréquent sur certains portables), l'installateur réessaie automatiquement via le chemin de secours amovible (`EFI/BOOT/BOOTX64.EFI` avec shim signé et GRUB) au lieu de s'arrêter.
- **Erreurs d'amorçage plus claires :** En cas d'échec de `grub-install` ou `efibootmgr`, l'installateur enregistre et affiche maintenant la vraie sortie d'erreur au lieu du seul code de retour.
- **Vérifications avant l'amorçage :** L'installateur vérifie que tous les paquets GRUB et shim nécessaires sont présents avant d'installer le chargeur d'amorçage et protège davantage la clé USB live contre toute sélection accidentelle.
- **Paquets Stable à jour :** Construite à partir de Raye Linux 3.0 Stable (`resolute`) avec `calamares-settings-raye 3.0.2`.

Tout le reste de [Raye Linux 3.0](https://dl.rayelinux.com/iso/3.0/release-notes-3.0.fr.md) est inclus tel quel.
