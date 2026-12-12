# Raye Linux 2.0

Raye Linux 2.0 est sortie le 11 décembre 2026. Elle apporte un noyau Raye
plus récent, KDE Plasma comme troisième bureau, des jeux plus fluides, les
jeux Windows sur les puces graphiques anciennes, un affichage du volume qui
ne gêne plus, un clavier à l'écran qui fonctionne, et de nombreuses
corrections.

English: https://dl.rayelinux.com/iso/2.0/release-notes-2.0.md

## Mettre à jour ou installer

- **Déjà sur Raye 1.0 ?** Pas besoin du nouveau téléchargement : Raye Update
  apporte la 2.0 tout seul. Pour l'avoir tout de suite, ouvrez Paramètres >
  Raye Update, cliquez sur Rechercher des mises à jour, puis redémarrez
  quand il le demande. Rien de ce que vous avez installé n'est retiré.
- **Nouvelle installation :** téléchargez l'image sur
  https://rayelinux.com/fr/download/, vérifiez-la et écrivez-la sur une clé
  USB de 8 Go ou plus avec Rufus (mode DD Image), balenaEtcher ou Ventoy.
  Démarrez l'ordinateur sur la clé (souvent F12, F11, F8 ou Échap à
  l'allumage).

## À lire : le nouveau noyau

Raye 2.0 passe au noyau Raye 7.3.8. Il corrige une faille de sécurité du
noyau 7.0 et apporte BBRv3 pour un réseau plus rapide. Nous l'avons testé
sur des machines virtuelles, avec Raye, KDE Plasma et Hyprland, mais **pas
encore sur de vrais PC**.

- **Mise à jour depuis la 1.0 :** le noyau 7.0 reste installé. Si votre PC
  ne démarre pas ou se comporte mal, choisissez **Options avancées pour Raye
  Linux** dans le menu de démarrage, puis la ligne avec 7.0, et dites-le-nous.
- **Nouvelle installation depuis l'image 2.0 :** elle n'a que le noyau
  7.3.8. Si la clé ne démarre pas sur votre PC, dites-le-nous et utilisez
  l'image 1.0 en attendant.

## Nouveau dans Raye Linux 2.0

- **KDE Plasma (standard).** Un troisième bureau à côté de Raye et de Raye
  sur Hyprland : KDE Plasma tel que KDE le fait, avec son Dolphin et sa
  Configuration du système, sur le même système Raye. Activez-le dans
  Paramètres > Personnalisation > Environnement de bureau, puis choisissez-le
  sur l'écran de connexion. Votre bureau Raye est gardé tel quel.
- **Jeux.** Le mode jeu garde l'ordonnanceur en mode performance pendant
  toute la partie, le pointeur ne grossit plus quand vous donnez un coup de
  souris en jeu, et Raye Update attend la fin de la partie pour télécharger,
  installer ou redémarrer.
- **Jeux Windows sur les puces graphiques anciennes.** Là où DXVK ne peut
  pas tourner (par exemple Intel HD Graphics 5500), Raye WinLayer et Raye
  Proton dessinent maintenant Direct3D avec OpenGL au lieu de s'arrêter. Les
  puces récentes gardent Vulkan. Un programme peut choisir avec
  `direct3d=opengl` ou `direct3d=vulkan`.
- **Affichage du volume.** L'affichage du volume, de la luminosité et du
  micro se place juste au-dessus de la barre des tâches, centré, sur Raye,
  KDE Plasma et Hyprland.
- **Clavier à l'écran.** Il tape sur l'écran de connexion, s'ouvre depuis un
  bouton de la zone de notification, et a un bouton dans la barre d'Hyprland.
- **Des fenêtres à la bonne taille.** Les Paramètres montrent toute leur page
  d'accueil ; sur un petit écran, les Paramètres, le Store et les applis Raye
  s'ouvrent agrandis.
- **Menu de démarrage.** Les autres systèmes Linux du PC sont de nouveau
  listés, même sur btrfs (Fedora, openSUSE, un autre Raye).
- **Installateur.** Réinstaller par-dessus Raye réutilise la partition EFI au
  lieu d'en ajouter une deuxième, et le diaporama montre le vrai système. Une
  copie de la clé incomplète ou abîmée (par exemple avec Ventoy) le dit
  maintenant en clair au lieu de « invalid magic number ».
- **Store.** Raye Community est proposée dans le Store au lieu d'être
  installée sur chaque PC, et une suppression qui emporterait Raye ou le
  bureau est refusée.
- **Mises à jour plus calmes.** apt n'avertit plus pour i386 sur la source de
  Firefox.
- **Et aussi.** Nouvelles icônes de dossiers (merci Mr-Kotlet), traductions
  russe et ukrainienne (merci ezzyqq), le premier point de restauration est
  vraiment créé sur une nouvelle installation, les enregistrements d'écran
  sont en MP4 et se terminent vite, et une mise en veille ratée est mieux
  détectée.

## Problèmes connus

- Le nouveau noyau n'a pas encore été testé sur de vrais PC (voir plus haut).
- Le russe n'est pas encore complet dans les Paramètres et le Store.
- Avec le thème clair, les petites icônes de dossiers de l'Explorateur sont
  noires.

## Signaler un problème

Dites-le-nous sur Discord, https://discord.gg/rayelinux, ou écrivez à
bonjour@rayelinux.com. Précisez votre ordinateur, ce que vous avez fait, ce
que vous attendiez et ce qui s'est passé. Une photo de l'écran aide.

Raye Linux est basée sur Ubuntu. Elle n'est ni affiliée à Canonical Ltd. ni
approuvée par elle.
