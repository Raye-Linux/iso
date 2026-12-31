// One leaf of a flip clock: the old figure's upper half falls over the
// hinge and shows the new figure's lower half on its back.
import QtQuick
import "motion.js" as Motion

Item {
    id: leaf

    property string from: ""
    property string to: ""
    property real since: 0
    property real slower: 1
    property color paper: "white"
    property color ink: "black"
    property color gap: "black"
    property int figure: 20
    readonly property real angle: from === to ? 180 : Motion.angle(since, slower)
    readonly property real tilt: Math.abs(Math.cos(angle * Math.PI / 180))
    readonly property bool landed: from === to || since >= Motion.FALL * slower

    component Half: Item {
        id: half
        property bool upper: true
        property string text: ""
        property real shade: 0
        width: leaf.width
        height: leaf.height / 2
        clip: true
        Rectangle {
            width: leaf.width
            height: leaf.height
            y: half.upper ? 0 : -half.height
            radius: 3
            color: Qt.tint(leaf.paper, Qt.rgba(0, 0, 0, half.shade))
            Text {
                anchors.centerIn: parent
                text: half.text
                color: leaf.ink
                font.family: "Inter"
                font.pixelSize: leaf.figure
                font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
            }
        }
    }

    Half { text: leaf.to; shade: leaf.angle < 90 ? 0.22 * (1 - leaf.angle / 90) : 0 }
    Half {
        y: leaf.height / 2
        upper: false
        text: leaf.landed ? leaf.to : leaf.from
        // the falling half throws its shadow just before it lands
        shade: leaf.angle > 90 && leaf.angle < 180 ? 0.25 * leaf.tilt : 0
    }
    Half {
        visible: leaf.angle < 180
        y: leaf.angle < 90 ? 0 : leaf.height / 2
        upper: leaf.angle < 90
        text: leaf.angle < 90 ? leaf.from : leaf.to
        shade: 0.20 * (1 - leaf.tilt)
        transform: Scale {
            origin.x: leaf.width / 2
            origin.y: leaf.angle < 90 ? leaf.height / 2 : 0
            // nearer to the eye when it stands out from the clock
            xScale: 1 + 0.07 * (1 - leaf.tilt)
            yScale: Math.max(0.02, leaf.tilt)
        }
    }
    Rectangle {
        y: Math.round(leaf.height / 2) - 0.5
        width: parent.width
        height: 1
        color: leaf.gap
        opacity: 0.6
    }
}
