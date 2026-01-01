from PySide6 import QtWidgets, QtCore, QtUiTools, QtWebEngineWidgets, QtGui
import os
import threading
import time
from datetime import datetime
import logging
import json
from TranscribeWorker import TranscribeWorker
from ApplicantDialog import ApplicantDialog
from FetchThread import FetchApiThread
from followups import generate_followups_for_latest_qa

# module logger
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')

UI_PATH = os.path.join(os.path.dirname(__file__), 'copilot_form.ui')

class CopilotFormUI(QtWidgets.QWidget):
    flushDoneSignal = QtCore.Signal(bool, str, str)
    followupsReady = QtCore.Signal(object)
    # emitted when a question's score is updated; listeners should recompute aggregate
    scoreUpdated = QtCore.Signal()

    def _create_question_store_object(self, question_key: str):
        if question_key not in self._question_store:
            self._question_store[question_key] = {'mp3_list': [], 'mp3_text': [], 'stt_text': [], 'ai_converted_result': '', 'ai_summary': ''}

    # 把 mp3記錄到store, 另外呼叫LLM轉錄音檔並更新摘要
    def _add_mp3_into_store(self, question_key: str, mp3_path: str):
        try:
            # self._create_question_store_object(question_key)
       
            # append mp3 path if not already present
            if mp3_path not in self._question_store[question_key]['mp3_list']:
                self._question_store[question_key]['mp3_list'].append(mp3_path)

                logger.info(f"_add_mp3_into_store: mp3 {mp3_path} added to question_key {question_key}")

                # spawn a background thread to transcribe the local mp3 and accumulate result
                def _transcribe_and_accumulate(qk: str, path: str):
                    try:
                        # import here to avoid import cycles at module load
                        import google_genai_local_mp3

                        # perform transcription (may raise)
                        text = google_genai_local_mp3.transcribe_local_mp3(path)

                        # store the transcription result into mp3_text list
                        with self._question_store_lock:
                            self._create_question_store_object(qk)
                            if 'mp3_text' not in self._question_store[qk] or self._question_store[qk]['mp3_text'] is None:
                                self._question_store[qk]['mp3_text'] = []
                            self._question_store[qk]['mp3_text'].append(text)

                    except Exception:
                        logger.exception("_transcribe_and_accumulate failed for mp3: %s", path)

                    # 把這個問題的mp3_text, stt_text合併後送去genai做整合
                    try:
                        from ai_summary import merge_text_and_summary
                        summary_json = merge_text_and_summary(self._question_store[qk]['stt_text'], self._question_store[qk]['mp3_text'])

                        # summary_json = json.loads(summary)
                        ai_text = summary_json.get('ai_text') if isinstance(summary_json, dict) else None
                        ai_summary = summary_json.get('ai_summary') if isinstance(summary_json, dict) else None

                        print(f"Generated merge text for question_key {qk}: {ai_text}")
                        print(f"Generated summary for question_key {qk}: {ai_summary}")

                        self._question_store[qk]['ai_converted_result'] = ai_text
                        self._question_store[qk]['ai_summary'] = ai_summary

                        # 在 UI 主線程更新摘要文字框（aiTextEdit），使用 singleShot 保證在 Qt 主線程執行
                        try:
                            sn = globals().get('_azure_summary_notifier')
                            if sn is not None:
                                sn.summaryReady.emit(ai_summary or '', ai_text or '')
                            else:
                                logger.warning('_azure_summary_notifier not found in globals, falling back to singleShot')

                        except Exception:
                            logger.exception('Failed to schedule UI update for ai_summary')

                        
                    except Exception:
                        logger.exception("Failed to import merge_text_and_summary from google_genai_summary")



                th = threading.Thread(target=_transcribe_and_accumulate, args=(question_key, mp3_path), daemon=True)
                th.start()
            else:
                logger.info(f"_add_mp3_into_store: mp3 {mp3_path} already exists for question_key {question_key}")

        except Exception:
            logger.exception("_add_mp3_into_list failed")

    # 使用 LLM 評分特定問題
    def _score_question(self, question_key: str):
        try:
            logger.info(f"_score_question called for question_key: {question_key}")

            from scoring import score_interview_answers

            question = self._question_store[question_key].get('question', '')
            conversation_history = self._question_store[question_key].get('ai_converted_result', '')
            weight = self._question_store[question_key].get('weight', 1.0)

            response = score_interview_answers(
                conversation=conversation_history,
                questions=question)

            print(f'Scoring Result for {question_key}: {response.final_pct} / {response.max_points}')
            print(f'summary: {response.one_line_summary}')

            self._question_store[question_key]['score'] = response.final_pct
            logger.info(f"_score_question: score for {question_key} updated to {response.final_pct}")
            # notify listeners to recompute aggregate score and update UI
            try:
                self.scoreUpdated.emit()
            except Exception:
                logger.exception('Failed to emit scoreUpdated signal')
    
            self.call_api_to_update_question(question_key)

            return response

        except Exception:
            logger.exception("_score failed")
            return None

    def call_api_to_update_question(self, question_key: str) -> bool:
        """Send question update to HRMIS API using data from `self._question_store[question_key]`.

        Payload format:
        {
            "applicant_id": 4,
            "question_id": 1,
            "transcript": "...",
            "summary": "...",
            "score": 20.0
        }

        Returns True if HTTP POST succeeded (2xx), False otherwise.
        """
        try:
            logger.info(f"call_api_to_update_question called for question_key: {question_key}")
            
            hrmis_base = os.environ.get('HRMIS_API_URL')
            if not hrmis_base:
                logger.error('HRMIS_API_URL not set; cannot call update_question')
                return False

            if question_key not in self._question_store:
                logger.error(f'call_api_to_update_question: unknown question_key {question_key}')
                return False

            # collect data under lock to avoid races
            with self._question_store_lock:
                qobj = dict(self._question_store.get(question_key, {}))

            applicant_id = getattr(self, 'selected_applicant_id', None)
            if applicant_id is None:
                logger.error('call_api_to_update_question: no applicant_id available')
                return False

            question_id = qobj.get('question_id') or qobj.get('question_id', None)

            # transcript: prefer ai_converted_result, otherwise join stt_text and mp3_text
            transcript = qobj.get('ai_converted_result') or ''
            if not transcript:
                parts = []
                try:
                    parts.extend(qobj.get('stt_text', []) or [])
                    parts.extend(qobj.get('mp3_text', []) or [])
                except Exception:
                    logger.exception('call_api_to_update_question: failed collecting transcript parts')
                transcript = ' '.join([p for p in parts if p])

            summary = qobj.get('ai_summary') or ''
            score = qobj.get('score', 0.0) or 0.0

            payload = {
                'applicant_id': int(applicant_id),
                'question_id': int(question_id) if question_id is not None else None,
                'transcript': transcript,
                'summary': summary,
                'score': float(score)
            }

            # sanity: question_id must be present
            if payload['question_id'] is None:
                logger.error('call_api_to_update_question: question_id missing; aborting')
                return False

            url = hrmis_base.rstrip('/') + '/api/interview_questions/update_question'

            # Use requests (assumed available from pyproject.toml)
            import requests
            try:
                resp = requests.post(url, json=payload, timeout=8)
                status = getattr(resp, 'status_code', None)
                body = getattr(resp, 'text', '')
                logger.info(f'call_api_to_update_question: requests POST {url} -> status {status}, body: {body}')
                return 200 <= int(status) < 300
            except Exception:
                logger.exception('call_api_to_update_question: requests POST failed')
                return False

        except Exception:
            logger.exception('call_api_to_update_question: unexpected error')
            return False

    def _post_update_interview_result(self, applicant_id: int, result: str) -> bool:
        """POST applicant interview result to HRMIS endpoint.

        Returns True on success (HTTP 2xx), False otherwise.
        """
        try:
            hrmis_base = os.environ.get('HRMIS_API_URL')
            if not hrmis_base:
                logger.error('_post_update_interview_result: HRMIS_API_URL not set')
                return False

            url = hrmis_base.rstrip('/') + '/api/applicants/updateInterviewResult'
            import requests
            payload = {'applicant_id': int(applicant_id), 'result': result}
            try:
                resp = requests.post(url, json=payload, timeout=8)
                status = getattr(resp, 'status_code', None)
                body = getattr(resp, 'text', '')
                logger.info(f'_post_update_interview_result: POST {url} -> status {status}, body: {body}')
                return 200 <= int(status) < 300
            except Exception:
                logger.exception('_post_update_interview_result: requests POST failed')
                return False

        except Exception:
            logger.exception('_post_update_interview_result: unexpected error')
            return False

    def _confirm_and_update_result(self, result_str: str):
        """Confirm recording/questions state and update interview result in background."""
        try:
            logger.info(f"_confirm_and_update_result invoked with result={result_str}")
            need_confirm = False
            reasons = []
            # if recording is active, ask for confirmation (do not stop yet)
            try:
                if getattr(self, 'rec_on', False):
                    need_confirm = True
                    reasons.append('目前仍在錄音中')
            except Exception:
                logger.exception('Failed checking rec_on flag')

            # check remaining questions: if table has rows we assume some questions remain
            try:
                if getattr(self, 'tableWidget', None) is not None and self.tableWidget.rowCount() > 0:
                    need_confirm = True
                    reasons.append(f'尚有 {self.tableWidget.rowCount()} 題未完成')
            except Exception:
                logger.exception('_confirm_and_update_result: failed checking tableWidget')

            if need_confirm:
                msg = '；'.join(reasons) + f'。確定要將面試結果設為「{"通過" if result_str=="pass" else "不通過"}」嗎？'
                resp = QtWidgets.QMessageBox.question(self, '確認', msg, QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
                if resp != QtWidgets.QMessageBox.Yes:
                    return


            # user confirmed — if recording is still active, stop it now
            try:
                if getattr(self, 'rec_on', False):
                    logger.info('_confirm_and_update_result: stopping active recording after user confirmation')
                    try:
                        self._toggle_rec()
                    except Exception:
                        logger.exception('Failed to stop recording via _toggle_rec')
            except Exception:
                logger.exception('Error while attempting to stop recording after confirmation')

            applicant_id = getattr(self, 'selected_applicant_id', None)
            if applicant_id is None:
                QtWidgets.QMessageBox.warning(self, '錯誤', '尚未選擇應徵者，無法更新結果')
                return

            # disable buttons while updating
            try:
                if getattr(self, 'passBtn', None) is not None:
                    self.passBtn.setEnabled(False)
                if getattr(self, 'rejectBtn', None) is not None:
                    self.rejectBtn.setEnabled(False)
            except Exception:
                logger.exception('Failed to disable pass/reject buttons')

            def _worker(aid, res_str):
                ok = self._post_update_interview_result(aid, res_str)
                # notify user on main thread
                def _notify():
                    if ok:
                        QtWidgets.QMessageBox.information(self, '完成', '面試結果已更新')
                    else:
                        QtWidgets.QMessageBox.warning(self, '失敗', '更新面試結果失敗，請查看日誌')
                    # re-enable buttons only on failure so user can retry
                    if not ok:
                        try:
                            if getattr(self, 'passBtn', None) is not None:
                                self.passBtn.setEnabled(True)
                            if getattr(self, 'rejectBtn', None) is not None:
                                self.rejectBtn.setEnabled(True)
                        except Exception:
                            logger.exception('Failed to re-enable pass/reject buttons')

                try:
                    QtCore.QTimer.singleShot(0, _notify)
                except Exception:
                    logger.exception('Failed to schedule notification after update')

            t = threading.Thread(target=_worker, args=(applicant_id, result_str), daemon=True)
            t.start()

        except Exception:
            logger.exception('_confirm_and_update_result: unexpected error')

    def on_pass_clicked(self):
        try:
            logger.info('on_pass_clicked invoked')
            self._confirm_and_update_result('pass')
        except Exception:
            logger.exception('on_pass_clicked failed')

    def on_reject_clicked(self):
        try:
            logger.info('on_reject_clicked invoked')
            self._confirm_and_update_result('fail')
        except Exception:
            logger.exception('on_reject_clicked failed')

    # Recompute aggregated weighted score based on rows present in pickedTable
    def _recompute_and_update_score(self):
        logger.info("_recompute_and_update_score called")
        try:
            total_weight = 0.0
            weighted_sum = 0.0

            if getattr(self, 'pickedTable', None) is None:
                avg = 0.0
            else:
                for r in range(self.pickedTable.rowCount()):
                    try:
                        itm = self.pickedTable.item(r, 0)
                        qid = itm.data(QtCore.Qt.UserRole) if itm is not None else None
                        if qid is None:
                            continue
                        qkey = f'q{qid}' if not str(qid).startswith('q') else str(qid)
                        if qkey not in self._question_store:
                            continue
                        score = self._question_store[qkey].get('score', None)
                        weight = self._question_store[qkey].get('weight', 1.0) or 1.0
                        if score is None:
                            continue
                        try:
                            s = float(score)
                            w = float(weight)
                            weighted_sum += s * w
                            total_weight += w
                        except Exception:
                            logger.exception(f"Invalid score/weight for {qkey}: score={score}, weight={weight}")
                    except Exception:
                        logger.exception('Error reading pickedTable row for scoring')

                avg = (weighted_sum / total_weight) if total_weight > 0 else 0.0

            # update UI label if present
            try:
                if getattr(self, 'scoreValueLabel', None) is not None:
                    # display as integer percent
                    self.scoreValueLabel.setText(f"{avg:.0f}")
                    logger.info(f"_recompute_and_update_score: updated scoreValueLabel to {avg:.0f}")
            except Exception:
                logger.exception('Failed to update scoreValueLabel')

        except Exception:
            logger.exception('_recompute_and_update_score failed')

    # 處理 flush 完成事件
    def _flush_done_handler(self, ok: bool, mp3_path: str = None, question_id: str = None):
        try:
            logger.info(f"INFO: _flush_done_handler invoked - ok={ok}, mp3_path={mp3_path}, question_id={question_id}")

            # early return, flushBtn存在時才處理
            # if there is no flush button, nothing to update
            if getattr(self, 'flushBtn', None) is None:
                return
            
            self.flushBtn.setEnabled(True)
            if ok:
                self.flushBtn.setText('完成')

                if mp3_path:
                    logger.info(f'_flush_done_handler 已產生: {mp3_path}')

                    qkey = f'q{question_id}'
                    # self._add_mp3_into_store(qkey, mp3_path)

                    # 進行評分
                    self._score_question(qkey)
            else:
                self.flushBtn.setText('失敗')
                logger.error('未能確認輸出檔案，請檢查 console 與 mp3/ 目錄')
        except Exception:
            logger.exception("_flush_done_handler: unexpected error")

    def get_flush_function(self):
        try:
            import AzureConversationTranscriber
            flush_fn = getattr(AzureConversationTranscriber, '_azure_flush_current_segment', None)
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
        self.selectApplicantBtn = self.findChild(QtWidgets.QPushButton, 'selectApplicantBtn')
        self.generateBtn = self.findChild(QtWidgets.QPushButton, 'generateBtn')
        self.tableWidget = self.findChild(QtWidgets.QTableWidget, 'tableWidget')

        # 初始狀態: 未選擇應徵者時將主要動作按鈕設為 disabled
        try:
            if getattr(self, 'passBtn', None) is not None:
                self.passBtn.setEnabled(False)
            if getattr(self, 'rejectBtn', None) is not None:
                self.rejectBtn.setEnabled(False)
            if getattr(self, 'recBtn', None) is not None:
                self.recBtn.setEnabled(False)
            if getattr(self, 'generateBtn', None) is not None:
                self.generateBtn.setEnabled(False)
        except Exception:
            logger.exception('Failed to set initial enabled state for action buttons')

        # 調整選擇應徵者與分數區塊高度，使其與 PASS/REJECT 區塊一致
        try:
            # make applicant panel and score frame match controlFrame height (72)
            applicant_panel = self.findChild(QtWidgets.QWidget, 'applicantPanel')
            score_frame = self.findChild(QtWidgets.QWidget, 'scoreFrame')
            target_h = 72
            if applicant_panel is not None:
                try:
                    applicant_panel.setMaximumHeight(target_h)
                except Exception:
                    pass
            if score_frame is not None:
                try:
                    score_frame.setMaximumHeight(target_h)
                except Exception:
                    pass

            if getattr(self, 'selectApplicantBtn', None) is not None:
                try:
                    # match dimensions to PASS button if available
                    pass_btn = getattr(self, 'passBtn', None) or self.findChild(QtWidgets.QPushButton, 'passBtn')
                    if pass_btn is not None:
                        try:
                            sz = pass_btn.sizeHint()
                            # set width to at least pass button width, and match height
                            self.selectApplicantBtn.setMinimumWidth(max(self.selectApplicantBtn.minimumWidth(), sz.width()))
                            self.selectApplicantBtn.setMinimumHeight(sz.height())
                        except Exception:
                            # fallback to reasonable default
                            self.selectApplicantBtn.setMinimumSize(110, 52)
                    else:
                        self.selectApplicantBtn.setMinimumSize(110, 52)

                    sbf = self.selectApplicantBtn.font(); sbf.setPointSize(12); self.selectApplicantBtn.setFont(sbf)
                except Exception:
                    logger.exception('Failed to adjust selectApplicantBtn size')
        except Exception:
            logger.exception('Failed to normalize applicant/score heights')

        # checkbox 置中的class
        # Delegate for larger centered checkboxes in the first column
        try:
            from CenteredCheckBoxDelegate import CenteredCheckBoxDelegate
        except Exception:
            logger.exception("Failed to import CenteredCheckBoxDelegate")
            CenteredCheckBoxDelegate = None

        # make checkbox single-line height size
        self._checkbox_delegate = CenteredCheckBoxDelegate(self, size=20)
        #self.aiTextEdit = self.findChild(QtWidgets.QTextEdit, 'aiTextEdit')
        self.timelineTextEdit = self.findChild(QtWidgets.QTextEdit, 'timelineTextEdit')
        self.extTextEdit = self.findChild(QtWidgets.QTextEdit, 'extTextEdit')

        try:
            # Increase font size for readability. Use both QFont and stylesheet
            # so that widget chrome and content both render larger across platforms.
 
            try:
                self.timelineTextEdit.setFontPointSize(16)
            except Exception:
                pass

            # f = self.extTextEdit.font()
            # f.setPointSize(16)
            # self.extTextEdit.setFont(f)
            # try:
            #     self.extTextEdit.setStyleSheet('font-size:16pt;')
            # except Exception:
            #     pass
            try:
                self.extTextEdit.setFontPointSize(16)
            except Exception:
                pass
        except Exception:
            logger.exception("sttTextEdit: setting font failed")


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
                            try:
                                self.flushBtn.setEnabled(False)
                            except Exception:
                                logger.exception('Failed to set flushBtn initial disabled state')
                        gen_layout.addWidget(self.flushBtn)
                        # 隱藏輸出按鈕（flushBtn），使用者要求不顯示此按鈕
                        try:
                            self.flushBtn.hide()
                        except Exception:
                            logger.exception('Failed to hide flushBtn')


                        # connect click handler
                        # 按下 輸出 (flush)會呼叫
                        # 勾選上面問題時也會呼叫
                        def flush_current_sound():
                            logger.info("flush_current_sound called")

                            try:

                                # azure_stt.flush_current_recording_segment
                                flush_fn = self.get_flush_function()
                                if not flush_fn:
                                    QtWidgets.QMessageBox.information(self, 'Info', '尚未啟動錄音或無 flush 功能')
                                    return

                                # 連接 flushDone Signal 到處理程序
                                self.flushDoneSignal.connect(self._flush_done_handler, QtCore.Qt.ConnectionType.UniqueConnection)
                                
                                logger.info(f"flush button pressed at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                                self.flushBtn.setEnabled(False)
                                self.flushBtn.setText('輸出中...')

                                # 啟動一個執行緒來執行 _save_mp3_worker, 讓UI不會卡住
                                def _save_mp3_worker_when_flush(top_question_id=None):
                                    start_ts = time.time()
                                    start_ts_str = datetime.fromtimestamp(start_ts).strftime('%Y-%m-%d %H:%M:%S')
                                    logger.info(f"_save_mp3_worker_when_flush started at {start_ts_str}")
                                    ok = False
                                    mp3_path = None
                                    res = None


                                    try:
                                        # prefer calling blocking form with a short timeout so recorder has time to write file

                                        try:
                                            res = flush_fn(timeout = 5.0)
                                        except Exception:
                                            logger.exception('flush_fn call error')
                                            res = None

                                        mp3_path = res
                                        ok = True

                                        # if OK, attempt to find new mp3 in mp3/ dir created after start_ts
                                        try:
                                            mp3_dir = os.path.join(os.path.dirname(__file__), 'mp3')
                                            # immediate scan + short polling to tolerate async conversion
                                            found = None
                                            def scan_once():
                                                cand = []
                                                if os.path.isdir(mp3_dir):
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
                                                    return cand[0][1]
                                                return None

                                            # first immediate attempt
                                            if os.path.isdir(mp3_dir):
                                                found = scan_once()

                                            # if not found, poll briefly for conversion to finish
                                            if not found:
                                                end_time = time.time() + 6.0
                                                while time.time() < end_time and not found:
                                                    time.sleep(0.4)
                                                    found = scan_once()

                                            if found:
                                                mp3_path = found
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

                                            # attempt to emit signal (best-effort), include question id
                                            qid_str = str(top_question_id) if top_question_id is not None else None
                                            self.flushDoneSignal.emit(ok, mp3_path, qid_str)
                                        except Exception:
                                            logger.exception("flush worker: unexpected error in finally block")

                                # determine current top question id (if any) and pass to worker
                                top_qid = None
                                try:
                                    if getattr(self, 'tableWidget', None) is not None and self.tableWidget.rowCount() > 0:
                                        it_top = self.tableWidget.item(0, 0)
                                        if it_top is not None:
                                            top_qid = it_top.data(QtCore.Qt.UserRole)
                                except Exception:
                                    top_qid = None

                                # mark flush intent so mp3 callback uses this question id (short-lived)
                                try:
                                    self._flush_intended_question_id = top_qid
                                    self._flush_intended_ts = time.time()
                                except Exception:
                                    logger.exception('Failed to set _flush_intended markers')


                                logger.info(f'starting _save_mp3_worker_when_flush with top_qid={top_qid}')
                                # start background thread to save mp3 with top_qid as argument
                                t = threading.Thread(target=_save_mp3_worker_when_flush, args=(top_qid,), daemon=True)
                                t.start()

                            except Exception as e:
                                logger.exception("flush click error: %s", e)

                        self.flushBtn.clicked.connect(flush_current_sound)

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


        # also connect the scoreUpdated signal to trigger recompute
        try:
            self.scoreUpdated.connect(self._recompute_and_update_score)
        except Exception:
            logger.exception('scoreUpdated connect failed')

        # transcription worker state (set `self.azure_transcriber` externally)
        self._transcribe_thread = None
        self._transcribe_worker = None
        self.azure_transcriber = None
        # per-question transcription accumulator and periodic summary timer
        self._rec_question_acc = {}
        # per-question persistent storage for related data
        # keys are like 'q123' or '__top'
        self._question_store = {}
        # lock to protect concurrent access to _question_store from background threads
        self._question_store_lock = threading.Lock()
        self._summary_timer = None
        # flush intent markers: populated when a flush is initiated so mp3 callbacks
        # can associate the resulting file with the intended question.
        self._flush_intended_question_id = None
        self._flush_intended_ts = 0


        # register callback for background recorder mp3 events
        try:
            # prefer registering callback directly into BackgroundRecorder module globals
            try:
                import BackgroundRecorder
                # create a small QObject notifier with a signal so background threads can emit safely
                class _MP3Notifier(QtCore.QObject):
                    mp3Ready = QtCore.Signal(str)

                notifier = _MP3Notifier(self)
                try:
                    notifier.mp3Ready.connect(self._record_mp3_path)
                except Exception:
                    logger.exception('Failed to connect notifier.mp3Ready to _record_mp3_path')



                # create a summary notifier so background threads can emit summaries to the UI
                class _SummaryNotifier(QtCore.QObject):
                    summaryReady = QtCore.Signal(str, str)

                summary_notifier = _SummaryNotifier(self)
                try:
                    def _on_summary_ready(ai_summary, ai_text):
                        try:
                            if getattr(self, 'timelineTextEdit', None) is not None and ai_summary is not None:
                                self.timelineTextEdit.setPlainText(ai_summary)
                        except Exception:
                            logger.exception('summary_notifier: failed to set timelineTextEdit')

                        try:
                            if getattr(self, 'aiDialogTextEdit', None) is not None and ai_text is not None:
                                self.aiDialogTextEdit.setPlainText(ai_text)
                        except Exception:
                            logger.exception('summary_notifier: failed to set aiDialogTextEdit')

                    summary_notifier.summaryReady.connect(_on_summary_ready)
                except Exception:
                    logger.exception('Failed to connect summary notifier')

                globals()['_azure_summary_notifier'] = summary_notifier
                logger.info('Registered _azure_summary_notifier in globals')

                # register user callback to emit the notifier signal (thread-safe queued delivery)
                BackgroundRecorder._azure_recorder_mp3_user_callback = (lambda p, n=notifier: n.mp3Ready.emit(p))
                logger.info(f"Registered _azure_recorder_mp3_user_callback on BackgroundRecorder: {repr(getattr(BackgroundRecorder, '_azure_recorder_mp3_user_callback', None))}")
                # also keep a local reference in this module namespace for redundancy
                globals()['_azure_recorder_mp3_user_callback'] = BackgroundRecorder._azure_recorder_mp3_user_callback
                globals()['_azure_recorder_mp3_notifier'] = notifier
                logger.info(f"Also stored _azure_recorder_mp3_user_callback and notifier in copilot_form_ui_loader globals")
            except Exception:
                # fallback: register in this module's globals (older approach)
                # globals()['_azure_recorder_mp3_user_callback'] = (lambda p: QtCore.QTimer.singleShot(0, lambda: self._record_mp3_path(p)))
                logger.info(f"Registered _azure_recorder_mp3_user_callback in copilot_form_ui_loader globals: {repr(globals().get('_azure_recorder_mp3_user_callback'))}")


        except Exception:
            logger.exception("Failed to register _azure_recorder_mp3_callback")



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

        # 左上角放Logo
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
                
                # 讓 logo 可以被點擊來觸發 _show_question_store_dialog
                try:
                    # 創建事件過濾器來處理點擊
                    class LogoEventFilter(QtCore.QObject):
                        def __init__(self, parent, callback):
                            super().__init__(parent)
                            self.callback = callback
                        
                        def eventFilter(self, obj, event):
                            if event.type() == QtCore.QEvent.MouseButtonPress:
                                try:
                                    logger.info("Logo 被點擊 - 觸發檢視Store對話框")
                                    self.callback()
                                    return True
                                except Exception:
                                    logger.exception("Logo click handler failed")
                            return False
                    
                    # 安裝事件過濾器
                    self._logo_event_filter = LogoEventFilter(self, self._show_question_store_dialog)
                    title_label.installEventFilter(self._logo_event_filter)
                    # 設置游標為手型，表示可點擊
                    title_label.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
                except Exception:
                    logger.exception("Failed to make logo clickable")
                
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
                # try:
                #     self.selectApplicantBtn = QtWidgets.QPushButton('選擇應徵者', control_frame)
                #     self.selectApplicantBtn.setObjectName('selectApplicantBtn')
                #     sbf = self.selectApplicantBtn.font(); sbf.setPointSize(12); self.selectApplicantBtn.setFont(sbf)
                #     ctl_layout.addWidget(self.selectApplicantBtn)
                # except Exception:
                #     logger.exception("selectApplicantBtn creation failed in controlFrame")
                #     self.selectApplicantBtn = None
                # keep a reference for later
                self._pass_reject_panel = control_frame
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

        # 確保在 PASS 按鈕完成所有設定之後，再同步調整選擇應徵者按鈕高度以配合 UI
        try:
            pass_btn = getattr(self, 'passBtn', None) or self.findChild(QtWidgets.QPushButton, 'passBtn')
            if pass_btn is not None and getattr(self, 'selectApplicantBtn', None) is not None:
                try:
                    sz = pass_btn.sizeHint()
                    self.selectApplicantBtn.setMinimumWidth(max(self.selectApplicantBtn.minimumWidth(), sz.width()))
                    self.selectApplicantBtn.setMinimumHeight(sz.height())
                    # also mirror font and icon if any
                    try:
                        self.selectApplicantBtn.setFont(pass_btn.font())
                    except Exception:
                        pass
                except Exception:
                    logger.exception('Failed to align selectApplicantBtn to passBtn after icons setup')
        except Exception:
            logger.exception('Post-action-button sizing failed')

        # 如果上面仍不同步，延遲一次在事件循環後強制使用 PASS 實際高度
        try:
            def _align_after_show():
                try:
                    pb = getattr(self, 'passBtn', None) or self.findChild(QtWidgets.QPushButton, 'passBtn')
                    sab = getattr(self, 'selectApplicantBtn', None)
                    if pb is None or sab is None:
                        return
                    h = pb.height() if pb.height() > 0 else pb.sizeHint().height()
                    w = pb.width() if pb.width() > 0 else pb.sizeHint().width()
                    try:
                        sab.setFixedHeight(h)
                        sab.setMinimumWidth(w)
                    except Exception:
                        try:
                            sab.setMinimumSize(w, h)
                        except Exception:
                            pass
                    # also adjust containing panels
                    try:
                        ap = self.findChild(QtWidgets.QWidget, 'applicantPanel')
                        sf = self.findChild(QtWidgets.QWidget, 'scoreFrame')
                        if ap is not None:
                            ap.setFixedHeight(h + 16)
                        if sf is not None:
                            sf.setFixedHeight(h + 16)
                    except Exception:
                        pass
                except Exception:
                    logger.exception('_align_after_show failed')

            try:
                QtCore.QTimer.singleShot(0, _align_after_show)
            except Exception:
                _align_after_show()
        except Exception:
            logger.exception('Deferred align scheduling failed')

        # find embedded web view (left column)
        self.webView = self.findChild(QtWebEngineWidgets.QWebEngineView, 'webView')

        # if present, load a default URL (modify as needed)
        if self.webView:
            # default to blank page; will load applicant view when one is selected
            try:
                self.webView.setUrl(QtCore.QUrl('about:blank'))
            except Exception:
                logger.exception("webView: setUrl failed")

            # ===== 新增：注入自訂 CSS =====
            def inject_custom_css():
                """在頁面載入完成後注入自訂 CSS"""
                custom_css = """
                <style>
                /* 整體頁面樣式 */
                body {
                    font-family: 'Microsoft JhengHei', 'PingFang TC', -apple-system, sans-serif;
                    font-size: 16px;
                    line-height: 1.6;
                    color: #333;
                    padding: 20px;
                    max-width: 1200px;
                    margin: 0 auto;
                }
                
                /* 標題樣式 */
                h1, h2, h3 {
                    font-weight: 600;
                    margin-top: 24px;
                    margin-bottom: 12px;
                    color: #1976d2;
                }
                
                h1 { font-size: 28px; }
                h2 { font-size: 22px; }
                h3 { font-size: 18px; }
                
                /* 段落間距 */
                p {
                    margin-bottom: 12px;
                }
                
                /* 清單樣式 */
                ul, ol {
                    padding-left: 24px;
                    margin-bottom: 16px;
                }
                
                li {
                    margin-bottom: 8px;
                }
                
                /* 區塊容器 */
                .section {
                    background: #f5f7f9;
                    padding: 16px;
                    border-radius: 8px;
                    margin-bottom: 16px;
                }
                
                /* 表格樣式 */
                table {
                    width: 100%;
                    border-collapse: collapse;
                    margin-bottom: 20px;
                }
                
                th, td {
                    padding: 12px;
                    text-align: left;
                    border-bottom: 1px solid #e0e0e0;
                }
                
                th {
                    background-color: #d6eaf8;
                    font-weight: 600;
                    font-size: 16px;
                }
                
                /* 標籤/按鈕樣式 */
                .tab-button, button {
                    font-size: 16px;
                    padding: 10px 20px;
                    border-radius: 6px;
                    border: none;
                    cursor: pointer;
                    background: #1976d2;
                    color: white;
                    margin-right: 8px;
                }
                
                .tab-button:hover, button:hover {
                    background: #2a79c6;
                }
                
                /* 強調文字 */
                strong, b {
                    font-weight: 600;
                    color: #1565c0;
                }
                
                /* 連結樣式 */
                a {
                    color: #1976d2;
                    text-decoration: none;
                }
                
                a:hover {
                    text-decoration: underline;
                }
                </style>
                """
                
                # 使用 JavaScript 注入 CSS
                js_code = f"""
                (function() {{
                    var style = document.createElement('style');
                    style.textContent = `{custom_css}`;
                    document.head.appendChild(style);
                }})();
                """
                
                try:
                    self.webView.page().runJavaScript(js_code)
                    logger.info("Custom CSS injected successfully")
                except Exception:
                    logger.exception("Failed to inject custom CSS")
            
            # 連接載入完成信號
            try:
                self.webView.loadFinished.connect(lambda ok: inject_custom_css() if ok else None)
            except Exception:
                logger.exception("Failed to connect loadFinished signal")

        # adjust table header so the last column (題目) stretches to fill remaining space
        if self.tableWidget:
            header = self.tableWidget.horizontalHeader()
            header.setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
            header.resizeSection(0, 60)
            header.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
            
            # ensure the題目 column stretches to fill remaining space
            try:
                header.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
            except Exception:
                logger.exception("tableWidget: setSectionResizeMode stretch failed")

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
            try:
                self.passBtn.clicked.connect(self.on_pass_clicked, QtCore.Qt.ConnectionType.UniqueConnection)
            except Exception:
                logger.exception('Failed to connect passBtn to handler')
        if self.rejectBtn:
            try:
                self.rejectBtn.clicked.connect(self.on_reject_clicked, QtCore.Qt.ConnectionType.UniqueConnection)
            except Exception:
                logger.exception('Failed to connect rejectBtn to handler')
        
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
            # connect a signal to update UI from worker thread
            try:
                def _on_followups_ready(payload):
                    try:
                        out_text, results = payload
                    except Exception:
                        out_text = str(payload)
                        results = None

                    try:
                        if getattr(self, 'extTextEdit', None) is not None:
                            self.extTextEdit.setPlainText(out_text)
                    except Exception:
                        logger.exception('Failed to update extTextEdit with results (signal)')
                    # try:
                    #     if getattr(self, 'timelineTextEdit', None) is not None:
                    #         status_line = '已產生追問' if results else '未產生追問或發生錯誤'
                    #         self.timelineTextEdit.append(status_line)
                    # except Exception:
                    #     logger.exception('Failed to append status to timelineTextEdit (signal)')
                    
                    try:
                        self.generateBtn.setEnabled(True)
                        self.generateBtn.setText('產生')
                    except Exception:
                        pass

                    try:
                        if not results:
                            QtWidgets.QMessageBox.information(self, 'Info', '未產生追問或發生錯誤，請查看日誌')
                    except Exception:
                        pass

                self.followupsReady.connect(_on_followups_ready)
            except Exception:
                logger.exception('Failed to connect followupsReady signal')

            def _on_generate_clicked():
                logger.info("生成按鈕被按下 - 開始產生追問問題")
                try:
                    # UI: show busy message immediately and disable button
                    try:
                        if getattr(self, 'extTextEdit', None) is not None:
                            self.extTextEdit.setPlainText('產生中, 請稍等')
                    except Exception:
                        logger.exception('Failed to set extTextEdit to busy message')

                    try:
                        self.generateBtn.setEnabled(False)
                        self.generateBtn.setText('產生中...')
                    except Exception:
                        pass

                    # gather inputs for generator
                    def _worker():
                        try:
                            # determine question (top row, column 2) if present
                            question = ''
                            question_id = None
                            try:
                                if getattr(self, 'tableWidget', None) is not None and self.tableWidget.rowCount() > 0:
                                    # get question text from column 2
                                    it = self.tableWidget.item(0, 2)
                                    if it is not None:
                                        question = it.text() or ''
                                    # get question id from column 0's UserRole data
                                    it_id = self.tableWidget.item(0, 0)
                                    if it_id is not None:
                                        question_id = it_id.data(QtCore.Qt.UserRole)
                            except Exception:
                                logger.exception('Failed to read question from tableWidget')

                            logger.info(f'Generating followups for question: {question}, question_id: {question_id}')

                            # conversation: use current question's ai_converted_result from question_store
                            conversation = ''
                            try:
                                if question_id:
                                    # question_id is a number, need to use q{question_id} format as key
                                    question_key = f'q{question_id}'
                                    if question_key in self._question_store:
                                        conversation = self._question_store[question_key].get('ai_converted_result', '')
                                        logger.info(f'conversation for followups (from {question_key}): {conversation}')
                                    else:
                                        logger.warning(f'{question_key} not found in _question_store, using empty conversation')
                                else:
                                    logger.warning(f'question_id is None, using empty conversation')
                            except Exception:
                                logger.exception('Failed to retrieve conversation from _question_store')
                                conversation = ''

                            # call the followups generator (use my_llm_call by default)
                            try:
                                results = generate_followups_for_latest_qa(
                                    question=question,
                                    conversation=conversation,
                                    num_questions=3,
                                )
                            except Exception as e:
                                logger.exception('generate_followups_for_latest_qa failed')
                                results = []

                            # format results for display
                            try:
                                if results:
                                    lines = []
                                    for i, fq in enumerate(results):
                                        try:
                                            qtext = getattr(fq, 'question', str(fq))
                                        except Exception:
                                            qtext = str(fq)
                                        lines.append(f"{i+1}. {qtext}")
                                    out_text = '\n'.join(lines)

                                else:
                                    out_text = '未產生追問或發生錯誤'
                            except Exception:
                                out_text = '處理結果時發生錯誤'

                            # schedule UI update on main thread
                            def _update_followup_ui():
                                logger.info('Updating UI with generated followups, out_text={out_text}')
                                try:
                                    if getattr(self, 'extTextEdit', None) is not None:
                                        self.extTextEdit.setPlainText(out_text)
                                except Exception:
                                    logger.exception('Failed to update extTextEdit with results')

                                try:
                                    self.generateBtn.setEnabled(True)
                                    self.generateBtn.setText('產生')
                                except Exception:
                                    pass

                            try:
                                try:
                                    self.followupsReady.emit((out_text, results))
                                except Exception:
                                    # fallback to QTimer if emission fails
                                    QtCore.QTimer.singleShot(0, _update_followup_ui)
                            except Exception:
                                logger.exception('Failed to schedule UI update after generating followups')

                        except Exception:
                            logger.exception('Unexpected error in _worker')
                            def _err_ui():
                                try:
                                    if getattr(self, 'extTextEdit', None) is not None:
                                        self.extTextEdit.setPlainText('產生失敗')
                                except Exception:
                                    pass
                                try:
                                    self.generateBtn.setEnabled(True)
                                    self.generateBtn.setText('產生')
                                except Exception:
                                    pass
                            try:
                                QtCore.QTimer.singleShot(0, _err_ui)
                            except Exception:
                                pass

                    t = threading.Thread(target=_worker, daemon=True)
                    t.start()

                except Exception:
                    logger.exception('Error in _on_generate_clicked')

            self.generateBtn.clicked.connect(_on_generate_clicked)
        
        if self.selectApplicantBtn:
            self.selectApplicantBtn.clicked.connect(lambda: open_applicant_dialog(self))


        # populate table placeholder data
        # NOTE: do NOT populate default suggested questions at startup.
        # Clear any design-time placeholder rows so the table starts empty.
        if self.tableWidget:
            try:
                # disable in-place editing for the main table; delegate handles checkbox interaction
                self.tableWidget.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            except Exception:
                logger.exception("tableWidget: setEditTriggers NoEditTriggers failed")

            try:
                self.tableWidget.setRowCount(0)
            except Exception:
                logger.exception("tableWidget: clearing placeholder rows failed")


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
                    # match number of columns to the top table (no extra content column)
                    try:
                        ncols = self.tableWidget.columnCount() if getattr(self, 'tableWidget', None) is not None else 3
                    except Exception:
                        ncols = 3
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
            # 勾選第一欄的 Checkbox 後，將該列移動到下方的 pickedTable
            def _on_top_item_changed(item):
                try:
                    # 「過濾掉不感興趣的事件」**，確保只有當使用者「勾選了第一欄的 Checkbox」時，程式才會繼續執行後續邏輯。
                    if item is None or not getattr(self, 'tableWidget', None):
                        return
                    if item.column() != 0:  # 只關心「第 0 欄」（最左邊那欄）的變化
                        return
                    if item.checkState() != QtCore.Qt.Checked: # 當狀態變為 Checked（已勾選）時，程式才會通過這一關，進入後面的核心業務邏輯。
                        return

                    # capture row data
                    row = item.row()

                    # 只允許第一列被勾選移動，其他列的勾選會被自動還原為未勾選狀態
                    if row != 0:
                        try:
                            # revert check state for non-first rows
                            idx_revert = self.tableWidget.model().index(row, 0)
                            self.tableWidget.model().setData(idx_revert, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                            self.tableWidget.viewport().update()
                            logger.info(f'Ignored checkbox on non-first row {row}; reverted to Unchecked')
                        except Exception:
                            logger.exception('Failed to revert checkbox state for non-first row')
                        return
                    
                    # preserve original index (if present) so we can restore ordering later
                    question_id = item.data(QtCore.Qt.UserRole)  # 開發者自定義用途, 原本存question_id

                    typ_item = self.tableWidget.item(row, 1)    # 第二欄：通常是「題目類型」（如：追問）
                    q_item = self.tableWidget.item(row, 2)      # 第三欄：題目本文
                    typ_text = typ_item.text() if typ_item is not None else ''
                    q_text = q_item.text() if q_item is not None else ''

                    # force model to reflect checked state and repaint so user sees the check
                    try:
                        idx0 = self.tableWidget.model().index(row, 0)
                        self.tableWidget.model().setData(idx0, QtCore.Qt.Checked, QtCore.Qt.CheckStateRole)
                        self.tableWidget.viewport().update()
                    except Exception:
                        logger.exception("tableWidget: forcing model update for checked state failed")

                    # trigger flush for current top question before moving it to pickedTable
                    try:
                        try:
                            flush_current_sound()
                        except NameError:
                            # _on_flush_clicked may not be defined in some contexts; ignore if absent
                            logger.exception('_on_flush_clicked not available in this scope')
                    except Exception:
                        logger.exception('Failed to invoke _on_flush_clicked from _on_top_item_changed')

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
                                    vh2.setDefaultSectionSize(minh)
                                    self.pickedTable.setRowHeight(r2, minh)

                                except Exception:
                                    logger.exception("pickedTable: setting row height failed")

                                # first column: checkbox (checked) so user can uncheck to move back
                                i0 = QtWidgets.QTableWidgetItem()
                                try:
                                    i0.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                                except Exception:
                                    logger.exception("pickedTable: setting item flags failed")
                                    
                                # bottom table should show unchecked initially
                                i0.setCheckState(QtCore.Qt.Unchecked)
                                # store original index so we can reinsert in the same order
                                i0.setData(QtCore.Qt.UserRole, question_id)
                                self.pickedTable.setItem(r2, 0, i0)

                                try:
                                    idx_p = self.pickedTable.model().index(r2, 0)
                                    self.pickedTable.model().setData(idx_p, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                                    self.pickedTable.viewport().update()
                                except Exception:
                                    pass

                                # second and third columns: type and question text
                                item1_p = QtWidgets.QTableWidgetItem(typ_text)
                                item1_p.setFlags(item1_p.flags() | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                                self.pickedTable.setItem(r2, 1, item1_p)
                                it2 = QtWidgets.QTableWidgetItem(q_text)
                                it2.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                                self.pickedTable.setItem(r2, 2, it2)

                                # no content button for picked rows (column removed)
                                try:
                                    self.pickedTable.resizeRowsToContents()
                                except Exception:
                                    pass
                        except Exception:
                            pass

                    QtCore.QTimer.singleShot(80, _do_move)
                except Exception:
                    logger.exception("_on_top_item_changed failed")

            self.tableWidget.itemChanged.connect(_on_top_item_changed)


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

                    # content button removed; no cell widget to restore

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

    # Toggle REC button handler
    def _toggle_rec(self):
        """
        按下REC按鈕時的處理
        """
        # 用來記錄目前錄音狀態的Flag
        self.rec_on = not getattr(self, 'rec_on', False)

        logger.info(f"REC button toggled, rec_on={self.rec_on}")
        # debug prints removed; rely on logging

        # 依據rec_on的狀態進行UI顯示處理
        # update icon to reflect state
        try:
            if getattr(self, 'recBtn', None) is not None:
                if self.rec_on and getattr(self, '_rec_icon_on', None) is not None:
                    self.recBtn.setIcon(self._rec_icon_on)
                elif not self.rec_on and getattr(self, '_rec_icon_off', None) is not None:
                    self.recBtn.setIcon(self._rec_icon_off)
        except Exception:
            logger.exception("Failed to update recBtn icon")
    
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
                                    summary_interval = int(os.environ.get('SUMMARY_INTERVAL_SECONDS', '40'))
                                    self._summary_timer.setInterval(summary_interval * 1000)
                            except Exception:
                                logger.exception("Failed to initialize summary timer")

                            try:
                                # Ensure cleanup runs in the main (GUI) thread to avoid waiting on the current thread.
                                # Use QTimer.singleShot(0, ...) which queues a call on the main thread.
                                self._transcribe_worker.TranscribeWorker_FinishedSignal.connect(
                                    lambda: QtCore.QTimer.singleShot(0, self._notify_transcribe_finished)
                                )
                            except Exception:
                                logger.exception("Failed to connect finished signal from transcribe worker")

                            self._transcribe_thread.start()
                            
                except Exception:
                    logger.exception("Failed to start transcription thread")
            else:   # 按下REC 停止錄影
                logger.info("Stopping recording...")
                try:
                    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    elapsed = getattr(self, '_rec_elapsed', None)
                    logger.info(f"REC stopped at {ts}, elapsed={elapsed}")
                    thr = getattr(self, '_transcribe_thread', None)
                    worker_present = getattr(self, '_transcribe_worker', None) is not None
                    logger.info(f"transcribe_thread present={thr is not None}, transcribe_worker present={worker_present}")
                    summary_timer = getattr(self, '_summary_timer', None)
                    logger.info(f"summary_timer running={(summary_timer is not None and summary_timer.isActive()) if summary_timer is not None else False}")
                    # log current top question store sizes for quick inspection
                    try:
                        qcount = len(getattr(self, '_question_store', {}))
                        logger.info(f"_question_store entries={qcount}")
                    except Exception:
                        pass
                except Exception:
                    logger.exception("Failed to emit stopping logs")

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
                            logger.info("Stopping transcribe worker...")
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
                    thr = getattr(self, '_transcribe_thread', None)
                    if thr is not None:
                        try:
                            thr.quit()
                            thr.wait(2000)
                        except Exception:
                            logger.exception("Failed to quit/wait transcribe thread")
                    self._transcribe_worker = None
                    self._transcribe_thread = None
                except Exception:
                    logger.exception("Failed to clean up transcribe worker and thread")
        except Exception:
            logger.exception("Failed to clean up transcribe worker and thread")
        # no popup: keep REC toggle silent

    # 錄影時間更新的Timer處理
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

    # Determine the key for the current topmost question
    def _get_top_question_key(self) -> str:
        """Determine the key for the current topmost question.
            Returns:
            str: The question key, e.g. 'q1', 'q2', or '__top' if no question is found.
        """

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
        return qkey

    # Add an mp3 path into the question store
    def _record_mp3_path(self, mp3_path: str):
        """Called on the GUI thread when BackgroundRecorder creates an mp3 file.
        Append the path into the current top question's `mp3_list`.
        """
        try:
            logger.info(f"callback function, _record_mp3_path invoked with path: {mp3_path}")

            if not mp3_path:
                return
            
            # 如果是Flush的會走這裡, 取得之前存的值
            # Prefer a recently-set flush intent so that mp3 produced by a flush
            # is attributed to the intended question instead of whatever is
            # currently the top row at callback time.
            qkey = None
            try:
                intended = getattr(self, '_flush_intended_question_id', None)
                ts = getattr(self, '_flush_intended_ts', 0)
                if intended is not None and ts:
                    # use datetime to compute age (file already imports datetime elsewhere)
                    age = datetime.now().timestamp() - float(ts)
                    if age <= 3:
                        # normalize to 'qN' form if necessary
                        qkey = f'q{intended}' if not str(intended).startswith('q') else str(intended)
                        # clear intent immediately so it's not reused for subsequent callbacks
                        try:
                            self._flush_intended_question_id = None
                            self._flush_intended_ts = 0
                        except Exception:
                            logger.exception('Failed to clear flush intent markers')
            except Exception:
                logger.exception('Error while checking flush intent markers')

            # 如果不是flush來的, 就用原方法取第一筆
            if qkey is None:
                qkey = self._get_top_question_key()

            # Finally, add into store (this will run further processing: transcription, summary)
            self._add_mp3_into_store(qkey, mp3_path)
        except Exception:
            logger.exception("_record_mp3_path failed")



    # 用來除錯用的按鈕, 按下時, 顯示這個目前store裡的內容
    def _show_question_store_dialog(self):
        """Show a modal dialog containing the current `self._question_store` as readable JSON."""
        logger.info("檢視Store按鈕被按下 - 顯示問題儲存庫對話框")
        try:
            import json
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle('Question Store')
            dlg.resize(820, 560)
            lo = QtWidgets.QVBoxLayout(dlg)
            te = QtWidgets.QPlainTextEdit(dlg)
            te.setReadOnly(True)
            try:
                text = json.dumps(self._question_store, ensure_ascii=False, indent=2)
            except Exception:
                try:
                    text = str(self._question_store)
                except Exception:
                    text = '<unable to render question_store>'
            te.setPlainText(text)
            lo.addWidget(te)
            btns = QtWidgets.QHBoxLayout()
            btns.addStretch(1)
            close = QtWidgets.QPushButton('關閉', dlg)
            close.clicked.connect(dlg.accept)
            btns.addWidget(close)
            lo.addLayout(btns)
            dlg.exec()
        except Exception:
            logger.exception('_show_question_store_dialog failed')

    # 按下REC 錄影結束時
    def _notify_transcribe_finished(self):
        """Cleanup handler invoked on the GUI thread when the transcribe worker signals finished."""
        try:
            logger.info("_notify_transcribe_finished invoked")
            thr = getattr(self, '_transcribe_thread', None)
            if thr is not None:
                try:
                    thr.quit()
                except Exception:
                    logger.exception("transcribe worker: quitting thread failed")
                try:
                    thr.wait(2000)
                except Exception:
                    logger.exception("transcribe worker: waiting for thread failed")
        except Exception:
            logger.exception("transcribe worker: finished handler failed")
        finally:
            self._transcribe_worker = None
            self._transcribe_thread = None

    # 處理轉錄文字的UI更新
    def _on_transcribed_text(self, text: str):
        try:
            # Accumulate transcription for the current topmost question and also append to visible STT area
            try:
                qkey = self._get_top_question_key()

                # append to per-question STT list
                try:
                    self._create_question_store_object(qkey)
                    self._question_store[qkey]['stt_text'].append(text)
                except Exception:
                    logger.exception("_on_transcribed_text: failed to append to question_store")

            except Exception:
                logger.exception("Failed to accumulate transcribed text for current question")

            # Also append live STT to the realtime display areas (preserve existing behavior)
            if getattr(self, 'sttTextEdit', None) is not None:
                try:
                    self.sttTextEdit.append(text)
                except Exception:
                    logger.exception("Failed to append text to sttTextEdit")

        except Exception:
            logger.exception("Failed to handle transcribed text")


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

# 選擇應徵者的對話框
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
        applicant_id = getattr(dlg, 'selected_applicant_id', None)
        if not applicant_id:
            return None

        # store selection on parent and print
        try:
            setattr(parent, 'selected_applicant_id', applicant_id)
        except Exception:
            logger.exception("Failed to store selected applicant ID on parent")
        
        logger.info(f'選取 applicant_id: {applicant_id}')

        # 把button enable起來
        try:
            enable_action_buttons(parent)
        except Exception:
            logger.exception('Failed to enable action buttons after applicant selection')

        # load applicant view if possible
        try:
            load_applicant_view(parent, applicant_id)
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
            # fetch suggested questions via helper
            suggested_question = fetch_suggested_questions(resume_id)

            try:
                questionTable = getattr(parent, 'tableWidget', None)
                if questionTable is not None:
                    questionTable.setRowCount(0)

                    # 根據API回傳的每個建議問題, 加入到問題列表中
                    for question in suggested_question:
                        rowIndex = questionTable.rowCount()
                        questionTable.insertRow(rowIndex)  # 在索引為 rowIndex 的位置插入一個新空行。

                        # 設定列高
                        # ensure row height is at least checkbox/delegate size so checkbox remains consistent
                        try:
                            vh = questionTable.verticalHeader()
                            delegate_size = None
                            try:
                                delegate_size = getattr(parent._checkbox_delegate, '_size', None)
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
                                questionTable.setRowHeight(rowIndex, min_row_h)
                            except Exception:
                                pass
                        except Exception:
                            pass

                        # 設定 QTableWidgetItem (勾選框)
                        i0 = QtWidgets.QTableWidgetItem()
                        try:
                            i0.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                        except Exception:
                            pass
                        i0.setCheckState(QtCore.Qt.Unchecked)

                        # 針對這個問題的資料處理
                        # assign stable qid to this new question row so accumulation follows it
                        try:
                            question_id = question.get('question_id', 1) if isinstance(question, dict) else 1
                            # qid = getattr(parent, '_next_question_id', 1)
                            i0.setData(QtCore.Qt.UserRole, question_id)
                               
                            # initialize parent question store for this suggested question
                            try:
                                if getattr(parent, '_question_store', None) is None:
                                    parent._question_store = {}

                                qkey = f'q{question_id}'
                                if qkey not in parent._question_store:
                                    parent._question_store[qkey] = {'question_id': question_id, 
                                                                    'question': question.get('question', '') if isinstance(question, dict) else str(question),
                                                                    'focus': question.get('evaluation_focus', '' ) if isinstance(question, dict) else '',
                                                                    'mp3_list': [], 
                                                                    'mp3_text': [], 
                                                                    'stt_text': [], 
                                                                    'ai_converted_result': '', 
                                                                    'ai_summary': '', 
                                                                    'weight': question.get('weight', 1) if isinstance(question, dict) else 1,
                                                                    'score': 0}
                            except Exception:
                                logger.exception("Failed to init question_store for suggested question")
                        except Exception:
                            logger.exception("Failed to assign question ID to suggested question row")

                        questionTable.setItem(rowIndex, 0, i0)
                        
                        try:
                            idx0 = questionTable.model().index(rowIndex, 0)  # 指向第 rowIndex 列、第 0 欄的「座標對象」
                            questionTable.model().setData(idx0, QtCore.Qt.Unchecked, QtCore.Qt.CheckStateRole)
                        except Exception:
                            logger.exception("Failed to set check state on suggested question row")

                        src = ''
                        ques = ''
                        if isinstance(question, dict):
                            src = question.get('source', '')
                            ques = question.get('question', '')
                        else:
                            ques = str(question)

                        questionTable.setItem(rowIndex, 1, QtWidgets.QTableWidgetItem(str(src)))

                        # 問題欄
                        it2 = QtWidgets.QTableWidgetItem(str(ques))
                        it2.setFlags(it2.flags() | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled)
                        questionTable.setItem(rowIndex, 2, it2)

                        # 內容欄 removed — no content button per row
                    try:
                        questionTable.resizeRowsToContents()
                    except Exception:
                        logger.exception("Failed to resize rows to contents")
            except Exception:
                logger.exception("Failed to populate suggested questions table")

        return applicant_id
    return None


def enable_action_buttons(parent):
    """Enable common action buttons on the provided parent widget if they exist."""
    try:
        for name in ('passBtn', 'rejectBtn', 'recBtn', 'generateBtn', 'flushBtn', 'viewStoreBtn'):
            w = getattr(parent, name, None)
            if w is not None:
                try:
                    w.setEnabled(True)
                except Exception:
                    logger.exception(f'enable_action_buttons: failed to enable {name}')
    except Exception:
        logger.exception('enable_action_buttons: unexpected error')


def load_applicant_view(parent, sel):
    """Load applicant view URL into parent's `webView` with a simple HTML fallback."""
    try:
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
        logger.exception('load_applicant_view: unexpected error')


def fetch_suggested_questions(resume_id):
    """Fetch suggested interview questions for given resume_id from HRMIS API.

    Returns a list of suggested question objects (may be empty on error).
    """
    obj = None
    try:
        import json, urllib.request, os
        base = os.environ.get('HRMIS_API_URL')
        if not base:
            return []
        qurl = base.rstrip('/') + f'/api/interview_questions?resume_id={resume_id}'
        try:
            req = urllib.request.Request(qurl, headers={'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=8) as resp:
                obj = json.loads(resp.read().decode('utf-8'))
        except Exception:
            obj = None
    except Exception:
        obj = None

    # normalize to a list of suggested questions
    try:
        if isinstance(obj, dict):
            suggested = obj.get('suggested_questions') or obj.get('suggestedQuestions') or []
            if not isinstance(suggested, list):
                suggested = []
        elif isinstance(obj, list):
            suggested = obj
        else:
            suggested = []
    except Exception:
        suggested = []

    return suggested


if __name__ == '__main__':
    app = QtWidgets.QApplication([])
    try:
        app.setApplicationDisplayName('CoRe')
        app.setApplicationName('CoRe')
    except Exception:
        pass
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
    try:
        copilotFormObject.setWindowTitle('CoRe')
    except Exception:
        pass
    # attach credentials and returned payload to the main window for downstream use
    copilotFormObject.username = username
    copilotFormObject.password = password
    try:
        copilotFormObject.user_payload = user_payload
    except Exception:
        copilotFormObject.user_payload = {}

    # NOTE: Do not open applicant dialog here; will open after main window shows.

    # 建立 Azure STT 自動轉錄器（如果環境變數設定正確且 SDK 可用）
    # 存到 azure_transcriber 屬性上以供後續使用
    try:
        from dotenv import load_dotenv
        load_dotenv()
        from AzureConversationTranscriber import AzureConversationTranscriber, LanguageCode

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
    # 在主視窗顯示後再自動開啟選擇應徵者視窗，使用 singleShot 保證在 Qt 事件迴圈啟動後執行
    try:
        QtCore.QTimer.singleShot(200, lambda: open_applicant_dialog(copilotFormObject))
    except Exception:
        logger.exception('Failed to schedule auto-open of applicant dialog')
    app.exec()
