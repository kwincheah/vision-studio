import QtQuick 2.15
import ApexTheme 1.0

// Standard push button.  kind: "secondary" (default), "primary", "run", "stop", "danger".
//
// Every kind is a SOLID block: the fill IS the border colour (no lighter edge, no two-tone
// bead) and the label is white.  Hierarchy comes from the block's colour, not from an
// outline.  The only exception is keyboard focus, which paints a 2px indigo ring - a focus
// indicator has to be distinguishable from the resting state to be usable at all.
Rectangle {
    id: root
    property string text: "Button"
    property string kind: "secondary"
    property string icon: ""
    property bool enabledState: true
    signal clicked()

    activeFocusOnTab: true
    enabled: enabledState                // a disabled button leaves the focus chain (and loses focus cleanly)
    Keys.onPressed: function (e) {
        var act = e.key === Qt.Key_Return || e.key === Qt.Key_Enter || e.key === Qt.Key_Space
        if (enabledState && act) clicked()
        e.accepted = act          // Tab, Esc ... go on to the dialog
    }

    implicitHeight: Theme.heightButton
    implicitWidth: Math.max(72, label.implicitWidth + (icon !== "" ? 22 : 0) + 2 * Theme.spLoose + 6)
    radius: Theme.radiusPanel
    opacity: enabledState ? 1 : 0.55

    //: One colour for the fill and the border, so the two can never drift apart.
    readonly property color fill: {
        var down = mouse.pressed, hov = mouse.containsMouse
        switch (kind) {
        case "primary": return down ? Theme.primaryPressed : hov ? Theme.primaryHover : Theme.primary
        case "run": return down ? Theme.runGreenPressed : hov ? Theme.runGreenHover : Theme.runGreen
        case "stop": return down ? Theme.stopRedPressed : hov ? Theme.stopRedHover : Theme.stopRed
        case "danger": return down ? Theme.dangerBgPressed : hov ? Theme.dangerBgHover : Theme.dangerBg
        default: return down ? Theme.buttonPressed : hov ? Theme.buttonHover : Theme.buttonBg
        }
    }
    color: fill
    border.width: activeFocus ? 2 : 1
    // Focus cannot be indigo here: on the indigo button it is ~1.2:1 and on the neutral
    // block 2.54:1, i.e. invisible.  A white 2px ring clears 3:1 on every fill (4.70-11.92:1).
    border.color: activeFocus ? Theme.inkOnAccent : fill

    Row {
        anchors.centerIn: parent
        spacing: Theme.spSnug
        Icon {
            visible: root.icon !== ""
            name: root.icon
            tone: "white"
            size: 16
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            id: label
            text: root.text
            anchors.verticalCenter: parent.verticalCenter
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            // Weight stays per-kind: DemiBold widens the label enough to wrap and clip in
            // fixed-width buttons ("Generate Synthetic" at 114px). The fill carries the
            // emphasis; the label just has to be white.
            font.weight: (root.kind === "secondary" || root.kind === "danger") ? Font.Normal : Font.DemiBold
            color: Theme.inkOnAccent
        }
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        enabled: root.enabledState
        cursorShape: Qt.PointingHandCursor
        onClicked: {
            if (!root.activeFocus) root.forceActiveFocus()
            root.clicked()
        }
    }
}
