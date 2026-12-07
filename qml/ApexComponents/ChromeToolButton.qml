import QtQuick 2.15
import QtQuick.Controls 2.15
import ApexTheme 1.0

// Square icon button for the dark toolbar strips.
Rectangle {
    id: root
    property string icon: "save"
    property string tone: "light"
    property bool checked: false
    property string tooltip: ""
    // The glyph's tone (an asset folder: light / dark / accent / white).  Empty means
    // "follow the checked state", which is what every existing button wants.
    property string iconTone: ""
    // optional filled variants: "run" (green), "stop" (red), "" (plain)
    property string kind: ""
    // Optional accent border for a plain button (e.g. the amber loop control).  This was
    // passed as a `color` in the screen, which this component does not have, so it silently
    // did nothing.
    property color accentColor: Theme.accent
    signal clicked()
    activeFocusOnTab: true
    Keys.onPressed: function (e) { var act = e.key === Qt.Key_Space || e.key === Qt.Key_Return; if (act) clicked(); e.accepted = act }

    implicitWidth: 36
    implicitHeight: 32
    radius: Theme.radiusPanel
    //: One colour for the fill and the border, exactly like AppButton.
    readonly property color fill: {
        if (kind === "run") return mouse.containsMouse ? Theme.runGreenHover : Theme.runGreen
        if (kind === "stop") return mouse.containsMouse ? Theme.stopRedHover : Theme.stopRed
        if (checked) return Theme.accentDim
        return mouse.containsMouse ? Theme.railHover : "transparent"
    }
    color: fill
    border.width: activeFocus ? 2 : (kind !== "" || checked ? 1 : 0)
    // The run/stop blocks are solid: an outline in a lighter hue made them look unfilled on
    // the old light strip, and on the dark one a dim wash with a 1px edge was barely visible.
    border.color: activeFocus ? Theme.inkOnAccent
                             : kind !== "" ? fill
                             : root.accentColor

    Icon {
        anchors.centerIn: parent
        name: root.icon
        tone: root.iconTone !== "" ? root.iconTone
                                  : root.kind !== "" ? "white"
                                  : root.checked ? "dark" : root.tone
        size: 18
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
    ToolTip.visible: mouse.containsMouse && root.tooltip !== ""
    ToolTip.delay: 500
    ToolTip.text: root.tooltip
}
