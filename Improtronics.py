# The display is a container for all the possible features that can be displayed
import logging

from PySide6.QtWidgets import QPushButton, QLineEdit, QStyle, QApplication, QMainWindow, QLabel, QGraphicsDropShadowEffect
from PySide6.QtCore import Slot, Signal, Qt, QUrl, QObject, QEvent, QVariantAnimation, QEasingCurve, QFileInfo
from PySide6.QtGui import QMovie, QGuiApplication, QImageReader, QIcon, QColor, QFont, QPalette
from PySide6.QtMultimedia import QSoundEffect

import utilities
from Timer import CountdownTimer
from monitor_preview import SmartOverlayLabel
from ui_ImproTron import Ui_ImproTron

logger = logging.getLogger(__name__)

# Class to handle display on a separate monitor
class ImproTron(QMainWindow):
    def __init__(self, name, parent=None):
        super(ImproTron, self).__init__()

        self._screen_number = 0
        self.shutting_down = False # used to flag a controlled shutdown to be able to filter a user accidentally closing the window
        self._display_name = name

        self.ui = Ui_ImproTron()
        self.ui.setupUi(self)
        logger.info(f"Loading display {name}")

        # Replace textDisplay in layout dynamically
        old_label = self.ui.textDisplay
        parent_layout = old_label.parentWidget().layout()

        self.ui.textDisplay = SmartOverlayLabel(old_label.parentWidget(), False)
        self.ui.textDisplay.setObjectName("textDisplay")

        if parent_layout:
            parent_layout.replaceWidget(old_label, self.ui.textDisplay)
            old_label.deleteLater()

        # Prevent White Flashes During Tab Swaps

        # Apply a solid black stylesheet ONLY to QStackedWidget, NOT child widgets
        self.ui.stackedWidget.setStyleSheet("#stackedWidget { background-color: black; }")

        # Set the base palette background for stackedWidget
        black_palette = self.ui.stackedWidget.palette()
        black_palette.setColor(QPalette.ColorRole.Window, QColor(Qt.GlobalColor.black))
        black_palette.setColor(QPalette.ColorRole.Base, QColor(Qt.GlobalColor.black))

        self.ui.stackedWidget.setPalette(black_palette)
        self.ui.stackedWidget.setAutoFillBackground(True)

        # Set up the custom logo for the scoring display
        self.logoLabel = QLabel(self.ui.displayScore) # Parented to the score container
        self.logoLabel.setAlignment(Qt.AlignCenter)
        self.logoLabel.setAttribute(Qt.WA_TransparentForMouseEvents) # Don't block clicks

        # FIX: Ensure logoLabel has a transparent background for the GIF
        self.logoLabel.setStyleSheet("background-color: transparent;")
        self.logoLabel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.logoLabel.setAutoFillBackground(False)

        self.logoLabel.setScaledContents(True)
        self.logoLabel.hide() # Hide by default until a logo is loaded

        # Match the size logic used in repositionLogo (30% vs 20%)
        side = int(self.height() * 0.30)
        self.logoLabel.setFixedSize(side, side)

        self.logoMovie = QMovie(":/icons/scorelogo")

        # Important: Check if movie is valid before starting
        if self.logoMovie.isValid():
            self.logoMovie.setScaledSize(self.logoLabel.size())
            self.logoLabel.setMovie(self.logoMovie)
            self.logoMovie.start()
        else:
            logger.error("GIF failed to load from resources! Check resources_rc import.")

        self.logoLabel.show()
        self.repositionLogo()

        # Fine tune the appearance of the digits
        for label in [self.ui.leftScoreLCD, self.ui.rightScoreLCD]:
            shadow = QGraphicsDropShadowEffect()
            # High blur radius (15-20) smooths out differences between digit shapes
            shadow.setBlurRadius(18)
            shadow.setColor(QColor(0, 0, 0, 230)) # Dense black
            # A 6px vertical offset anchors the text downward, away from the glass shine
            shadow.setOffset(0, 6)
            label.setGraphicsEffect(shadow)

        # Force a score update to force a font scaling
        self.updateScores(0.0, 0.0)

        # Countdown Timer Passthrough controls
        self._timer = CountdownTimer(self._display_name+" Timer")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.repositionLogo()

    def repositionLogo(self):
        if not self.logoLabel.isVisible():
            return

        # Define the size of the logo
        side = int(self.height() * 0.30)
        self.logoLabel.setFixedSize(side, side)

        # Horizontal Center (Midpoint of the thick divider)
        left_edge_of_right_col = self.ui.rightTeamLabel.geometry().left()
        right_edge_of_left_col = self.ui.leftTeamLabel.geometry().right()
        center_x = (right_edge_of_left_col + left_edge_of_right_col) // 2

        # Vertical Position (Aligned to top of scores)
        # We take the top Y-coordinate of the score labels
        score_top_y = self.ui.leftScoreLCD.geometry().top()

        # Final Placement
        final_x = center_x - (side // 2) -5 # this last constant is a visual tweak based on the gif
        final_y = score_top_y - 50
        self.logoLabel.move(final_x, final_y)

        # Add Glow Behind the label
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(20)
        shadow.setColor(QColor(0, 0, 0, 150))
        shadow.setOffset(0, 4)
        self.logoLabel.setGraphicsEffect(shadow)

        # Ensure GIF continues to render at the correct resolution
        if self.logoMovie.state() != QMovie.NotRunning:
            if self.logoMovie.scaledSize() != self.logoLabel.size():
                self.logoMovie.setScaledSize(self.logoLabel.size())

        self.logoLabel.raise_()

    def timerStart(self, time, redTime):
        self._timer.start(time, redTime)

    def timerPause(self):
        self._timer.pause()

    def timerReset(self, time, redTime):
        self._timer.reset(time, redTime)

    def shutdown(self):
        self.shutting_down = True

    # Functions for the Countdown Timer
    def timerVisible(self, visible = False):
        self._timer.showTimer(self.frameGeometry(), visible)

    # Colorize the Left score display
    def colorizeLeftScore(self, color):
        # Ensure we have a hex string (e.g., "#0000FF")
        hex_color = color.name() if isinstance(color, QColor) else color

        name_s, score_s = utilities.get_modern_styles(hex_color, is_left=True)

        self.ui.leftTeamLabel.setStyleSheet(name_s)
        self.ui.leftScoreLCD.setStyleSheet(score_s)

    # Colorize the Right score display
    def colorizeRightScore(self, color):
        # Ensure we have a hex string
        hex_color = color.name() if isinstance(color, QColor) else color

        name_s, score_s = utilities.get_modern_styles(hex_color, is_left=False)

        self.ui.rightTeamLabel.setStyleSheet(name_s)
        self.ui.rightScoreLCD.setStyleSheet(score_s)

    # Clear the display to black
    def blackout(self):
        # Let SmartOverlayLabel handle its internal cleanup/reset
        self.ui.textDisplay.blackout()
        self.ui.stackedWidget.setCurrentWidget(self.ui.displayText)

    # Pass through to set stretch mode on the display
    def set_stretch(self, enable: bool):
        self.ui.textDisplay.set_stretch(enable)

    # Show a background then overlay text using a font and ratio to the display
    def show_player(
        self,
        background_path: str,
        player_name: str,
        team_name: str,
        font: QFont,
        scale: float,
        textColor: QColor = QColor(Qt.GlobalColor.white),
    ):
        self.blackout()
        if not background_path or not QFileInfo.exists(background_path):
            logger.warning(f"Invalid player background path: {background_path}")
            return

        self.ui.textDisplay.set_player_overlay(
            background_path=background_path,
            player_name=player_name,
            team_name=team_name,
            font=font,
            scale=scale,
            color=textColor,
        )
        self.ui.stackedWidget.setCurrentWidget(self.ui.displayText)

    # Dynamically handles showing game text over either a static image
    # or an animated GIF on the main/auxiliary display windows.
    # The background follows Auto Fit instead of filling the screen if fill is off.
    def show_overlay_text(
        self,
        background_path: str,
        overlay_text: str,
        font: QFont,
        scale: float,
        textColor: QColor = QColor(Qt.GlobalColor.white),
        fill: bool = True,
    ):
        self.blackout()
        if not background_path or not QFileInfo.exists(background_path):
            logger.warning(f"Invalid game background path: {background_path}")
            return

        self.ui.textDisplay.set_text_overlay(
            background_path=background_path,
            overlay_text=overlay_text,
            font=font,
            scale=scale,
            color=textColor,
            fill=fill,
        )
        self.ui.stackedWidget.setCurrentWidget(self.ui.displayText)

    # Show Text on the display
    def show_text(self, text_msg, font=None, color = QColor(Qt.GlobalColor.black)):
        self.blackout()
        self.ui.textDisplay.set_plain_text(text = text_msg, font = font, background_color = color)

    # Show an image on the display
    def show_image(self, image):
        self.blackout() # Clears the display
        self.ui.textDisplay.set_background_image(image) # Clears the display

    # Show an image on the from the clipboard
    def paste_image(self):
        self.blackout() # Clears the display and sets it to the current tab
        pixmap = QGuiApplication.clipboard().pixmap()
        if pixmap != None:
            self.ui.textDisplay.set_background_pixmap(pixmap)

    # Show an animated image (GIF/WEBP) directly from an in-memory byte buffer
    def show_animated_buffer(self, raw_data=True):
        self.blackout()  # Resets assets and clears active overlays
        if raw_data:
            self.ui.textDisplay.set_animated_buffer(raw_data)
            self.ui.stackedWidget.setCurrentWidget(self.ui.displayText)

    # Show an pixel map on the from a drop event on the preview
    def show_pixmap(self, pixmap):
        self.blackout() # Clears the display
        if pixmap != None:
            self.ui.textDisplay.set_background_pixmap(pixmap)

    # Show a static or animated image on the display
    def show_file(self, file_name):
        self.blackout() # Clears the display
        self.ui.textDisplay.set_background(file_name)

    # Show something that keeps changing, drawn by a function. See SmartOverlayLabel.set_live_page.
    def show_live_page(self, page):
        self.blackout() # Clears the display and sets it to the current tab
        self.ui.textDisplay.set_live_page(page)

    # The file being shown, or an empty string if it is something else such as a score, text or video
    def current_media(self) -> str:
        if self.ui.stackedWidget.currentWidget() is not self.ui.displayText:
            return ""
        return self.ui.textDisplay.background_file

    # Record the file that holds an image shown from memory. It is forgotten when the display changes.
    def set_media_source(self, file_name: str):
        self.ui.textDisplay.background_file = file_name

    # Find the optimal width for the team name
    def find_optimal_team_font_size(self, nameLabel):

        # Get the team name
        labelText = nameLabel.text()

        fontMetrics = nameLabel.fontMetrics()
        textWidth = fontMetrics.horizontalAdvance(labelText)
        textHeight = fontMetrics.boundingRect(labelText).height()

        # If the string is empty, don't scale as it result in a divide by zero
        if textHeight == 0 or textWidth == 0:
            return

        labelRect = nameLabel.rect()
        labelHeight = labelRect.height() * 0.8 - 30 # as a margin
        labelWidth = labelRect.width() * 0.9 - 50 # as a margin

        heightRatio = textHeight/labelHeight
        widthRatio  = textWidth/labelWidth

        scaleByF = 1.0

        # Case 1: Text would fully fit inside the QLabel. Scale up by the smallest ratio. That is the one that
        # increases the size in one direction that is almost the right scale
        if textHeight <= labelHeight and textWidth <= labelWidth:
            scaleByF = 1/max(heightRatio, widthRatio)

        # Case 2: The text is outside the label on both sides. Find the most egregious side and scale down by that
        # Since the ratios will be by definition > 1, invert them
        if textHeight > labelHeight and textWidth > labelWidth:
            scaleByF = 1/max(heightRatio, widthRatio)

        # Case 3a: The text is too high so scale down by the height ratio
        if textHeight > labelHeight and  textWidth <= labelWidth:
            scaleByF = 1/heightRatio

        # Case 3b: The text is too wide so scale down by the width ratio
        if textHeight <= labelHeight and  textWidth > labelWidth:
            scaleByF = 1/widthRatio

        textBoxFont = nameLabel.font()
        originalSize = textBoxFont.pointSize()
        newSize = int(originalSize * scaleByF)

        if (abs(originalSize-newSize) < 3): # Ignore very small changes that will cause the string to oscillate in size
            newSize = originalSize
        textBoxFont.setPointSize(newSize)
        nameLabel.setFont(textBoxFont) # and put it back

    # Set the name of the Left Team
    def showLeftTeam(self, teamName):

        self.ui.leftTeamLabel.setText(teamName)

        # Determine the font size needed to fit the text in the label width
        self.find_optimal_team_font_size(self.ui.leftTeamLabel)

    # Set the name of the Right Team
    def showRightTeam(self, teamName):

        self.ui.rightTeamLabel.setText(teamName)

        # Determine the font size needed to fit the text in the label width
        self.find_optimal_team_font_size(self.ui.rightTeamLabel)

    # Update the scores on the score board
    def updateScores(self, argLeft, argRight):
        # Trim the fractional part if it is zero
        if argLeft.is_integer():
            self.ui.leftScoreLCD.setText(str(int(argLeft)))
        else:
            self.ui.leftScoreLCD.setText(str(argLeft))

        if argRight.is_integer():
            self.ui.rightScoreLCD.setText(str(int(argRight)))
        else:
            self.ui.rightScoreLCD.setText(str(argRight))

        self.ui.stackedWidget.setCurrentWidget(self.ui.displayScore)

        # Force a resize after display so as to ensure the final dimensions are locked it
        # Changing before viewing for the first time doesn't work due the stacked tab not being fully initialized
        self.find_optimal_team_font_size(self.ui.leftTeamLabel)
        self.find_optimal_team_font_size(self.ui.rightTeamLabel)
        self.find_optimal_team_font_size(self.ui.leftScoreLCD)
        self.find_optimal_team_font_size(self.ui.rightScoreLCD)

        # After font scaling has occurred, the labels might have shifted.
        # We reposition the logo now to ensure it sits perfectly on the new intersection.
        if hasattr(self, 'logoLabel') and self.logoLabel.isVisible():
            self.repositionLogo()
            self.logoLabel.raise_() # Keep it on top of the text labels

    # Flip to the video player and return the widget to connect the video play to
    def showVideo(self):
        # Go straight to the video page. Leaving that page, even briefly, stops the video.
        self.ui.textDisplay.blackout()
        self.ui.stackedWidget.setCurrentWidget(self.ui.displayVideo)
        return self.ui.videoPlayer

    # Return the location to persist
    def get_location(self):
        return self.pos()

    # Move to the location
    def set_location(self, q):
        self.move(q)

    # Maximize on the screen where the improtron was moved to
    def maximize(self):
        flags = Qt.Window | Qt.FramelessWindowHint
        self.setWindowFlags(flags)
        self.showMaximized()

    # Restore and move the allotted screen
    def restore(self):
        self.show_text(self._display_name)
        self.setWindowTitle(self._display_name)

        flags = Qt.Window
        self.setWindowFlags(flags)
        self.showNormal()

    def closeEvent(self, event):
        # Override closeEvent to prevent accidental closure
        if not self.shutting_down:
            event.ignore()
# End Class ImproTron

class HotButtonHandler(QObject):
    mainMediaShow = Signal(str)    # Custom signal that decouples the media display from controlboard
    auxMediaShow  = Signal(str)    # Custom signal that decouples the media display from controlboard
    def __init__(self, button_number, ui, media_features):

        super(HotButtonHandler,self).__init__()

        self.button_number = button_number
        self.text = "Button "+str(button_number)
        self.media_features = media_features

        # Take control of the actual button
        self.hot_button = utilities.findWidget(ui, QPushButton, "hotPB" +str(button_number))
        self.hot_button.installEventFilter(self)

        self.hot_button_title = utilities.findWidget(ui, QLineEdit, "titleHotButton" +str(button_number))
        self.hot_button_title.textChanged.connect(self.hotButtonNameChange)
        self.hot_button_title.setText(self.text)

        self.hot_button_image_file = utilities.findWidget(ui, QLineEdit, "imageFileTxt" +str(button_number))
        self.hot_button_image_file.setText("")

        self.hot_button_select_file = utilities.findWidget(ui, QPushButton, "selectPB" +str(button_number))
        self.hot_button_select_file.clicked.connect(self.selectImage)

    # Allow for right and left click actions
    def eventFilter(self, obj, event):
        if obj is self.hot_button and event.type() == QEvent.MouseButtonPress:
            if event.button() == Qt.LeftButton:
                self.mainMediaShow.emit(self.hot_button_image_file.text())
                return True
            elif event.button() == Qt.RightButton:
                self.auxMediaShow.emit(self.hot_button_image_file.text())
                return True
        return False  # Pass the event to the default handler

    def clear(self):
        self.hot_button_image_file.clear()
        self.hot_button_title.clear()
        self.text = "Button "+str(self.button_number)
        self.hot_button.setText(self.text)

    def save(self, hot_buttons_json):
        hot_buttons_json[self.hot_button_title.objectName()] = self.hot_button_title.text()
        hot_buttons_json[self.hot_button_image_file.objectName()] = self.hot_button_image_file.text()

    def load(self, hot_buttons_json):
        # Missing or unusable entries go back to an unassigned button
        title = hot_buttons_json.get(self.hot_button_title.objectName())
        image_file = hot_buttons_json.get(self.hot_button_image_file.objectName())
        self.hot_button_title.setText(title if isinstance(title, str) else f"Button {self.button_number}")
        self.hot_button_image_file.setText(image_file if isinstance(image_file, str) else "")

    @Slot(str)
    def hotButtonNameChange(self,new_name):
        self.hot_button.setText(new_name)
        self.text = new_name

    @Slot()
    def selectImage(self):
        fileName = self.media_features.select_image_file()
        if fileName: # Empty if the operator cancelled
            self.hot_button_image_file.setText(fileName)

# SoundFX Palette Management. This class handles loading of a saved queue and converting
# and WAV files contained into sound effect buttons
class SoundFX(QObject):
    def __init__(self, sfx_button, media_file_database):
        super().__init__()
        self.sfx_button = sfx_button
        self.soundFX = QSoundEffect()
        self.media_file_database = media_file_database

        # Store the "target" volume to return to after a fade or duck
        self.user_volume = 1.0

        # Animation for smooth volume transitions
        self.fade_anim = QVariantAnimation(self)
        self.fade_anim.setDuration(1000)  # 1 second fade
        self.fade_anim.setEasingCurve(QEasingCurve.Type.OutQuad)
        self.fade_anim.valueChanged.connect(self._update_fade_volume)
        self.fade_anim.finished.connect(self._finalize_stop)

        self.sfx_button.clicked.connect(self.soundFXButtonClicked)

    def _update_fade_volume(self, value):
        """Internal slot called by animation to ramp volume"""
        self.soundFX.setVolume(value)

    def _finalize_stop(self):
            """Called when fade-out finishes"""
            # Changed .getVolume() to .volume()
            if self.soundFX.volume() <= 0.01:
                self.soundFX.stop()
                # Reset volume to the user's preferred level so it's ready for the next play
                self.soundFX.setVolume(self.user_volume)

    @Slot(float)
    def set_fx_volume(self, value):
        self.user_volume = value
        # Only update immediately if not currently fading
        if self.fade_anim.state() != QVariantAnimation.State.Running:
            self.soundFX.setVolume(value)

    @Slot()
    def fadeOut(self, duration=1000):
        """Triggers a fade out if the sound is playing"""
        if self.soundFX.isPlaying() and self.fade_anim.state() != QVariantAnimation.State.Running:
            self.fade_anim.setDuration(duration)
            self.fade_anim.setStartValue(self.soundFX.volume())
            self.fade_anim.setEndValue(0.0)
            self.fade_anim.start()

    @Slot()
    def soundFXButtonClicked(self):
        if self.soundFX.isPlaying():
            # If already fading, just stop immediately (panic mode)
            if self.fade_anim.state() == QVariantAnimation.State.Running:
                self.fade_anim.stop()
                self._finalize_stop()
            else:
                # Start the smooth fade out
                self.fade_anim.setStartValue(self.soundFX.volume())
                self.fade_anim.setEndValue(0.0)
                self.fade_anim.start()
        else:
            self.fade_anim.stop() # Ensure no leftover fade is running
            self.soundFX.setVolume(self.user_volume)
            self.soundFX.play()

    @Slot(object)
    def loadSoundEffect(self, new_SoundFX):
        # Get the extension (e.g., ".wav")
        ext = f"*.{new_SoundFX.suffix().lower()}"

        # Simple extension check against your database
        if ext in self.media_file_database.sfx_supported():
            self.sfx_button.setIcon(QIcon())
            self.sfx_button.setText(new_SoundFX.completeBaseName().replace("&", "&&")) # A single & would be hidden
            self.soundFX.setSource(QUrl.fromLocalFile(new_SoundFX.absoluteFilePath()))
            self.sfx_button.setEnabled(True)
        else:
            # Not a supported extension for QSoundEffect
            self.disable_with_error(f"Unsupported: {new_SoundFX.suffix()}")

    def disable_with_error(self, text):
        self.sfx_button.setText(text)
        self.sfx_button.setIcon(QApplication.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxCritical))
        self.sfx_button.setEnabled(False)

    @Slot()
    def disable(self):
        self.sfx_button.setText("")
        self.sfx_button.setIcon(QApplication.style().standardIcon(QStyle.StandardPixmap.SP_DialogCancelButton))
        self.sfx_button.setEnabled(False)

# Used during slide shows and Whammy to load images asynchronously
class SlideLoaderThread(QObject):

    def __init__(self):
        super(SlideLoaderThread, self).__init__()
        self.reader = QImageReader()
        self.reader.setAutoTransform(True)
        self.newImage = None

    @Slot(str)
    def loadSlide(self, fileName):
        self.reader.setFileName(fileName)
        self.newImage = self.reader.read()

    @Slot()
    def getSlide(self):
        return self.newImage
