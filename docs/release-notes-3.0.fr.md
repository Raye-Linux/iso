# Raye Linux 3.0

19 décembre 2026

Vous avez déjà Raye ? Ouvrez Paramètres → Raye Update → Rechercher des mises à
jour. Si Raye vous demande de redémarrer, faites-le depuis Raye Update. Vous
pouvez garder votre installation.

Pour une nouvelle installation, [téléchargez l’image](https://www.rayelinux.com/telecharger/) et préparez une clé USB de 8 Go ou plus.

## Connexion et récupération

Dans l’installateur, choisissez la connexion par code PIN ou par mot de passe et configurez vos questions de sécurité. Vous pourrez modifier vos choix dans Paramètres → Comptes → Options de connexion.

Votre code PIN ouvre la session et déverrouille l’écran. Votre mot de passe fonctionne toujours et reste nécessaire pour sudo. En cas d’oubli, utilisez le lien sous le champ de connexion ou de déverrouillage. Répondez aux questions que vous avez configurées pour choisir un nouveau code ou mot de passe.

## Le bureau et les raccourcis

Dans Paramètres → Personnalisation, choisissez Windows 10 pour retrouver la barre des tâches à gauche, les tuiles de Démarrer et le centre de notifications. Choisissez Windows 11 pour revenir aux icônes centrées.

Dans Démarrer, faites un clic droit sur une appli et choisissez « Ajouter au bureau », ou faites-la glisser sur le bureau. Vous pouvez aussi créer automatiquement des raccourcis pour les nouvelles applis.

Raye Community est installé et épinglé à la barre des tâches. Ouvrez-le et connectez-vous avec votre compte Raye pour discuter avec les autres utilisateurs.

Chaque jeu Steam a son icône dans la barre des tâches. Vous pouvez aussi choisir KDE Plasma (standard). Chaque bureau lance ses propres composants et le retour à Raye ne rouvre plus l’accueil.

## Affichage et jeux

Dans Paramètres → Système → Affichage, sélectionnez votre écran, puis Résolution personnalisée. Indiquez la largeur, la hauteur et la fréquence de rafraîchissement. Cette option fonctionne aussi sous Hyprland.

Pour jouer à une résolution plus basse en plein écran, ouvrez Paramètres → Jeux → Résolution étirée. Choisissez la résolution du jeu et un rendu lisse, net ou FSR. Dans Steam, ouvrez les propriétés du jeu et collez la commande affichée dans les options de lancement.

Dans FL Studio, Raye ASIO s’ouvre à 44,1 kHz et les fenêtres agrandies restent à leur place.

## Réactivité, son et mises à jour

Les tâches de fond attendent que le processeur soit disponible. Les à-coups sont moins fréquents et Raye garde les applis ouvertes tant qu’il reste de la mémoire d’échange. Sur secteur, le processeur conserve son réglage de performance.

Le casque ne craque plus quand le son reprend. Raye choisit des miroirs Ubuntu plus rapides et explique mieux les erreurs de mise à jour. La recherche de l’Explorateur garde votre saisie. Les nouveaux textes sont disponibles en ukrainien et en russe.

## En option sur les processeurs x86-64-v3

Les paquets amd64v3 sont désactivés par défaut. Sur un PC qui utilise le noyau Raye, cette option ajoute aussi le noyau Raye v3. Au redémarrage, il démarre en priorité. Le noyau générique reste dans le menu de démarrage.

**Attention ! Après le changement, ce disque exige un processeur x86-64-v3. Il ne démarrera plus sur un PC ou une machine virtuelle incompatible. Désactiver l’option arrête les nouvelles installations amd64v3, mais laisse les paquets déjà installés en place. En cas de doute, laissez l’option désactivée.**

La prochaine mise à jour téléchargera environ 750 Mo et réinstallera près de 1 500 paquets. Pour vérifier la compatibilité, lancez `/usr/libexec/raye-apt-v3 status`. Si votre processeur est compatible et que vous acceptez ces contraintes, lancez `sudo /usr/libexec/raye-apt-v3 enable --yes`.

## Problèmes connus

- Dans FL Studio, Raye ASIO reste à 44,1 kHz même si vous choisissez 48 kHz.
- TikTok LIVE Studio reste à tester sur une carte graphique physique. Pour diffuser dès maintenant, utilisez OBS Studio.
- Si votre PC ne pouvait pas afficher l’ukrainien, ouvrez une fois Paramètres → Heure et langue → Langue après la mise à jour.
- Sous Secure Boot, si vous manquez l’écran bleu d’inscription de la clé, utilisez le nouveau code affiché au démarrage suivant. Le code de l’installateur a expiré.
- Dans une machine virtuelle avec VirtIO GPU, l’écran peut rester noir après la mise en veille. Enregistrez votre travail et arrêtez la machine au lieu de la mettre en veille.

## Signaler un problème

https://github.com/Raye-Linux/iso/issues
ou écrivez à bonjour@rayelinux.com.
