# SPDX-License-Identifier: GPL-3.0-or-later
"""The words of the first screens. Everything after them comes from the Internet."""
# name shown, language, locale, keyboards offered first
LANGUAGES = (
    ("English", "en", "en_US.UTF-8", ("us", "gb", "ca")),
    ("Français", "fr", "fr_FR.UTF-8", ("fr", "be", "ch:fr", "ca")),
    ("Français (Canada)", "fr", "fr_CA.UTF-8", ("ca", "us", "ca:multix")),
    ("Español", "es", "es_ES.UTF-8", ("es", "latam", "us:intl")),
    ("Deutsch", "de", "de_DE.UTF-8", ("de", "at", "ch")),
    ("Português (Brasil)", "pt_BR", "pt_BR.UTF-8", ("br", "pt", "us:intl")),
    ("Italiano", "it", "it_IT.UTF-8", ("it", "ch")),
    ("Magyar", "hu", "hu_HU.UTF-8", ("hu", "us")),
    ("Українська", "uk", "uk_UA.UTF-8", ("ua", "us")),
    ("Русский", "ru", "ru_RU.UTF-8", ("ru", "us")),
)
# on the first screen, before a language is known
ACCESSIBILITY = "Accessibility / Accessibilité / Accesibilidad / Barrierefreiheit"
KEYS = ("ok", "back", "keyboard", "other", "plain", "net", "cable", "hidden", "again", "name", "protection", "personal",
        "wpa3", "enterprise", "open", "user", "method", "unchecked", "password", "joining", "refused", "old", "looking",
        "getting", "failed", "changed", "restart", "shell", "stopped", "change", "retry", "access", "large", "reader", "osk")
