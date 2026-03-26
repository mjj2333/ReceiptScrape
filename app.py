import sys
import threading
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal, QObject
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QProgressBar, QFileDialog,
    QMessageBox, QScrollArea, QCheckBox, QFrame, QSizePolicy,
    QTextEdit, QDialog, QDialogButtonBox,
)

from auth import authenticate, get_credentials, build_gmail_service, sign_out, is_signed_in
from config import Settings, APP_NAME, VERSION
from gmail_client import search_emails, get_email_detail, EmailSummary
from downloader import process_email


class WorkerSignals(QObject):
    """Signals for background threads to communicate with the UI."""
    finished = pyqtSignal()
    error = pyqtSignal(str)
    progress = pyqtSignal(int, int, str)  # current, total, message
    auth_success = pyqtSignal()
    auth_error = pyqtSignal(str)
    search_results = pyqtSignal(list)
    download_complete = pyqtSignal(int, int)  # files_saved, emails_processed


class EmailRow(QFrame):
    """A single email row in the results list."""

    def __init__(self, email_summary: EmailSummary, parent=None):
        super().__init__(parent)
        self.email = email_summary
        self.setFrameStyle(QFrame.Shape.StyledPanel | QFrame.Shadow.Plain)
        self.setLineWidth(0)
        self.setStyleSheet("""
            EmailRow {
                background-color: palette(base);
                border-bottom: 1px solid palette(mid);
                padding: 2px;
            }
            EmailRow:hover {
                background-color: palette(alternate-base);
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)

        self.checkbox = QCheckBox()
        self.checkbox.setChecked(True)
        layout.addWidget(self.checkbox)

        info_layout = QVBoxLayout()
        info_layout.setSpacing(2)

        sender_date = f"{email_summary.display_sender}  ·  {email_summary.date_str}"
        sender_label = QLabel(sender_date)
        sender_label.setFont(QFont(sender_label.font().family(), -1, QFont.Weight.Bold))
        info_layout.addWidget(sender_label)

        subject_text = email_summary.subject or "(no subject)"
        if email_summary.has_attachments:
            subject_text = "📎 " + subject_text
        subject_label = QLabel(subject_text)
        subject_label.setStyleSheet("color: gray;")
        subject_label.setWordWrap(True)
        info_layout.addWidget(subject_label)

        layout.addLayout(info_layout, stretch=1)

    @property
    def is_selected(self) -> bool:
        return self.checkbox.isChecked()

    @is_selected.setter
    def is_selected(self, value: bool):
        self.checkbox.setChecked(value)


class CredentialsHelpDialog(QDialog):
    """Dialog showing setup instructions when credentials.json is missing."""

    def __init__(self, message: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Setup Required")
        self.resize(550, 400)

        layout = QVBoxLayout(self)

        text = QTextEdit()
        text.setPlainText(message)
        text.setReadOnly(True)
        layout.addWidget(text)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle(f"{APP_NAME} v{VERSION}")
        self.resize(750, 650)
        self.setMinimumSize(600, 500)

        self.settings = Settings()
        self.service = None
        self.email_rows: list[EmailRow] = []
        self.signals = WorkerSignals()

        self._connect_signals()
        self._build_ui()
        self._check_auth()

    def _connect_signals(self):
        self.signals.auth_success.connect(self._on_auth_success)
        self.signals.auth_error.connect(self._on_auth_error)
        self.signals.search_results.connect(self._show_results)
        self.signals.progress.connect(self._on_progress)
        self.signals.download_complete.connect(self._on_download_complete)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(6)
        main_layout.setContentsMargins(12, 12, 12, 12)

        # ── Auth bar ──
        auth_frame = QFrame()
        auth_frame.setFrameStyle(QFrame.Shape.StyledPanel)
        auth_layout = QHBoxLayout(auth_frame)

        self.sign_in_btn = QPushButton("Sign In with Google")
        self.sign_in_btn.setFixedWidth(180)
        self.sign_in_btn.clicked.connect(self._on_sign_in)
        auth_layout.addWidget(self.sign_in_btn)

        self.auth_status = QLabel("Not signed in")
        self.auth_status.setStyleSheet("color: gray;")
        auth_layout.addWidget(self.auth_status, stretch=1)

        self.sign_out_btn = QPushButton("Sign Out")
        self.sign_out_btn.setFixedWidth(80)
        self.sign_out_btn.clicked.connect(self._on_sign_out)
        auth_layout.addWidget(self.sign_out_btn)

        main_layout.addWidget(auth_frame)

        # ── Search bar ──
        search_frame = QFrame()
        search_frame.setFrameStyle(QFrame.Shape.StyledPanel)
        search_layout = QHBoxLayout(search_frame)

        self.search_entry = QLineEdit()
        self.search_entry.setPlaceholderText(
            "Gmail search (e.g., from:amazon subject:receipt has:attachment)"
        )
        self.search_entry.returnPressed.connect(self._on_search)
        search_layout.addWidget(self.search_entry, stretch=1)

        self.search_btn = QPushButton("Search")
        self.search_btn.setFixedWidth(100)
        self.search_btn.clicked.connect(self._on_search)
        search_layout.addWidget(self.search_btn)

        main_layout.addWidget(search_frame)

        # ── Select bar ──
        select_layout = QHBoxLayout()

        self.result_count = QLabel("")
        select_layout.addWidget(self.result_count, stretch=1)

        self.select_all_btn = QPushButton("Select All")
        self.select_all_btn.setFixedWidth(80)
        self.select_all_btn.clicked.connect(self._select_all)
        select_layout.addWidget(self.select_all_btn)

        self.select_none_btn = QPushButton("Select None")
        self.select_none_btn.setFixedWidth(90)
        self.select_none_btn.clicked.connect(self._select_none)
        select_layout.addWidget(self.select_none_btn)

        main_layout.addLayout(select_layout)

        # ── Results list (scrollable) ──
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.results_container = QWidget()
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setSpacing(0)
        self.results_layout.setContentsMargins(0, 0, 0, 0)
        self.results_layout.addStretch()

        self.scroll_area.setWidget(self.results_container)
        main_layout.addWidget(self.scroll_area, stretch=1)

        # ── Bottom bar ──
        bottom_frame = QFrame()
        bottom_frame.setFrameStyle(QFrame.Shape.StyledPanel)
        bottom_layout = QHBoxLayout(bottom_frame)

        bottom_layout.addWidget(QLabel("Save to:"))

        self.folder_label = QLabel(str(self.settings.download_dir))
        self.folder_label.setStyleSheet("color: gray;")
        self.folder_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        bottom_layout.addWidget(self.folder_label, stretch=1)

        change_btn = QPushButton("Change")
        change_btn.setFixedWidth(70)
        change_btn.clicked.connect(self._on_change_folder)
        bottom_layout.addWidget(change_btn)

        self.download_btn = QPushButton("Download Receipts")
        self.download_btn.setFixedWidth(160)
        self.download_btn.setStyleSheet("""
            QPushButton {
                background-color: #2ea44f;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #22863a; }
            QPushButton:disabled { background-color: #94d3a2; }
        """)
        self.download_btn.clicked.connect(self._on_download)
        bottom_layout.addWidget(self.download_btn)

        main_layout.addWidget(bottom_frame)

        # ── Progress ──
        self.progress = QProgressBar()
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        main_layout.addWidget(self.progress)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: gray; font-size: 11px;")
        main_layout.addWidget(self.status_label)

    def _check_auth(self):
        if is_signed_in():
            creds = get_credentials()
            self.service = build_gmail_service(creds)
            self.auth_status.setText("Signed in ✓")
            self.auth_status.setStyleSheet("color: green;")
            self.sign_in_btn.setEnabled(False)
        else:
            self.auth_status.setText("Not signed in")
            self.auth_status.setStyleSheet("color: gray;")

    def _on_sign_in(self):
        self.auth_status.setText("Opening browser...")
        self.auth_status.setStyleSheet("color: orange;")
        self.sign_in_btn.setEnabled(False)

        def do_auth():
            try:
                creds = authenticate()
                self.service = build_gmail_service(creds)
                self.signals.auth_success.emit()
            except FileNotFoundError as e:
                self.signals.auth_error.emit(str(e))
            except Exception as e:
                self.signals.auth_error.emit(str(e))

        threading.Thread(target=do_auth, daemon=True).start()

    def _on_auth_success(self):
        self.auth_status.setText("Signed in ✓")
        self.auth_status.setStyleSheet("color: green;")

    def _on_auth_error(self, message: str):
        self.sign_in_btn.setEnabled(True)
        self.auth_status.setText("Not signed in")
        self.auth_status.setStyleSheet("color: gray;")

        if "credentials.json" in message:
            dialog = CredentialsHelpDialog(message, self)
            dialog.exec()
        else:
            QMessageBox.critical(self, "Auth Error", message)

    def _on_sign_out(self):
        sign_out()
        self.service = None
        self.auth_status.setText("Not signed in")
        self.auth_status.setStyleSheet("color: gray;")
        self.sign_in_btn.setEnabled(True)
        self._clear_results()

    def _on_search(self):
        query = self.search_entry.text().strip()
        if not query:
            return
        if not self.service:
            QMessageBox.warning(self, "Not Signed In", "Please sign in with Google first.")
            return

        self._clear_results()
        self.search_btn.setEnabled(False)
        self.status_label.setText("Searching...")
        self.progress.setValue(0)

        def do_search():
            try:
                results = search_emails(self.service, query, self.settings.max_results)
                self.signals.search_results.emit(results)
            except Exception as e:
                self.signals.auth_error.emit(f"Search error: {e}")
            finally:
                pass

        threading.Thread(target=do_search, daemon=True).start()

    def _clear_results(self):
        for row in self.email_rows:
            row.setParent(None)
            row.deleteLater()
        self.email_rows.clear()
        self.result_count.setText("")

    def _show_results(self, results: list[EmailSummary]):
        self.search_btn.setEnabled(True)
        self.status_label.setText("")
        self.result_count.setText(f"{len(results)} emails found")

        for email_summary in results:
            row = EmailRow(email_summary)
            # Insert before the stretch item
            self.results_layout.insertWidget(
                self.results_layout.count() - 1, row
            )
            self.email_rows.append(row)

    def _select_all(self):
        for row in self.email_rows:
            row.is_selected = True

    def _select_none(self):
        for row in self.email_rows:
            row.is_selected = False

    def _on_change_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Choose download folder", str(self.settings.download_dir)
        )
        if folder:
            self.settings.download_dir = Path(folder)
            self.folder_label.setText(folder)

    def _on_download(self):
        selected = [row for row in self.email_rows if row.is_selected]
        if not selected:
            QMessageBox.information(
                self, "Nothing Selected", "Select at least one email to process."
            )
            return
        if not self.service:
            QMessageBox.warning(self, "Not Signed In", "Please sign in with Google first.")
            return

        self.download_btn.setEnabled(False)
        self.progress.setMaximum(len(selected))
        self.progress.setValue(0)
        output_dir = self.settings.download_dir

        def do_download():
            total = len(selected)
            total_files = 0

            for i, row in enumerate(selected):
                subject_preview = row.email.subject[:40] if row.email.subject else ""
                self.signals.progress.emit(
                    i, total,
                    f"Processing {i+1}/{total}: {row.email.display_sender} - {subject_preview}"
                )

                try:
                    detail = get_email_detail(self.service, row.email.msg_id)
                    saved = process_email(detail, output_dir)
                    total_files += len(saved)
                except Exception as e:
                    print(f"Error processing {row.email.msg_id}: {e}")

            self.signals.progress.emit(total, total, "")
            self.signals.download_complete.emit(total_files, total)

        threading.Thread(target=do_download, daemon=True).start()

    def _on_progress(self, current: int, total: int, message: str):
        self.progress.setValue(current)
        self.status_label.setText(message)

    def _on_download_complete(self, files_saved: int, emails_processed: int):
        self.progress.setValue(self.progress.maximum())
        self.download_btn.setEnabled(True)
        self.status_label.setText(
            f"Done! Downloaded {files_saved} files from {emails_processed} emails."
        )

        if files_saved > 0:
            QMessageBox.information(
                self, "Download Complete",
                f"Downloaded {files_saved} PDF(s) to:\n{self.settings.download_dir}"
            )
        else:
            QMessageBox.information(
                self, "No PDFs Found",
                "No PDF attachments or download links were found in the selected emails."
            )


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)

    # Use system style on macOS for native look
    if sys.platform == "darwin":
        app.setStyle("macOS")

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
