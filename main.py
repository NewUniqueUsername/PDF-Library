import sys
import os
import sqlite3
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QGridLayout, QVBoxLayout,
    QPushButton, QLabel, QScrollArea, QFileDialog, QDialog, QListWidget,
    QHBoxLayout, QDialogButtonBox, QInputDialog, QLineEdit, QMessageBox, QFrame,
    QFormLayout, QMenu
)
from PyQt6.QtGui import QIcon, QPixmap, QCloseEvent, QDesktopServices
from PyQt6.QtCore import Qt, QSize, QUrl, QTimer
import fitz  # PyMuPDF


class DatabaseManager:
    """
    Manages the SQLite database for storing directory paths and their groups.
    """
    def __init__(self, db_name='pdf_directories.db'):
        self.conn = sqlite3.connect(db_name)
        self.cursor = self.conn.cursor()
        self.create_table()

    def create_table(self):
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS directories (
                path TEXT NOT NULL,
                group_name TEXT NOT NULL,
                PRIMARY KEY (path, group_name)
            )
        ''')
        self.conn.commit()

    def add_directory(self, path, group_name):
        try:
            self.cursor.execute("INSERT INTO directories (path, group_name) VALUES (?, ?)", (path, group_name))
            self.conn.commit()
        except sqlite3.IntegrityError:
            pass  # Path already exists in this group

    def remove_directory(self, path):
        self.cursor.execute("DELETE FROM directories WHERE path = ?", (path,))
        self.conn.commit()

    def get_directory_groups(self):
        self.cursor.execute("SELECT path, group_name FROM directories")
        groups = {}
        for path, group_name in self.cursor.fetchall():
            if group_name not in groups:
                groups[group_name] = set()
            groups[group_name].add(path)
        return groups

    def rename_group(self, old_name, new_name):
        """Renames a group in the database."""
        self.cursor.execute("UPDATE directories SET group_name = ? WHERE group_name = ?", (new_name, old_name))
        self.conn.commit()

    def remove_group(self, group_name):
        """Removes a group and all its associated directories."""
        self.cursor.execute("DELETE FROM directories WHERE group_name = ?", (group_name,))
        self.conn.commit()

    def close(self):
        self.conn.close()


class ManageDirectoriesDialog(QDialog):
    """A dialog for managing directories and renaming the group."""
    def __init__(self, group_name, current_dirs, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Manage Group and Directories")
        self.setMinimumSize(400, 350)
        self.layout = QVBoxLayout(self)

        self.layout.addWidget(QLabel("Group Name:"))
        self.group_name_edit = QLineEdit(group_name)
        self.layout.addWidget(self.group_name_edit)
        self.layout.addSpacing(10)

        self.list_widget = QListWidget()
        if current_dirs:
            self.list_widget.addItems(sorted(list(current_dirs)))
        self.layout.addWidget(self.list_widget)

        button_layout = QHBoxLayout()
        self.add_button = QPushButton("Add Directory")
        self.add_button.clicked.connect(self.add_directory)
        button_layout.addWidget(self.add_button)

        self.remove_button = QPushButton("Remove Directory")
        self.remove_button.clicked.connect(self.remove_directory)
        button_layout.addWidget(self.remove_button)
        self.layout.addLayout(button_layout)

        self.button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        self.layout.addWidget(self.button_box)

    def add_directory(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Select Directory")
        if dir_path and not self.list_widget.findItems(dir_path, Qt.MatchFlag.MatchExactly):
            self.list_widget.addItem(dir_path)

    def remove_directory(self):
        for item in self.list_widget.selectedItems():
            self.list_widget.takeItem(self.list_widget.row(item))

    def get_new_group_name(self):
        return self.group_name_edit.text().strip()

    def get_directories(self):
        return {self.list_widget.item(i).text() for i in range(self.list_widget.count())}

class MetadataEditDialog(QDialog):
    def __init__(self, pdf_path, parent=None):
        super().__init__(parent)
        self.pdf_path = pdf_path
        self.setWindowTitle("Edit PDF Metadata")

        self.doc = None
        try:
            self.doc = fitz.open(self.pdf_path)
            self.metadata = self.doc.metadata
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to open PDF or read metadata: {e}")
            QTimer.singleShot(0, self.reject)
            return

        self.layout = QFormLayout(self)

        self.title_edit = QLineEdit(self.metadata.get('title', ''))
        self.author_edit = QLineEdit(self.metadata.get('author', ''))
        self.subject_edit = QLineEdit(self.metadata.get('subject', ''))
        self.keywords_edit = QLineEdit(self.metadata.get('keywords', ''))

        self.layout.addRow("Title:", self.title_edit)
        self.layout.addRow("Author:", self.author_edit)
        self.layout.addRow("Subject:", self.subject_edit)
        self.layout.addRow("Keywords:", self.keywords_edit)

        self.button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        self.layout.addWidget(self.button_box)

    def accept(self):
        new_metadata = {
            'title': self.title_edit.text(),
            'author': self.author_edit.text(),
            'subject': self.subject_edit.text(),
            'keywords': self.keywords_edit.text(),
        }
        try:
            if self.doc:
                self.doc.set_metadata(new_metadata)
                self.doc.saveIncr()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save metadata: {e}")
        finally:
            if self.doc:
                self.doc.close()
        super().accept()

    def reject(self):
        if self.doc:
            self.doc.close()
        super().reject()

class PDFThumbnail(QWidget):
    """A widget to display a PDF thumbnail and its title, handling clicks and selection."""

    def __init__(self, pixmap, title, path, parent_previewer, parent=None):
        super().__init__(parent)
        self.path = path
        self.parent_previewer = parent_previewer
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.frame = QFrame()
        self.frame.setFrameShape(QFrame.Shape.StyledPanel)
        self.frame.setLineWidth(1)
        self.frame.setContentsMargins(3, 3, 3, 3)
        self.frame.setStyleSheet("QFrame { border: 2px solid transparent; }")

        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(5)

        thumbnail_label = QLabel()
        thumbnail_label.setPixmap(pixmap)
        thumbnail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        frame_layout.addWidget(thumbnail_label)

        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setWordWrap(True)
        frame_layout.addWidget(title_label)
        frame_layout.addStretch()

        layout.addWidget(self.frame)
        self.setLayout(layout)

    def set_selected(self, selected):
        if selected:
            self.frame.setStyleSheet("QFrame { border: 2px solid gray; }")
        else:
            self.frame.setStyleSheet("QFrame { border: 2px solid transparent; }")

    def mousePressEvent(self, event):
        """Handle single-clicks to select the thumbnail."""
        self.parent_previewer.thumbnail_clicked(self)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        """Open the PDF file in the default application on double-click."""
        if self.path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.path))
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        context_menu = QMenu(self)
        edit_action = context_menu.addAction("Change Metadata")
        action = context_menu.exec(self.mapToGlobal(event.pos()))

        if action == edit_action:
            self.edit_metadata()

    def edit_metadata(self):
        dialog = MetadataEditDialog(self.path, self)
        if dialog.exec():
            self.parent_previewer.refresh_pdfs()



class PDFPreviewer(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDF Previewer")
        self.setGeometry(100, 100, 1280, 800)
        self.setWindowIcon(QIcon("assets/icon.png"))

        self.db_manager = DatabaseManager()
        self.directory_groups = self.db_manager.get_directory_groups()
        if not self.directory_groups:
            self.directory_groups['Default'] = set()
        self.active_group = next(iter(self.directory_groups))
        self.group_buttons = {}
        self.selected_thumbnail = None

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        self.main_layout = QHBoxLayout(central_widget)

        # --- PDF Grid Panel (Left Side) ---
        grid_panel = QWidget()
        grid_panel_layout = QVBoxLayout(grid_panel)
        grid_panel_layout.setContentsMargins(0, 0, 0, 0)

        self.grid_scroll_area = QScrollArea()
        self.grid_scroll_area.setWidgetResizable(True)
        self.grid_scroll_area.setFrameShape(QFrame.Shape.Box)
        self.grid_scroll_area.setFrameShadow(QFrame.Shadow.Sunken)
        self.grid_widget = QWidget()
        self.grid_layout = QGridLayout(self.grid_widget)
        self.grid_scroll_area.setWidget(self.grid_widget)
        grid_panel_layout.addWidget(self.grid_scroll_area)

        # --- Thumbnail Size Controls ---
        zoom_controls_layout = QHBoxLayout()
        zoom_out_button = QPushButton("-")
        zoom_out_button.setFixedSize(30, 30)
        zoom_out_button.clicked.connect(self.zoom_out)
        zoom_controls_layout.addWidget(zoom_out_button)

        zoom_in_button = QPushButton("+")
        zoom_in_button.setFixedSize(30, 30)
        zoom_in_button.clicked.connect(self.zoom_in)
        zoom_controls_layout.addWidget(zoom_in_button)
        zoom_controls_layout.addStretch()
        grid_panel_layout.addLayout(zoom_controls_layout)

        self.main_layout.addWidget(grid_panel, 4)

        # --- Control Panel (Right Side) ---
        self.control_panel = QWidget()
        self.control_panel.setFixedWidth(250)
        self.control_layout = QVBoxLayout(self.control_panel)
        self.main_layout.addWidget(self.control_panel, 1)

        group_header_layout = QHBoxLayout()
        group_header_layout.addWidget(QLabel("<b>Groups</b>"))
        add_group_button = QPushButton("+")
        add_group_button.setFixedSize(24, 24)
        add_group_button.clicked.connect(self.add_new_group)
        group_header_layout.addWidget(add_group_button)

        remove_group_button = QPushButton("-")
        remove_group_button.setFixedSize(24, 24)
        remove_group_button.clicked.connect(self.remove_active_group)
        group_header_layout.addWidget(remove_group_button)
        self.control_layout.addLayout(group_header_layout)

        self.groups_widget = QWidget()
        self.groups_layout = QVBoxLayout(self.groups_widget)
        self.groups_layout.setContentsMargins(0, 5, 0, 5)
        self.control_layout.addWidget(self.groups_widget)

        self.control_layout.addStretch()
        self.manage_dirs_button = QPushButton(f"Manage '{self.active_group}' Group")
        self.manage_dirs_button.clicked.connect(self.open_manage_directories_dialog)
        self.control_layout.addWidget(self.manage_dirs_button)

        # --- Initial Load & State ---
        self.pdf_files = set()
        self.thumbnail_sizes = [QSize(150, 210), QSize(200, 280), QSize(250, 350), QSize(300, 420)]
        self.current_size_index = 1
        self.thumbnail_size = self.thumbnail_sizes[self.current_size_index]
        self.grid_columns = 4
        self.rebuild_group_buttons()

        # Delay initial PDF loading to allow the UI to stabilize
        QTimer.singleShot(100, self.refresh_pdfs)

    def thumbnail_clicked(self, thumbnail):
        if self.selected_thumbnail:
            self.selected_thumbnail.set_selected(False)
        self.selected_thumbnail = thumbnail
        self.selected_thumbnail.set_selected(True)

    def load_pdf_files_for_active_group(self):
        self.pdf_files.clear()
        active_dirs = self.directory_groups.get(self.active_group, set())
        for dir_path in active_dirs:
            self.find_pdfs_in_directory(dir_path)

    def zoom_in(self):
        """Increases the size of the thumbnails and refreshes the grid."""
        self.current_size_index = (self.current_size_index + 1) % len(self.thumbnail_sizes)
        self.thumbnail_size = self.thumbnail_sizes[self.current_size_index]
        self.update_grid()

    def zoom_out(self):
        """Decreases the size of the thumbnails and refreshes the grid."""
        self.current_size_index = (self.current_size_index - 1 + len(self.thumbnail_sizes)) % len(self.thumbnail_sizes)
        self.thumbnail_size = self.thumbnail_sizes[self.current_size_index]
        self.update_grid()

    def rebuild_group_buttons(self):
        for btn in self.group_buttons.values():
            btn.deleteLater()
        self.group_buttons.clear()

        for group_name in sorted(self.directory_groups.keys()):
            button = QPushButton(group_name)
            button.setCheckable(True)
            button.clicked.connect(lambda _, g=group_name: self.activate_group(g))
            self.groups_layout.addWidget(button)
            self.group_buttons[group_name] = button
        self.update_active_group_button()

    def update_active_group_button(self):
        for name, button in self.group_buttons.items():
            button.setChecked(name == self.active_group)
        self.manage_dirs_button.setText(f"Manage '{self.active_group}' Group")

    def activate_group(self, group_name):
        self.active_group = group_name
        self.update_active_group_button()
        self.refresh_pdfs()

    def add_new_group(self):
        text, ok = QInputDialog.getText(self, 'Add Group', 'Enter new group name:')
        if ok and text and text not in self.directory_groups:
            self.directory_groups[text] = set()
            self.db_manager.add_directory(None, text) # To save the group name
            self.rebuild_group_buttons()
            self.activate_group(text)

    def remove_active_group(self):
        if len(self.directory_groups) <= 1 and next(iter(self.directory_groups.values())):
            QMessageBox.warning(self, "Cannot Remove", "Cannot remove the last group with directories in it.")
            return

        reply = QMessageBox.question(self, 'Confirm Deletion',
                                     f"Are you sure you want to remove the group '{self.active_group}'?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)

        if reply == QMessageBox.StandardButton.Yes:
            old_group = self.active_group
            self.db_manager.remove_group(old_group)
            del self.directory_groups[old_group]

            if not self.directory_groups: self.directory_groups['Default'] = set()
            self.active_group = next(iter(self.directory_groups))
            self.rebuild_group_buttons()
            self.refresh_pdfs()

    def open_manage_directories_dialog(self):
        original_name = self.active_group
        current_dirs = self.directory_groups.get(original_name, set())
        dialog = ManageDirectoriesDialog(original_name, current_dirs, self)

        if dialog.exec():
            new_name = dialog.get_new_group_name()
            if new_name != original_name:
                if not new_name:
                    QMessageBox.warning(self, "Invalid Name", "Group name cannot be empty.")
                    return
                if new_name in self.directory_groups:
                    QMessageBox.warning(self, "Duplicate Name", "A group with this name already exists.")
                    return

                self.db_manager.rename_group(original_name, new_name)
                self.directory_groups[new_name] = self.directory_groups.pop(original_name)
                self.active_group = new_name
                self.rebuild_group_buttons()

            current_dirs_after_rename = self.directory_groups.get(self.active_group, set())
            new_dirs = dialog.get_directories()
            added = new_dirs - current_dirs_after_rename
            removed = current_dirs_after_rename - new_dirs

            for path in added: self.db_manager.add_directory(path, self.active_group)
            for path in removed: self.db_manager.remove_directory(path)

            self.directory_groups[self.active_group] = new_dirs
            if added or removed:
                self.refresh_pdfs()

    def refresh_pdfs(self):
        self.load_pdf_files_for_active_group()
        self.update_grid()

    def find_pdfs_in_directory(self, dir_path):
        if not dir_path or not os.path.isdir(dir_path): return
        for root, _, files in os.walk(dir_path):
            for file in files:
                if file.lower().endswith('.pdf'):
                    self.pdf_files.add(os.path.join(root, file))

    def update_grid(self):
        self.selected_thumbnail = None
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.grid_layout.setRowStretch(self.grid_layout.rowCount(), 0)
        self.grid_layout.setColumnStretch(self.grid_layout.columnCount(), 0)

        scroll_area_width = self.grid_scroll_area.viewport().width()
        thumbnail_width = self.thumbnail_size.width() + 25
        if thumbnail_width > 25:
            self.grid_columns = max(1, (scroll_area_width - 10) // thumbnail_width)

        row, col = 0, 0
        for pdf_path in sorted(list(self.pdf_files)):
            pixmap, title = self.create_pdf_thumbnail(pdf_path)
            if pixmap:
                pdf_widget = PDFThumbnail(pixmap, title, pdf_path, self)
                self.grid_layout.addWidget(pdf_widget, row, col)
                col = (col + 1) % self.grid_columns
                if col == 0: row += 1

        self.grid_layout.setRowStretch(row, 1)
        self.grid_layout.setColumnStretch(col, 1)


    def create_pdf_thumbnail(self, pdf_path):
        try:
            doc = fitz.open(pdf_path)
            page = doc.load_page(0)
            pix = page.get_pixmap(dpi=150)
            img = QPixmap()
            img.loadFromData(pix.tobytes("ppm"))
            title = doc.metadata.get('title') or os.path.basename(pdf_path)
            doc.close()
            return img.scaled(self.thumbnail_size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation), title
        except Exception as e:
            print(f"Error processing {pdf_path}: {e}")
            return None, None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_grid()

    def closeEvent(self, event: QCloseEvent):
        self.db_manager.close()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    main_window = PDFPreviewer()
    main_window.show()
    sys.exit(app.exec())