_TEXT = {
    "en": """OK|Back|Which keyboard?|Another keyboard|Standard
Raye Linux Net Install needs the Internet. Choose a Wi-Fi network, or plug in a cable.
I plugged in a cable|A Wi-Fi network that hides its name|Look again|Name of the network|How is it protected?
Password (WPA2, or WPA2 and WPA3)|Password (WPA3 only)|User name and password (work or school)|Not protected
User name|How does it ask who you are?|The certificate of this network isn't checked.|Password of %1|Connecting to %1...
Couldn't connect to %1. Check the password.|%1 uses WEP, which protects nothing. Use another network or a cable.
Looking for the Internet...|Getting the newest Raye Setup...
Raye Setup couldn't be downloaded. Nothing on this PC was changed.
What was downloaded isn't what Raye signed, so it wasn't used. Nothing on this PC was changed.
Restart the PC|Open a shell|Raye Setup stopped.|Change the network|Try again
What do you need? The space bar turns a line on or off.|Large text|Screen reader (speaks once Raye Setup opens)|On-screen keyboard in Raye Setup""",
    "fr": """OK|Retour|Quel clavier ?|Un autre clavier|Standard
Raye Linux Net Install a besoin d'Internet. Choisissez un réseau Wi-Fi ou branchez un câble.
J'ai branché un câble|Un réseau Wi-Fi qui cache son nom|Chercher de nouveau|Nom du réseau|Comment est-il protégé ?
Mot de passe (WPA2, ou WPA2 et WPA3)|Mot de passe (WPA3 seulement)|Nom et mot de passe (travail ou école)|Sans protection
Nom d'utilisateur|Comment vous identifie-t-il ?|Le certificat de ce réseau n'est pas vérifié.|Mot de passe de %1|Connexion à %1...
Connexion à %1 impossible. Vérifiez le mot de passe.|%1 utilise WEP, qui ne protège rien. Utilisez un autre réseau ou un câble.
Recherche d'Internet...|Téléchargement de la dernière version de Raye Setup...
Raye Setup n'a pas pu être téléchargé. Rien n'a changé sur ce PC.
Ce qui a été téléchargé n'est pas ce que Raye a signé et n'a pas été utilisé. Rien n'a changé sur ce PC.
Redémarrer le PC|Ouvrir un terminal|Raye Setup s'est arrêté.|Changer de réseau|Réessayer
De quoi avez-vous besoin ? La barre d'espace active ou désactive une ligne.|Texte agrandi|Lecteur d'écran (parle dès que Raye Setup s'ouvre)|Clavier à l'écran dans Raye Setup""",
    "es": """Aceptar|Atrás|¿Qué teclado?|Otro teclado|Estándar
Raye Linux Net Install necesita Internet. Elija una red Wi-Fi o conecte un cable.
He conectado un cable|Una red Wi-Fi que oculta su nombre|Buscar de nuevo|Nombre de la red|¿Cómo está protegida?
Contraseña (WPA2, o WPA2 y WPA3)|Contraseña (solo WPA3)|Usuario y contraseña (trabajo o escuela)|Sin protección
Nombre de usuario|¿Cómo le identifica?|El certificado de esta red no se comprueba.|Contraseña de %1|Conectando a %1...
No se pudo conectar a %1. Compruebe la contraseña.|%1 usa WEP, que no protege nada. Use otra red o un cable.
Buscando Internet...|Descargando la última versión de Raye Setup...
No se pudo descargar Raye Setup. No se ha cambiado nada en este PC.
Lo descargado no es lo que Raye firmó y no se ha usado. No se ha cambiado nada en este PC.
Reiniciar el PC|Abrir un terminal|Raye Setup se ha detenido.|Cambiar de red|Intentar de nuevo
¿Qué necesita? La barra espaciadora activa o desactiva una línea.|Texto grande|Lector de pantalla (habla al abrirse Raye Setup)|Teclado en pantalla en Raye Setup""",
    "de": """OK|Zurück|Welche Tastatur?|Andere Tastatur|Standard
Raye Linux Net Install braucht das Internet. Wählen Sie ein WLAN oder stecken Sie ein Kabel ein.
Ich habe ein Kabel eingesteckt|Ein WLAN mit verborgenem Namen|Erneut suchen|Name des Netzwerks|Wie ist es geschützt?
Passwort (WPA2 oder WPA2 und WPA3)|Passwort (nur WPA3)|Benutzername und Passwort (Arbeit oder Schule)|Ungeschützt
Benutzername|Wie werden Sie erkannt?|Das Zertifikat dieses Netzwerks wird nicht geprüft.|Passwort von %1|Verbindung mit %1...
Keine Verbindung mit %1. Prüfen Sie das Passwort.|%1 benutzt WEP, das nichts schützt. Nehmen Sie ein anderes Netzwerk oder ein Kabel.
Internet wird gesucht...|Das neueste Raye Setup wird geladen...
Raye Setup konnte nicht geladen werden. An diesem PC wurde nichts geändert.
Das Geladene ist nicht, was Raye signiert hat, und wurde nicht benutzt. An diesem PC wurde nichts geändert.
PC neu starten|Terminal öffnen|Raye Setup wurde beendet.|Netzwerk ändern|Erneut versuchen
Was brauchen Sie? Die Leertaste schaltet eine Zeile ein oder aus.|Großer Text|Bildschirmleser (spricht, sobald Raye Setup offen ist)|Bildschirmtastatur in Raye Setup""",
    "pt_BR": """OK|Voltar|Qual teclado?|Outro teclado|Padrão
O Raye Linux Net Install precisa da Internet. Escolha uma rede Wi-Fi ou conecte um cabo.
Conectei um cabo|Uma rede Wi-Fi que esconde o nome|Procurar de novo|Nome da rede|Como ela é protegida?
Senha (WPA2, ou WPA2 e WPA3)|Senha (somente WPA3)|Usuário e senha (trabalho ou escola)|Sem proteção
Nome de usuário|Como ela identifica você?|O certificado desta rede não é verificado.|Senha de %1|Conectando a %1...
Não foi possível conectar a %1. Verifique a senha.|%1 usa WEP, que não protege nada. Use outra rede ou um cabo.
Procurando a Internet...|Baixando o Raye Setup mais recente...
Não foi possível baixar o Raye Setup. Nada foi alterado neste PC.
O que foi baixado não é o que o Raye assinou e não foi usado. Nada foi alterado neste PC.
Reiniciar o PC|Abrir um terminal|O Raye Setup parou.|Mudar de rede|Tentar de novo
Do que você precisa? A barra de espaço liga ou desliga uma linha.|Texto grande|Leitor de tela (fala quando o Raye Setup abre)|Teclado na tela no Raye Setup""",
    "it": """OK|Indietro|Quale tastiera?|Un'altra tastiera|Standard
Raye Linux Net Install ha bisogno di Internet. Scegli una rete Wi-Fi o collega un cavo.
Ho collegato un cavo|Una rete Wi-Fi che nasconde il nome|Cerca di nuovo|Nome della rete|Com'è protetta?
Password (WPA2, o WPA2 e WPA3)|Password (solo WPA3)|Nome utente e password (lavoro o scuola)|Nessuna protezione
Nome utente|Come ti identifica?|Il certificato di questa rete non viene controllato.|Password di %1|Connessione a %1...
Connessione a %1 non riuscita. Controlla la password.|%1 usa WEP, che non protegge nulla. Usa un'altra rete o un cavo.
Ricerca di Internet...|Scaricamento dell'ultimo Raye Setup...
Non è stato possibile scaricare Raye Setup. Su questo PC non è cambiato nulla.
Ciò che è stato scaricato non è ciò che Raye ha firmato e non è stato usato. Su questo PC non è cambiato nulla.
Riavvia il PC|Apri un terminale|Raye Setup si è fermato.|Cambia rete|Riprova
Di cosa hai bisogno? La barra spaziatrice attiva o disattiva una riga.|Testo grande|Lettore di schermo (parla quando si apre Raye Setup)|Tastiera su schermo in Raye Setup""",
    "hu": """OK|Vissza|Melyik billentyűzet?|Másik billentyűzet|Szabványos
A Raye Linux Net Install internetet igényel. Válasszon Wi-Fi hálózatot, vagy csatlakoztasson kábelt.
Csatlakoztattam egy kábelt|Rejtett nevű Wi-Fi hálózat|Keresés újra|A hálózat neve|Hogyan védett?
Jelszó (WPA2, vagy WPA2 és WPA3)|Jelszó (csak WPA3)|Felhasználónév és jelszó (munka vagy iskola)|Nem védett
Felhasználónév|Hogyan azonosítja Önt?|Ennek a hálózatnak a tanúsítványát nem ellenőrizzük.|%1 jelszava|Csatlakozás: %1...
Nem sikerült csatlakozni: %1. Ellenőrizze a jelszót.|%1 WEP-et használ, ami semmit sem véd. Használjon másik hálózatot vagy kábelt.
Internet keresése...|A legújabb Raye Setup letöltése...
A Raye Setup letöltése nem sikerült. Ezen a gépen semmi sem változott.
A letöltött fájl nem az, amit a Raye aláírt, ezért nem használtuk. Ezen a gépen semmi sem változott.
A gép újraindítása|Terminál megnyitása|A Raye Setup leállt.|Hálózat módosítása|Újra
Mire van szüksége? A szóköz be- vagy kikapcsol egy sort.|Nagy betűk|Képernyőolvasó (a Raye Setup megnyílásakor szólal meg)|Képernyő-billentyűzet a Raye Setupban""",
    "uk": """OK|Назад|Яка клавіатура?|Інша клавіатура|Стандартна
Raye Linux Net Install потребує Інтернету. Виберіть мережу Wi-Fi або під'єднайте кабель.
Кабель під'єднано|Мережа Wi-Fi з прихованою назвою|Шукати ще раз|Назва мережі|Як її захищено?
Пароль (WPA2 або WPA2 і WPA3)|Пароль (лише WPA3)|Ім'я та пароль (робота або навчання)|Без захисту
Ім'я користувача|Як мережа вас розпізнає?|Сертифікат цієї мережі не перевіряється.|Пароль %1|З'єднання з %1...
Не вдалося з'єднатися з %1. Перевірте пароль.|%1 використовує WEP, який нічого не захищає. Візьміть іншу мережу або кабель.
Пошук Інтернету...|Завантаження найновішого Raye Setup...
Не вдалося завантажити Raye Setup. На цьому ПК нічого не змінено.
Завантажене не збігається з підписаним Raye, тому його не використано. На цьому ПК нічого не змінено.
Перезапустити ПК|Відкрити термінал|Raye Setup зупинився.|Змінити мережу|Спробувати ще раз
Що вам потрібно? Пробіл вмикає або вимикає рядок.|Великий текст|Читач екрана (говорить, коли відкриється Raye Setup)|Екранна клавіатура в Raye Setup""",
    "ru": """OK|Назад|Какая клавиатура?|Другая клавиатура|Стандартная
Raye Linux Net Install нужен Интернет. Выберите сеть Wi-Fi или подключите кабель.
Кабель подключён|Сеть Wi-Fi со скрытым именем|Искать снова|Имя сети|Как она защищена?
Пароль (WPA2 или WPA2 и WPA3)|Пароль (только WPA3)|Имя и пароль (работа или учёба)|Без защиты
Имя пользователя|Как сеть вас узнаёт?|Сертификат этой сети не проверяется.|Пароль %1|Подключение к %1...
Не удалось подключиться к %1. Проверьте пароль.|%1 использует WEP, который ничего не защищает. Возьмите другую сеть или кабель.
Поиск Интернета...|Загрузка новейшего Raye Setup...
Не удалось загрузить Raye Setup. На этом ПК ничего не изменено.
Загруженное не совпадает с подписанным Raye и не было использовано. На этом ПК ничего не изменено.
Перезагрузить ПК|Открыть терминал|Raye Setup остановился.|Сменить сеть|Попробовать ещё раз
Что вам нужно? Пробел включает или выключает строку.|Крупный текст|Чтение с экрана (говорит, когда откроется Raye Setup)|Экранная клавиатура в Raye Setup""",
}
WORDS = {lang: dict(zip(KEYS, text.replace("\n", "|").split("|"))) for lang, text in _TEXT.items()}


def say(lang, key, value=""):
    return WORDS[lang][key].replace("%1", value)
