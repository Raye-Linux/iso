// "Raye 4.0": what is new, one picture and one sentence at a time. It opens
// after midnight when 4.0 waits on this PC. Nothing here restarts the PC:
// the program that opens this window answers the two signals.
import QtQuick
import QtQuick.Templates as T

Window {
    id: news

    property bool dark: true
    property bool still: false          // animations are off
    property string picturesUrl: Qt.resolvedUrl("pictures/")
    property int page: 0
    property int look: 0

    signal restartWanted()
    signal laterWanted()

    readonly property color paper: dark ? "#1c1a21" : "#faf9fb"
    readonly property color ink: dark ? "#f1f0f4" : "#17151c"
    readonly property color faintInk: dark ? "#b3afbd" : "#5c5866"
    readonly property color edge: dark ? "#3a3742" : "#d5d2dc"
    readonly property color accent: "#7b3cff"

    readonly property var lookNames: ["Raye", "Tiles", "Glass", "Retro", "Blocks"]
    readonly property var pages: [
        { picture: "", title: i18n("Five looks for your desktop"),
          text: i18n("Raye, Tiles, Glass, Retro and Blocks change Start, the taskbar, windows, menus and apps.") },
        { picture: "own.jpg", title: i18n("Make it your own"),
          text: i18n("Set the colors, corners, icons and sounds you like, then save your own look.") },
        { picture: "games.jpg", title: i18n("Press Win+G in a game"),
          text: i18n("The game bar takes screenshots, records the screen (without sound for now) and changes the volume.") },
        { picture: "reader.jpg", title: i18n("A screen reader before you sign in"),
          text: i18n("It works on the sign-in and lock screens, and it never speaks a password.") },
        { picture: "repairs.jpg", title: i18n("Check my PC"),
          text: i18n("It looks for the most common problems and repairs them. Your files are not touched.") }
    ]
    readonly property string countText: i18n("%1 of %2", page + 1, pages.length)

    function turnTo(wanted) {
        page = Math.max(0, Math.min(pages.length - 1, wanted))
        look = 0
        if (words.Accessible.announce)
            words.Accessible.announce(countText + ". " + pages[page].title + ". " + pages[page].text)
    }

    title: "Raye 4.0"
    width: 760
    height: 560
    minimumWidth: 760
    minimumHeight: 560
    maximumWidth: 760
    maximumHeight: 560
    color: paper
    onClosing: laterWanted()

    Shortcut { sequence: "Escape"; onActivated: news.laterWanted() }
    Shortcut { sequence: "Left"; onActivated: news.turnTo(news.page - 1) }
    Shortcut { sequence: "Right"; onActivated: news.turnTo(news.page + 1) }

    component Key: T.Button {
        id: key
        property bool main: false
        implicitWidth: Math.max(88, label.implicitWidth + 32)
        implicitHeight: 34
        focusPolicy: Qt.StrongFocus
        opacity: enabled ? 1 : 0.4
        Accessible.name: text
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
        background: Rectangle {
            radius: 5
            color: key.main ? (key.down ? "#6a2fe6" : key.hovered ? (news.dark ? "#8950ff" : "#6c2ff0") : news.accent)
                            : Qt.alpha(news.ink, key.down ? 0.05 : key.hovered ? 0.12 : 0.07)
            border.width: key.main ? 0 : 1
            border.color: news.edge
            Rectangle {
                anchors.fill: parent
                anchors.margins: -3
                visible: key.visualFocus
                color: "transparent"
                radius: 8
                border.width: 2
                border.color: news.ink
            }
        }
        contentItem: Text {
            id: label
            text: key.text
            color: key.main ? "white" : news.ink
            font.family: "Inter"
            font.pixelSize: 14
            font.weight: key.main ? Font.DemiBold : Font.Normal
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
    }

    Rectangle { anchors.fill: parent; color: news.paper }

    // --- the picture ------------------------------------------------------
    Item {
        id: pictureArea
        width: parent.width
        height: 400
        clip: true
        Accessible.role: Accessible.Graphic
        Accessible.name: news.pages[news.page].title

        // a click holds the look on show, another lets it go on
        TapHandler { onTapped: round.held = !round.held }

        Repeater {
            model: news.lookNames
            Image {
                required property int index
                required property string modelData
                anchors.fill: parent
                source: news.picturesUrl + "look-" + modelData.toLowerCase() + ".jpg"
                asynchronous: true
                mipmap: true
                // the one below stays until the next one covers it
                z: news.look === index ? 1 : 0
                opacity: news.page === 0 && news.look === index ? 1 : 0
                Behavior on opacity {
                    enabled: !news.still && news.page === 0
                    NumberAnimation { duration: 260; easing.type: Easing.OutCubic }
                }
            }
        }
        Image {
            anchors.fill: parent
            visible: news.page > 0
            source: news.page > 0 ? news.picturesUrl + news.pages[news.page].picture : ""
            mipmap: true
            z: 2
        }
        Rectangle {
            z: 3
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: news.edge
        }
        // once through the five and back to the first
        Timer {
            interval: 2400
            repeat: true
            running: news.visible && news.page === 0 && !news.still && !round.held && !round.done
            onTriggered: {
                news.look = (news.look + 1) % news.lookNames.length
                round.done = news.look === 0
            }
        }
        QtObject {
            id: round
            property bool done: false
            property bool held: false
        }
    }

    // --- the words --------------------------------------------------------
    Column {
        id: words
        x: 28
        y: pictureArea.height + 18
        width: parent.width - 2 * x
        spacing: 6
        Item {
            width: parent.width
            height: heading.implicitHeight
            Text {
                id: heading
                text: news.pages[news.page].title
                color: news.ink
                font.family: "Inter"
                font.pixelSize: 20
                font.weight: Font.DemiBold
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Text {
                anchors.right: parent.right
                anchors.baseline: heading.baseline
                visible: news.page === 0
                text: news.lookNames[news.look]
                color: news.faintInk
                font.family: "Inter"
                font.pixelSize: 14
            }
        }
        Text {
            width: parent.width
            text: news.pages[news.page].text
            wrapMode: Text.WordWrap
            color: news.faintInk
            font.family: "Inter"
            font.pixelSize: 14
            lineHeight: 1.2
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }

    // --- the buttons ------------------------------------------------------
    Row {
        x: 28
        y: parent.height - height - 18
        spacing: 8
        Key {
            text: i18n("Back")
            enabled: news.page > 0
            onClicked: news.turnTo(news.page - 1)
        }
        Key {
            text: i18n("Next")
            enabled: news.page < news.pages.length - 1
            onClicked: news.turnTo(news.page + 1)
        }
        Text {
            leftPadding: 8
            anchors.verticalCenter: parent.verticalCenter
            text: news.countText
            color: news.faintInk
            font.family: "Inter"
            font.pixelSize: 14
            font.features: { "tnum": 1 }
        }
    }
    Row {
        anchors.right: parent.right
        anchors.rightMargin: 28
        y: parent.height - height - 18
        spacing: 8
        Key { text: i18n("Later"); onClicked: news.laterWanted() }
        Key { main: true; text: i18n("Restart now"); onClicked: news.restartWanted() }
    }
}
