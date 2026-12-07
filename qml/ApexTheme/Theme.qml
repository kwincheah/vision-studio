pragma Singleton
import QtQuick 2.15

/*
 * Design tokens for Apex Industrial Vision Studio.
 *
 * Dark system: hierarchy comes from a four-step neutral ladder plus 1px hairlines.
 * No shadows, no glows, no blur, no gradients - if something needs to stand out it moves
 * up a step or gains a border.
 *
 *   canvas    #08090a   app background, flow-graph canvas
 *   surface1  #0f1011   sidebars, menu strip, toolbars, outer panels
 *   surface2  #141516   cards, modals, form inputs
 *   surface3  #191a1b   hover, dropdowns, active tabs
 *
 * Every ratio in the comments below is measured WCAG contrast against the surface the
 * colour is actually drawn on, not eyeballed.
 *
 * The widget UI (apex_vision/ui/theme.py) is NOT synced with this file: it still carries
 * the old light palette and is reachable only via `python main.py --widgets`.
 */
QtObject {
    // ---- the neutral ladder ------------------------------------------------------
    readonly property color canvasStep: "#08090a"
    readonly property color surface1: "#0f1011"
    readonly property color surface2: "#141516"
    readonly property color surface3: "#191a1b"
    readonly property color hairline: "#23252a"          // dividers: decorative (1.24:1)
    readonly property color hairlineStrong: "#34343a"    // functional edges: inputs, checkboxes
    readonly property color hairlineHover: "#4a4d55"

    // ---- chrome (menu bar, toolbars, rail, status bar) ---------------------------
    // The chrome used to be light grey with dark ink; it is now surface1 with light ink.
    readonly property color chrome: "#0f1011"
    readonly property color chromeDark: "#08090a"        // status bar, sits with the canvas
    readonly property color rail: "#0f1011"
    readonly property color railHover: "#191a1b"
    readonly property color chromeOutline: "#23252a"
    readonly property color chromeHover: "#191a1b"
    readonly property color textOnChrome: "#f7f8f8"      // 17.4:1 on surface1

    // ---- panels and canvas -------------------------------------------------------
    readonly property color appBg: "#08090a"
    readonly property color panel: "#0f1011"
    readonly property color panelAlt: "#141516"
    readonly property color panelHeader: "#191a1b"
    readonly property color canvas: "#08090a"            // the flow-graph area
    readonly property color canvasDot: "#26282e"         // 1.4:1, decorative grid
    // The image viewport keeps its own step instead of going to #08090a: a near-black
    // surround measurably shifts how an operator reads defect contrast on a bright part.
    readonly property color viewport: "#101113"
    readonly property color viewportText: "#d0d6e0"      // 12.6:1 on viewport
    readonly property color card: "#141516"

    // ---- ink ---------------------------------------------------------------------
    readonly property color textPrimary: "#f7f8f8"       // 17.2:1 on surface2
    readonly property color textSecondary: "#d0d6e0"     // 12.5:1 on surface2
    readonly property color textMuted: "#8a8f98"         // 5.63:1 - labels and metadata
    readonly property color textDisabled: "#62666d"      // 3.17:1 - disabled only, never body
    readonly property color inkPrimary: "#f7f8f8"
    readonly property color inkSecondary: "#d0d6e0"
    readonly property color inkMuted: "#8a8f98"

    // ---- accent ------------------------------------------------------------------
    // One chromatic accent for the whole UI.  It is a flat indigo, never a gradient, and
    // never fills a card or a section header - fills only, with white text, plus rings.
    readonly property color accent: "#5e6ad2"            // 4.24:1 on canvas (non-text 3:1)
    readonly property color accentHover: "#828fff"       // ring / border emphasis, 6.95:1
    readonly property color accentDim: "#1b1d2b"         // 12% indigo over surface2 (selected row)
    readonly property color accentBorder: "#5e6ad2"
    readonly property color accentText: "#828fff"        // 6.37:1 on surface2 - the only
                                                         // legible way to write accent text
    readonly property color primary: "#5e6ad2"           // default action, white text 4.70:1
    // Hover DARKENS rather than lightening.  Linear lightens (#828fff), which drops white
    // text to 2.87:1 - below AA for a 12px label.  Darkening keeps it at 5.42:1.
    readonly property color primaryHover: "#5360c8"
    readonly property color primaryPressed: "#4a55b8"
    readonly property color primaryText: "#828fff"
    readonly property color focusOnChrome: "#828fff"     // 6.4:1 on surface1
    readonly property color wire: "#3f434a"
    readonly property color chromeDivider: "#23252a"
    readonly property color portHot: "#27a644"           // valid drop target

    // ---- data ink (NOT the UI accent) --------------------------------------------
    // ROIs, boxes, labels and wire colours are data drawn over the image.  Amber stays:
    // it holds far more contrast over a dark image than indigo, and red/green result boxes
    // must stay distinguishable from it.  These are exempt from the single-accent rule.
    readonly property color overlayInk: "#e4b030"
    readonly property color overlayInkAlt: "#f0c050"
    //: The colours Display Setup offers for a module's own drawings on the image.
    readonly property var overlaySwatches: ["#e4b030", "#27a644", "#ef4444", "#5183ac", "#8a70ba"]
    //: Wash behind a rubber band / drag preview drawn over the image.
    readonly property color overlayWash: "#22e4b030"
    //: Content colours for the lens-calibration board.  A chessboard has to stay black and
    //: white whatever the interface theme is - these are picture content, not chrome.
    readonly property color calibBoardLight: "#f4f4f4"
    readonly property color calibBoardDark: "#1c1c1c"
    //: Translucent washes used for transient states (drop rings, floating hints).
    readonly property color okWash: "#3327a644"
    readonly property color errorWash: "#33ef4444"
    readonly property color deepSurface: "#e6141516"

    // ---- inputs ------------------------------------------------------------------
    // Buttons are SOLID blocks: the fill IS the border colour, and the label is white.
    // These are the neutral (secondary) blocks; the coloured ones are the action tokens
    // below.  Each fill clears 4.5:1 against white text.
    readonly property color fieldBg: "#141516"
    readonly property color fieldBorder: "#34343a"       // functional edge, not a divider
    readonly property color fieldBorderHover: "#4a4d55"
    readonly property color buttonBg: "#34373e"          // white text 11.4:1
    readonly property color buttonHover: "#3d4048"       // white text 10.9:1
    readonly property color buttonPressed: "#2b2e34"     // white text 14.4:1

    // ---- status ------------------------------------------------------------------
    // Badges are solid blocks too (fill = border, white text), matching the buttons.
    // The tints below are for inline/quiet uses such as table cells and hints.
    readonly property color okText: "#27a644"            // 4.99:1 on its own pill
    readonly property color okBg: "#16261c"
    readonly property color okBorder: "#5527a644"
    readonly property color errorText: "#f87171"         // #ef4444 on the pill is 4.33:1;
                                                         // the lighter read clears AA
    readonly property color errorBg: "#2e1b1c"
    readonly property color errorBorder: "#55ef4444"
    readonly property color warnText: "#e8a838"          // 7.12:1 on its own pill
    readonly property color warnBg: "#2d271a"
    readonly property color warnBorder: "#55e8a838"
    readonly property color warnSolid: "#9a6614"         // white text 4.90:1 (a badge block)
    readonly property color runGreen: "#1b7f34"          // white text 5.08:1
    readonly property color runGreenHover: "#187a2e"     // white text 5.44:1
    readonly property color runGreenPressed: "#14682a"   // white text 6.90:1
    readonly property color stopRed: "#d92d20"           // white text 4.83:1
    readonly property color stopRedHover: "#c92a2a"      // white text 5.46:1
    readonly property color stopRedPressed: "#b42318"    // white text 6.57:1
    readonly property color dangerBg: "#b42318"          // destructive action, white text
    readonly property color dangerBgHover: "#9a1c12"     // white text 8.24:1
    readonly property color dangerBgPressed: "#801608"
    readonly property color inkOnAccent: "#ffffff"       // the label on every solid block

    // ---- type --------------------------------------------------------------------
    readonly property string fontFamily: "Segoe UI"
    readonly property string monoFamily: "Consolas"
    // Tabular figures: keeps digits from shifting as values update.  Qt 6.11 supports
    // font.features, so numerics do not need a monospace family.
    readonly property var tabularNums: ({ "tnum": 1 })

    // ---- script editor -------------------------------------------------------------
    // Retuned for the dark well (surface2 #141516).  The old set was measured against a
    // white editor; every one of these is measured against #141516.
    readonly property color syntaxKeyword: "#8ab4f8"     // def / return / if      8.68:1
    readonly property color syntaxBuiltin: "#c39ac9"     // print / len / int      7.65:1
    readonly property color syntaxString: "#7ee2a8"      // 'text'                11.61:1
    readonly property color syntaxNumber: "#f0b072"      // 42 / 3.14              9.71:1
    readonly property color syntaxComment: "#7d828b"     // # note                 4.73:1
    readonly property color syntaxOperator: "#a8adb6"    // + - = ==               8.11:1
    readonly property color syntaxDef: "#9ecbff"         // a defined name        10.83:1
    readonly property color syntaxPlain: "#e6e8ea"       // ordinary text         14.88:1
    readonly property color editorGutter: "#191a1b"      // line-number column
    readonly property color editorLineText: "#7d828b"    // line numbers           4.73:1
    readonly property color editorCurrentLine: "#1a1c1e"  // the caret's line
    readonly property color editorErrorLine: "#2e1b1c"   // a line the compiler rejects
    readonly property color editorErrorText: "#f87171"
    readonly property int fontCaption: 11
    readonly property int fontBody: 12
    readonly property int fontLabel: 13
    readonly property int fontSubtitle: 14
    readonly property int fontTitle: 16

    // ---- spacing, radii, heights -------------------------------------------------
    readonly property int spHair: 2
    readonly property int spTight: 4
    readonly property int spSnug: 6
    readonly property int spBase: 8
    readonly property int spLoose: 12
    readonly property int spSection: 16
    readonly property int radiusControl: 6
    readonly property int radiusPanel: 8
    readonly property int radiusNode: 4          // flow-canvas cards stay tighter than panels
    readonly property int heightControl: 26
    readonly property int heightButton: 26
    readonly property int tableRowHeight: 24
    readonly property int heightMenuBar: 31
    readonly property int heightToolbar: 42
    readonly property int heightTabBar: 34
    readonly property int railWidth: 42
    readonly property int statusBarHeight: 24

    // ---- data-type colours: ports and the wires leaving them share one colour per type ---------
    // Desaturated ~40% toward the muted ink: full-saturation hues next to one indigo accent
    // read as decoration.  These stay legible on the canvas (4.85:1 - 7.51:1).
    function portColor(dtype, kind) {
        switch (dtype) {
        case "IMAGE": return "#5183ac"
        case "VALUE": case "BOOLEAN": return "#c09950"
        case "STRING": return "#8a70ba"
        case "POINT": return "#b86b86"
        case "LINE": return "#459aab"
        case "CIRCLE": return "#82a564"
        case "REGION": return "#539873"
        case "ANY": case "DICT": return "#77818a"
        }
        return kind === "image" ? "#5183ac" : kind === "value" ? "#c09950" : kind === "string" ? "#8a70ba" : "#539873"
    }
}
