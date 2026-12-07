import QtQuick 2.15
import ApexTheme 1.0

// Overall verdict badge: a solid block, fill = border colour, white label - the same
// treatment as AppButton, so the RUNNING indicator reads exactly like the old one.
// kind = "ok" | "error" | "warn" | "run"; both the fill and the text follow `kind` / `text`,
// so they always show the real verdict.
Rectangle {
    id: root
    property string text: "PASS"
    property string kind: "ok"

    implicitWidth: label.implicitWidth + 2 * Theme.spLoose + 8
    implicitHeight: 30
    radius: Theme.radiusPanel
    // Each of these clears 4.5:1 against the white label:
    //   ok    #1b7f34 5.08:1      error #d92d20 4.83:1
    //   warn  #9a6614 4.90:1      run   #5e6ad2 4.70:1
    color: kind === "ok" ? Theme.runGreen
         : kind === "error" ? Theme.stopRed
         : kind === "warn" ? Theme.warnSolid
         : Theme.primary
    border.width: 1
    border.color: color

    Text {
        id: label
        color: Theme.inkOnAccent
        anchors.centerIn: parent
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
        font.weight: Font.Bold
        text: root.text
    }
}
