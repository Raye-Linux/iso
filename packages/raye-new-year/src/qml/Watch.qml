// Is there a full-screen window that is not minimised, on any screen?
import QtQuick
import org.kde.taskmanager as TaskManager

Item {
    id: watch
    property int covering: 0
    readonly property bool busy: covering > 0

    TaskManager.TasksModel {
        id: tasks
        groupMode: TaskManager.TasksModel.GroupDisabled
        filterByScreen: false
        filterByVirtualDesktop: false
        filterByActivity: false
    }
    Instantiator {
        model: tasks
        QtObject {
            required property var model
            readonly property bool covers: model.IsWindow === true && model.IsFullScreen === true && model.IsMinimized !== true
            property bool counted: false
            onCoversChanged: count(covers)
            Component.onCompleted: count(covers)
            Component.onDestruction: count(false)
            function count(on) {
                if (on === counted)
                    return
                counted = on
                watch.covering += on ? 1 : -1
            }
        }
    }
}
