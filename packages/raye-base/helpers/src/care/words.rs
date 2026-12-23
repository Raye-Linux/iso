// SPDX-License-Identifier: GPL-3.0-or-later
//! Every message: what happened, what Raye did, what the person can do. No
//! word that has to be looked up. Other languages see the English one.
use std::env;

pub struct Text {
    pub title: &'static str,
    pub body: &'static str,
    pub button: &'static str,
}

pub struct Message {
    pub code: &'static str,
    /// Not again before this many hours.
    pub hours: u64,
    /// The page of Settings its button opens.
    pub page: &'static str,
    pub icon: &'static str,
    /// In a window: the notices are down too.
    pub window: bool,
    en: Text,
    fr: Text,
}

/// Where the history is.
pub const HISTORY_PAGE: &str = "system/troubleshoot";
const DAY: u64 = 24;
const WEEK: u64 = 7 * DAY;

const MESSAGES: [Message; 11] = [
    Message {
        code: "RAYE-START-01",
        hours: DAY,
        page: HISTORY_PAGE,
        icon: "dialog-information",
        window: false,
        en: Text {
            title: "Your PC had trouble starting",
            body: "It works again. Raye checked it before you signed in. Your files are safe.",
            button: "Details",
        },
        fr: Text {
            title: "Votre PC a eu du mal à démarrer",
            body: "Il fonctionne de nouveau. Raye l'a vérifié avant l'ouverture de votre session. Vos fichiers sont intacts.",
            button: "Détails",
        },
    },
    Message {
        code: "RAYE-START-02",
        hours: DAY,
        page: HISTORY_PAGE,
        icon: "edit-undo",
        window: false,
        en: Text {
            title: "Raye repaired your PC",
            body: "It didn't start any more, so Raye went back to how it was on {when}. Your files are all here. Updates and apps installed after that moment were undone.",
            button: "Details",
        },
        fr: Text {
            title: "Raye a réparé votre PC",
            body: "Il ne démarrait plus. Raye est revenu à son état du {when}. Tous vos fichiers sont là. Les mises à jour et les applications installées après ce moment ont été annulées.",
            button: "Détails",
        },
    },
    Message {
        code: "RAYE-DISK-02",
        hours: DAY,
        page: "system/storage",
        icon: "drive-harddisk",
        window: false,
        en: Text {
            title: "Your PC can't save anything right now",
            body: "The disk reported errors, so Raye stopped writing to it to protect your files. Copy your important files to another drive, then restart.",
            button: "Open Storage",
        },
        fr: Text {
            title: "Votre PC ne peut plus rien enregistrer",
            body: "Le disque a signalé des erreurs. Raye a arrêté d'y écrire pour protéger vos fichiers. Copiez vos fichiers importants sur un autre disque, puis redémarrez.",
            button: "Ouvrir Stockage",
        },
    },
    Message {
        code: "RAYE-BOOT-01",
        hours: WEEK,
        page: HISTORY_PAGE,
        icon: "system-software-update",
        window: false,
        en: Text {
            title: "The next big update may not fit",
            body: "The small part of the disk that starts your PC is almost full, and Raye couldn't make room. Your PC keeps working. Deleting your own files doesn't help here.",
            button: "Details",
        },
        fr: Text {
            title: "La prochaine grosse mise à jour risque de ne pas tenir",
            body: "La petite partie du disque qui démarre votre PC est presque pleine, et Raye n'a pas pu faire de place. Votre PC continue de fonctionner. Supprimer vos fichiers n'y change rien.",
            button: "Détails",
        },
    },
    Message {
        code: "RAYE-UPD-01",
        hours: DAY,
        page: "system/recovery",
        icon: "system-software-update",
        window: false,
        en: Text {
            title: "An update didn't finish",
            body: "Raye tried to finish it and couldn't. Your files are safe. You can go back to how your PC was before the update.",
            button: "Open Recovery",
        },
        fr: Text {
            title: "Une mise à jour ne s'est pas terminée",
            body: "Raye a essayé de la terminer, sans succès. Vos fichiers sont intacts. Vous pouvez revenir à l'état d'avant la mise à jour.",
            button: "Ouvrir Récupération",
        },
    },
    Message {
        code: "RAYE-NET-01",
        hours: DAY,
        page: HISTORY_PAGE,
        icon: "network-wired",
        window: false,
        en: Text {
            title: "Websites can't be found",
            body: "Your PC is connected, but it can't find websites by their name. Raye tried to repair this and couldn't. Restarting your PC may help.",
            button: "Troubleshoot",
        },
        fr: Text {
            title: "Les sites web sont introuvables",
            body: "Votre PC est connecté, mais il ne trouve pas les sites par leur nom. Raye a essayé de réparer, sans succès. Redémarrer votre PC peut aider.",
            button: "Résoudre le problème",
        },
    },
    Message {
        code: "RAYE-NET-02",
        hours: DAY,
        page: HISTORY_PAGE,
        icon: "network-wired",
        window: false,
        en: Text {
            title: "Wi-Fi and network stopped working",
            body: "Raye tried to start them again and couldn't. Restarting your PC may help.",
            button: "Troubleshoot",
        },
        fr: Text {
            title: "Le Wi-Fi et le réseau ne fonctionnent plus",
            body: "Raye a essayé de les relancer, sans succès. Redémarrer votre PC peut aider.",
            button: "Résoudre le problème",
        },
    },
    Message {
        code: "RAYE-TIME-01",
        hours: DAY,
        page: "time/date-time",
        icon: "preferences-system-time",
        window: false,
        en: Text {
            title: "Your PC's clock may be wrong",
            body: "Raye couldn't set the time by itself. Websites may refuse to open until the date and time are right.",
            button: "Check date and time",
        },
        fr: Text {
            title: "L'horloge de votre PC est peut-être fausse",
            body: "Raye n'a pas pu régler l'heure tout seul. Des sites peuvent refuser de s'ouvrir tant que la date et l'heure ne sont pas justes.",
            button: "Vérifier la date et l'heure",
        },
    },
    Message {
        code: "RAYE-PRN-01",
        hours: DAY,
        page: "devices/printers",
        icon: "printer",
        window: false,
        en: Text {
            title: "Printing has stopped",
            body: "Raye tried to start it again and couldn't. Check that the printer is on, has paper and is connected.",
            button: "Open Printers",
        },
        fr: Text {
            title: "L'impression s'est arrêtée",
            body: "Raye a essayé de la relancer, sans succès. Vérifiez que l'imprimante est allumée, qu'elle a du papier et qu'elle est connectée.",
            button: "Ouvrir Imprimantes",
        },
    },
    Message {
        code: "RAYE-SND-01",
        hours: DAY,
        page: HISTORY_PAGE,
        icon: "audio-volume-muted",
        window: false,
        en: Text {
            title: "Sound stopped working",
            body: "Raye tried to start it again and couldn't. Signing out and in again may help.",
            button: "Troubleshoot",
        },
        fr: Text {
            title: "Le son ne fonctionne plus",
            body: "Raye a essayé de le relancer, sans succès. Fermer puis rouvrir votre session peut aider.",
            button: "Résoudre le problème",
        },
    },
    Message {
        code: "RAYE-DESK-01",
        hours: 1,
        page: "system/recovery",
        icon: "dialog-warning",
        window: true,
        en: Text {
            title: "The taskbar and Start don't open",
            body: "Raye tried to bring them back and couldn't. Your files and open apps are safe. Save your work and restart your PC. If it happens again, go back to an earlier state.",
            button: "Open Recovery",
        },
        fr: Text {
            title: "La barre des tâches et Démarrer ne s'ouvrent pas",
            body: "Raye a essayé de les rétablir, sans succès. Vos fichiers et vos applications ouvertes sont intacts. Enregistrez votre travail et redémarrez votre PC. Si cela se reproduit, revenez à un état précédent.",
            button: "Ouvrir Récupération",
        },
    },
];

impl Message {
    pub fn text(&self, french: bool) -> &Text {
        if french { &self.fr } else { &self.en }
    }
}

pub fn find(code: &str) -> Option<&'static Message> {
    MESSAGES.iter().find(|message| message.code == code)
}

/// The first language the session asks for.
pub fn french() -> bool {
    ["LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"]
        .iter()
        .find_map(|name| env::var(name).ok().filter(|value| !value.is_empty()))
        .is_some_and(|value| value.to_lowercase().starts_with("fr"))
}

pub fn print() {
    for message in &MESSAGES {
        for (language, text) in [("en", &message.en), ("fr", &message.fr)] {
            println!("{}\t{language}\t{}\t{}\t{}", message.code, text.title, text.body, text.button);
        }
    }
}
