from PySide6 import QtWidgets, QtCore, QtUiTools, QtWebEngineWidgets, QtGui
import os
import traceback
import threading
import time
from TranscribeWorker import TranscribeWorker
from ApplicantDialog import ApplicantDialog
from FetchThread import FetchThread

UI_PATH = os.path.join(os.path.dirname(__file__), 'copilot_form.ui')

class CopilotFormUI(QtWidgets.QWidget):
    flushDone = QtCore.Signal(bool, str)
    def _flush_done_handler(self, ok: bool, mp3_path: str = None):
        try:
            try:
                print(f"INFO: _flush_done_handler invoked - ok={ok}, mp3_path={mp3_path}")
            except Exception:
                pass
            if getattr(self, 'flushBtn', None) is not None:
                try:
                    self.flushBtn.setEnabled(True)
                    if ok:
                        self.flushBtn.setText('完成')
                        if mp3_path:
                            try:
                                QtWidgets.QMessageBox.information(self, '輸出完成', f'已產生: {mp3_path}')
                            except Exception:
                                print('產生檔案:', mp3_path)
                    else:
                        self.flushBtn.setText('失敗')
                        try:
                            QtWidgets.QMessageBox.warning(self, '輸出失敗', '未能確認輸出檔案，請檢查 console 與 mp3/ 目錄')
                        except Exception:
                            print('Flush failed')
                    QtCore.QTimer.singleShot(1200, lambda: self.flushBtn.setText('輸出'))
                except Exception:
                    pass
        except Exception:
            pass

    def _flush_watchdog_fired(self):
        try:
            # only act if a flush was in progress
            if getattr(self, '_flush_in_progress', False):
                try:
                    print('WARN: flush watchdog fired; forcing reset')
                except Exception:
                    pass
                try:
                    self._flush_done_handler(False, None)
                except Exception:
                    pass
        except Exception:
            pass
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

        # make checkbox single-line height size
        self._checkbox_delegate = CenteredCheckBoxDelegate(self, size=20)
        self.aiTextEdit = self.findChild(QtWidgets.QTextEdit, 'aiTextEdit')
        self.timelineTextEdit = self.findChild(QtWidgets.QTextEdit, 'timelineTextEdit')
        self.extTextEdit = self.findChild(QtWidgets.QTextEdit, 'extTextEdit')
        # Create tab widget: first tab = 智慧摘要 (original group boxes), second tab = 即時對話內容 (STT output)
        try:
            timeline_gb = self.findChild(QtWidgets.QGroupBox, 'timelineGroupBox')
            ext_gb = self.findChild(QtWidgets.QGroupBox, 'extQGroupBox')
            # parent widget and layout where the group boxes currently live
            parent_widget = None
            parent_layout = None
            if timeline_gb is not None:
                parent_widget = timeline_gb.parentWidget()
            elif ext_gb is not None:
                parent_widget = ext_gb.parentWidget()
            if parent_widget is not None:
                parent_layout = parent_widget.layout()

            # create tabs
            self.rightTabs = QtWidgets.QTabWidget(parent_widget if parent_widget is not None else self)
            # summary tab
            self.summaryTab = QtWidgets.QWidget()
            self.summaryTabLayout = QtWidgets.QVBoxLayout(self.summaryTab)
            self.summaryTabLayout.setContentsMargins(0, 0, 0, 0)
            if timeline_gb is not None:
                try:
                    timeline_gb.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignTop)
                    try:
                        f = timeline_gb.font()
                        f.setPointSize(14)
                        timeline_gb.setFont(f)
                    except Exception:
                        pass
                except Exception:
                    pass
                self.summaryTabLayout.addWidget(timeline_gb)
                # place generate button between timeline and ext sections
                try:
                    gen_layout = QtWidgets.QHBoxLayout()
                    gen_spacer = QtWidgets.QSpacerItem(0, 0, QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Minimum)
                    gen_layout.addItem(gen_spacer)
                    if getattr(self, 'generateBtn', None) is not None:
                        gen_layout.addWidget(self.generateBtn)
                    # add a Flush button to trigger current recording flush (non-blocking)
                    try:
                        if getattr(self, 'flushBtn', None) is None:
                            self.flushBtn = QtWidgets.QPushButton(self)
                            self.flushBtn.setObjectName('flushBtn')
                            self.flushBtn.setText('輸出')
                            # compact styling will be applied by styles.qss if present
                            self.flushBtn.setMinimumSize(72, 28)
                        gen_layout.addWidget(self.flushBtn)
                        # connect click handler
                        def _on_flush_clicked():
                            try:
                                # try find flush function in this module first, then in azure_stt module
                                flush_fn = globals().get('_azure_flush_current_segment')
                                if not flush_fn:
                                    try:
                                        import azure_stt
                                        flush_fn = getattr(azure_stt, '_azure_flush_current_segment', None)
                                    except Exception:
                                        flush_fn = None
                                if not flush_fn:
                                    QtWidgets.QMessageBox.information(self, 'Info', '尚未啟動錄音或無 flush 功能')
                                    return
                                # run flush in background so UI doesn't block
                                def _worker():
                                    ok = False
                                    mp3_path = None
                                    start_ts = time.time()
                                    try:
                                        # log that worker started
                                        try:
                                            print(f"INFO: flush worker started at {start_ts}")
                                        except Exception:
                                            pass

                                        # debug: print where flush_fn came from
                                        try:
                                            print(f"DEBUG: flush_fn = {flush_fn} (module={getattr(flush_fn, '__module__', None)})")
                                        except Exception:
                                            pass

                                        # prefer calling blocking form with a short timeout so recorder has time to write file
                                        res = None
                                        try:
                                            try:
                                                res = flush_fn(5.0)
                                            except TypeError:
                                                # maybe signature is flush_fn(wait=True/False) or flush_fn() without args
                                                try:
                                                    res = flush_fn(True)
                                                except TypeError:
                                                    try:
                                                        res = flush_fn()
                                                    except Exception:
                                                        res = None
                                        except Exception as e:
                                            print('flush_fn call error', e)
                                            res = None

                                        if isinstance(res, threading.Event):
                                            try:
                                                ok = res.wait(10)
                                            except Exception:
                                                ok = False
                                        elif isinstance(res, bool):
                                            ok = res
                                        elif res is None:
                                            # unknown return; assume success and wait briefly for file to appear
                                            ok = True
                                        elif isinstance(res, str):
                                            # flush helper returned a path directly
                                            mp3_path = res
                                            ok = True
                                        else:
                                            ok = True

                                        # if OK, attempt to find new mp3 in mp3/ dir created after start_ts
                                        try:
                                            mp3_dir = os.path.join(os.path.dirname(__file__), 'mp3')
                                            if os.path.isdir(mp3_dir):
                                                cand = []
                                                for fn in os.listdir(mp3_dir):
                                                    if fn.lower().endswith('.mp3') or fn.lower().endswith('.wav'):
                                                        p = os.path.join(mp3_dir, fn)
                                                        try:
                                                            m = os.path.getmtime(p)
                                                            if m >= start_ts - 2:
                                                                cand.append((m, p))
                                                        except Exception:
                                                            pass
                                                if cand:
                                                    cand.sort(reverse=True)
                                                    mp3_path = cand[0][1]
                                        except Exception:
                                            mp3_path = None
                                    except Exception as e:
                                        print('flush worker exception', e)
                                    finally:
                                        # always notify main thread with result and path so button resets
                                        try:
                                            # if we found a file, consider it success even if ok==False
                                            try:
                                                if not ok and mp3_path:
                                                    ok = True
                                            except Exception:
                                                pass
                                            # attempt to emit signal (best-effort), then ALWAYS schedule class handler
                                            try:
                                                try:
                                                    self.flushDone.emit(ok, mp3_path)
                                                except Exception:
                                                    pass
                                                # ensure main-thread handler always runs to reset UI
                                                try:
                                                    QtCore.QTimer.singleShot(0, lambda ok=ok, mp3_path=mp3_path: self._flush_done_handler(ok, mp3_path))
                                                except Exception:
                                                    pass
                                            except Exception:
                                                pass
                                        except Exception:
                                            pass


                                def _on_flush_done(ok: bool, mp3_path: str = None):
                                    try:
                                        try:
                                            print(f"INFO: _on_flush_done invoked - ok={ok}, mp3_path={mp3_path}")
                                        except Exception:
                                            pass
                                        self.flushBtn.setEnabled(True)
                                        if ok:
                                            self.flushBtn.setText('完成')
                                            if mp3_path:
                                                try:
                                                    QtWidgets.QMessageBox.information(self, '輸出完成', f'已產生: {mp3_path}')
                                                except Exception:
                                                    print('產生檔案:', mp3_path)
                                        else:
                                            self.flushBtn.setText('失敗')
                                            try:
                                                QtWidgets.QMessageBox.warning(self, '輸出失敗', '未能確認輸出檔案，請檢查 console 與 mp3/ 目錄')
                                            except Exception:
                                                print('Flush failed')
                                        QtCore.QTimer.singleShot(1200, lambda: self.flushBtn.setText('輸出'))
                                    except Exception:
                                        pass
                                # keep a persistent reference to the handler on the instance (use class-level handler)
                                try:
                                    self._tmp_flush_done_handler = self._flush_done_handler
                                except Exception:
                                    pass
                                # connect signal so handler runs on main thread
                                    try:
                                        # connect to class-level handler (preferred) to satisfy UniqueConnection requirement
                                        try:
                                            self.flushDone.connect(self._flush_done_handler, QtCore.Qt.ConnectionType.UniqueConnection)
                                        except TypeError:
                                            try:
                                                self.flushDone.connect(self._flush_done_handler)
                                            except Exception:
                                                pass
                                    except Exception:
                                        pass

                                # start worker (log click)
                                try:
                                    print(f"INFO: flush button pressed at {time.time()}")
                                except Exception:
                                    pass
                                self.flushBtn.setEnabled(False)
                                self.flushBtn.setText('輸出中...')
                                t = threading.Thread(target=_worker, daemon=True)
                                t.start()
                            except Exception as e:
                                print('flush click error', e)

                        try:
                            self.flushBtn.clicked.connect(_on_flush_clicked)
                        except Exception:
                            pass
                    except Exception:
                        pass
                    self.summaryTabLayout.addLayout(gen_layout)
                except Exception:
                    pass
            if ext_gb is not None:
                try:
                    ext_gb.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignTop)
                    try:
                        f2 = ext_gb.font()
                        f2.setPointSize(16)
                        ext_gb.setFont(f2)
                    except Exception:
                        pass
                except Exception:
                    pass
                self.summaryTabLayout.addWidget(ext_gb)
            # stt tab
            self.sttTab = QtWidgets.QWidget()
            self.sttTabLayout = QtWidgets.QVBoxLayout(self.sttTab)
            self.sttTabLayout.setContentsMargins(0, 0, 0, 0)
            self.sttTextEdit = QtWidgets.QTextEdit(self.sttTab)
            self.sttTextEdit.setObjectName('sttTextEdit')
            try:
                f = self.sttTextEdit.font()
                f.setPointSize(12)
                self.sttTextEdit.setFont(f)
            except Exception:
                pass
            self.sttTabLayout.addWidget(self.sttTextEdit)

            self.rightTabs.addTab(self.summaryTab, '智慧摘要')
            self.rightTabs.addTab(self.sttTab, '即時對話內容')

            # AI 對話內容 tab (新增)
            try:
                self.aiDialogTab = QtWidgets.QWidget()
                self.aiDialogTabLayout = QtWidgets.QVBoxLayout(self.aiDialogTab)
                self.aiDialogTabLayout.setContentsMargins(0, 0, 0, 0)
                self.aiDialogTextEdit = QtWidgets.QTextEdit(self.aiDialogTab)
                self.aiDialogTextEdit.setObjectName('aiDialogTextEdit')
                try:
                    f3 = self.aiDialogTextEdit.font()
                    f3.setPointSize(12)
                    self.aiDialogTextEdit.setFont(f3)
                except Exception:
                    pass
                self.aiDialogTabLayout.addWidget(self.aiDialogTextEdit)
                self.rightTabs.addTab(self.aiDialogTab, 'AI對話內容')
            except Exception:
                pass

            # set tab title font size to 16
            try:
                tab_bar = self.rightTabs.tabBar()
                tab_font = tab_bar.font()
                tab_font.setPointSize(18)
                tab_bar.setFont(tab_font)
            except Exception:
                pass

            # insert tab widget into the original parent layout (replace position of timeline_gb if possible)
            if parent_layout is not None:
                insert_index = None
                for i in range(parent_layout.count()):
                    it = parent_layout.itemAt(i)
                    try:
                        w = it.widget()
                    except Exception:
                        w = None
                    if w is timeline_gb or w is ext_gb:
                        insert_index = i
                        break
                if insert_index is None:
                    parent_layout.addWidget(self.rightTabs)
                else:
                    parent_layout.insertWidget(insert_index, self.rightTabs)
        except Exception:
            pass
        # transcription worker state (set `self.azure_transcriber` externally)
        self._transcribe_thread = None
        self._transcribe_worker = None
        self.azure_transcriber = None
        # per-question transcription accumulator and periodic summary timer
        self._rec_question_acc = {}
        self._summary_timer = None
        # incremental id for questions so accumulators follow items when moved
        self._next_question_id = 1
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
                # color moved to styles.qss (QLabel#scoreValueLabel)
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
                # default (stopped) color: gray (defined in styles.qss)
                try:
                    # use property to indicate recording state for QSS rules
                    self.recDisplay.setProperty('recording', False)
                    try:
                        st = self.recDisplay.style()
                        st.unpolish(self.recDisplay)
                        st.polish(self.recDisplay)
                    except Exception:
                        pass
                except Exception:
                    pass
        except Exception:
            pass

        # Create an independent PASS/REJECT panel (do NOT insert into original parent)
        try:
            pr_panel = QtWidgets.QGroupBox(self)
            pr_panel.setObjectName('passRejectPanel')
            pr_panel.setTitle('')
            pr_layout = QtWidgets.QHBoxLayout(pr_panel)
            pr_layout.setContentsMargins(6, 6, 6, 6)
            pr_layout.setSpacing(8)
            if getattr(self, 'passBtn', None) is not None:
                try:
                    self.passBtn.setParent(pr_panel)
                    pr_layout.addWidget(self.passBtn)
                except Exception:
                    pass
            if getattr(self, 'rejectBtn', None) is not None:
                try:
                    self.rejectBtn.setParent(pr_panel)
                    pr_layout.addWidget(self.rejectBtn)
                except Exception:
                    pass
            # add a Select Applicant button to open modal for choosing applicants
            try:
                self.selectApplicantBtn = QtWidgets.QPushButton('選擇應徵者', pr_panel)
                self.selectApplicantBtn.setObjectName('selectApplicantBtn')
                sbf = self.selectApplicantBtn.font(); sbf.setPointSize(12); self.selectApplicantBtn.setFont(sbf)
                # styling moved to styles.qss (QPushButton#selectApplicantBtn)
                pr_layout.addWidget(self.selectApplicantBtn)
            except Exception:
                self.selectApplicantBtn = None
                # pr_panel styling moved to styles.qss (QGroupBox#passRejectPanel)

            # place the new panel into the topBarWidget layout if available, otherwise attach to the main layout
            try:
                top = self.findChild(QtWidgets.QWidget, 'topBarWidget')
                if top is not None and top.layout() is not None:
                    top.layout().addWidget(pr_panel)
                else:
                    # place at the left of this widget's top-level layout
                    try:
                        lay = self.layout()
                        if lay is not None:
                            lay.insertWidget(0, pr_panel)
                    except Exception:
                        pass
            except Exception:
                pass
            # keep reference
            self._pass_reject_panel = pr_panel
        except Exception:
            pass

        # enforce larger button sizes if UI didn't set them
        try:
            def _make_action_icon(color, diameter=20, symbol='check'):
                pix = QtGui.QPixmap(diameter, diameter)
                pix.fill(QtCore.Qt.transparent)
                p = QtGui.QPainter(pix)
                p.setRenderHint(QtGui.QPainter.Antialiasing)
                brush = QtGui.QBrush(QtGui.QColor(color))
                p.setBrush(brush)
                pen = QtGui.QPen(QtGui.QColor('#222222'))
                pen.setWidth(1)
                p.setPen(pen)
                rect = QtCore.QRect(1, 1, max(1, diameter - 2), max(1, diameter - 2))
                try:
                    p.drawRoundedRect(rect, 4, 4)
                except Exception:
                    p.drawRect(rect)
                pen2 = QtGui.QPen(QtGui.QColor('#ffffff'))
                pen2.setWidth(max(1, diameter // 8))
                pen2.setCapStyle(QtCore.Qt.RoundCap)
                pen2.setJoinStyle(QtCore.Qt.RoundJoin)
                p.setPen(pen2)
                if symbol == 'check':
                    path = QtGui.QPainterPath()
                    path.moveTo(diameter * 0.22, diameter * 0.52)
                    path.lineTo(diameter * 0.45, diameter * 0.75)
                    path.lineTo(diameter * 0.82, diameter * 0.28)
                    p.drawPath(path)
                elif symbol == 'plus':
                    cx = diameter / 2
                    cy = diameter / 2
                    length = diameter * 0.32
                    try:
                        p.drawLine(cx - length, cy, cx + length, cy)
                        p.drawLine(cx, cy - length, cx, cy + length)
                    except Exception:
                        pass
                elif symbol == 'play':
                    try:
                        path = QtGui.QPainterPath()
                        path.moveTo(diameter * 0.30, diameter * 0.20)
                        path.lineTo(diameter * 0.30, diameter * 0.80)
                        path.lineTo(diameter * 0.78, diameter * 0.50)
                        path.closeSubpath()
                        p.drawPath(path)
                    except Exception:
                        pass
                else:
                    try:
                        p.drawLine(diameter * 0.25, diameter * 0.25, diameter * 0.75, diameter * 0.75)
                        p.drawLine(diameter * 0.75, diameter * 0.25, diameter * 0.25, diameter * 0.75)
                    except Exception:
                        pass
                p.end()
                return QtGui.QIcon(pix)

            if self.passBtn:
                self.passBtn.setMinimumSize(110, 52)
                f = self.passBtn.font(); f.setPointSize(12); self.passBtn.setFont(f)
                try:
                    self._pass_icon = _make_action_icon('#2e7d32', 36, 'check')
                    # pad icon pixmap to make icon-text gap reliable across styles
                    try:
                        orig_pm = self._pass_icon.pixmap(36, 36)
                        pad = 16
                        new_pm = QtGui.QPixmap(orig_pm.width() + pad, orig_pm.height())
                        new_pm.fill(QtCore.Qt.transparent)
                        painter = QtGui.QPainter(new_pm)
                        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                        painter.drawPixmap(0, 0, orig_pm)
                        painter.end()
                        self.passBtn.setIcon(QtGui.QIcon(new_pm))
                        self.passBtn.setIconSize(QtCore.QSize(orig_pm.width(), orig_pm.height()))
                    except Exception:
                        self.passBtn.setIcon(self._pass_icon)
                        self.passBtn.setIconSize(QtCore.QSize(36, 36))
                    # passBtn styling moved to styles.qss (QPushButton#passBtn)
                except Exception:
                    pass
            if self.rejectBtn:
                self.rejectBtn.setMinimumSize(110, 52)
                f = self.rejectBtn.font(); f.setPointSize(12); self.rejectBtn.setFont(f)
                try:
                    self._reject_icon = _make_action_icon('#d32f2f', 48, 'x')
                    try:
                        orig_pm = self._reject_icon.pixmap(36, 36)
                        pad = 16
                        new_pm = QtGui.QPixmap(orig_pm.width() + pad, orig_pm.height())
                        new_pm.fill(QtCore.Qt.transparent)
                        painter = QtGui.QPainter(new_pm)
                        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                        painter.drawPixmap(0, 0, orig_pm)
                        painter.end()
                        self.rejectBtn.setIcon(QtGui.QIcon(new_pm))
                        self.rejectBtn.setIconSize(QtCore.QSize(orig_pm.width(), orig_pm.height()))
                    except Exception:
                        self.rejectBtn.setIcon(self._reject_icon)
                        self.rejectBtn.setIconSize(QtCore.QSize(48, 48))
                    # rejectBtn styling moved to styles.qss (QPushButton#rejectBtn)
                except Exception:
                    pass
            if self.recBtn:
                self.recBtn.setMinimumSize(110, 52)
                f = self.recBtn.font(); f.setPointSize(12); self.recBtn.setFont(f)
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
                        try:
                            p.drawEllipse(margin, margin, diameter - margin * 2, diameter - margin * 2)
                        except Exception:
                            p.drawRect(margin, margin, diameter - margin * 2, diameter - margin * 2)
                        p.end()
                        return QtGui.QIcon(pix)

                    self._rec_icon_on = _make_circle_icon('#d32f2f', 36)
                    self._rec_icon_off = _make_circle_icon('#777777', 36)
                    try:
                        # create padded versions so on/off icons have identical visual footprint
                        pad = 16
                        pm_on = self._rec_icon_on.pixmap(36, 36)
                        pm_off = self._rec_icon_off.pixmap(36, 36)
                        new_on = QtGui.QPixmap(pm_on.width() + pad, pm_on.height())
                        new_off = QtGui.QPixmap(pm_off.width() + pad, pm_off.height())
                        new_on.fill(QtCore.Qt.transparent)
                        new_off.fill(QtCore.Qt.transparent)
                        painter = QtGui.QPainter(new_on)
                        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                        painter.drawPixmap(0, 0, pm_on)
                        painter.end()
                        painter2 = QtGui.QPainter(new_off)
                        painter2.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                        painter2.drawPixmap(0, 0, pm_off)
                        painter2.end()
                        self._rec_icon_on = QtGui.QIcon(new_on)
                        self._rec_icon_off = QtGui.QIcon(new_off)
                        self.recBtn.setIcon(self._rec_icon_off)
                        self.recBtn.setIconSize(QtCore.QSize(pm_off.width(), pm_off.height()))
                    except Exception:
                        self.recBtn.setIcon(self._rec_icon_off)
                        self.recBtn.setIconSize(QtCore.QSize(36, 36))
                    # neutral background for REC; visual state primarily via icon and recDisplay color
                    # recBtn styling moved to styles.qss (QPushButton#recBtn)
                except Exception:
                    self._rec_icon_on = None
                    self._rec_icon_off = None
            if self.generateBtn:
                self.generateBtn.setMinimumSize(94, 28)
                fg = self.generateBtn.font(); fg.setPointSize(10); self.generateBtn.setFont(fg)
                try:
                    self._gen_icon = _make_action_icon('#1565c0', 36, 'plus')
                    # create a padded pixmap so icon-text gap is visible across platforms
                    try:
                        orig_pm = self._gen_icon.pixmap(36, 36)
                        pad = 16
                        new_pm = QtGui.QPixmap(orig_pm.width() + pad, orig_pm.height())
                        new_pm.fill(QtCore.Qt.transparent)
                        painter = QtGui.QPainter(new_pm)
                        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                        painter.drawPixmap(0, 0, orig_pm)
                        painter.end()
                        self.generateBtn.setIcon(QtGui.QIcon(new_pm))
                        self.generateBtn.setIconSize(QtCore.QSize(orig_pm.width(), orig_pm.height()))
                    except Exception:
                        self.generateBtn.setIcon(self._gen_icon)
                        self.generateBtn.setIconSize(QtCore.QSize(20, 20))
                    # button style
                    # generateBtn styling moved to styles.qss (QPushButton#generateBtn)
                except Exception:
                    pass
        except Exception:
            pass

        # find embedded web view (left column)
        try:
            self.webView = self.findChild(QtWebEngineWidgets.QWebEngineView, 'webView')
        except Exception:
            self.webView = None

        # if present, load a default URL (modify as needed)
        if self.webView:
                # default to blank page; will load applicant view when one is selected
                try:
                    self.webView.setUrl(QtCore.QUrl('about:blank'))
                except Exception:
                    try:
                        self.webView.setHtml('<html><body></body></html>')
                    except Exception:
                        pass

        # adjust table header so the last column (題目) stretches to fill remaining space
        if self.tableWidget:
            header = self.tableWidget.horizontalHeader()
            header.setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
            header.resizeSection(0, 60)
            header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
            # ensure we have a "內容" column as the last column (index 3)
            try:
                cur_cols = self.tableWidget.columnCount()
            except Exception:
                cur_cols = 0
            try:
                if cur_cols < 4:
                    # collect existing header labels and append '內容'
                    labels = []
                    for i in range(cur_cols):
                        hi = self.tableWidget.horizontalHeaderItem(i)
                        labels.append(hi.text() if hi is not None else '')
                    labels.append('內容')
                    self.tableWidget.setColumnCount(len(labels))
                    self.tableWidget.setHorizontalHeaderLabels(labels)
                    cur_cols = len(labels)
            except Exception:
                pass

            # column 2 = 題目 stretch, column 3 = 內容 fixed small button column
            try:
                header.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
            except Exception:
                pass
            try:
                header.setSectionResizeMode(3, QtWidgets.QHeaderView.Fixed)
                try:
                    header.resizeSection(3, 100)
                except Exception:
                    pass
                try:
                    # ensure column width set on the widget too
                    self.tableWidget.setColumnWidth(3, 100)
                except Exception:
                    pass
            except Exception:
                pass
            try:
                # ensure only the '題目' column stretches; do NOT stretch the last column
                header.setStretchLastSection(False)
            except Exception:
                pass
            # make table header labels more prominent
                try:
                    hf = header.font()
                    hf.setPointSize(16)
                    header.setFont(hf)
                    # header background moved to styles.qss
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
                def _make_circle_icon(color, diameter=32):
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

                self._rec_icon_on = _make_circle_icon('#d32f2f', 36)
                self._rec_icon_off = _make_circle_icon('#777777', 36)
                try:
                    pad = 16
                    pm_on = self._rec_icon_on.pixmap(36, 36)
                    pm_off = self._rec_icon_off.pixmap(36, 36)
                    new_on = QtGui.QPixmap(pm_on.width() + pad, pm_on.height())
                    new_off = QtGui.QPixmap(pm_off.width() + pad, pm_off.height())
                    new_on.fill(QtCore.Qt.transparent)
                    new_off.fill(QtCore.Qt.transparent)
                    painter = QtGui.QPainter(new_on)
                    painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                    painter.drawPixmap(0, 0, pm_on)
                    painter.end()
                    painter2 = QtGui.QPainter(new_off)
                    painter2.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                    painter2.drawPixmap(0, 0, pm_off)
                    painter2.end()
                    self._rec_icon_on = QtGui.QIcon(new_on)
                    self._rec_icon_off = QtGui.QIcon(new_off)
                    self.recBtn.setIcon(self._rec_icon_off)
                    self.recBtn.setIconSize(QtCore.QSize(pm_off.width(), pm_off.height()))
                except Exception:
                    self.recBtn.setIcon(self._rec_icon_off)
                    self.recBtn.setIconSize(QtCore.QSize(36, 36))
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
        if getattr(self, 'selectApplicantBtn', None):
            try:
                self.selectApplicantBtn.clicked.connect(lambda: open_applicant_dialog(self))
            except Exception:
                pass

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
                # assign a stable question id so accumulators follow the item when moved
                try:
                    qid = getattr(self, '_next_question_id', 1)
                    item0.setData(QtCore.Qt.UserRole, qid)
                    try:
                        self._next_question_id = qid + 1
                    except Exception:
                        self._next_question_id = qid + 1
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
                # add content button in new "內容" column (index 3)
                try:
                    from functools import partial
                    btn = QtWidgets.QPushButton('內容')
                    btn.setObjectName(f'contentBtn_top_{r}')
                    btn.setFixedWidth(84)
                    btn.clicked.connect(partial(self._show_question_content_by_widget, self.tableWidget, btn))
                    self.tableWidget.setCellWidget(r, 3, btn)
                except Exception:
                    pass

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
                    preferred_col_w = max(72, getattr(self._checkbox_delegate, '_size', 20) + 24)
                    self.tableWidget.setColumnWidth(0, preferred_col_w)
                except Exception:
                    self.tableWidget.setColumnWidth(0, 72)
                # ensure row height is at least checkbox size + padding so checkbox won't overflow
                try:
                    vh = self.tableWidget.verticalHeader()
                    cur = vh.defaultSectionSize()
                    min_row_h = max(cur, getattr(self._checkbox_delegate, '_size', 20) + 20)
                    try:
                        vh.setDefaultSectionSize(min_row_h)
                    except Exception:
                        pass
                    # apply to current rows as well
                    for r in range(self.tableWidget.rowCount()):
                        try:
                            if self.tableWidget.rowHeight(r) < min_row_h:
                                self.tableWidget.setRowHeight(r, min_row_h)
                        except Exception:
                            pass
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
                    # match number of columns to the top table (including 新增的「內容」欄)
                    try:
                        ncols = self.tableWidget.columnCount() if getattr(self, 'tableWidget', None) is not None else 4
                    except Exception:
                        ncols = 4
                    self.pickedTable.setColumnCount(ncols)
                    try:
                        headers = [self.tableWidget.horizontalHeaderItem(i).text() if self.tableWidget.horizontalHeaderItem(i) is not None else '' for i in range(ncols)]
                        self.pickedTable.setHorizontalHeaderLabels(headers)
                    except Exception:
                        pass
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
                        ph.resizeSection(0, getattr(self._checkbox_delegate, '_size', 20) + 24)
                        ph.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
                        ph.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
                        try:
                            ph.setSectionResizeMode(3, QtWidgets.QHeaderView.Fixed)
                            ph.resizeSection(3, 100)
                            try:
                                self.pickedTable.setColumnWidth(3, 100)
                            except Exception:
                                pass
                        except Exception:
                            pass
                        try:
                            # match header font and background to the top table
                            phf = ph.font()
                            phf.setPointSize(16)
                            ph.setFont(phf)
                            # header background moved to styles.qss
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
                                    # keep picked table row height consistent with checkbox delegate
                                    try:
                                        vh2 = self.pickedTable.verticalHeader()
                                        dsize = None
                                        try:
                                            dsize = getattr(self._checkbox_delegate, '_size', None)
                                        except Exception:
                                            dsize = None
                                        if not dsize:
                                            dsize = 20
                                        minh = max(vh2.defaultSectionSize(), dsize + 20)
                                        try:
                                            vh2.setDefaultSectionSize(minh)
                                        except Exception:
                                            pass
                                        try:
                                            self.pickedTable.setRowHeight(r2, minh)
                                        except Exception:
                                            pass
                                    except Exception:
                                        pass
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
                                    # add content button for picked row (col 3)
                                    try:
                                        from functools import partial
                                        btn_p = QtWidgets.QPushButton('內容')
                                        btn_p.setObjectName(f'contentBtn_picked_{r2}')
                                        btn_p.setFixedWidth(84)
                                        btn_p.clicked.connect(partial(self._show_question_content_by_widget, self.pickedTable, btn_p))
                                        self.pickedTable.setCellWidget(r2, 3, btn_p)
                                    except Exception:
                                        pass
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
                pref_w = max(72, getattr(self._checkbox_delegate, '_size', 20) + 24)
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
                    # add content button on restored top-row (col 3)
                    try:
                        from functools import partial
                        btn_top = QtWidgets.QPushButton('內容')
                        btn_top.setFixedWidth(84)
                        btn_top.clicked.connect(partial(self._show_question_content_by_widget, self.tableWidget, btn_top))
                        self.tableWidget.setCellWidget(insert_at, 3, btn_top)
                    except Exception:
                        pass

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
        """
        按下REC按鈕時的處理
        """

        # 用來記錄目前錄音狀態的Flag
        self.rec_on = not getattr(self, 'rec_on', False)

        # 依據rec_on的狀態進行UI顯示處理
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
                            # indicate recording via property used by styles.qss
                            try:
                                self.recDisplay.setProperty('recording', True)
                                st = self.recDisplay.style()
                                try:
                                    st.unpolish(self.recDisplay)
                                    st.polish(self.recDisplay)
                                except Exception:
                                    pass
                            except Exception:
                                pass
                        except Exception:
                            pass
                if getattr(self, '_rec_update_timer', None) is not None:
                    self._rec_update_timer.start()

                # initialize scoring display to 0 when recording starts
                try:
                    if getattr(self, 'scoreValueLabel', None) is not None:
                        try:
                            self.scoreValueLabel.setText('0')
                        except Exception:
                            try:
                                self.scoreValueLabel.setText(str(0))
                            except Exception:
                                pass
                except Exception:
                    pass

                # start transcription in background thread
                try:
                    at = getattr(self, 'azure_transcriber', None)
                    if at is None:
                        QtWidgets.QMessageBox.warning(self, 'No Transcriber', 'Azure transcriber not configured.')
                        # revert state
                        self.rec_on = False
                        if getattr(self, '_rec_update_timer', None) is not None:
                            self._rec_update_timer.stop()
                        try:
                            if getattr(self, '_rec_icon_off', None) is not None:
                                self.recBtn.setIcon(self._rec_icon_off)
                        except Exception:
                            pass
                    else:
                        # 如果沒有建立過轉錄執行緒，則建立一個新的
                        if getattr(self, '_transcribe_thread', None) is None:
                            self._transcribe_worker = TranscribeWorker(at)
                            self._transcribe_thread = QtCore.QThread(self)
                            self._transcribe_worker.moveToThread(self._transcribe_thread)
                            self._transcribe_thread.started.connect(self._transcribe_worker.run)
                            # connect to UI update slot
                            try:
                                self._transcribe_worker.transcribed.connect(self._on_transcribed_text)
                            except Exception:
                                pass

                            # ensure summary timer exists (will be started when recording starts)
                            try:
                                if getattr(self, '_summary_timer', None) is None:
                                    self._summary_timer = QtCore.QTimer(self)
                                    self._summary_timer.setInterval(60 * 1000)  # 1 minute
                                    self._summary_timer.setSingleShot(False)
                                    try:
                                        self._summary_timer.timeout.connect(self._flush_current_question_summary)
                                    except Exception:
                                        pass
                            except Exception:
                                pass

                            def _on_finished():
                                try:
                                    self._transcribe_thread.quit()
                                except Exception:
                                    pass
                                try:
                                    self._transcribe_thread.wait(2000)
                                except Exception:
                                    pass
                                self._transcribe_worker = None
                                self._transcribe_thread = None

                            try:
                                self._transcribe_worker.finished.connect(_on_finished)
                            except Exception:
                                pass
                            self._transcribe_thread.start()
                            # start summary timer when transcription thread starts
                            try:
                                if getattr(self, '_summary_timer', None) is not None:
                                    try:
                                        self._summary_timer.start()
                                    except Exception:
                                        pass
                            except Exception:
                                pass
                except Exception:
                    traceback.print_exc()
            else:
                if getattr(self, '_rec_update_timer', None) is not None:
                    self._rec_update_timer.stop()
                # revert color to stopped (gray)
                try:
                    if getattr(self, 'recDisplay', None) is not None:
                        try:
                            self.recDisplay.setProperty('recording', False)
                            st = self.recDisplay.style()
                            try:
                                st.unpolish(self.recDisplay)
                                st.polish(self.recDisplay)
                            except Exception:
                                pass
                        except Exception:
                            pass
                except Exception:
                    pass

                # stop transcription worker if exists
                try:
                    if getattr(self, '_transcribe_worker', None) is not None:
                        try:
                            self._transcribe_worker.stop()
                        except Exception:
                            pass
                    # stop summary timer when recording stops
                    try:
                        if getattr(self, '_summary_timer', None) is not None:
                            try:
                                self._summary_timer.stop()
                            except Exception:
                                pass
                    except Exception:
                        pass
                    if getattr(self, '_transcribe_thread', None) is not None:
                        try:
                            self._transcribe_thread.quit()
                            self._transcribe_thread.wait(2000)
                        except Exception:
                            pass
                    self._transcribe_worker = None
                    self._transcribe_thread = None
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

    def _on_transcribed_text(self, text: str):
        try:
            # Accumulate transcription for the current topmost question and also append to visible STT area
            # determine topmost question index (use row 0 as current topmost)
            top_idx = 0
            try:
                # if table exists and has rows, use first non-empty row index as top
                if getattr(self, 'tableWidget', None) is not None and self.tableWidget.rowCount() > 0:
                    top_idx = 0
            except Exception:
                top_idx = 0

            try:
                # find qid for current topmost question (checkbox in column 0)
                qid = None
                try:
                    if getattr(self, 'tableWidget', None) is not None and self.tableWidget.rowCount() > 0:
                        it = self.tableWidget.item(0, 0)
                        if it is not None:
                            qid = it.data(QtCore.Qt.UserRole)
                except Exception:
                    qid = None
                if qid is None:
                    qkey = '__top'
                else:
                    qkey = f'q{qid}'
                acc = self._rec_question_acc.get(qkey, '')
                acc = (acc + ' ' + text).strip() if acc else text
                self._rec_question_acc[qkey] = acc
            except Exception:
                pass

            # Also append live STT to the realtime display areas (preserve existing behavior)
            if getattr(self, 'sttTextEdit', None) is not None:
                try:
                    self.sttTextEdit.append(text)
                except Exception:
                    pass
            elif getattr(self, 'timelineTextEdit', None) is not None:
                try:
                    self.timelineTextEdit.append(text)
                except Exception:
                    pass
            elif getattr(self, 'aiTextEdit', None) is not None:
                try:
                    self.aiTextEdit.append(text)
                except Exception:
                    pass
        except Exception:
            pass

    def _flush_current_question_summary(self):
        try:
            # choose target summary widget: prefer timelineTextEdit, then aiTextEdit, then sttTextEdit
            # force display into the main '智慧摘要' area (timelineTextEdit) if present
            target = getattr(self, 'timelineTextEdit', None) or getattr(self, 'aiTextEdit', None) or getattr(self, 'sttTextEdit', None)
            if target is None:
                return
            # pick topmost question index
            # determine qid key for the topmost question
            qkey = '__top'
            try:
                if getattr(self, 'tableWidget', None) is not None and self.tableWidget.rowCount() > 0:
                    it = self.tableWidget.item(0, 0)
                    if it is not None:
                        qid = it.data(QtCore.Qt.UserRole)
                        if qid is not None:
                            qkey = f'q{qid}'
            except Exception:
                qkey = '__top'

            txt = self._rec_question_acc.get(qkey, '')
            if txt is None:
                txt = ''
            try:
                # replace summary content with accumulated text
                target.setPlainText(txt)
            except Exception:
                try:
                    target.setText(txt)
                except Exception:
                    pass
        except Exception:
            pass

    def _show_question_content_by_widget(self, table: QtWidgets.QTableWidget, btn: QtWidgets.QPushButton):
        try:
            # find the row that contains this button
            row = None
            for r in range(table.rowCount()):
                try:
                    if table.cellWidget(r, 3) is btn:
                        row = r
                        break
                except Exception:
                    pass
            if row is None:
                # fallback: try find by objectName
                for r in range(table.rowCount()):
                    try:
                        w = table.cellWidget(r, 3)
                        if w is btn:
                            row = r
                            break
                    except Exception:
                        pass

            qid = None
            try:
                it = table.item(row, 0) if row is not None else None
                if it is not None:
                    qid = it.data(QtCore.Qt.UserRole)
            except Exception:
                qid = None
            if qid is None:
                qkey = '__top'
            else:
                qkey = f'q{qid}'
            txt = self._rec_question_acc.get(qkey, '') or ''

            # show in a dialog with a read-only text edit
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle('問題內容')
            dlg.resize(640, 420)
            lo = QtWidgets.QVBoxLayout(dlg)
            te = QtWidgets.QTextEdit(dlg)
            te.setReadOnly(True)
            try:
                te.setPlainText(txt)
            except Exception:
                te.setText(txt)
            lo.addWidget(te)
            btns = QtWidgets.QHBoxLayout()
            btns.addStretch(1)
            ok = QtWidgets.QPushButton('關閉', dlg)
            ok.clicked.connect(dlg.accept)
            btns.addWidget(ok)
            lo.addLayout(btns)
            dlg.exec()
        except Exception:
            try:
                QtWidgets.QMessageBox.information(self, '內容', self._rec_question_acc.get('__top', '') or '')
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

def open_applicant_dialog(parent):
    dlg = ApplicantDialog(parent)
    th = FetchThread()

    def on_result(data):
        try:
            if isinstance(data, dict):
                for k in ('items', 'data', 'results', 'applicants'):
                    if k in data and isinstance(data[k], list):
                        data = data[k]
                        break
                else:
                    data = [data]
            if not isinstance(data, list):
                data = list(data) if data is not None else []
        except Exception:
            pass
        try:
            dlg.populate(data)
        except Exception:
            pass

    def on_error(msg):
        try:
            QtWidgets.QMessageBox.warning(parent, '錯誤', f'取得應徵者資料失敗: {msg}')
        except Exception:
            pass

    th.result.connect(on_result)
    th.error.connect(on_error)
    th.start()
    if dlg.exec() == QtWidgets.QDialog.Accepted:
        sel = getattr(dlg, 'selected_applicant_id', None)
        if not sel:
            return None

        # store selection on parent and print
        try:
            try:
                setattr(parent, 'selected_applicant_id', sel)
            except Exception:
                pass
            print(f'選取 applicant_id: {sel}')
        except Exception:
            pass

        # load applicant view if possible
        try:
            import os
            base = os.environ.get('HRMIS_API_URL')
            if base and getattr(parent, 'webView', None) is not None:
                url = base.rstrip('/') + f'/applicant_view/{sel}'
                try:
                    parent.webView.setUrl(QtCore.QUrl(url))
                except Exception:
                    try:
                        parent.webView.setHtml(f'<html><body><a href="{url}">{url}</a></body></html>')
                    except Exception:
                        pass
        except Exception:
            pass

        # determine resume_id from dialog and fetch suggested questions
        resume_id = None
        try:
            for r in range(dlg.table.rowCount()):
                it = dlg.table.item(r, 0)
                if it is not None and it.checkState() == QtCore.Qt.Checked:
                    resume_id = it.data(QtCore.Qt.UserRole + 1)
                    break
        except Exception:
            resume_id = None

        if resume_id:
            try:
                import json, urllib.request, os
                base = os.environ.get('HRMIS_API_URL')
                qurl = base.rstrip('/') + f'/api/interview_questions?resume_id={resume_id}'
                try:
                    req = urllib.request.Request(qurl, headers={'Accept': 'application/json'})
                    with urllib.request.urlopen(req, timeout=8) as resp:
                        obj = json.loads(resp.read().decode('utf-8'))
                except Exception:
                    obj = None
            except Exception:
                obj = None

            suggested = []
            try:
                if isinstance(obj, dict):
                    suggested = obj.get('suggested_questions') or obj.get('suggestedQuestions') or []
                    if not isinstance(suggested, list):
                        suggested = []
                elif isinstance(obj, list):
                    suggested = obj
            except Exception:
                suggested = []

            try:
                tw = getattr(parent, 'tableWidget', None)
                if tw is not None:
                    tw.setRowCount(0)
                    for q in suggested:
                        r2 = tw.rowCount()
                        tw.insertRow(r2)
                        # ensure row height is at least checkbox/delegate size so checkbox remains consistent
                        try:
                            vh = tw.verticalHeader()
                            delegate_size = None
                            try:
                                delegate_size = getattr(self._checkbox_delegate, '_size', None)
                            except Exception:
                                delegate_size = None
                            if delegate_size is None:
                                delegate_size = 20
                            min_row_h = max(vh.defaultSectionSize(), delegate_size + 20)
                            try:
                                vh.setDefaultSectionSize(min_row_h)
                            except Exception:
                                pass
                            try:
                                tw.setRowHeight(r2, min_row_h)
                            except Exception:
                                pass
                        except Exception:
                            pass
                        i0 = QtWidgets.QTableWidgetItem()
                        try:
                            i0.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                        except Exception:
                            pass
                        i0.setCheckState(QtCore.Qt.Unchecked)
                        # assign stable qid to this new question row so accumulation follows it
                        try:
                            qid = getattr(self, '_next_question_id', 1)
                            i0.setData(QtCore.Qt.UserRole, qid)
                            try:
                                self._next_question_id = qid + 1
                            except Exception:
                                self._next_question_id = qid + 1
                        except Exception:
                            pass
                        tw.setItem(r2, 0, i0)
                        try:
                            idx0 = tw.model().index(r2, 0)
                            tw.model().setData(idx0, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                        except Exception:
                            pass
                        src = ''
                        ques = ''
                        if isinstance(q, dict):
                            src = q.get('source') or q.get('category') or ''
                            ques = q.get('question') or q.get('text') or ''
                        else:
                            ques = str(q)
                        tw.setItem(r2, 1, QtWidgets.QTableWidgetItem(str(src)))
                        it2 = QtWidgets.QTableWidgetItem(str(ques))
                        it2.setFlags(it2.flags() | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                        tw.setItem(r2, 2, it2)
                        # add content button for suggested question row
                        try:
                            from functools import partial
                            b = QtWidgets.QPushButton('內容')
                            b.setFixedWidth(84)
                            b.clicked.connect(partial(parent._show_question_content_by_widget, tw, b))
                            tw.setCellWidget(r2, 3, b)
                        except Exception:
                            pass
                    try:
                        tw.resizeRowsToContents()
                    except Exception:
                        pass
            except Exception:
                pass

        return sel
    return None


if __name__ == '__main__':
    app = QtWidgets.QApplication([])
    # load centralized QSS styles (if present)
    try:
        qss_path = os.path.join(os.path.dirname(__file__), 'styles.qss')
        if os.path.exists(qss_path):
            try:
                with open(qss_path, 'r', encoding='utf-8') as _f:
                    app.setStyleSheet(_f.read())
            except Exception:
                pass
    except Exception:
        pass

    class LoginDialog(QtWidgets.QDialog):
        def __init__(self, parent=None, validate_callback=None):
            super().__init__(parent)
            self.setWindowTitle('登入')
            self.setModal(True)
            self.setFixedSize(420, 260)
            self.setWindowFlags(self.windowFlags() & ~QtCore.Qt.WindowContextHelpButtonHint)

            # overall styling moved to styles.qss

            main = QtWidgets.QVBoxLayout(self)
            # slightly reduce top/border margins to avoid excess vertical gap
            main.setContentsMargins(12, 8, 12, 12)
            main.setSpacing(8)

            # create a fixed-height top container and place the title inside it
            title = QtWidgets.QLabel('請先登入', self)
            title.setObjectName('title')
            title.setAlignment(QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft)
            try:
                tf = title.font()
                tf.setPointSize(16)
                title.setFont(tf)
            except Exception:
                pass
            try:
                title.setContentsMargins(0, 0, 0, 0)
            except Exception:
                pass

            # top area: title only (logo removed)
            top = QtWidgets.QHBoxLayout()
            # remove extra internal margins for tighter top spacing
            try:
                top.setContentsMargins(0, 0, 0, 0)
            except Exception:
                pass            
            top.addWidget(title)
            top.addStretch(1)
            main.addLayout(top)

            # form fields
            form_widget = QtWidgets.QWidget(self)
            form_layout = QtWidgets.QFormLayout(form_widget)
            try:
                form_layout.setContentsMargins(0, 0, 0, 0)
                form_layout.setVerticalSpacing(6)
                form_layout.setHorizontalSpacing(10)
            except Exception:
                pass
            form_layout.setLabelAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            form_layout.setFormAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)

            self.userEdit = QtWidgets.QLineEdit(self)
            self.userEdit.setPlaceholderText('輸入使用者名稱')
            # slightly reduce height so dialog content doesn't shift down
            self.userEdit.setFixedHeight(30)
            uf = self.userEdit.font(); uf.setPointSize(11); self.userEdit.setFont(uf)

            self.pwEdit = QtWidgets.QLineEdit(self)
            self.pwEdit.setPlaceholderText('輸入密碼')
            self.pwEdit.setEchoMode(QtWidgets.QLineEdit.Password)
            self.pwEdit.setFixedHeight(30)
            pf = self.pwEdit.font(); pf.setPointSize(11); self.pwEdit.setFont(pf)

            lbl_font = QtGui.QFont()
            lbl_font.setPointSize(12)
            lbl_font.setBold(True)
            lbl_user = QtWidgets.QLabel('帳號：', self)
            lbl_user.setFont(lbl_font)
            lbl_pw = QtWidgets.QLabel('密碼：', self)
            lbl_pw.setFont(lbl_font)
            # reserve label column width to avoid overlap
            lbl_user.setFixedWidth(80)
            lbl_pw.setFixedWidth(80)

            # set nicer spacing for the form
            try:
                form_layout.setHorizontalSpacing(12)
                form_layout.setVerticalSpacing(8)
            except Exception:
                pass

            # ensure inputs have enough width/height
            self.userEdit.setMinimumWidth(280)
            self.pwEdit.setMinimumWidth(280)

            form_layout.addRow(lbl_user, self.userEdit)
            form_layout.addRow(lbl_pw, self.pwEdit)

            # remember + show password (wrapped in widget to preserve layout)
            aux_widget = QtWidgets.QWidget()
            aux_layout = QtWidgets.QHBoxLayout(aux_widget)
            aux_layout.setContentsMargins(0, 0, 0, 0)
            aux_layout.setSpacing(8)
            self.rememberChk = QtWidgets.QCheckBox('記住我', self)
            self.showPwBtn = QtWidgets.QPushButton('顯示', self)
            self.showPwBtn.setCheckable(True)
            # increase display button size for better touch/click target
            self.showPwBtn.setFixedSize(80, 30)
            # styling moved to styles.qss (QPushButton#showPwBtn)
            try:
                self.showPwBtn.setObjectName('showPwBtn')
            except Exception:
                pass
            aux_layout.addWidget(self.rememberChk)
            aux_layout.addStretch(1)
            aux_layout.addWidget(self.showPwBtn)
            form_layout.addRow(QtWidgets.QLabel(''), aux_widget)

            main.addWidget(form_widget)

            # buttons
            btns = QtWidgets.QHBoxLayout()
            try:
                btns.setContentsMargins(8, 8, 8, 8)
                btns.setSpacing(6)
            except Exception:
                pass
            btns.addStretch(1)
            self.cancelBtn = QtWidgets.QPushButton('取消', self)
            self.cancelBtn.setObjectName('cancel')
            self.okBtn = QtWidgets.QPushButton('登入', self)
            self.okBtn.setObjectName('ok')
            btns.addWidget(self.cancelBtn)
            btns.addWidget(self.okBtn)
            main.addLayout(btns)

            # behavior
            self._validator = validate_callback
            self.okBtn.clicked.connect(self._on_ok)
            self.cancelBtn.clicked.connect(self.reject)
            self.showPwBtn.toggled.connect(self._on_toggle_showpw)
            self.userEdit.returnPressed.connect(self.pwEdit.setFocus)
            self.pwEdit.returnPressed.connect(self._on_ok)

            # loading indicator (hidden by default)
            self.loadingLabel = QtWidgets.QLabel('驗證中…', self)
            try:
                self.loadingLabel.setObjectName('loadingLabel')
            except Exception:
                pass
            self.loadingLabel.setAlignment(QtCore.Qt.AlignCenter)
            self.loadingLabel.hide()
            main.addWidget(self.loadingLabel)

            # default focus
            self.userEdit.setFocus()

        def _on_toggle_showpw(self, checked: bool):
            self.pwEdit.setEchoMode(QtWidgets.QLineEdit.Normal if checked else QtWidgets.QLineEdit.Password)
            self.showPwBtn.setText('隱藏' if checked else '顯示')

        def credentials(self):
            return self.userEdit.text().strip(), self.pwEdit.text()

        def _on_ok(self):
            username, password = self.credentials()
            if not self._validator:
                # no validator provided: accept immediately
                self.user_payload = {}
                self.accept()
                return
            # disable inputs and show loading
            self.okBtn.setEnabled(False)
            self.cancelBtn.setEnabled(False)
            self.userEdit.setEnabled(False)
            self.pwEdit.setEnabled(False)
            self.showPwBtn.setEnabled(False)
            self.rememberChk.setEnabled(False)
            self.loadingLabel.show()

            # start background thread to validate credentials
            class ValidatorThread(QtCore.QThread):
                result = QtCore.Signal(bool, object)
                def __init__(self, u, p, validator):
                    super().__init__()
                    self.u = u
                    self.p = p
                    self.validator = validator
                def run(self):
                    try:
                        ok, payload_or_msg = self.validator(self.u, self.p)
                    except Exception as e:
                        ok, payload_or_msg = False, str(e)
                    self.result.emit(ok, payload_or_msg)

            self._validator_thread = ValidatorThread(username, password, self._validator)
            self._validator_thread.result.connect(self._on_validation_done)
            self._validator_thread.finished.connect(self._validator_thread.deleteLater)
            self._validator_thread.start()

        def _on_validation_done(self, ok: bool, payload_or_msg):
            # restore UI
            try:
                self.okBtn.setEnabled(True)
                self.cancelBtn.setEnabled(True)
                self.userEdit.setEnabled(True)
                self.pwEdit.setEnabled(True)
                self.showPwBtn.setEnabled(True)
                self.rememberChk.setEnabled(True)
            except Exception:
                pass
            self.loadingLabel.hide()
            if ok:
                self.user_payload = payload_or_msg or {}
                self.accept()
            else:
                msg = str(payload_or_msg) if payload_or_msg else '帳號或密碼錯誤，請重試。'
                QtWidgets.QMessageBox.warning(self, '登入失敗', msg)

    def validate_credentials(username: str, password: str):
        """Validate against remote HRMIS API defined in HRMIS_API_URL (.env).
        Returns (True, payload) on success, or (False, error_message) on failure.
        """
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except Exception:
            pass
        import json
        try:
            base = os.environ.get('HRMIS_API_URL')
            if not base:
                return False, 'HRMIS_API_URL not configured in environment (.env)'
            url = base.rstrip('/') + '/api/users/logincheck'
            data = json.dumps({'username': username, 'password': password}).encode('utf-8')
            import urllib.request, urllib.error
            req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=8) as resp:
                body = resp.read().decode('utf-8')
                obj = json.loads(body)
                ok = bool(obj.get('checkresult', False))
                payload = obj.get('payload') if ok else None
                return ok, payload
        except urllib.error.HTTPError as e:
            try:
                msg = e.read().decode('utf-8')
            except Exception:
                msg = str(e)
            return False, f'HTTP error: {msg}'
        except Exception as e:
            return False, str(e)


    # show login dialog (dialog itself validates and stays open on failure)
    dlg = LoginDialog(validate_callback=validate_credentials)
    if dlg.exec() != QtWidgets.QDialog.Accepted:
        # user cancelled login
        raise SystemExit(0)
    username, password = dlg.credentials()
    user_payload = getattr(dlg, 'user_payload', {}) or {}

    w = CopilotFormUI()
    # attach credentials and returned payload to the main window for downstream use
    w.username = username
    w.password = password
    try:
        w.user_payload = user_payload
    except Exception:
        w.user_payload = {}

    # 建立 Azure STT 自動轉錄器（如果環境變數設定正確且 SDK 可用）
    # 存到 azure_transcriber 屬性上以供後續使用
    try:
        from dotenv import load_dotenv
        load_dotenv()
        from azure_stt import AzureConversationTranscriber, LanguageCode

        key = os.environ.get('AZURE_SPEECH_KEY')
        region = os.environ.get('AZURE_REGION')
        
        print(f'AZURE_SPEECH_KEY: {"set" if key else "not set"}')
        print(f'AZURE_REGION: {"set" if region else "not set"}')
        
        if key and region:
            try:
                w.azure_transcriber = AzureConversationTranscriber(key=key, region=region, language=LanguageCode.ZH_TW)
                print('Azure transcriber configured from environment.')
            except Exception:
                print('Failed to initialize AzureConversationTranscriber (check SDK and credentials).')
        else:
            print('Environment variables AZURE_SPEECH_KEY/AZURE_REGION not set; assign w.azure_transcriber manually.')


    except Exception:
        # azure_stt import may fail if SDK missing — just continue without transcriber
        print('azure_stt not available; run without automatic transcriber configuration.')

    w.showMaximized()
    app.exec()
