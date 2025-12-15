from PySide6 import QtWidgets, QtCore, QtUiTools, QtWebEngineWidgets
import os

UI_PATH = os.path.join(os.path.dirname(__file__), 'copilot_form.ui')

class CopilotFormUI(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        loader = QtUiTools.QUiLoader()
        ui_file = QtCore.QFile(UI_PATH)
        ui_file.open(QtCore.QFile.ReadOnly)
        try:
            self.ui = loader.load(ui_file, parent)
        finally:
            ui_file.close()
        # If loader returned a widget, reparent into this widget
        if self.ui is not None:
            layout = QtWidgets.QVBoxLayout(self)
            layout.setContentsMargins(0,0,0,0)
            layout.addWidget(self.ui)

        # find important widgets
        self.passBtn = self.findChild(QtWidgets.QPushButton, 'passBtn')
        self.rejectBtn = self.findChild(QtWidgets.QPushButton, 'rejectBtn')
        self.recBtn = self.findChild(QtWidgets.QPushButton, 'recBtn')
        self.generateBtn = self.findChild(QtWidgets.QPushButton, 'generateBtn')
        self.tableWidget = self.findChild(QtWidgets.QTableWidget, 'tableWidget')
        self.aiTextEdit = self.findChild(QtWidgets.QTextEdit, 'aiTextEdit')
        self.timelineTextEdit = self.findChild(QtWidgets.QTextEdit, 'timelineTextEdit')
        self.extTextEdit = self.findChild(QtWidgets.QTextEdit, 'extTextEdit')

        # find embedded web view (left column)
        try:
            self.webView = self.findChild(QtWebEngineWidgets.QWebEngineView, 'webView')
        except Exception:
            self.webView = None

        # if present, load a default URL (modify as needed)
        if self.webView:
            self.webView.setUrl(QtCore.QUrl('https://www.google.com'))

        # adjust table header so the last column (題目) stretches to fill remaining space
        if self.tableWidget:
            header = self.tableWidget.horizontalHeader()
            header.setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
            header.resizeSection(0, 60)
            header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
            header.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
            header.setStretchLastSection(True)

        # wire basic interactions
        if self.passBtn:
            self.passBtn.clicked.connect(lambda: QtWidgets.QMessageBox.information(self, '決定', '已標記為 PASS'))
        if self.rejectBtn:
            self.rejectBtn.clicked.connect(lambda: QtWidgets.QMessageBox.information(self, '決定', '已標記為 REJECT'))
        if self.recBtn:
            self.rec_on = True
            self.recBtn.clicked.connect(self._toggle_rec)
        if self.generateBtn:
            self.generateBtn.clicked.connect(lambda: QtWidgets.QMessageBox.information(self, '生成', '已生成摘要。'))

        # populate table placeholder data
        if self.tableWidget:
            for r in range(self.tableWidget.rowCount()):
                item0 = QtWidgets.QTableWidgetItem()
                item0.setCheckState(QtCore.Qt.Unchecked)
                self.tableWidget.setItem(r, 0, item0)
                self.tableWidget.setItem(r, 1, QtWidgets.QTableWidgetItem('追問'))
                # use a wrapping item for potentially long question text
                item2 = QtWidgets.QTableWidgetItem(f'範例題目 {r+1} — 這是一個測試的長文字範例，用來示範換行顯示。如果題目內容很多，應該會自動換行顯示多行。')
                item2.setFlags(item2.flags() | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                item2.setTextAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
                self.tableWidget.setItem(r, 2, item2)

            # enable word wrap and make rows resize to contents so long text becomes multi-line
            self.tableWidget.setWordWrap(True)
            try:
                self.tableWidget.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
            except Exception:
                pass
            # initial resize
            self.tableWidget.resizeRowsToContents()

            # keep rows auto-sized whenever cell data changes or rows are inserted/removed
            try:
                model = self.tableWidget.model()
                model.dataChanged.connect(lambda *args: self.tableWidget.resizeRowsToContents())
                model.rowsInserted.connect(lambda *args: self.tableWidget.resizeRowsToContents())
                model.rowsRemoved.connect(lambda *args: self.tableWidget.resizeRowsToContents())
            except Exception:
                pass
            # timer to debounce resizeRowsToContents during window resize/maximize
            try:
                self._row_resize_timer = QtCore.QTimer(self)
                self._row_resize_timer.setSingleShot(True)
                self._row_resize_timer.setInterval(120)
                self._row_resize_timer.timeout.connect(lambda: self.tableWidget.resizeRowsToContents())
            except Exception:
                self._row_resize_timer = None

    def _toggle_rec(self):
        self.rec_on = not getattr(self, 'rec_on', False)
        QtWidgets.QMessageBox.information(self, 'REC', f'錄音狀態: {"ON" if self.rec_on else "OFF"}')

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # debounce row resize so it runs after layout settles (fixes maximize oversizing)
        if getattr(self, 'tableWidget', None) is not None and getattr(self, '_row_resize_timer', None) is not None:
            try:
                self._row_resize_timer.start()
            except Exception:
                pass

    def changeEvent(self, event):
        super().changeEvent(event)
        # window state changes (e.g., maximize) should also trigger a debounced resize
        try:
            if event.type() == QtCore.QEvent.WindowStateChange and getattr(self, '_row_resize_timer', None) is not None:
                self._row_resize_timer.start()
        except Exception:
            pass

if __name__ == '__main__':
    app = QtWidgets.QApplication([])
    w = CopilotFormUI()
    w.show()
    app.exec()
