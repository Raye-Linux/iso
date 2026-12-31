// The "Raye 4.0" window: its keys, its buttons and the five looks.
import QtQuick
import QtTest

TestCase {
    id: test
    name: "News"
    when: windowShown
    visible: true
    width: 100
    height: 100

    property var win
    function i18n(text) {
        let s = text
        for (let i = 1; i < arguments.length; ++i)
            s = s.replace("%" + i, arguments[i])
        return s
    }
    SignalSpy { id: later; signalName: "laterWanted" }
    SignalSpy { id: restart; signalName: "restartWanted" }

    function open(still) {
        const c = Qt.createComponent("../News.qml")
        compare(c.status, Component.Ready, c.errorString())
        win = c.createObject(test, { still: still, visible: true })
        later.target = win; restart.target = win
        later.clear(); restart.clear()
        win.requestActivate()
        tryCompare(win, "active", true)
    }
    function cleanup() { if (win) win.destroy(); win = null }
    function button(text, item) {
        item = item || win.contentItem
        if (item.text === text && item.clicked) return item
        for (const child of item.children) { const f = button(text, child); if (f) return f }
        return null
    }

    function test_arrows_stop_at_both_ends() {
        open(true)
        const k = win.contentItem
        keyClick(Qt.Key_Left); compare(win.page, 0)
        for (let i = 0; i < 7; ++i) keyClick(Qt.Key_Right)
        compare(win.page, 4); compare(win.countText, "5 of 5")
        verify(!button("Next").enabled); verify(button("Back").enabled)
        compare(restart.count, 0); compare(later.count, 0)
    }
    function test_escape_is_later_never_restart() {
        open(true)
        keyClick(Qt.Key_Escape)
        compare(later.count, 1); compare(restart.count, 0)
    }
    function test_closing_is_later() {
        open(true); win.close()
        compare(later.count, 1); compare(restart.count, 0)
    }
    function test_nothing_has_the_focus_so_a_typed_key_does_nothing() {
        open(true)
        for (const key of [Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space, Qt.Key_R]) keyClick(key)
        compare(restart.count, 0); compare(later.count, 0); compare(win.page, 0)
    }
    function test_only_the_button_restarts() {
        open(true); button("Restart now").click()
        compare(restart.count, 1)
    }
    function test_looks_change_unless_still() {
        open(true); wait(2700); compare(win.look, 0); win.destroy()
        open(false); tryCompare(win, "look", 1, 4000)
        mouseClick(win.contentItem, 300, 200); wait(2700); compare(win.look, 1)
        mouseClick(win.contentItem, 300, 200); tryCompare(win, "look", 2, 4000)
    }
    function test_every_picture_loads_data() {
        return ["look-raye", "look-tiles", "look-glass", "look-retro", "look-blocks", "own", "games", "reader", "repairs"].map(n => ({ tag: n }))
    }
    Image { id: probe }
    function test_every_picture_loads(data) {
        probe.source = Qt.resolvedUrl("../pictures/" + data.tag + ".jpg")
        compare(probe.status, Image.Ready); compare(probe.implicitWidth / probe.implicitHeight > 1.88, true)
    }
}
