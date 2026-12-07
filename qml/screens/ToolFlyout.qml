import QtQuick 2.15
import QtQuick.Controls 2.15
import ApexTheme 1.0
import ApexComponents 1.0

/* Tool-box flyout:
   - Built-in categories: 2-column icon grid
   - Plugins category: word-first grouped accordion (By Plugin / By Domain / All A-Z)
   - Search active: unified word-first results across all built-in and plugin tools */
Rectangle {
    id: root
    property var category: SampleData.toolCategories[0]
    property string filter: ""
    property var categories: SampleData.toolCategories
    readonly property bool isPluginView: !!(category && category.isPluginCategory)
    property string pluginViewMode: "plugin"   // "plugin" | "domain" | "alpha"
    property var collapsedGroups: ({})
    signal toolChosen(string toolName)
    signal managePluginsRequested()

    function focusSearch() {
        search.focusInput()
    }

    function toggleGroup(key) {
        var next = {}
        for (var k in collapsedGroups) next[k] = collapsedGroups[k]
        next[key] = !next[key]
        collapsedGroups = next
    }

    function isCollapsed(key) {
        return !!collapsedGroups[key]
    }

    width: (isPluginView || filter !== "") ? 290 : 230
    color: Theme.panelAlt
    border.width: 1
    border.color: Theme.hairline
    clip: true

    function visibleTools() {
        var src = []
        if (!category || !category.tools) return src
        if (filter === "") {
            for (var k = 0; k < category.tools.length; k++)
                src.push({ name: category.tools[k], icon: category.icon })
        }
        return src
    }

    function searchResults() {
        var out = []
        var f = filter.trim().toLowerCase()
        if (f === "") return out
        var cats = categories || []
        for (var i = 0; i < cats.length; i++) {
            var cat = cats[i]
            if (cat.isPluginCategory && cat.pluginGroups) {
                for (var g = 0; g < cat.pluginGroups.length; g++) {
                    var grp = cat.pluginGroups[g]
                    var gTools = grp.tools || []
                    for (var t = 0; t < gTools.length; t++) {
                        var item = gTools[t]
                        var hay = (
                            (item.name || "") + " " +
                            (item.pluginName || "") + " " +
                            (item.category || "") + " " +
                            (item.tag || "") + " " +
                            (item.description || "") + " " +
                            ((item.tags || []).join(" "))
                        ).toLowerCase()
                        if (hay.indexOf(f) >= 0) {
                            out.push({
                                name: item.name,
                                description: item.description || "",
                                source: item.pluginName || "Plugin",
                                color: item.color || grp.color || "#828fff",
                                monogram: item.monogram || "PL",
                                icon: item.icon || "",
                                isPlugin: true
                            })
                        }
                    }
                }
            } else {
                var cTools = cat.tools || []
                var details = cat.toolDetails || []
                for (var j = 0; j < cTools.length; j++) {
                    var tname = cTools[j]
                    var det = j < details.length ? details[j] : null
                    var desc = det && det.description ? det.description : ""
                    var hayBuilt = (tname + " " + (cat.name || "") + " " + desc).toLowerCase()
                    if (hayBuilt.indexOf(f) >= 0) {
                        out.push({
                            name: tname,
                            description: desc,
                            source: cat.name || "",
                            color: "",
                            monogram: "",
                            icon: (det && det.icon) ? det.icon : (cat.icon || "list"),
                            isPlugin: false
                        })
                    }
                }
            }
        }
        return out
    }

    function pluginSections() {
        if (!category || !category.pluginGroups) return []
        var groups = category.pluginGroups
        if (pluginViewMode === "plugin") {
            var out = []
            for (var i = 0; i < groups.length; i++) {
                var g = groups[i]
                out.push({
                    key: "p:" + g.pluginId,
                    title: g.name,
                    subtitle: g.version ? ("v" + g.version) : "",
                    color: g.color || "#828fff",
                    tools: g.tools || [],
                    showDomainTag: true
                })
            }
            return out
        }
        if (pluginViewMode === "domain") {
            var byDomain = {}
            var order = []
            for (var p = 0; p < groups.length; p++) {
                var gt = groups[p].tools || []
                for (var k = 0; k < gt.length; k++) {
                    var tl = gt[k]
                    var dom = tl.tag || tl.category || "Custom"
                    if (!byDomain[dom]) {
                        byDomain[dom] = []
                        order.push(dom)
                    }
                    byDomain[dom].push(tl)
                }
            }
            var dOut = []
            for (var d = 0; d < order.length; d++) {
                var key = order[d]
                dOut.push({
                    key: "d:" + key,
                    title: key,
                    subtitle: "",
                    color: "#828fff",
                    tools: byDomain[key],
                    showDomainTag: false
                })
            }
            return dOut
        }
        // "alpha": flat sorted list in a single uncollapsible section
        var flat = []
        for (var a = 0; a < groups.length; a++) {
            var at = groups[a].tools || []
            for (var b = 0; b < at.length; b++) flat.push(at[b])
        }
        flat.sort(function (x, y) { return (x.name || "").localeCompare(y.name || "") })
        return [{
            key: "all",
            title: "All Plugin Tools",
            subtitle: "",
            color: "#828fff",
            tools: flat,
            showDomainTag: true
        }]
    }

    Text {
        id: heading
        x: 12; y: 10
        text: root.filter !== "" ? "Search results" : (root.category ? root.category.name : "Modules")
        font.family: Theme.fontFamily; font.pixelSize: Theme.fontSubtitle; font.weight: Font.DemiBold; color: Theme.textPrimary
    }
    Text {
        id: subheading
        visible: root.isPluginView && root.filter === ""
        anchors.right: parent.right; anchors.rightMargin: 12
        anchors.verticalCenter: heading.verticalCenter
        text: root.category ? ((root.category.pluginCount || 0) + " pkg \u00b7 " + (root.category.tools ? root.category.tools.length : 0) + " tools") : ""
        font.family: Theme.fontFamily; font.pixelSize: Theme.fontCaption; color: Theme.textMuted
    }
    TextBox {
        id: search
        anchors.top: heading.bottom; anchors.topMargin: 8
        x: 10; width: parent.width - 20
        placeholder: root.isPluginView ? "Search plugins, tools, tags..." : "Search modules..."
        onTextChanged: root.filter = text
    }

    Row {
        id: modeBar
        visible: root.isPluginView && root.filter === ""
        anchors.top: search.bottom; anchors.topMargin: 8
        x: 10; width: parent.width - 20
        spacing: 4
        Repeater {
            model: [
                { id: "plugin", label: "By Plugin" },
                { id: "domain", label: "By Domain" },
                { id: "alpha", label: "All A-Z" }
            ]
            delegate: Rectangle {
                width: (modeBar.width - 8) / 3
                height: 24
                radius: 4
                color: root.pluginViewMode === modelData.id ? Theme.accentDim : (modeMouse.containsMouse ? Theme.railHover : Theme.surface1)
                border.width: 1
                border.color: root.pluginViewMode === modelData.id ? Theme.accent : Theme.hairline
                Text {
                    anchors.centerIn: parent
                    text: modelData.label
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontCaption
                    font.weight: root.pluginViewMode === modelData.id ? Font.DemiBold : Font.Normal
                    color: root.pluginViewMode === modelData.id ? Theme.textPrimary : Theme.textSecondary
                }
                MouseArea {
                    id: modeMouse; anchors.fill: parent; hoverEnabled: true
                    onClicked: root.pluginViewMode = modelData.id
                }
            }
        }
    }

    Text {
        id: hint
        anchors.top: modeBar.visible ? modeBar.bottom : search.bottom
        anchors.topMargin: 6
        x: 12; width: parent.width - 24
        text: "Double-click a module to add it to the flow."
        wrapMode: Text.WordWrap
        font.family: Theme.fontFamily; font.pixelSize: Theme.fontCaption; color: Theme.textMuted
    }

    // 1. Built-in 2-column icon grid
    Flickable {
        visible: !root.isPluginView && root.filter === ""
        anchors.top: hint.bottom
        anchors.topMargin: 10
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 8
        anchors.left: parent.left
        anchors.right: parent.right
        clip: true
        contentWidth: width
        contentHeight: toolGrid.implicitHeight + 6
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ApexScrollBar { }
        Grid {
            id: toolGrid
            x: 10
            columns: 2
            spacing: 6
            Repeater {
                model: root.visibleTools()
                delegate: Rectangle {
                    width: 100; height: 76
                    radius: Theme.radiusPanel
                    color: cellMouse.containsMouse ? Theme.accentDim : "transparent"
                    border.width: cellMouse.containsMouse ? 1 : 0
                    border.color: Theme.accent
                    Icon { anchors.horizontalCenter: parent.horizontalCenter; y: 12; name: modelData.icon; tone: "dark"; size: 28 }
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 46; width: parent.width - 8
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                        text: modelData.name
                        font.family: Theme.fontFamily; font.pixelSize: Theme.fontCaption; color: Theme.textPrimary
                    }
                    MouseArea { id: cellMouse; anchors.fill: parent; hoverEnabled: true; onDoubleClicked: root.toolChosen(modelData.name) }
                }
            }
        }
    }

    // 2. Word-first grouped Plugins view
    Flickable {
        id: pluginFlick
        visible: root.isPluginView && root.filter === ""
        anchors.top: hint.bottom
        anchors.topMargin: 8
        anchors.bottom: pluginFooter.top
        anchors.bottomMargin: 4
        anchors.left: parent.left
        anchors.right: parent.right
        clip: true
        contentWidth: width
        contentHeight: pluginCol.implicitHeight + 8
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ApexScrollBar { }

        Column {
            id: pluginCol
            x: 8
            width: pluginFlick.width - 16
            spacing: 6

            Repeater {
                model: root.isPluginView && root.filter === "" ? root.pluginSections() : []
                delegate: Column {
                    width: pluginCol.width
                    spacing: 3
                    readonly property var sec: modelData
                    readonly property bool collapsed: root.isCollapsed(sec.key)

                    // Collapsible group header
                    Rectangle {
                        width: parent.width
                        height: 28
                        radius: 4
                        color: hdrMouse.containsMouse ? Theme.railHover : Theme.surface1
                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: 8
                            anchors.rightMargin: 8
                            spacing: 6
                            Rectangle {
                                width: 8; height: 8; radius: 4
                                anchors.verticalCenter: parent.verticalCenter
                                color: sec.color || Theme.accent
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - 78
                                text: sec.title
                                elide: Text.ElideRight
                                font.family: Theme.fontFamily; font.pixelSize: Theme.fontCaption; font.weight: Font.DemiBold
                                color: Theme.textPrimary
                            }
                            Text {
                                visible: sec.subtitle !== ""
                                anchors.verticalCenter: parent.verticalCenter
                                text: sec.subtitle
                                font.family: Theme.fontFamily; font.pixelSize: 10
                                color: Theme.textMuted
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: "(" + sec.tools.length + ") " + (collapsed ? "\u25b8" : "\u25be")
                                font.family: Theme.fontFamily; font.pixelSize: 10
                                color: Theme.textSecondary
                            }
                        }
                        MouseArea {
                            id: hdrMouse; anchors.fill: parent; hoverEnabled: true
                            onClicked: root.toggleGroup(sec.key)
                        }
                    }

                    // Word-first tool rows
                    Repeater {
                        model: collapsed ? [] : sec.tools
                        delegate: Rectangle {
                            width: parent.width
                            height: 40
                            radius: 5
                            color: pRowMouse.containsMouse ? Theme.accentDim : "transparent"
                            border.width: pRowMouse.containsMouse ? 1 : 0
                            border.color: Theme.accent

                            // Monogram or icon pill
                            Rectangle {
                                id: badge
                                x: 6; anchors.verticalCenter: parent.verticalCenter
                                width: 26; height: 26; radius: 5
                                color: Qt.rgba(0.18, 0.20, 0.26, 0.9)
                                border.width: 1
                                border.color: modelData.color || Theme.accent
                                Icon {
                                    visible: (modelData.icon || "") !== ""
                                    anchors.centerIn: parent
                                    name: modelData.icon || "plugin"
                                    tone: "dark"; size: 15
                                }
                                Text {
                                    visible: (modelData.icon || "") === ""
                                    anchors.centerIn: parent
                                    text: modelData.monogram || "PL"
                                    font.family: Theme.fontFamily; font.pixelSize: 10; font.weight: Font.Bold
                                    color: modelData.color || Theme.textPrimary
                                }
                            }

                            Column {
                                anchors.left: badge.right; anchors.leftMargin: 8
                                anchors.right: domPill.visible ? domPill.left : parent.right
                                anchors.rightMargin: 6
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 1
                                Text {
                                    width: parent.width
                                    text: modelData.name
                                    elide: Text.ElideRight
                                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontCaption; font.weight: Font.DemiBold
                                    color: Theme.textPrimary
                                }
                                Text {
                                    width: parent.width
                                    text: modelData.description || modelData.pluginName || ""
                                    elide: Text.ElideRight
                                    font.family: Theme.fontFamily; font.pixelSize: 10
                                    color: Theme.textMuted
                                }
                            }

                            Rectangle {
                                id: domPill
                                visible: sec.showDomainTag && (modelData.tag || "") !== "" && (modelData.tag !== sec.title)
                                anchors.right: parent.right; anchors.rightMargin: 6
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.min(72, domText.implicitWidth + 10); height: 18; radius: 3
                                color: Theme.surface1
                                border.width: 1; border.color: Theme.hairline
                                Text {
                                    id: domText
                                    anchors.centerIn: parent
                                    width: parent.width - 6
                                    horizontalAlignment: Text.AlignHCenter
                                    elide: Text.ElideRight
                                    text: modelData.tag || ""
                                    font.family: Theme.fontFamily; font.pixelSize: 9
                                    color: Theme.textSecondary
                                }
                            }

                            MouseArea {
                                id: pRowMouse; anchors.fill: parent; hoverEnabled: true
                                onDoubleClicked: root.toolChosen(modelData.name)
                                ToolTip.visible: pRowMouse.containsMouse
                                ToolTip.delay: 500
                                ToolTip.text: modelData.name + " (" + (modelData.pluginName || "Plugin") + ")"
                                              + (modelData.description ? ("\n" + modelData.description) : "")
                            }
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        id: pluginFooter
        visible: root.isPluginView && root.filter === ""
        anchors.bottom: parent.bottom
        width: parent.width
        height: visible ? 34 : 0
        color: Theme.surface1
        Rectangle { width: parent.width; height: 1; color: Theme.hairline }
        Text {
            anchors.centerIn: parent
            text: "+ Manage / Install Plugins..."
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontCaption; font.weight: Font.DemiBold
            color: footerMouse.containsMouse ? Theme.accent : Theme.textSecondary
        }
        MouseArea {
            id: footerMouse; anchors.fill: parent; hoverEnabled: true
            onClicked: root.managePluginsRequested()
        }
    }

    // 3. Unified search results (word-first across built-in & plugins)
    Flickable {
        id: searchFlick
        visible: root.filter !== ""
        anchors.top: hint.bottom
        anchors.topMargin: 8
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 8
        anchors.left: parent.left
        anchors.right: parent.right
        clip: true
        contentWidth: width
        contentHeight: searchCol.implicitHeight + 8
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ApexScrollBar { }

        Column {
            id: searchCol
            x: 8
            width: searchFlick.width - 16
            spacing: 4
            Repeater {
                model: root.filter !== "" ? root.searchResults() : []
                delegate: Rectangle {
                    width: searchCol.width
                    height: 40
                    radius: 5
                    color: sRowMouse.containsMouse ? Theme.accentDim : "transparent"
                    border.width: sRowMouse.containsMouse ? 1 : 0
                    border.color: Theme.accent

                    Rectangle {
                        id: sBadge
                        x: 6; anchors.verticalCenter: parent.verticalCenter
                        width: 30; height: 30; radius: 5
                        color: modelData.isPlugin ? Qt.rgba(0.18, 0.20, 0.26, 0.9) : "transparent"
                        border.width: modelData.isPlugin ? 1 : 0
                        border.color: modelData.color || Theme.hairline
                        Icon {
                            visible: !modelData.isPlugin || (modelData.icon || "") !== ""
                            anchors.centerIn: parent
                            name: modelData.icon || "list"
                            tone: "dark"; size: modelData.isPlugin ? 16 : 28
                        }
                        Text {
                            visible: modelData.isPlugin && (modelData.icon || "") === ""
                            anchors.centerIn: parent
                            text: modelData.monogram || "PL"
                            font.family: Theme.fontFamily; font.pixelSize: 10; font.weight: Font.Bold
                            color: modelData.color || Theme.textPrimary
                        }
                    }

                    Text {
                        anchors.left: sBadge.right; anchors.leftMargin: 8
                        anchors.right: sSrcPill.left; anchors.rightMargin: 6
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.name
                        elide: Text.ElideRight
                        font.family: Theme.fontFamily; font.pixelSize: Theme.fontCaption; font.weight: Font.DemiBold
                        color: Theme.textPrimary
                    }

                    Rectangle {
                        id: sSrcPill
                        anchors.right: parent.right; anchors.rightMargin: 6
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.min(92, sSrcTxt.implicitWidth + 10); height: 18; radius: 3
                        color: Theme.surface1
                        border.width: 1; border.color: modelData.isPlugin ? (modelData.color || Theme.hairline) : Theme.hairline
                        Text {
                            id: sSrcTxt
                            anchors.centerIn: parent
                            width: parent.width - 6
                            horizontalAlignment: Text.AlignHCenter
                            elide: Text.ElideRight
                            text: modelData.source
                            font.family: Theme.fontFamily; font.pixelSize: 9
                            color: modelData.isPlugin ? (modelData.color || Theme.textSecondary) : Theme.textMuted
                        }
                    }

                    MouseArea {
                        id: sRowMouse; anchors.fill: parent; hoverEnabled: true
                        onDoubleClicked: root.toolChosen(modelData.name)
                    }
                }
            }
        }
    }
}
