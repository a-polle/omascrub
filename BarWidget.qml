import QtQuick
import Quickshell
import qs.Ui

BarWidget {
  id: root
  moduleName: "a-polle.clean-mode"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰃢"
    tooltipText: "Cleaning mode"
    onPressed: Quickshell.execDetached([decodeURIComponent(Qt.resolvedUrl("bin/clean-mode").toString().replace("file://", ""))])
  }
}
