import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "io.github.ne0vo1d.idasen"

  readonly property string ctlPath: decodeURIComponent(String(Qt.resolvedUrl("bin/idasen-ctl")).replace(/^file:\/\//, ""))
  readonly property string deskGlyph: "\u{F1239}"
  readonly property color ink: bar ? bar.foreground : Commons.Color.popups.text

  property double heightCm: -1
  property double sitCm: -1
  property double standCm: -1
  property string deskAddress: ""
  property string deskName: ""
  property string errorCode: ""
  property string pendingCommand: ""
  property bool moving: false
  property bool popupOpen: false
  property bool remindDue: false
  property int sitMinutes: 0
  property double sitStartedMs: 0
  property var foundDesks: []

  readonly property int reminderLimit: {
    var value = Number(setting("sitReminderMinutes", 50))
    if (!isFinite(value)) return 50
    return Math.max(0, Math.min(180, Math.round(value)))
  }
  readonly property bool countingSit: heightCm >= 62 && sitCm >= 62
    && Math.abs(heightCm - sitCm) <= 2 && reminderLimit > 0
  readonly property string barLabel: !vertical && heightCm >= 62
    ? Commons.I18n.formatNumber(Math.round(heightCm))
    : deskGlyph
  readonly property string barTip: heightCm >= 62
    ? strings.t("tooltipHeight").arg(Commons.I18n.formatNumber(Math.round(heightCm)))
    : strings.t("tooltip")
  readonly property bool showScan: deskAddress === ""
    || errorCode === "not-found" || errorCode === "connect-failed"
    || errorCode === "bleak-missing" || errorCode === "no-address"
  readonly property string detailText: {
    if (moving) return strings.t("moving")
    if (remindDue) return strings.t("standUp")
    if (countingSit && sitMinutes >= 1)
      return strings.tn("sitting", sitMinutes).arg(Commons.I18n.formatNumber(sitMinutes))
    if (errorCode === "bleak-missing") return strings.t("installBleak")
    if (errorCode === "connect-failed") return strings.t("connectFailed")
    if (errorCode === "stalled") return strings.t("stalled")
    if (errorCode === "busy") return strings.t("busy")
    if (errorCode === "no-preset") return strings.t("noPreset")
    if (errorCode === "not-found") return strings.t("notFound")
    if (errorCode === "no-address" || (deskAddress === "" && foundDesks.length === 0))
      return strings.t("pairHint")
    if (errorCode !== "") return strings.t("failed")
    return ""
  }

  function plain(value) {
    return String(value == null ? "" : value).replace(/[<>&]/g, "")
  }

  function validMac(value) {
    return /^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$/.test(String(value || ""))
  }

  function asCm(value) {
    if (value === null || value === undefined || value === "") return -1
    var number = Number(value)
    if (!isFinite(number) || number < 62 || number > 127) return -1
    return number
  }

  function knownError(code) {
    var text = plain(code)
    var known = ["not-found", "connect-failed", "no-preset", "stalled", "busy",
      "failed", "bleak-missing", "out-of-range", "no-address", "bad-address"]
    for (var i = 0; i < known.length; i++) {
      if (known[i] === text) return text
    }
    return text === "" ? "" : "failed"
  }

  function cleanDesks(list) {
    var desks = []
    if (!Array.isArray(list)) return desks
    for (var i = 0; i < list.length && desks.length < 8; i++) {
      var item = list[i]
      if (!item || !validMac(item.address)) continue
      var name = plain(item.name || "Desk").substring(0, 40)
      desks.push({ address: String(item.address).toUpperCase(), name: name || "Desk" })
    }
    return desks
  }

  function applyBody(body, pending) {
    if (!body || typeof body !== "object") {
      if (pending !== "cached") root.errorCode = "failed"
      return
    }
    if (validMac(body.address)) root.deskAddress = String(body.address).toUpperCase()
    if (body.name) root.deskName = plain(body.name).substring(0, 40)
    var height = root.asCm(body.heightCm)
    if (height >= 62) root.heightCm = height
    var sit = root.asCm(body.sitCm)
    if (sit >= 62) root.sitCm = sit
    var stand = root.asCm(body.standCm)
    if (stand >= 62) root.standCm = stand
    if (pending === "scan") root.foundDesks = root.cleanDesks(body.desks)
    if (pending !== "cached") root.errorCode = body.ok === false ? root.knownError(body.error) : ""
  }

  function runCtl(args) {
    if (deskProcess.running) return false
    var command = [root.ctlPath].concat(args)
    var hasAddress = false
    for (var i = 0; i < args.length; i++) {
      if (args[i] === "--address") hasAddress = true
    }
    var configured = String(root.setting("address", "") || "")
    if (!hasAddress && root.validMac(configured))
      command.push("--address", configured.toUpperCase())
    root.pendingCommand = String(args[0] || "")
    root.moving = args[0] === "move" || args[0] === "nudge"
    deskProcess.command = command
    deskProcess.running = true
    return true
  }

  function choose(address, name) {
    if (!root.validMac(address)) return
    root.runCtl(["remember", "--address", address, "--name", root.plain(name).substring(0, 40) || "Desk"])
  }

  function tickSit() {
    if (root.sitStartedMs <= 0) return
    var minutes = Math.max(0, Math.floor((Date.now() - root.sitStartedMs) / 60000))
    root.sitMinutes = minutes
    if (!root.remindDue && root.reminderLimit > 0 && minutes >= root.reminderLimit) {
      root.remindDue = true
      Quickshell.execDetached([
        "omarchy-notification-send", "-g", root.deskGlyph,
        strings.t("standUp"),
        strings.tn("standUpBody", minutes).arg(Commons.I18n.formatNumber(minutes))
      ])
    }
  }

  function open() {
    root.popupOpen = true
    root.runCtl(root.deskAddress === "" ? ["scan"] : ["status"])
  }

  function close() {
    root.popupOpen = false
  }

  onCountingSitChanged: {
    if (root.countingSit) {
      if (root.sitStartedMs <= 0) root.sitStartedMs = Date.now()
    } else {
      root.sitStartedMs = 0
      root.remindDue = false
      root.sitMinutes = 0
    }
  }

  Component.onCompleted: root.runCtl(["cached"])
  Component.onDestruction: deskProcess.running = false

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Timer {
    interval: 15000
    repeat: true
    running: root.countingSit && !root.remindDue
    onTriggered: root.tickSit()
  }

  Timer {
    interval: 60000
    repeat: true
    running: root.countingSit && !root.popupOpen && !deskProcess.running
    onTriggered: root.runCtl(["status"])
  }

  Timer {
    interval: 15000
    repeat: true
    running: root.popupOpen && root.deskAddress !== "" && !deskProcess.running
    onTriggered: root.runCtl(["status"])
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.barLabel
    active: root.remindDue
    centerFigures: root.heightCm >= 62 && !root.vertical
    tooltipText: root.barTip
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) root.runCtl(["status"])
      else root.popupOpen ? root.close() : root.open()
    }
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(280))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(8)

      PlainText {
        text: strings.t("title")
        font.pixelSize: Style.font.subtitle
        font.bold: true
      }

      PlainText {
        text: root.heightCm >= 62
          ? strings.t("height").arg(Commons.I18n.formatNumber(Math.round(root.heightCm)))
          : "—"
        font.pixelSize: Style.font.title
      }

      PlainText {
        visible: text !== ""
        text: root.detailText
        font.pixelSize: Style.font.bodySmall
        color: root.remindDue ? root.ink : Commons.Color.popups.text
      }

      Row {
        id: presets
        width: parent.width
        spacing: Style.space(6)

        Button {
          width: (presets.width - presets.spacing) / 2
          text: root.sitCm >= 62 ? strings.t("sit") : strings.t("setSit")
          tooltipText: strings.t("saveHint")
          foreground: root.ink
          enabled: !deskProcess.running
          onClicked: root.runCtl(root.sitCm >= 62 ? ["move", "sit"] : ["save", "sit"])
          onRightClicked: root.runCtl(["save", "sit"])
        }

        Button {
          width: (presets.width - presets.spacing) / 2
          text: root.standCm >= 62 ? strings.t("stand") : strings.t("setStand")
          tooltipText: strings.t("saveHint")
          foreground: root.ink
          enabled: !deskProcess.running
          onClicked: root.runCtl(root.standCm >= 62 ? ["move", "stand"] : ["save", "stand"])
          onRightClicked: root.runCtl(["save", "stand"])
        }
      }

      Row {
        width: parent.width
        spacing: Style.space(6)

        PlainText {
          width: (parent.width - parent.spacing) / 2
          horizontalAlignment: Text.AlignHCenter
          font.pixelSize: Style.font.caption
          text: root.sitCm >= 62
            ? strings.t("height").arg(Commons.I18n.formatNumber(Math.round(root.sitCm)))
            : strings.t("notSet")
        }

        PlainText {
          width: (parent.width - parent.spacing) / 2
          horizontalAlignment: Text.AlignHCenter
          font.pixelSize: Style.font.caption
          text: root.standCm >= 62
            ? strings.t("height").arg(Commons.I18n.formatNumber(Math.round(root.standCm)))
            : strings.t("notSet")
        }
      }

      Row {
        id: nudge
        width: parent.width
        spacing: Style.space(6)

        Button {
          width: (nudge.width - nudge.spacing * 2) / 3
          text: strings.t("down")
          foreground: root.ink
          enabled: !deskProcess.running && root.deskAddress !== ""
          onClicked: root.runCtl(["nudge", "down"])
        }

        Button {
          width: (nudge.width - nudge.spacing * 2) / 3
          text: strings.t("stop")
          foreground: root.ink
          enabled: root.deskAddress !== "" || deskProcess.running
          onClicked: {
            // Stop any in-flight move, including ones voice started.
            Quickshell.execDetached([root.ctlPath, "stop"])
            if (deskProcess.running) deskProcess.running = false
          }
        }

        Button {
          width: (nudge.width - nudge.spacing * 2) / 3
          text: strings.t("up")
          foreground: root.ink
          enabled: !deskProcess.running && root.deskAddress !== ""
          onClicked: root.runCtl(["nudge", "up"])
        }
      }

      Button {
        width: parent.width
        visible: root.showScan
        text: root.pendingCommand === "scan" && deskProcess.running ? strings.t("scanning") : strings.t("scan")
        foreground: root.ink
        enabled: !deskProcess.running
        onClicked: root.runCtl(["scan"])
      }

      Repeater {
        model: root.foundDesks.length > 1 ? root.foundDesks : []

        Button {
          required property var modelData
          width: column.width
          text: modelData.name
          foreground: root.ink
          enabled: !deskProcess.running
          onClicked: root.choose(modelData.address, modelData.name)
        }
      }
    }
  }

  Process {
    id: deskProcess
    property string outText: ""
    readonly property int outLimit: 65536
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var t = String(text || "")
        // Refuse oversized ctl output instead of parsing attacker-controlled floods.
        deskProcess.outText = t.length > deskProcess.outLimit ? "" : t
      }
    }
    onExited: function(_code) {
      var pending = root.pendingCommand
      var raw = deskProcess.outText
      root.pendingCommand = ""
      root.moving = false
      deskProcess.outText = ""
      var body = null
      try {
        body = JSON.parse(String(raw || ""))
      } catch (error) {
        body = null
      }
      root.applyBody(body, pending)
      if (pending === "scan" && root.foundDesks.length === 1) {
        var only = root.foundDesks[0]
        root.choose(only.address, only.name)
      } else if (pending === "remember" && root.errorCode === "") {
        root.runCtl(["status"])
      }
    }
  }
}
