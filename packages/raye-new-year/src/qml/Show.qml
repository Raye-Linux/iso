// The window of one screen: clear, without focus, and clicks go through it.
import QtQuick

Window {
    id: window

    required property QtObject stage
    required property bool still
    required property bool withVersion
    required property bool dark
    required property bool onTop
    required property bool onLeft
    required property int side
    required property int edge
    required property real size
    required property real clockWidth

    color: "transparent"

    FrameAnimation {
        running: window.visible
        onTriggered: countdown.t = window.stage.seconds()
    }
    Countdown {
        id: countdown
        t: window.stage.seconds()
        still: window.still
        withVersion: window.withVersion
        dark: window.dark
        wantedWidth: window.clockWidth
        scale: window.size
        transformOrigin: window.onTop ? (window.onLeft ? Item.TopLeft : Item.TopRight)
                                      : (window.onLeft ? Item.BottomLeft : Item.BottomRight)
        x: window.onLeft ? window.side : window.width - width - window.side
        y: window.onTop ? window.edge : window.height - height - window.edge
    }
}
