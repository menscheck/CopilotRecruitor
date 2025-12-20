import os
import time
import threading
import wave
from datetime import datetime
try:
    import pyaudio
except Exception:
    pyaudio = None
try:
    from pydub import AudioSegment
except Exception:
    AudioSegment = None


def _background_record_to_file(out_basename=None, stop_event: threading.Event = None, flush_event: threading.Event = None, flush_done_event: threading.Event = None):
    """Record audio with PyAudio in a blocking loop, write segments to wav and optionally mp3.
    Returns last mp3 path or None.
    """
    if pyaudio is None:
        print("⚠️ PyAudio 未安裝，無法錄製音檔。若要錄音請安裝 pyaudio。")
        return None
    pa = pyaudio.PyAudio()
    FORMAT = pyaudio.paInt16
    CHANNELS = 1
    RATE = 16000
    CHUNK = 1024

    try:
        stream = pa.open(format=FORMAT,
                         channels=CHANNELS,
                         rate=RATE,
                         input=True,
                         frames_per_buffer=CHUNK)
    except Exception as e:
        print(f"⚠️ 無法開啟麥克風錄音串流: {e}")
        pa.terminate()
        return None

    mp3_dir = os.path.join(os.path.dirname(__file__), 'mp3')
    try:
        os.makedirs(mp3_dir, exist_ok=True)
    except Exception:
        pass

    seg_seconds = 60
    chunks_per_sec = RATE // CHUNK
    if chunks_per_sec <= 0:
        chunks_per_sec = 1
    chunks_per_segment = chunks_per_sec * seg_seconds

    frames_segment = []
    segment_index = 0
    print(f"🔴 背景錄音開始（每 {seg_seconds} 秒輸出一個檔案）")
    try:
        while not (stop_event and stop_event.is_set()):
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames_segment.append(data)
            if len(frames_segment) >= chunks_per_segment or (flush_event and flush_event.is_set()):
                timestamp = int(time.time())
                base_name = out_basename
                fname = f"{base_name}_{segment_index}_{timestamp}"
                wav_path = os.path.join(mp3_dir, fname + '.wav')
                try:
                    wf = wave.open(wav_path, 'wb')
                    wf.setnchannels(CHANNELS)
                    wf.setsampwidth(pa.get_sample_size(FORMAT))
                    wf.setframerate(RATE)
                    wf.writeframes(b''.join(frames_segment))
                    wf.close()
                    print(f"✅ 片段錄音已寫入: {wav_path}")
                except Exception as e:
                    print(f"無法寫出片段 wav 檔: {e}")
                if AudioSegment is not None:
                    try:
                        seg = AudioSegment.from_wav(wav_path)
                        mp3_path = os.path.join(mp3_dir, fname + '.mp3')
                        seg.export(mp3_path, format='mp3', bitrate='192k')
                        print(f"✅ 轉檔完成: {mp3_path}")
                        try:
                            os.remove(wav_path)
                        except Exception:
                            pass
                        # record last created path on the flush_done_event if available
                        try:
                            if flush_done_event is not None:
                                try:
                                    setattr(flush_done_event, '_last_path', mp3_path)
                                except Exception:
                                    pass
                        except Exception:
                            pass
                    except Exception as e:
                        print(f"⚠️ 轉檔成 MP3 失敗: {e}")
                frames_segment = []
                segment_index += 1
                if flush_event and flush_event.is_set():
                    try:
                        flush_event.clear()
                        print("✅ 錄音片段輸出完成 (flush)。flush_event.clear() called.")
                    except Exception:
                        pass
                    if flush_done_event is not None:
                        try:
                            flush_done_event.set()
                            print("✅ flush_done_event.set() called.")
                        except Exception:
                            pass
    except Exception as e:
        print(f"錄音時發生錯誤: {e}")

    try:
        stream.stop_stream()
        stream.close()
    except Exception:
        pass
    pa.terminate()

    if frames_segment:
        timestamp = int(time.time())
        base_name = out_basename
        fname = f"{base_name}_{segment_index}_{timestamp}"
        wav_path = os.path.join(mp3_dir, fname + '.wav')
        try:
            wf = wave.open(wav_path, 'wb')
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(pa.get_sample_size(FORMAT))
            wf.setframerate(RATE)
            wf.writeframes(b''.join(frames_segment))
            wf.close()
            print(f"✅ 最後片段錄音已寫入: {wav_path}")
        except Exception as e:
            print(f"無法寫出最後片段 wav 檔: {e}")

        if AudioSegment is not None:
            try:
                seg = AudioSegment.from_wav(wav_path)
                mp3_path = os.path.join(mp3_dir, fname + '.mp3')
                seg.export(mp3_path, format='mp3', bitrate='192k')
                print(f"✅ 轉檔完成: {mp3_path}")
                try:
                    os.remove(wav_path)
                except Exception:
                    pass
                # record last created path on the flush_done_event if available
                try:
                    if flush_done_event is not None:
                        try:
                            setattr(flush_done_event, '_last_path', mp3_path)
                        except Exception:
                            pass
                except Exception:
                    pass
                if flush_done_event is not None and flush_done_event.is_set():
                    try:
                        flush_done_event.set()
                    except Exception:
                        pass
                return mp3_path
            except Exception as e:
                print(f"⚠️ 轉檔成 MP3 失敗: {e}")
                return wav_path

    return None


class BackgroundRecorder:
    def __init__(self, out_base, recording_event):
        self.out_base = out_base
        self.recording_event = recording_event
        self.flush_event = threading.Event()
        self.flush_done_event = threading.Event()
        self._thread = None
        self._rec_path = None

    def _runner(self):
        path = _background_record_to_file(self.out_base, self.recording_event, self.flush_event, self.flush_done_event)
        self._rec_path = path
        try:
            globals()['_azure_rec_path'] = path
        except Exception:
            pass

    def start(self):
        self._thread = threading.Thread(target=self._runner, daemon=True)
        self._thread.start()

    def join(self, timeout=None):
        if self._thread is not None:
            try:
                self._thread.join(timeout)
            except Exception:
                pass

    def flush(self, timeout: float = 5.0) -> bool:
        try:
            try:
                # clear any previous recorded path
                if hasattr(self.flush_done_event, '_last_path'):
                    try:
                        delattr(self.flush_done_event, '_last_path')
                    except Exception:
                        try:
                            setattr(self.flush_done_event, '_last_path', None)
                        except Exception:
                            pass
            except Exception:
                pass
            self.flush_event.set()
            ok = self.flush_done_event.wait(timeout)
            # return the last created path if available (caller treats non-None as success)
            try:
                path = getattr(self.flush_done_event, '_last_path', None)
            except Exception:
                path = None
            return path
        except Exception:
            return None

    @property
    def rec_path(self):
        return self._rec_path
