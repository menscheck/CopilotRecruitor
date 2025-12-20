from PySide6 import QtCore
import threading
import traceback


class TranscribeWorker(QtCore.QObject):
    transcribed = QtCore.Signal(str)
    finished = QtCore.Signal()

    def __init__(self, transcriber):
        super().__init__()
        self.transcriber = transcriber
        self._stop_event = threading.Event()

    def run(self):
        print(f'TranscribeWorker.run() started.')
        try:
            # transcribe_from_mic_with_diarization must support on_transcribed and stop_event
            self.transcriber.transcribe_from_mic_with_diarization(on_transcribed=self._emit, stop_event=self._stop_event)
        except Exception:
            traceback.print_exc()
        finally:
            try:
                self.finished.emit()
            except Exception:
                pass

    def _emit(self, text):
        try:
            self.transcribed.emit(text)
        except Exception:
            pass

    def stop(self):
        try:
            self._stop_event.set()
        except Exception:
            pass

        
        try:
            if hasattr(self.transcriber, 'stop_transcribing_async'):
                try:
                    self.transcriber.stop_transcribing_async()
                except Exception:
                    pass
        except Exception:
            pass