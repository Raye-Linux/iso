// The whole drawing for one moment "t", the seconds from midnight. The item
// is the plate's size; the paper flies outside of it.
import QtQuick
import "motion.js" as Motion

Item {
    id: countdown

    property real t: -10
    property int year: 2027
    property bool dark: true
    property bool still: false          // animations are off: only the year
    property bool withVersion: false
    property string oldVersion: "3.9"
    property string newVersion: "4.0"
    property real wantedWidth: 0        // the clock under it may be wider

    readonly property color plate: dark ? "#0c0b0f" : "#d9d7df"
    readonly property color leafPaper: dark ? "#2c2a33" : "#ffffff"
    readonly property color leafInk: dark ? "#f1f0f4" : "#17151c"
    readonly property var papers: ["#7b3cff", "#d8452e", "#e8b13a", "#2f8a68", dark ? "#f3f1f6" : "#b9b3c9"]
    readonly property real countRoom: still ? 0 : Motion.countRoom(t)
    readonly property var number: Motion.count(t)

    implicitWidth: Math.max(116, wantedWidth)
    implicitHeight: 40

    Rectangle {
        anchors.fill: parent
        radius: 5
        color: countdown.plate
        opacity: countdown.still ? 1 : Motion.presence(countdown.t, countdown.withVersion)
        visible: opacity > 0

        Row {
            anchors.centerIn: parent
            Item {
                width: 36 * countdown.countRoom
                height: 34
                clip: countdown.countRoom < 1
                visible: countdown.countRoom > 0
                Leaf {
                    width: 30
                    height: 34
                    paper: "#7b3cff"
                    ink: "white"
                    gap: countdown.plate
                    from: countdown.number.from
                    to: countdown.number.to
                    since: countdown.number.since
                }
            }
            Row {
                spacing: 2
                Repeater {
                    model: 4
                    Leaf {
                        required property int index
                        readonly property var now: countdown.still
                            ? { from: "", to: String(countdown.year).charAt(index), since: 9, slower: 1 }
                            : Motion.leaf(index, countdown.t, countdown.year, countdown.withVersion, countdown.oldVersion, countdown.newVersion)
                        width: 17
                        height: 34
                        paper: countdown.leafPaper
                        ink: countdown.leafInk
                        gap: countdown.plate
                        from: now.from
                        to: now.to
                        since: now.since
                        slower: now.slower
                    }
                }
            }
        }
    }

    Repeater {
        model: countdown.still ? [] : Motion.PIECES
        Rectangle {
            required property var modelData
            readonly property var now: Motion.paper(modelData, countdown.t - Motion.PAPER)
            visible: now.there > 0
            opacity: now.there
            width: modelData.w
            height: modelData.h
            x: countdown.width / 2 + now.x - width / 2
            y: countdown.height / 2 + now.y - height / 2
            color: now.flat < 0 ? Qt.darker(countdown.papers[modelData.c], 1.22) : countdown.papers[modelData.c]
            antialiasing: true
            transform: [
                Scale { origin.x: modelData.w / 2; origin.y: modelData.h / 2; yScale: Math.max(0.12, Math.abs(now.flat)) },
                Rotation { origin.x: modelData.w / 2; origin.y: modelData.h / 2; angle: now.turn }
            ]
        }
    }
}
