from PySide6 import QtWidgets, QtCore, QtUiTools, QtWebEngineWidgets, QtGui
import os
import traceback

class FetchThread(QtCore.QThread):
    result = QtCore.Signal(object)
    error = QtCore.Signal(str)
    def run(self):
        try:
            try:
                from dotenv import load_dotenv
                load_dotenv()
            except Exception:
                pass
            import os, json, urllib.request
            base = os.environ.get('HRMIS_API_URL')
            if not base:
                self.error.emit('HRMIS_API_URL not configured in environment')
                return
            url = base.rstrip('/') + '/api/applicants/getReadyApplicant'
            req = urllib.request.Request(url, headers={'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=8) as resp:
                body = resp.read().decode('utf-8')
                data = json.loads(body)
        except Exception as e:
            try:
                import traceback; traceback.print_exc()
            except Exception:
                pass
            try:
                self.error.emit(str(e))
            except Exception:
                pass
            return
        if isinstance(data, dict) and 'data' in data:
            data = data.get('data')
        try:
            self.result.emit(data)
        except Exception:
            pass

