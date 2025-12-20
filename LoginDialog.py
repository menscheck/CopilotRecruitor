from PySide6 import QtWidgets, QtCore, QtGui
import os


class LoginDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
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
        # Use the built-in staticmethod by default. Callers no longer pass a
        # validator; this keeps the dialog self-contained while allowing
        # `LoginDialog.validate_credentials` to be overridden in tests if needed.
        self._validator = LoginDialog.validate_credentials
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
    @staticmethod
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

