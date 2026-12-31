# recent_images_feature.py
# This Python file uses the following encoding: utf-8
import logging
import re
from PySide6.QtCore import (QObject, Slot, Signal, Qt, QEvent, QSize, QRect, QTimer, QDir, QFile, QFileInfo, QBuffer,
                                QByteArray, QIODevice, QCryptographicHash, QStandardPaths, QUrl)
from PySide6.QtGui import QImage, QImageReader, QPixmap, QColor
from PySide6.QtNetwork import QNetworkRequest, QNetworkReply
from PySide6.QtWidgets import QFileDialog, QListWidgetItem, QMessageBox, QStyle, QStyledItemDelegate

logger = logging.getLogger(__name__)

MAX_IMAGES = 12
COLUMNS = 4
ROWS = 3
KEY_ROLE = Qt.UserRole + 1  # Identifies an image so the same one isn't listed twice

# Draws each image to fill its cell, with a badge when it is what the audience sees
class RecentImageDelegate(QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.on_main = ""
        self.on_aux = ""

    def paint(self, painter, option, index):
        painter.save()
        cell = option.rect.adjusted(4, 4, -4, -4)
        painter.fillRect(cell, QColor(Qt.GlobalColor.black))

        pixmap = index.data(Qt.DecorationRole)
        size = pixmap.size().scaled(cell.size(), Qt.KeepAspectRatio)
        target = QRect(cell.topLeft(), size)
        target.moveCenter(cell.center())
        painter.drawPixmap(target, pixmap)

        if option.state & QStyle.State_Selected:
            pen = painter.pen()
            pen.setColor(option.palette.highlight().color())
            pen.setWidth(4)
            painter.setPen(pen)
            painter.drawRect(cell)

        path = index.data(Qt.UserRole)
        left = cell.left() + 4
        for label, shown, color in (("MAIN", self.on_main, "#1a5fd0"), ("AUX", self.on_aux, "#a13030")):
            if path == shown:
                badge = QRect(left, cell.top() + 4, painter.fontMetrics().horizontalAdvance(label) + 10,
                              painter.fontMetrics().height() + 4)
                painter.fillRect(badge, QColor(color))
                painter.setPen(Qt.GlobalColor.white)
                painter.drawText(badge, Qt.AlignCenter, label)
                left = badge.right() + 5

        painter.restore()

    def sizeHint(self, option, index):
        return self.parent().gridSize()  # Fill the cell

# Keeps the images the operator has used so they can be switched between. Images that came from the web
# or the clipboard have no file of their own, so they are stored in a temporary folder until the app closes.
class RecentImagesFeature(QObject):
    mainMediaShow = Signal(str)    # Custom signal that decouples the media display from controlboard
    auxMediaShow  = Signal(str)    # Custom signal that decouples the media display from controlboard

    def __init__(self, ui, settings, mainDisplay, auxiliaryDisplay, media_features, network_manager):
        super(RecentImagesFeature, self).__init__()

        self.ui = ui
        self._settings = settings
        self.mainDisplay = mainDisplay
        self.auxiliaryDisplay = auxiliaryDisplay
        self.media_features = media_features
        self.network_manager = network_manager

        # Start with an empty folder in case the last session couldn't delete an image that was in use
        self._store = QDir(QDir(QStandardPaths.writableLocation(QStandardPaths.TempLocation)).filePath("ImproTronRecentImages"))
        self._store.removeRecursively()
        self._store.mkpath(".")
        self._stored_count = 0

        self.list = self.ui.recentImagesLW
        self._delegate = RecentImageDelegate(self.list)
        self.list.setItemDelegate(self._delegate)
        self.list.viewport().setAcceptDrops(True)
        self.list.viewport().installEventFilter(self)

        # Many features can replace what is on a screen, so ask the displays instead of tracking each one
        self._badge_timer = QTimer(self)
        self._badge_timer.setInterval(300)
        self._badge_timer.timeout.connect(self.update_badges)
        self._badge_timer.start()

        self.connect_slots()
        self.selection_changed()

    def connect_slots(self):
        self.list.itemSelectionChanged.connect(self.selection_changed)
        self.ui.recentAddTextPB.clicked.connect(self.add_text)
        self.ui.recentSavePB.clicked.connect(self.save_to_library)
        self.ui.recentRemovePB.clicked.connect(self.remove_selected)
        self.ui.recentClearPB.clicked.connect(self.clear_all)

        # Images shown from the search tab are worth coming back to as well
        self.ui.searchToMainShowPB.clicked.connect(self.add_searched_image)
        self.ui.searchToAuxShowPB.clicked.connect(self.add_searched_image)

    def shutdown(self):
        self._badge_timer.stop()
        self._store.removeRecursively()

    # Mouse and drop handling for the thumbnails
    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Resize:
            self._fit_grid(event.size())
        elif kind == QEvent.MouseButtonPress:
            item = self.list.itemAt(event.position().toPoint())
            if item is None:
                return True
            self.list.setCurrentItem(item)
            if event.modifiers() & Qt.ControlModifier:
                return True  # Select only, so an image can be edited or removed without the audience seeing it
            if event.button() == Qt.LeftButton:
                self.mainMediaShow.emit(item.data(Qt.UserRole))
            elif event.button() == Qt.RightButton:
                self.auxMediaShow.emit(item.data(Qt.UserRole))
            self.update_badges()
            return True
        elif kind in (QEvent.MouseButtonDblClick, QEvent.MouseMove):
            return True
        elif kind in (QEvent.DragEnter, QEvent.DragMove):
            if event.mimeData().hasUrls() or event.mimeData().hasImage():
                event.acceptProposedAction()
            else:
                event.ignore()
            return True
        elif kind == QEvent.Drop:
            self._drop(event.mimeData())
            event.acceptProposedAction()
            return True
        return False  # Pass the event to the default handler

    def _fit_grid(self, size):
        self.list.setGridSize(QSize(max(1, (size.width() - 1) // COLUMNS), max(1, (size.height() - 1) // ROWS)))

    def _drop(self, mime_data):
        if mime_data.hasUrls() and mime_data.urls():
            url = mime_data.urls()[0]
            if url.isLocalFile():
                self.add_file(url.toLocalFile())
            else:
                reply = self.network_manager.get(QNetworkRequest(url))
                reply.finished.connect(lambda r=reply, u=url: self._download_finished(r, u))
        elif mime_data.hasImage():
            self.add_pixmap(QPixmap.fromImage(QImage(mime_data.imageData())))

    def _download_finished(self, reply, url):
        if reply.error() == QNetworkReply.NetworkError.NoError:
            self.add_data(reply.readAll(), url.fileName())
        else:
            logger.warning(f"Error downloading image: {reply.errorString()}")
        reply.deleteLater()

    # Adding images. Each returns the path of the listed image, or an empty string if it couldn't be added.
    def add_file(self, file_name: str) -> str:
        if not file_name:
            return ""
        return self._add(QFileInfo(file_name).absoluteFilePath(), QFileInfo(file_name).canonicalFilePath())

    def add_data(self, raw_data: QByteArray, name: str = "") -> str:
        key = bytes(QCryptographicHash.hash(raw_data, QCryptographicHash.Algorithm.Sha1).toHex()).decode()
        existing = self._find(key)
        if existing is not None:
            self.list.setCurrentItem(existing)
            return existing.data(Qt.UserRole)

        buffer = QBuffer()
        buffer.setData(raw_data)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        image_format = bytes(QImageReader(buffer).format()).decode()
        buffer.close()
        if not image_format:
            logger.warning(f"Recent images: {name or 'data'} is not a supported image")
            return ""

        # Number the files so that two images called "giphy.gif" can't overwrite each other
        self._stored_count += 1
        base = re.sub(r"[^\w-]+", "_", QFileInfo(name).completeBaseName())[:60] or "image"
        path = self._store.absoluteFilePath(f"{self._stored_count}_{base}.{image_format}")
        file = QFile(path)
        if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(raw_data) != raw_data.size():
            logger.error(f"Recent images: could not store {path}: {file.errorString()}")
            file.close()
            return ""
        file.close()
        return self._add(path, key)

    def add_pixmap(self, pixmap: QPixmap) -> str:
        if pixmap.isNull():
            return ""
        raw_data = QByteArray()
        buffer = QBuffer(raw_data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        pixmap.save(buffer, "PNG")
        buffer.close()
        return self.add_data(raw_data, "pasted")

    # Images that were dropped or pasted on a preview are already on that display. Tell the display
    # which file now holds the image so that it is recognized as showing.
    def record_data(self, display, raw_data, name):
        path = self.add_data(raw_data, name)
        if path:
            display.set_media_source(path)
        self.update_badges()

    def record_pixmap(self, display, pixmap):
        path = self.add_pixmap(pixmap)
        if path:
            display.set_media_source(path)
        self.update_badges()

    @Slot()
    def add_searched_image(self):
        self.add_file(self.ui.mediaFileNameLBL.text())

    def _find(self, key, path=None):
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(KEY_ROLE) == key or item.data(Qt.UserRole) == path:
                return item
        return None

    def _add(self, path, key) -> str:
        existing = self._find(key, path)
        if existing is not None:
            # Leave it where it is so that images don't move around while switching between them
            self.list.setCurrentItem(existing)
            return existing.data(Qt.UserRole)

        reader = QImageReader(path)
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            logger.warning(f"Recent images: {path} is not a supported image")
            return ""

        item = QListWidgetItem()
        item.setData(Qt.DecorationRole, QPixmap.fromImage(image.scaled(480, 270, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
        item.setData(Qt.UserRole, path)
        item.setData(KEY_ROLE, key)
        item.setToolTip(QFileInfo(path).fileName())
        self.list.insertItem(0, item)
        self.list.setCurrentItem(item)
        while self.list.count() > MAX_IMAGES:
            self.list.takeItem(self.list.count() - 1)
        return path

    @Slot()
    def update_badges(self):
        on_main, on_aux = self.mainDisplay.current_media(), self.auxiliaryDisplay.current_media()
        if (on_main, on_aux) != (self._delegate.on_main, self._delegate.on_aux):
            self._delegate.on_main, self._delegate.on_aux = on_main, on_aux
            self.list.viewport().update()

    # Buttons, which act on the selected image
    @Slot()
    def selection_changed(self):
        selected = len(self.list.selectedItems()) > 0
        for button in (self.ui.recentAddTextPB, self.ui.recentSavePB, self.ui.recentRemovePB):
            button.setEnabled(selected)

    # Hand the image to the overlay tool on the Image Search tab
    @Slot()
    def add_text(self):
        if not self.list.selectedItems():
            return
        self.media_features.clear_image(None)  # Also drops the text and selection left from the last search
        self.media_features.preview_selected_media(self.list.currentIndex())
        self.ui.featureTabs.setCurrentWidget(self.ui.mediaSearchTab)
        self.ui.mediaSearchOverlayLE.setFocus()

    @Slot()
    def save_to_library(self):
        if not self.list.selectedItems():
            return
        source = self.list.currentItem().data(Qt.UserRole)
        suffix = QFileInfo(source).suffix()
        name = re.sub(r"^\d+_", "", QFileInfo(source).fileName())
        # Search works on the words in the file name, so let the operator choose them
        target = QFileDialog.getSaveFileName(self.ui, "Save to Library: use words you would search for",
                                    QDir(self._settings.get_media_directory()).filePath(name),
                                    f"Image (*.{suffix})")[0]
        if not target:
            return
        if QFileInfo(target).suffix().lower() != suffix.lower():
            target += "." + suffix
        if QFileInfo(target) == QFileInfo(source):
            return

        # The dialog has already asked about replacing an existing file
        if QFileInfo.exists(target):
            QFile.remove(target)
        if not QFile.copy(source, target):
            logger.error(f"Recent images: could not save {target}")
            QMessageBox.warning(self.ui, "Save to Library", f"The image could not be saved to {target}")

    @Slot()
    def remove_selected(self):
        if self.list.selectedItems():
            self.list.takeItem(self.list.currentRow())

    @Slot()
    def clear_all(self):
        if self.list.count() == 0:
            return
        reply = QMessageBox.question(self.ui, 'Clear Recent Images', 'Are you sure you want to clear all recent images?',
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            self.list.clear()
