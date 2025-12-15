from PySide6 import QtWidgets, QtCore, QtUiTools, QtWebEngineWidgets, QtGui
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

        # Delegate for larger centered checkboxes in the first column
        class CenteredCheckBoxDelegate(QtWidgets.QStyledItemDelegate):
            def __init__(self, parent=None, size=24):
                super().__init__(parent)
                self._size = size

            def paint(self, painter, option, index):
                # custom draw centered checkbox using a pixmap so the internal checkmark
                # scales exactly to the box and never overflows the cell
                value = index.data(QtCore.Qt.CheckStateRole)
                checked = (value == QtCore.Qt.Checked)

                r = option.rect
                pad = 6
                max_w = max(8, r.width() - pad)
                max_h = max(8, r.height() - pad)
                s = int(min(self._size, max_w, max_h))

                cx = r.center().x() - s // 2
                cy = r.center().y() - s // 2

                pix = QtGui.QPixmap(s, s)
                pix.fill(QtCore.Qt.transparent)
                p = QtGui.QPainter(pix)
                p.setRenderHint(QtGui.QPainter.Antialiasing)

                # draw outer box (white fill, subtle border)
                box_rect = QtCore.QRectF(1.0, 1.0, max(1, s - 2), max(1, s - 2))
                pen = QtGui.QPen(QtGui.QColor('#2c3e50'))
                pen.setWidth(max(1, s // 12))
                p.setPen(pen)
                p.setBrush(QtGui.QBrush(QtGui.QColor('#ffffff')))
                radius = max(1.0, s * 0.12)
                p.drawRoundedRect(box_rect, radius, radius)

                if checked:
                    # draw check mark scaled to the box
                    pen2 = QtGui.QPen(QtGui.QColor('#1565c0'))
                    pen2.setWidth(max(1, s // 8))
                    pen2.setCapStyle(QtCore.Qt.RoundCap)
                    pen2.setJoinStyle(QtCore.Qt.RoundJoin)
                    p.setPen(pen2)
                    path = QtGui.QPainterPath()
                    path.moveTo(s * 0.22, s * 0.52)
                    path.lineTo(s * 0.45, s * 0.75)
                    path.lineTo(s * 0.82, s * 0.28)
                    p.drawPath(path)

                p.end()

                painter.save()
                painter.drawPixmap(cx, cy, pix)
                painter.restore()

            def editorEvent(self, event, model, option, index):
                # toggle check state on click only when click is inside the checkbox rect
                if event.type() == QtCore.QEvent.MouseButtonRelease:
                    r = option.rect
                    pad = 6
                    max_w = max(8, r.width() - pad)
                    max_h = max(8, r.height() - pad)
                    s = min(self._size, max_w, max_h)
                    click_rect = QtCore.QRect(r.center().x() - s // 2, r.center().y() - s // 2, s, s)
                    # use event.position() when available (QMouseEvent.pos() is deprecated)
                    try:
                        pt = event.position().toPoint() if hasattr(event, 'position') else event.pos()
                    except Exception:
                        pt = event.pos()
                    if click_rect.contains(pt):
                        cur = index.data(QtCore.Qt.CheckStateRole)
                        new = QtCore.Qt.Unchecked if cur == QtCore.Qt.Checked else QtCore.Qt.Checked
                        return model.setData(index, new, QtCore.Qt.CheckStateRole)
                return False

        # make checkbox visibly larger by default
        self._checkbox_delegate = CenteredCheckBoxDelegate(self, size=32)
        self.aiTextEdit = self.findChild(QtWidgets.QTextEdit, 'aiTextEdit')
        self.timelineTextEdit = self.findChild(QtWidgets.QTextEdit, 'timelineTextEdit')
        self.extTextEdit = self.findChild(QtWidgets.QTextEdit, 'extTextEdit')
        # emphasize score value label: bold + noticeable color
        try:
            self.scoreValueLabel = self.findChild(QtWidgets.QLabel, 'scoreValueLabel')
            if getattr(self, 'scoreValueLabel', None) is not None:
                f = self.scoreValueLabel.font()
                f.setBold(True)
                try:
                    # keep existing point size if set, otherwise set to 24
                    if f.pointSize() <= 0:
                        f.setPointSize(24)
                except Exception:
                    f.setPointSize(24)
                self.scoreValueLabel.setFont(f)
                # noticeable color (red)
                try:
                    self.scoreValueLabel.setStyleSheet('color: #d32f2f;')
                except Exception:
                    pass
        except Exception:
            pass
        # replace the top-left title text with a logo image if available
        try:
            title_label = self.findChild(QtWidgets.QLabel, 'titleLabel')
            if title_label is not None:
                # look for common logo file names next to this script
                candidates = ['copilot_logo.png', 'logo.png', os.path.join('assets', 'logo.png'), os.path.join('resources', 'logo.png')]
                found = None
                base = os.path.dirname(__file__)
                for c in candidates:
                    p = os.path.join(base, c)
                    if os.path.exists(p):
                        found = p
                        break
                if found:
                    pix = QtGui.QPixmap(found)
                    if not pix.isNull():
                        # attempt to scale to (almost) full top bar height with small padding
                        try:
                            top = self.findChild(QtWidgets.QWidget, 'topBarWidget')
                            target_h = 64
                            if top is not None:
                                th = top.maximumHeight() if top.maximumHeight() > 0 else top.height()
                                if th and th > 32:
                                    # use most of the available height (smaller padding)
                                    target_h = max(24, th - 8)
                            # allow upscaling so logo can occupy most of the top bar
                            # use almost full top bar height (small padding)
                            # target_h may exceed native pixmap height to enlarge
                            scaled = pix.scaledToHeight(target_h, QtCore.Qt.SmoothTransformation)
                            title_label.setPixmap(scaled)
                            # allow the label to scale contents if layout changes and increase max height
                            title_label.setScaledContents(True)
                            title_label.setMaximumHeight(target_h + 8)
                            title_label.setMinimumHeight(max(24, target_h - 2))
                            title_label.setAlignment(QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft)
                            title_label.setText('')
                        except Exception:
                            title_label.setPixmap(pix)
                else:
                    # no logo file found; keep existing text
                    pass
        except Exception:
            pass
        # digital time display (QLCDNumber) next to REC
        try:
            self.recDisplay = self.findChild(QtWidgets.QLCDNumber, 'recTimeDisplay')
        except Exception:
            self.recDisplay = None
        # ensure default display reads 00:00:00
        try:
            if getattr(self, 'recDisplay', None) is not None:
                self.recDisplay.display('00:00:00')
                # default (stopped) color: gray
                try:
                    self.recDisplay.setStyleSheet('QLCDNumber { color: #777777; background: transparent; }')
                except Exception:
                    pass
        except Exception:
            pass

        # enforce larger button sizes if UI didn't set them
        try:
            if self.passBtn:
                self.passBtn.setMinimumSize(94, 40)
                f = self.passBtn.font(); f.setPointSize(12); self.passBtn.setFont(f)
            if self.rejectBtn:
                self.rejectBtn.setMinimumSize(94, 40)
                f = self.rejectBtn.font(); f.setPointSize(12); self.rejectBtn.setFont(f)
            if self.recBtn:
                self.recBtn.setMinimumSize(94, 40)
                f = self.recBtn.font(); f.setPointSize(12); self.recBtn.setFont(f)
            if self.generateBtn:
                self.generateBtn.setMinimumSize(94, 40)
                fg = self.generateBtn.font(); fg.setPointSize(12); self.generateBtn.setFont(fg)
        except Exception:
            pass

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
            # make table header labels more prominent
            try:
                hf = header.font()
                hf.setPointSize(16)
                header.setFont(hf)
                # light blue background for header sections
                header.setStyleSheet('QHeaderView::section { background-color: #d6eaf8; }')
            except Exception:
                pass
            except Exception:
                pass

        # wire basic interactions
        if self.passBtn:
            self.passBtn.clicked.connect(lambda: None)
        if self.rejectBtn:
            self.rejectBtn.clicked.connect(lambda: None)
        if self.recBtn:
            # create simple circular icons for REC on/off
            try:
                def _make_circle_icon(color, diameter=16):
                    pix = QtGui.QPixmap(diameter, diameter)
                    pix.fill(QtCore.Qt.transparent)
                    p = QtGui.QPainter(pix)
                    p.setRenderHint(QtGui.QPainter.Antialiasing)
                    brush = QtGui.QBrush(QtGui.QColor(color))
                    p.setBrush(brush)
                    pen = QtGui.QPen(QtGui.QColor('#222222'))
                    pen.setWidth(1)
                    p.setPen(pen)
                    margin = 2
                    p.drawEllipse(margin, margin, diameter - margin*2, diameter - margin*2)
                    p.end()
                    return QtGui.QIcon(pix)

                self._rec_icon_on = _make_circle_icon('#d32f2f', 24)
                self._rec_icon_off = _make_circle_icon('#777777', 24)
                self.recBtn.setIcon(self._rec_icon_off)
                self.recBtn.setIconSize(QtCore.QSize(24, 24))
            except Exception:
                self._rec_icon_on = None
                self._rec_icon_off = None
            self.rec_on = False
            self.recBtn.clicked.connect(self._toggle_rec)
            # setup rec timer (1s) to update recTimeLabel
            try:
                self._rec_elapsed = 0
                self._rec_update_timer = QtCore.QTimer(self)
                self._rec_update_timer.setInterval(1000)
                self._rec_update_timer.timeout.connect(self._update_rec_time)
            except Exception:
                self._rec_update_timer = None
        if self.generateBtn:
            self.generateBtn.clicked.connect(lambda: None)

        # populate table placeholder data
        if self.tableWidget:
            try:
                # disable in-place editing for the main table; delegate handles checkbox interaction
                self.tableWidget.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            except Exception:
                pass
            for r in range(self.tableWidget.rowCount()):
                item0 = QtWidgets.QTableWidgetItem()
                # make checkbox item user-checkable so delegate and model updates work
                try:
                    item0.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                except Exception:
                    pass
                item0.setCheckState(QtCore.Qt.Unchecked)
                # preserve the original ordering index so moved items can be reinserted
                try:
                    item0.setData(QtCore.Qt.UserRole, r)
                except Exception:
                    pass
                item0.setTextAlignment(QtCore.Qt.AlignCenter)
                self.tableWidget.setItem(r, 0, item0)
                try:
                    idx0 = self.tableWidget.model().index(r, 0)
                    self.tableWidget.model().setData(idx0, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                except Exception:
                    pass
                item1 = QtWidgets.QTableWidgetItem('追問')
                item1.setFlags(item1.flags() | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                self.tableWidget.setItem(r, 1, item1)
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
            # apply centered large checkbox delegate for column 0 and widen the column
            try:
                self.tableWidget.setItemDelegateForColumn(0, self._checkbox_delegate)
                # adjust column width to fit the checkbox comfortably
                try:
                    preferred_col_w = max(72, getattr(self._checkbox_delegate, '_size', 32) + 24)
                    self.tableWidget.setColumnWidth(0, preferred_col_w)
                except Exception:
                    self.tableWidget.setColumnWidth(0, 72)
                # ensure row height is at least checkbox size + padding so checkbox won't overflow
                try:
                    vh = self.tableWidget.verticalHeader()
                    cur = vh.defaultSectionSize()
                    min_row_h = max(cur, getattr(self._checkbox_delegate, '_size', 32) + 20)
                    vh.setDefaultSectionSize(min_row_h)
                    # apply to current rows as well
                    for r in range(self.tableWidget.rowCount()):
                        if self.tableWidget.rowHeight(r) < min_row_h:
                            self.tableWidget.setRowHeight(r, min_row_h)
                    try:
                        # ensure viewport redraw
                        self.tableWidget.viewport().update()
                        self.tableWidget.updateGeometry()
                    except Exception:
                        pass
                except Exception:
                    pass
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

            # create a second table below the main one to receive moved rows
            try:
                mid_container = self.findChild(QtWidgets.QWidget, 'midContainer')
                if mid_container is not None:
                    mid_layout = mid_container.layout()
                    # create pickedTable
                    self.pickedTable = QtWidgets.QTableWidget()
                    self.pickedTable.setObjectName('pickedTable')
                    self.pickedTable.setColumnCount(3)
                    self.pickedTable.setHorizontalHeaderLabels([self.tableWidget.horizontalHeaderItem(i).text() if self.tableWidget.horizontalHeaderItem(i) is not None else '' for i in range(3)])
                    self.pickedTable.setWordWrap(True)
                    # do NOT enable in-place editors; keep NoEditTriggers so delegate.editorEvent handles clicks
                    try:
                        self.pickedTable.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
                    except Exception:
                        pass
                    self.pickedTable.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
                    # apply same header behavior for columns
                    try:
                        ph = self.pickedTable.horizontalHeader()
                        ph.setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
                        ph.resizeSection(0, getattr(self._checkbox_delegate, '_size', 32) + 24)
                        ph.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
                        ph.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
                        try:
                            # match header font and background to the top table
                            phf = ph.font()
                            phf.setPointSize(16)
                            ph.setFont(phf)
                            ph.setStyleSheet('QHeaderView::section { background-color: #d6eaf8; }')
                        except Exception:
                            pass
                    except Exception:
                        pass

                    # insert into layout below existing tableWidget
                    try:
                        # if mid_layout already has the main table as first widget, add pickedTable after
                        mid_layout.addWidget(self.pickedTable)
                        # set stretch so top table is 2/3 and bottom is 1/3
                        try:
                            idx_top = 0
                            idx_bottom = 1
                            mid_layout.setStretch(idx_top, 2)
                            mid_layout.setStretch(idx_bottom, 1)
                        except Exception:
                            pass
                    except Exception:
                        pass

                else:
                    self.pickedTable = None
            except Exception:
                self.pickedTable = None

            # when a checkbox in the top table is checked, move that row to pickedTable
            try:
                def _on_top_item_changed(item):
                    try:
                        if item is None or not getattr(self, 'tableWidget', None):
                            return
                        if item.column() != 0:
                            return
                        if item.checkState() != QtCore.Qt.Checked:
                            return

                        # capture row data
                        row = item.row()
                        # preserve original index (if present) so we can restore ordering later
                        try:
                            orig_index = item.data(QtCore.Qt.UserRole)
                            if orig_index is None:
                                orig_index = row
                        except Exception:
                            orig_index = row
                        typ_item = self.tableWidget.item(row, 1)
                        q_item = self.tableWidget.item(row, 2)
                        typ_text = typ_item.text() if typ_item is not None else ''
                        q_text = q_item.text() if q_item is not None else ''

                        # force model to reflect checked state and repaint so user sees the check
                        try:
                            idx0 = self.tableWidget.model().index(row, 0)
                            self.tableWidget.model().setData(idx0, QtCore.Qt.Checked, QtCore.Qt.CheckStateRole)
                            self.tableWidget.viewport().update()
                        except Exception:
                            pass

                        # delay actual row removal/move slightly so the painted checkmark is visible
                        def _do_move():
                            try:
                                # remove from top table (block signals while modifying)
                                self.tableWidget.blockSignals(True)
                                try:
                                    self.tableWidget.removeRow(row)
                                finally:
                                    self.tableWidget.blockSignals(False)

                                # append to pickedTable
                                if getattr(self, 'pickedTable', None) is not None:
                                    r2 = self.pickedTable.rowCount()
                                    self.pickedTable.insertRow(r2)
                                    # first column: checkbox (checked) so user can uncheck to move back
                                    i0 = QtWidgets.QTableWidgetItem()
                                    try:
                                        i0.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                                    except Exception:
                                        pass
                                    # bottom table should show unchecked initially
                                    i0.setCheckState(QtCore.Qt.Unchecked)
                                    # store original index so we can reinsert in the same order
                                    try:
                                        i0.setData(QtCore.Qt.UserRole, orig_index)
                                    except Exception:
                                        pass
                                    self.pickedTable.setItem(r2, 0, i0)
                                    try:
                                        idx_p = self.pickedTable.model().index(r2, 0)
                                        self.pickedTable.model().setData(idx_p, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                                        self.pickedTable.viewport().update()
                                    except Exception:
                                        pass
                                    item1_p = QtWidgets.QTableWidgetItem(typ_text)
                                    item1_p.setFlags(item1_p.flags() | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                                    self.pickedTable.setItem(r2, 1, item1_p)
                                    it2 = QtWidgets.QTableWidgetItem(q_text)
                                    it2.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                                    self.pickedTable.setItem(r2, 2, it2)
                                    try:
                                        self.pickedTable.resizeRowsToContents()
                                    except Exception:
                                        pass
                            except Exception:
                                pass

                        QtCore.QTimer.singleShot(80, _do_move)
                    except Exception:
                        pass

                self.tableWidget.itemChanged.connect(_on_top_item_changed)
            except Exception:
                pass

            # if pickedTable exists, set delegate for its checkbox column and handle uncheck -> move back
            if getattr(self, 'pickedTable', None) is not None:
                # apply checkbox delegate and size
                self.pickedTable.setItemDelegateForColumn(0, self._checkbox_delegate)
                pref_w = max(72, getattr(self._checkbox_delegate, '_size', 32) + 24)
                self.pickedTable.setColumnWidth(0, pref_w)

                def _move_picked_row_back(row):
                    if not getattr(self, 'pickedTable', None):
                        return
                    typ_item = self.pickedTable.item(row, 1)
                    q_item = self.pickedTable.item(row, 2)
                    typ_text = typ_item.text() if typ_item is not None else ''
                    q_text = q_item.text() if q_item is not None else ''
                    chk = self.pickedTable.item(row, 0)
                    orig_index = chk.data(QtCore.Qt.UserRole) if chk is not None else None

                    # remove row safely
                    self.pickedTable.blockSignals(True)
                    try:
                        self.pickedTable.removeRow(row)
                    finally:
                        self.pickedTable.blockSignals(False)

                    # insert back to top table at original position (or append if not possible)
                    if getattr(self, 'tableWidget', None) is None:
                        return
                    insert_at = None
                    if orig_index is not None:
                        for rr in range(self.tableWidget.rowCount()):
                            itm = self.tableWidget.item(rr, 0)
                            other_orig = itm.data(QtCore.Qt.UserRole) if itm is not None else None
                            if other_orig is not None and other_orig > orig_index:
                                insert_at = rr
                                break
                    if insert_at is None:
                        insert_at = self.tableWidget.rowCount()

                    self.tableWidget.insertRow(insert_at)
                    i0_top = QtWidgets.QTableWidgetItem()
                    i0_top.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                    i0_top.setCheckState(QtCore.Qt.Unchecked)
                    # restore original index metadata if known
                    if orig_index is not None:
                        i0_top.setData(QtCore.Qt.UserRole, orig_index)
                    else:
                        i0_top.setData(QtCore.Qt.UserRole, insert_at)

                    self.tableWidget.setItem(insert_at, 0, i0_top)
                    item1_top = QtWidgets.QTableWidgetItem(typ_text)
                    item1_top.setFlags(item1_top.flags() | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                    self.tableWidget.setItem(insert_at, 1, item1_top)
                    it_top = QtWidgets.QTableWidgetItem(q_text)
                    it_top.setFlags(it_top.flags() | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                    self.tableWidget.setItem(insert_at, 2, it_top)

                    try:
                        idx_top = self.tableWidget.model().index(insert_at, 0)
                        self.tableWidget.model().setData(idx_top, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                        self.tableWidget.viewport().update()
                    except Exception:
                        pass

                    # remove any fully-empty rows at the bottom of the top table
                    try:
                        def _is_row_empty(r):
                            try:
                                for c in range(self.tableWidget.columnCount()):
                                    itm = self.tableWidget.item(r, c)
                                    if itm is not None and itm.text().strip() != '':
                                        return False
                                return True
                            except Exception:
                                return False

                        # remove trailing empty rows
                        try:
                            while self.tableWidget.rowCount() > 0 and _is_row_empty(self.tableWidget.rowCount() - 1):
                                self.tableWidget.removeRow(self.tableWidget.rowCount() - 1)
                        except Exception:
                            pass
                    except Exception:
                        pass

                def _on_picked_item_changed(item):
                    if item is None or not getattr(self, 'pickedTable', None):
                        return
                    if item.column() != 0:
                        return
                    # when bottom checkbox is checked, show it then move back to top
                    if item.checkState() == QtCore.Qt.Checked:
                        try:
                            m = self.pickedTable.model()
                            r = item.row()
                            idx = m.index(r, 0)
                            m.setData(idx, QtCore.Qt.Checked, QtCore.Qt.CheckStateRole)
                            self.pickedTable.viewport().update()
                            QtCore.QTimer.singleShot(120, lambda rr=r: _move_picked_row_back(rr))
                        except Exception:
                            try:
                                _move_picked_row_back(item.row())
                            except Exception:
                                pass

                try:
                    self.pickedTable.itemChanged.connect(_on_picked_item_changed)
                except Exception:
                    pass

                def _on_picked_model_changed(topLeft, bottomRight, roles=None):
                    try:
                        model = topLeft.model()
                        for r in range(topLeft.row(), bottomRight.row() + 1):
                            idx = model.index(r, 0)
                            state = model.data(idx, QtCore.Qt.CheckStateRole)
                            if state == QtCore.Qt.Checked:
                                try:
                                    QtCore.QTimer.singleShot(120, lambda rr=r: _move_picked_row_back(rr))
                                except Exception:
                                    _move_picked_row_back(r)
                    except Exception:
                        pass

                try:
                    m = self.pickedTable.model()
                    m.dataChanged.connect(_on_picked_model_changed)
                except Exception:
                    pass

                def _on_picked_cell_clicked(row, col):
                    if col != 0:
                        return
                    def _check_and_move():
                        try:
                            m = self.pickedTable.model()
                            idx = m.index(row, 0)
                            cur = m.data(idx, QtCore.Qt.CheckStateRole)
                            new = QtCore.Qt.Unchecked if cur == QtCore.Qt.Checked else QtCore.Qt.Checked
                            m.setData(idx, new, QtCore.Qt.CheckStateRole)
                            self.pickedTable.viewport().update()
                            if new == QtCore.Qt.Checked:
                                QtCore.QTimer.singleShot(120, lambda rr=row: _move_picked_row_back(rr))
                        except Exception:
                            try:
                                itm = self.pickedTable.item(row, 0)
                                if itm is not None and itm.checkState() == QtCore.Qt.Checked:
                                    _move_picked_row_back(row)
                            except Exception:
                                pass
                    QtCore.QTimer.singleShot(40, _check_and_move)

                try:
                    self.pickedTable.cellClicked.connect(_on_picked_cell_clicked)
                except Exception:
                    pass

    def _toggle_rec(self):
        self.rec_on = not getattr(self, 'rec_on', False)
        # update icon to reflect state
        try:
            if getattr(self, 'recBtn', None) is not None:
                if self.rec_on and getattr(self, '_rec_icon_on', None) is not None:
                    self.recBtn.setIcon(self._rec_icon_on)
                elif not self.rec_on and getattr(self, '_rec_icon_off', None) is not None:
                    self.recBtn.setIcon(self._rec_icon_off)
        except Exception:
            pass
        # start/stop the rec timer and reset when starting
        try:
            if self.rec_on:
                self._rec_elapsed = 0
                if getattr(self, 'recDisplay', None) is not None:
                    try:
                        self.recDisplay.display('00:00:00')
                        # change color to indicate recording
                        try:
                            self.recDisplay.setStyleSheet('QLCDNumber { color: #d32f2f; background: transparent; }')
                        except Exception:
                            pass
                    except Exception:
                        pass
                if getattr(self, '_rec_update_timer', None) is not None:
                    self._rec_update_timer.start()
            else:
                if getattr(self, '_rec_update_timer', None) is not None:
                    self._rec_update_timer.stop()
                # revert color to stopped (gray)
                try:
                    if getattr(self, 'recDisplay', None) is not None:
                        self.recDisplay.setStyleSheet('QLCDNumber { color: #777777; background: transparent; }')
                except Exception:
                    pass
        except Exception:
            pass
        # no popup: keep REC toggle silent

    def _update_rec_time(self):
        try:
            self._rec_elapsed = getattr(self, '_rec_elapsed', 0) + 1
            h = self._rec_elapsed // 3600
            m = (self._rec_elapsed % 3600) // 60
            s = self._rec_elapsed % 60
            if getattr(self, 'recDisplay', None) is not None:
                try:
                    self.recDisplay.display(f"{h:02d}:{m:02d}:{s:02d}")
                except Exception:
                    pass
        except Exception:
            pass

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
