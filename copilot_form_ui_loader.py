from PySide6 import QtWidgets, QtCore, QtUiTools, QtWebEngineWidgets, QtGui
import os
import traceback
import threading
import time
from datetime import datetime
import logging

# module logger
logger = logging.getLogger(__name__)
from TranscribeWorker import TranscribeWorker
from ApplicantDialog import ApplicantDialog
from FetchThread import FetchApiThread

UI_PATH = os.path.join(os.path.dirname(__file__), 'copilot_form.ui')

class CopilotFormUI(QtWidgets.QWidget):
    flushDoneSignal = QtCore.Signal(bool, str)

    def _flush_done_handler(self, ok: bool, mp3_path: str = None):
        try:
            logger.info(f"INFO: _flush_done_handler invoked - ok={ok}, mp3_path={mp3_path}")

            # early return, flushBtn存在時才處理
            # if there is no flush button, nothing to update
            if getattr(self, 'flushBtn', None) is None:
                return
            
            self.flushBtn.setEnabled(True)
            if ok:
                self.flushBtn.setText('完成')
                if mp3_path:
                    logger.info(f'已產生: {mp3_path}')
            else:
                self.flushBtn.setText('失敗')
                logger.error('未能確認輸出檔案，請檢查 console 與 mp3/ 目錄')
        except Exception:
            logger.exception("_flush_done_handler: unexpected error")

    def get_flush_function(self):
        try:
            import azure_stt
            flush_fn = getattr(azure_stt, '_azure_flush_current_segment', None)
        except Exception:
            flush_fn = None
        
        return flush_fn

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

        # checkbox 置中的class
        # Delegate for larger centered checkboxes in the first column
        try:
            from CenteredCheckBoxDelegate import CenteredCheckBoxDelegate
        except Exception:
            logger.exception("Failed to import CenteredCheckBoxDelegate")
            CenteredCheckBoxDelegate = None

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
                        logger.exception("timeline_gb: setting font failed")
                except Exception:
                    logger.exception("timeline_gb: parent layout handling failed")
                self.summaryTabLayout.addWidget(timeline_gb)
                
                
                # place generate button between timeline and ext sections
                try:
                    gen_layout = QtWidgets.QHBoxLayout()
                    gen_layout.setContentsMargins(0, 0, 0, 0)
                    gen_spacer = QtWidgets.QSpacerItem(0, 0, QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Minimum)
                    gen_layout.addItem(gen_spacer)
                    if getattr(self, 'generateBtn', None) is not None:
                        try:
                            # ensure the generate button is parented into the summary tab
                            if getattr(self, 'summaryTab', None) is not None:
                                try:
                                    self.generateBtn.setParent(self.summaryTab)
                                except Exception:
                                    logger.exception("generateBtn: setParent to summaryTab failed")
                        except Exception:
                            logger.exception("generateBtn: setParent to summaryTab failed")

                        gen_layout.addWidget(self.generateBtn)
                    # add a Flush button to trigger current recording flush (non-blocking)
                    self.summaryTabLayout.addLayout(gen_layout)

                    try:
                        if getattr(self, 'flushBtn', None) is None:
                            # parent the flush button to the summary tab so it stays in that layout
                            parent_for_flush = self.summaryTab if getattr(self, 'summaryTab', None) is not None else self
                            self.flushBtn = QtWidgets.QPushButton(parent_for_flush)
                            self.flushBtn.setObjectName('flushBtn')
                            self.flushBtn.setText('輸出')
                            # compact styling will be applied by styles.qss if present
                            self.flushBtn.setMinimumSize(72, 28)
                        gen_layout.addWidget(self.flushBtn)


                        # connect click handler
                        def _on_flush_clicked():
                            try:

                                # azure_stt.flush_current_recording_segment
                                flush_fn = self.get_flush_function()
                                if not flush_fn:
                                    QtWidgets.QMessageBox.information(self, 'Info', '尚未啟動錄音或無 flush 功能')
                                    return

                                # 連接 flushDone Signal 到處理程序
                                self.flushDoneSignal.connect(self._flush_done_handler, QtCore.Qt.ConnectionType.UniqueConnection)
                                
                                print(f"INFO: flush button pressed at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                                self.flushBtn.setEnabled(False)
                                self.flushBtn.setText('輸出中...')

                                # 啟動一個執行緒來執行 _save_mp3_worker, 讓UI不會卡住
                                def _save_mp3_worker():
                                    start_ts = time.time()
                                    start_ts_str = datetime.fromtimestamp(start_ts).strftime('%Y-%m-%d %H:%M:%S')
                                    print(f"DEBUG: _save_mp3_worker started at {start_ts_str}")
                                    ok = False
                                    mp3_path = None
                                    res = None


                                    try:
                                        # prefer calling blocking form with a short timeout so recorder has time to write file

                                        try:
                                            res = flush_fn(timeout = 5.0)
                                        except Exception as e:
                                            print('flush_fn call error', e)
                                            res = None

                                        mp3_path = res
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
                                                            logger.exception("flush worker: os.path.getmtime failed for %s", p)
                                                if cand:
                                                    cand.sort(reverse=True)
                                                    mp3_path = cand[0][1]
                                        except Exception:
                                            logger.exception("flush worker: scanning mp3 dir failed")
                                            mp3_path = None
                                    except Exception as e:
                                        logger.exception("flush worker exception: %s", e)
                                    finally:
                                        # always notify main thread with result and path so button resets
                                        try:
                                            # if we found a file, consider it success even if ok==False
                                            if not ok and mp3_path:
                                                ok = True                                            

                                            # attempt to emit signal (best-effort), then ALWAYS schedule class handler
                                            self.flushDoneSignal.emit(ok, mp3_path)
                                        except Exception:
                                            logger.exception("flush worker: unexpected error in finally block")

                                # start background thread to save mp3
                                t = threading.Thread(target=_save_mp3_worker, daemon=True)
                                t.start()

                            except Exception as e:
                                logger.exception("flush click error: %s", e)

                        self.flushBtn.clicked.connect(_on_flush_clicked)

                    except Exception:
                        logger.exception("gen_layout/flushBtn setup failed")

                except Exception:
                    logger.exception("summaryTab layout setup failed")
            if ext_gb is not None:
                try:
                    ext_gb.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignTop)
                    try:
                        f2 = ext_gb.font()
                        f2.setPointSize(16)
                        ext_gb.setFont(f2)
                    except Exception:
                        logger.exception("ext_gb: setting font failed")
                except Exception:
                    logger.exception("passBtn: setParent or addWidget failed")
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
                logger.exception("sttTextEdit: setting font failed")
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
                    logger.exception("aiDialogTextEdit: setting font failed")
                self.aiDialogTabLayout.addWidget(self.aiDialogTextEdit)
                self.rightTabs.addTab(self.aiDialogTab, 'AI對話內容')
            except Exception:
                logger.exception("aiDialogTab: setup failed")

            # set tab title font size to 16
            try:
                tab_bar = self.rightTabs.tabBar()
                tab_font = tab_bar.font()
                tab_font.setPointSize(18)
                tab_bar.setFont(tab_font)
            except Exception:
                logger.exception("rightTabs: setting tab bar font failed")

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
            logger.exception("rightTabs: setup failed")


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
            logger.exception("scoreValueLabel: setup failed")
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
                    logger.info("No logo file found; keeping title text.")
        except Exception:
            logger.exception("title_label: unexpected error during logo handling")
        # digital time display (QLCDNumber) next to REC
        try:
            self.recDisplay = self.findChild(QtWidgets.QLCDNumber, 'recTimeDisplay')
        except Exception:
            logger.exception("recDisplay: findChild failed")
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
                        logger.exception("recDisplay: style polish failed")
                except Exception:
                    logger.exception("recDisplay: setProperty failed")
        except Exception:
            logger.exception("title label/logo handling failed")

        # Try to attach PASS/REJECT and related controls into the UI's existing control frame
        try:
            control_frame = self.findChild(QtWidgets.QWidget, 'controlFrame')
            if control_frame is not None and control_frame.layout() is not None:
                ctl_layout = control_frame.layout()
                # ensure pass/reject stay in the controlFrame; only add selectApplicantBtn here
                try:
                    self.selectApplicantBtn = QtWidgets.QPushButton('選擇應徵者', control_frame)
                    self.selectApplicantBtn.setObjectName('selectApplicantBtn')
                    sbf = self.selectApplicantBtn.font(); sbf.setPointSize(12); self.selectApplicantBtn.setFont(sbf)
                    ctl_layout.addWidget(self.selectApplicantBtn)
                except Exception:
                    logger.exception("selectApplicantBtn creation failed in controlFrame")
                    self.selectApplicantBtn = None
                # keep a reference for later
                self._pass_reject_panel = control_frame
            else:
                # fallback: create an independent PASS/REJECT panel (legacy behavior)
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
                            logger.exception("rejectBtn: setParent or addWidget failed")
                    if getattr(self, 'rejectBtn', None) is not None:
                        try:
                            self.rejectBtn.setParent(pr_panel)
                            pr_layout.addWidget(self.rejectBtn)
                        except Exception:
                            logger.exception("rejectBtn: setParent or addWidget failed")
                    # add a Select Applicant button to open modal for choosing applicants
                    try:
                        self.selectApplicantBtn = QtWidgets.QPushButton('選擇應徵者', pr_panel)
                        self.selectApplicantBtn.setObjectName('selectApplicantBtn')
                        sbf = self.selectApplicantBtn.font(); sbf.setPointSize(12); self.selectApplicantBtn.setFont(sbf)
                        pr_layout.addWidget(self.selectApplicantBtn)
                    except Exception:
                        logger.exception("selectApplicantBtn creation failed")
                        self.selectApplicantBtn = None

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
                                logger.exception("topBarWidget layout insert failed")
                    except Exception:
                        logger.exception("placing pass/reject panel failed")
                    # keep reference
                    self._pass_reject_panel = pr_panel
                except Exception:
                    logger.exception("pass/reject panel setup failed")
        except Exception:
            logger.exception("pass/reject panel or controlFrame handling failed")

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
                        logger.exception("_make_action_icon: draw plus lines failed")
                elif symbol == 'play':
                    try:
                        path = QtGui.QPainterPath()
                        path.moveTo(diameter * 0.30, diameter * 0.20)
                        path.lineTo(diameter * 0.30, diameter * 0.80)
                        path.lineTo(diameter * 0.78, diameter * 0.50)
                        path.closeSubpath()
                        p.drawPath(path)
                    except Exception:
                        logger.exception("_make_action_icon: draw play path failed")
                else:
                    try:
                        p.drawLine(diameter * 0.25, diameter * 0.25, diameter * 0.75, diameter * 0.75)
                        p.drawLine(diameter * 0.75, diameter * 0.25, diameter * 0.25, diameter * 0.75)
                    except Exception:
                        logger.exception("_make_action_icon: draw fallback lines failed")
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
                    logger.exception("_make_action_icon: drawRoundedRect fallback failed")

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
                    logger.exception("_make_action_icon: drawLine (plus) failed")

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
                    logger.exception("_make_action_icon: create gen icon failed")
        except Exception:
            logger.exception("action button icon setup failed")

        # find embedded web view (left column)
        self.webView = self.findChild(QtWebEngineWidgets.QWebEngineView, 'webView')

        # if present, load a default URL (modify as needed)
        if self.webView:
            # default to blank page; will load applicant view when one is selected
            try:
                self.webView.setUrl(QtCore.QUrl('about:blank'))
            except Exception:
                logger.exception("webView: setUrl failed")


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
                logger.exception("tableWidget: ensure 內容 column failed")

            # column 2 = 題目 stretch, column 3 = 內容 fixed small button column
            try:
                header.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
            except Exception:
                logger.exception("tableWidget: setSectionResizeMode stretch failed")

            try:
                header.setSectionResizeMode(3, QtWidgets.QHeaderView.Fixed)
                header.resizeSection(3, 100)
                self.tableWidget.setColumnWidth(3, 100)
                # ensure only the '題目' column stretches; do NOT stretch the last column
                header.setStretchLastSection(False)                
            except Exception:
                logger.exception("tableWidget: setSectionResizeMode fixed failed")

            # make table header labels more prominent
            try:
                hf = header.font()
                hf.setPointSize(16)
                header.setFont(hf)
                # header background moved to styles.qss
            except Exception:
                logger.exception("tableWidget: header font setup failed")
            

        # wire basic interactions
        if self.passBtn:
            self.passBtn.clicked.connect(lambda: None)
        if self.rejectBtn:
            self.rejectBtn.clicked.connect(lambda: None)
        
        # REC Button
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
                logger.exception("selectApplicantBtn: connecting clicked signal failed")

        # populate table placeholder data
        if self.tableWidget:
            try:
                # disable in-place editing for the main table; delegate handles checkbox interaction
                self.tableWidget.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            except Exception:
                logger.exception("tableWidget: setEditTriggers NoEditTriggers failed")
            for r in range(self.tableWidget.rowCount()):
                item0 = QtWidgets.QTableWidgetItem()
                # make checkbox item user-checkable so delegate and model updates work
                try:
                    item0.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                except Exception:
                    logger.exception("tableWidget: setting item0 flags failed")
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
                    logger.exception("tableWidget: setting _next_question_id failed")
                
                item0.setTextAlignment(QtCore.Qt.AlignCenter)
                self.tableWidget.setItem(r, 0, item0)
                
                try:
                    idx0 = self.tableWidget.model().index(r, 0)
                    self.tableWidget.model().setData(idx0, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                except Exception:
                    logger.exception("tableWidget: setting check state failed")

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
                    logger.exception("tableWidget: adding content button failed")

            # enable word wrap and make rows resize to contents so long text becomes multi-line
            self.tableWidget.setWordWrap(True)
            try:
                self.tableWidget.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
            except Exception:
                logger.exception("tableWidget: setSectionResizeMode ResizeToContents failed")

            # initial resize
            self.tableWidget.resizeRowsToContents()

            # keep rows auto-sized whenever cell data changes or rows are inserted/removed
            try:
                model = self.tableWidget.model()
                model.dataChanged.connect(lambda *args: self.tableWidget.resizeRowsToContents())
                model.rowsInserted.connect(lambda *args: self.tableWidget.resizeRowsToContents())
                model.rowsRemoved.connect(lambda *args: self.tableWidget.resizeRowsToContents())
            except Exception:
                logger.exception("tableWidget: model signal connections failed")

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
                        logger.exception("tableWidget: setting default section size failed")
                    # apply to current rows as well
                    for r in range(self.tableWidget.rowCount()):
                        try:
                            if self.tableWidget.rowHeight(r) < min_row_h:
                                self.tableWidget.setRowHeight(r, min_row_h)
                        except Exception:
                            logger.exception("tableWidget: setting row height failed")
                    try:
                        # ensure viewport redraw
                        self.tableWidget.viewport().update()
                        self.tableWidget.updateGeometry()
                    except Exception:
                        logger.exception("tableWidget: updating geometry failed")
                except Exception:
                    logger.exception("tableWidget: resizing rows to contents failed")
            except Exception:
                logger.exception("tableWidget: setting item delegate for column 0 failed")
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
                        logger.exception("pickedTable: setting horizontal header labels failed")
                    self.pickedTable.setWordWrap(True)
                    # do NOT enable in-place editors; keep NoEditTriggers so delegate.editorEvent handles clicks
                    try:
                        self.pickedTable.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
                    except Exception:
                        logger.exception("pickedTable: setting edit triggers failed")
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
                                logger.exception("pickedTable: setting column width failed")
                        except Exception:
                            logger.exception("pickedTable: setting section resize mode for column 3 failed")
                        try:
                            # match header font and background to the top table
                            phf = ph.font()
                            phf.setPointSize(16)
                            ph.setFont(phf)
                            # header background moved to styles.qss
                        except Exception:
                            logger.exception("pickedTable: setting header font failed")
                    except Exception:
                        logger.exception("pickedTable: setting section resize mode failed")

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
                            logger.exception("pickedTable: setting layout stretch failed")
                    except Exception:
                        logger.exception("pickedTable: adding to layout failed")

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
                logger.exception("tableWidget: itemChanged signal connection failed")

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
                        logger.exception(f"restoring content button for row {insert_at} failed")

                    try:
                        idx_top = self.tableWidget.model().index(insert_at, 0)
                        self.tableWidget.model().setData(idx_top, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                        self.tableWidget.viewport().update()
                    except Exception:
                        logger.exception(f"restoring checkbox state for row {insert_at} failed")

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
                            logger.exception("tableWidget: removing trailing empty rows failed")
                    except Exception:
                        logger.exception("tableWidget: checking if row is empty failed")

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
                                logger.exception("pickedTable: moving picked row back failed")

                try:
                    self.pickedTable.itemChanged.connect(_on_picked_item_changed)
                except Exception:
                    logger.exception("pickedTable: itemChanged signal connection failed")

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
                        logger.exception("pickedTable: handling model data changed failed")

                try:
                    m = self.pickedTable.model()
                    m.dataChanged.connect(_on_picked_model_changed)
                except Exception:
                    logger.exception("pickedTable: dataChanged signal connection failed")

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
                                logger.exception("pickedTable: moving picked row back failed")
                    QtCore.QTimer.singleShot(40, _check_and_move)

                try:
                    self.pickedTable.cellClicked.connect(_on_picked_cell_clicked)
                except Exception:
                    logger.exception("pickedTable: cellClicked signal connection failed")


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
                
                # 錄影時間 UI Component
                if getattr(self, 'recDisplay', None) is not None:
                    try:
                        self.recDisplay.display('00:00:00')
                        # indicate recording via property used by styles.qss
                        self.recDisplay.setProperty('recording', True)
                        st = self.recDisplay.style()
                        st.unpolish(self.recDisplay)
                        st.polish(self.recDisplay)
                    except Exception:
                        pass

                # 啟動顯示錄影時間的Timer
                if getattr(self, '_rec_update_timer', None) is not None:
                    self._rec_update_timer.start()

                # initialize scoring display to 0 when recording starts
                if getattr(self, 'scoreValueLabel', None) is not None:
                    self.scoreValueLabel.setText('0')

                # start transcription in background thread
                try:
                    azure_transcriber_object = getattr(self, 'azure_transcriber', None)
                    if azure_transcriber_object is None:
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
                            self._transcribe_worker = TranscribeWorker(azure_transcriber_object)
                            self._transcribe_thread = QtCore.QThread(self)
                            self._transcribe_worker.moveToThread(self._transcribe_thread)
                            self._transcribe_thread.started.connect(self._transcribe_worker.run)
                            # connect to UI update slot
                            try:
                                self._transcribe_worker.TranscribeWorker_Transcribed_Signal.connect(self._on_transcribed_text)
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
                                        logger.exception("Failed to connect summary timer timeout signal")
                            except Exception:
                                logger.exception("Failed to ensure summary timer exists")

                            def _transcribeworker_on_finished():
                                try:
                                    self._transcribe_thread.quit()
                                except Exception:
                                    logger.exception("transcribe worker: quitting thread failed")
                                try:
                                    self._transcribe_thread.wait(2000)
                                except Exception:
                                    logger.exception("transcribe worker: waiting for thread failed")
                                self._transcribe_worker = None
                                self._transcribe_thread = None

                            try:
                                self._transcribe_worker.TranscribeWorker_FinishedSignal.connect(_transcribeworker_on_finished)
                            except Exception:
                                logger.exception("Failed to connect finished signal from transcribe worker")

                            self._transcribe_thread.start()
                            
                            # start summary timer when transcription thread starts
                            try:
                                if getattr(self, '_summary_timer', None) is not None:
                                    try:
                                        self._summary_timer.start()
                                    except Exception:
                                        logger.exception("Failed to start summary timer")
                            except Exception:
                                logger.exception("Failed to check or start summary timer")
                except Exception:
                    logger.exception("Failed to start transcription thread")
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
                                logger.exception("Failed to unpolish/polish recDisplay style")
                        except Exception:
                            logger.exception("Failed to set recording property on recDisplay")
                except Exception:
                    logger.exception("Failed to revert recDisplay to stopped state")

                # stop transcription worker if exists
                try:
                    if getattr(self, '_transcribe_worker', None) is not None:
                        try:
                            self._transcribe_worker.stop()
                        except Exception:
                            logger.exception("Failed to stop transcribe worker")
                    # stop summary timer when recording stops
                    try:
                        if getattr(self, '_summary_timer', None) is not None:
                            try:
                                self._summary_timer.stop()
                            except Exception:
                                logger.exception("Failed to stop summary timer")
                    except Exception:
                        logger.exception("Failed to check or stop summary timer")
                    if getattr(self, '_transcribe_thread', None) is not None:
                        try:
                            self._transcribe_thread.quit()
                            self._transcribe_thread.wait(2000)
                        except Exception:
                            logger.exception("Failed to quit/wait transcribe thread")
                    self._transcribe_worker = None
                    self._transcribe_thread = None
                except Exception:
                    logger.exception("Failed to clean up transcribe worker and thread")
        except Exception:
            logger.exception("Failed to clean up transcribe worker and thread")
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
                    logger.exception("Failed to update recDisplay with elapsed time")
        except Exception:
            logger.exception("Failed to update recording elapsed time")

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
                logger.exception("Failed to accumulate transcribed text for current question")

            # Also append live STT to the realtime display areas (preserve existing behavior)
            if getattr(self, 'sttTextEdit', None) is not None:
                try:
                    self.sttTextEdit.append(text)
                except Exception:
                    logger.exception("Failed to append text to sttTextEdit")
            elif getattr(self, 'timelineTextEdit', None) is not None:
                try:
                    self.timelineTextEdit.append(text)
                except Exception:
                    logger.exception("Failed to append text to timelineTextEdit")
            elif getattr(self, 'aiTextEdit', None) is not None:
                try:
                    self.aiTextEdit.append(text)
                except Exception:
                    logger.exception("Failed to append text to aiTextEdit")
        except Exception:
            logger.exception("Failed to handle transcribed text")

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
                    logger.exception("Failed to set text on target summary widget")
        except Exception:
            logger.exception("Failed to flush current question summary")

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
                    logger.exception("Failed to find row containing button")
            if row is None:
                # fallback: try find by objectName
                for r in range(table.rowCount()):
                    try:
                        w = table.cellWidget(r, 3)
                        if w is btn:
                            row = r
                            break
                    except Exception:
                        logger.exception("Failed to find row containing button")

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
                logger.exception("Failed to show information message box for question content")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # debounce row resize so it runs after layout settles (fixes maximize oversizing)
        if getattr(self, 'tableWidget', None) is not None and getattr(self, '_row_resize_timer', None) is not None:
            try:
                self._row_resize_timer.start()
            except Exception:
                logger.exception("Failed to start row resize timer")

    def changeEvent(self, event):
        super().changeEvent(event)
        # window state changes (e.g., maximize) should also trigger a debounced resize
        try:
            if event.type() == QtCore.QEvent.WindowStateChange and getattr(self, '_row_resize_timer', None) is not None:
                self._row_resize_timer.start()
        except Exception:
            logger.exception("Failed to start row resize timer")

def open_applicant_dialog(parent):
    dlg = ApplicantDialog(parent)
    th = FetchApiThread()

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
            logger.exception("Failed to normalize result data")
        try:
            dlg.populate(data)
        except Exception:
            logger.exception("Failed to populate applicant dialog")

    def on_error(msg):
        try:
            QtWidgets.QMessageBox.warning(parent, '錯誤', f'取得應徵者資料失敗: {msg}')
        except Exception:
            logger.exception("Failed to show warning message box for applicant data retrieval error")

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
                logger.exception("Failed to store selected applicant ID on parent")
            print(f'選取 applicant_id: {sel}')
        except Exception:
            logger.exception("Failed to print selected applicant ID")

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
                        logger.exception("Failed to set HTML on webView with fallback link")
        except Exception:
            logger.exception("Failed to load applicant view URL")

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
                            logger.exception("Failed to assign question ID to suggested question row")
                        tw.setItem(r2, 0, i0)
                        try:
                            idx0 = tw.model().index(r2, 0)
                            tw.model().setData(idx0, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                        except Exception:
                            logger.exception("Failed to set check state on suggested question row")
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
                            logger.exception("Failed to add content button for suggested question row")
                    try:
                        tw.resizeRowsToContents()
                    except Exception:
                        logger.exception("Failed to resize rows to contents")
            except Exception:
                logger.exception("Failed to populate suggested questions table")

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
                logger.exception("Failed to load QSS styles")
    except Exception:
        logger.exception("Failed to check or load QSS styles")

    from LoginDialog import LoginDialog


    # show login dialog (dialog itself validates and stays open on failure)
    dlg = LoginDialog()
    if dlg.exec() != QtWidgets.QDialog.Accepted:
        # user cancelled login
        raise SystemExit(0)
    username, password = dlg.credentials()
    user_payload = getattr(dlg, 'user_payload', {}) or {}

    copilotFormObject = CopilotFormUI()
    # attach credentials and returned payload to the main window for downstream use
    copilotFormObject.username = username
    copilotFormObject.password = password
    try:
        copilotFormObject.user_payload = user_payload
    except Exception:
        copilotFormObject.user_payload = {}

    # 建立 Azure STT 自動轉錄器（如果環境變數設定正確且 SDK 可用）
    # 存到 azure_transcriber 屬性上以供後續使用
    try:
        from dotenv import load_dotenv
        load_dotenv()
        from azure_stt import AzureConversationTranscriber, LanguageCode

        key = os.environ.get('AZURE_SPEECH_KEY')
        region = os.environ.get('AZURE_REGION')
        
        logger.info(f'AZURE_SPEECH_KEY: {"set" if key else "not set"}')
        logger.info(f'AZURE_REGION: {"set" if region else "not set"}')
        
        if key and region:
            try:
                copilotFormObject.azure_transcriber = AzureConversationTranscriber(key=key, region=region, language=LanguageCode.ZH_TW)
                logger.info('Azure transcriber configured from environment.')
            except Exception:
                logger.exception("Failed to initialize AzureConversationTranscriber (check SDK and credentials).")
        else:
            logger.warning('Environment variables AZURE_SPEECH_KEY/AZURE_REGION not set; assign w.azure_transcriber manually.')


    except Exception:
        # azure_stt import may fail if SDK missing — just continue without transcriber
        logger.warning('azure_stt not available; run without automatic transcriber configuration.')

    copilotFormObject.showMaximized()
    app.exec()
