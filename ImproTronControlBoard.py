import json
import logging

from PySide6.QtUiTools import QUiLoader
from PySide6.QtGui import QImageReader, QPixmap
from PySide6.QtWidgets import (QFileDialog, QFileSystemModel, QMessageBox, QWidget,
                                QApplication, QPushButton, QDoubleSpinBox, QStyle, QListWidgetItem, QSizePolicy,
                                QDialog,
                                QDialogButtonBox,
                                QTextEdit,
                                QVBoxLayout)

from PySide6.QtCore import (Slot, Signal, Qt, QTimer, QItemSelection, QFileInfo, QDir, QTextStream,
                                QFile, QIODevice, QEvent, QUrl, QRandomGenerator, QSize, QThread, QJsonDocument)
from PySide6.QtMultimedia import (QCamera, QCameraDevice, QMediaCaptureSession, QMediaDevices, QMediaPlayer, QAudioOutput)
from PySide6.QtNetwork import QNetworkAccessManager

from PySide6.QtMultimediaWidgets import QVideoWidget

from settings import Settings
from Improtronics import ImproTron, HotButtonHandler, SlideLoaderThread

from games_feature import GamesFeature
from text_feature import TextFeature
from media_features import MediaFeatures
from thingz_feature import ThingzFeature
from roster_feature import RosterFeature
from recent_images_feature import RecentImagesFeature
from practice_feature import PracticeFeature
from monitor_preview import MonitorPreview
import utilities
from monitor_preview import SmartOverlayLabel

import ImproTronIcons
from osc_server import OSCServer

logger = logging.getLogger(__name__)

class ImproTronControlBoard(QWidget):
    slideLoadSignal = Signal(str)
    def __init__(self, parent=None):
        super(ImproTronControlBoard,self).__init__()
        self._settings = Settings()
        logger.info("Settings loaded.")

        loader = QUiLoader()
        self.ui = loader.load("ImproTronControlPanel.ui")
        logger.info("UI loaded.")

        # Model/View/Controller model for images
        self.mediaModel = QFileSystemModel()
        self.mediaModel.setRootPath(self._settings.get_media_directory())

        # --- THEATER PIPELINE (Videos, Promos, Webcams) ---
        self.videoPlayer = QMediaPlayer()
        self.videoAudioOutput = QAudioOutput()
        utilities.prevent_audio_freeze(self.videoAudioOutput)
        self.videoPlayer.setAudioOutput(self.videoAudioOutput)
        logger.info("Media player and audio output initialized.")

        self.videoAudioOutput.setVolume(self.ui.soundVolumeSL.value()/self.ui.soundVolumeSL.maximum())
        self.m_devices = QMediaDevices()
        self.m_devices.videoInputsChanged.connect(self.updateCameras)
        self.updateCameras()
        self.last_media_duration = 0 # used to over come a problem in slides with a single video

        self.m_captureSession = QMediaCaptureSession()
        self.setCamera(QMediaDevices.defaultVideoInput())
        logger.info("Default camera set up.")

        # Connect error signal
        self.videoPlayer.errorOccurred.connect(self.videoPlayer_handle_error)

        # Create Screens and relocate. Main done second so it is on top
        self.mainDisplay = ImproTron("Main")
        self.auxiliaryDisplay = ImproTron("Auxiliary")
        logger.info("Displays created")

        self.auxiliaryDisplay.restore()
        self.auxiliaryDisplay.set_location(self._settings.get_aux_location())
        self.auxiliaryDisplay.maximize()

        self.mainDisplay.restore()
        self.mainDisplay.set_location(self._settings.get_main_location())
        self.mainDisplay.maximize()
        logger.info("Main and Auxiliary displays initialized and configured.")

        # Create a shared QNetworkAccessManager
        self.shared_network_manager = QNetworkAccessManager()

        # Replace the main image preview with a Smart Overlay
        self.main_preview = MonitorPreview(self.ui.imagePreviewMain, self.ui.imagePreviewMainHL, self.mainDisplay, self.ui.stretchMainCB.isChecked(), self.shared_network_manager, parent=self.ui.imagePreviewMain.parent())
        self.ui.imagePreviewMain = self.main_preview
        self.ui.loadImageMainPB.clicked.connect(self.getImageFileMain)
        self.ui.pasteImageMainPB.clicked.connect(self.main_preview.paste_image)
        self.ui.blackoutMainPB.clicked.connect(self.main_preview.blackout)
        self.ui.stretchMainCB.checkStateChanged.connect(self.main_preview.fit_to_width)

        # Replace the auxilliary image preview with a Smart Overlay
        self.aux_preview = MonitorPreview(self.ui.imagePreviewAuxiliary, self.ui.imagePreviewAuxiliaryHL, self.auxiliaryDisplay, self.ui.stretchMainCB.isChecked(), self.shared_network_manager, parent=self.ui.imagePreviewAuxiliary.parent())
        self.ui.imagePreviewAuxiliary = self.aux_preview
        self.ui.loadImageAuxiliaryPB.clicked.connect(self.getImageFileAuxiliary)
        self.ui.pasteImageAuxiliaryPB.clicked.connect(self.aux_preview.paste_image)
        self.ui.blackoutAuxPB.clicked.connect(self.aux_preview.blackout)
        self.ui.stretchAuxCB.checkStateChanged.connect(self.aux_preview.fit_to_width)
        logger.info("Main and Auxiliary preview handlers initialized.")

        self.ui.blackoutBothPB.clicked.connect(self.blackout_both)

        # Instantiate Features
        self.games_feature = GamesFeature(self.ui, self._settings, self.mainDisplay, self.auxiliaryDisplay)
        self.text_feature = TextFeature(self.ui, self._settings, self.mainDisplay, self.auxiliaryDisplay)
        self.thingz_feature = ThingzFeature(self.ui, self._settings, self.mainDisplay, self.auxiliaryDisplay)
        self.media_features = MediaFeatures(self.ui, self._settings, self.mediaModel, self.mainDisplay, self.auxiliaryDisplay)
        self.media_features.reset_media_view(self._settings.get_media_directory())
        self.roster_feature = RosterFeature(self.ui, self._settings, self.mainDisplay, self.auxiliaryDisplay)

        logger.info("Core feature modules (Games, Text, Thingz, Media) initialized.")

        # Custom Signals allows the media feature to leave screen control encapulated in the control panel
        self.media_features.mainMediaShow.connect(self.showMediaOnMain)
        self.media_features.auxMediaShow.connect(self.showMediaOnAux)

        # Recent images: everything dropped, pasted or loaded by hand. Hot buttons, slides and OSC images are left
        # out because they can already be recalled and would push out the images that can't be.
        self.recent_images_feature = RecentImagesFeature(self.ui, self._settings, self.mainDisplay, self.auxiliaryDisplay,
                                                         self.media_features, self.shared_network_manager)
        self.recent_images_feature.mainMediaShow.connect(self.showMediaOnMain)
        self.recent_images_feature.auxMediaShow.connect(self.showMediaOnAux)
        for preview in (self.main_preview, self.aux_preview):
            preview.fileReceived.connect(self.recent_images_feature.add_file)
            preview.dataReceived.connect(lambda data, name, display=preview.monitor:
                                         self.recent_images_feature.record_data(display, data, name))
            preview.pixmapReceived.connect(lambda pixmap, display=preview.monitor:
                                           self.recent_images_feature.record_pixmap(display, pixmap))

        self.practice_feature = PracticeFeature(self.ui, self._settings, self.mainDisplay, self.auxiliaryDisplay)

        # Camera Configuration
        # Wire camera controls
        self.ui.cameraStartPB.clicked.connect(self.startCamera)
        self.ui.cameraStopPB.clicked.connect(self.stopCamera)

        # Fetch and configure camera devices
        self.ui.camerasLW.itemClicked.connect(self.updateCameraDevice)

        # Connect the media player to retrieve duration after the file is loaded
        self.videoPlayer.durationChanged.connect(self.updateDuration)

        # Set up volume control
        self.ui.soundVolumeSL.valueChanged.connect(self.set_sound_volume)
        self.ui.soundVolumeSL.valueChanged.connect(self.media_features.set_sound_volume)

        # Recall Team names and colors then connect Score related signals to slots
        self.ui.teamNameLeft.textChanged.connect(self.show_left_team)
        self.ui.teamNameRight.textChanged.connect(self.show_right_team)
        self.ui.showScoresMainPB.clicked.connect(self.show_scores_main)
        self.ui.showScoresBothPB.clicked.connect(self.show_scores_both)
        self.ui.showScoresAuxiliaryPB.clicked.connect(self.show_scores_auxiliary)

        self.set_left_team_colors(self._settings.get_left_team_color())
        self.set_right_team_colors(self._settings.get_right_team_color())
        self.ui.teamNameLeft.setText(self._settings.get_left_team_name())
        self.ui.teamNameRight.setText(self._settings.get_right_team_name())

        # Quick Add Buttons for score updates.
        self.ui.add50PB.clicked.connect(self.quickAdd50) # Add 5 to Left team
        self.ui.add32PB.clicked.connect(self.quickAdd32) # Add 3 to Left, 2 to Right
        self.ui.add23PB.clicked.connect(self.quickAdd23) # Add 2 to Left, 3 to Right
        self.ui.add05PB.clicked.connect(self.quickAdd05) # Add 5 to Right team

        # Countdown timer controls
        self.ui.startTimerPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaPlay))
        self.ui.startTimerPB.clicked.connect(self.startTimer)

        self.ui.resetTimerPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaSkipBackward))
        self.ui.resetTimerPB.clicked.connect(self.resetTimer)

        self.ui.pauseTimerPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaPause))
        self.ui.pauseTimerPB.clicked.connect(self.pauseTimerPB)

        self.ui.timerVisibleMainCB.stateChanged.connect(self.timerVisibleMain)

        # Slide Show Management
        # Promote the slideshow preview labels so it can handle QMovies with smart overlays
        old_label = self.ui.slidePreviewLBL
        layout = self.ui.ssListFilesVL
        index = layout.indexOf(old_label)

        if index != -1:
            stretch = layout.stretch(index)
            alignment = layout.alignment()
            old_stylesheet = old_label.styleSheet()  # Capture Style Sheet

            new_label = SmartOverlayLabel(old_label.parentWidget())
            new_label.setObjectName(old_label.objectName())
            new_label.setMinimumSize(old_label.minimumSize())
            new_label.setMaximumSize(old_label.maximumSize())
            new_label.setSizePolicy(old_label.sizePolicy())
            new_label.setStyleSheet(old_stylesheet)  # Apply Style Sheet

            layout.removeWidget(old_label)
            layout.insertWidget(index, new_label, stretch=stretch, alignment=alignment)

            self.ui.slidePreviewLBL = new_label
            old_label.deleteLater()

        # Selection changes will trigger a slot
        selectionModel = self.ui.slideShowFilesTreeView.selectionModel()
        selectionModel.selectionChanged.connect(self.imageSelectedfromDir)

        # Connect Slide Show Management
        self.ui.searchtoSlideShowPB.clicked.connect(self.searchtoSlideShow) # On Image search but part of this feature
        self.ui.slideListLW.itemClicked.connect(self.previewSelectedSlide)
        self.ui.slideListLW.itemDoubleClicked.connect(self.showSlideMain)
        self.ui.addSlidePB.clicked.connect(self.addSlidetoList)
        self.ui.slideShowSecondSB.valueChanged.connect(self.slideShowSecondChanged)

        self.ui.slideMoveUpPB.setIcon(QApplication.style().standardIcon(QStyle.SP_ArrowUp))
        self.ui.slideMoveUpPB.clicked.connect(self.slideMoveUp)

        self.ui.slideMoveDownPB.setIcon(QApplication.style().standardIcon(QStyle.SP_ArrowDown))
        self.ui.slideMoveDownPB.clicked.connect(self.slideMoveDown)

        self.ui.removeSlidePB.setIcon(QApplication.style().standardIcon(QStyle.SP_DialogCloseButton))
        self.ui.removeSlidePB.clicked.connect(self.removeSlidefromList)

        self.ui.clearSlideShowPB.setIcon(QApplication.style().standardIcon(QStyle.SP_DialogDiscardButton))
        self.ui.clearSlideShowPB.clicked.connect(self.clearSlideShow)

        self.ui.loadSlideShowPB.setIcon(QApplication.style().standardIcon(QStyle.SP_DialogOpenButton))
        self.ui.loadSlideShowPB.clicked.connect(self.loadSlideShow)

        self.ui.saveSlideShowPB.setIcon(QApplication.style().standardIcon(QStyle.SP_DialogSaveButton))
        self.ui.saveSlideShowPB.clicked.connect(self.saveSlideShow)

        self.ui.showSlideMainPB.clicked.connect(self.showSlideMain)
        self.ui.showSlideAuxiliaryPB.clicked.connect(self.showSlideAuxiliary)
        self.ui.showSlideBothPB.clicked.connect(self.showSlideBoth)

        # Slideshow Timer wiring
        self.slideShowTimer = QTimer()
        self.ui.slideShowSecondSB.setValue(self._settings.get_slideshow_delay())
        self.paused = False
        self. currentSlide = 0
        self.slideShowTimer.timeout.connect(self.nextSlide)

        # Async thread set up
        self.slideLoaderThread = SlideLoaderThread()

        self.slideLoadSignal.connect(self.slideLoaderThread.loadSlide)

        self.thread = QThread()
        self.slideLoaderThread.moveToThread(self.thread)
        self.thread.start()

        # Slide controls connections
        self.ui.slideShowSkipPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaSkipForward))
        self.ui.slideShowSkipPB.clicked.connect(self.slideShowSkip)

        self.ui.slideShowRestartPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaSkipBackward))
        self.ui.slideShowRestartPB.clicked.connect(self.slideShowRestart)

        self.ui.slideShowForwardPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaSeekForward))
        self.ui.slideShowForwardPB.clicked.connect(self.slideShowForward)

        self.ui.slideShowRewindPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaSeekBackward))
        self.ui.slideShowRewindPB.clicked.connect(self.slideShowBack)

        self.ui.slideShowPlayPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaPlay))
        self.ui.slideShowPlayPB.clicked.connect(self.slideShowPlay)

        self.ui.slideShowPausePB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaPause))
        self.ui.slideShowPausePB.clicked.connect(self.slideShowPause)

        self.ui.slideShowStopPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaStop))
        self.ui.slideShowStopPB.clicked.connect(self.slideShowStop)

        # Promo Slides - replaces the slide show with a direct load from a preset directory
        self.ui.startPromosPB.clicked.connect(self.startPromosSlideShow)
        self.promosMode = False # determines whether the slide list is resampled from the promo dir each cycle

        # Whammy seconds settings
        self.ui.secsPerWhamCB.addItems(['0.5', '1.0', '1.5', '2.0'])
        self.ui.whammyPB.clicked.connect(self.startWhamming)
        self.whammyTimer = QTimer()
        self.whammyRandomizer = QRandomGenerator.global_() # Seeded differently on every launch
        self.whams = 0
        self.whammyTimer.timeout.connect(self.nextWham)

        # Video Player Wiring

        # The Video Widget is not support by the designer so it is created here
        # using code from the generated UI
        self.mediaViewerVW = QVideoWidget(self.ui.videoTab)
        self.mediaViewerVW.setObjectName(u"mediaViewerVW")
        sizePolicy11 = QSizePolicy(QSizePolicy.Policy.MinimumExpanding, QSizePolicy.Policy.Fixed)
        sizePolicy11.setHorizontalStretch(1)
        sizePolicy11.setVerticalStretch(1)
        sizePolicy11.setHeightForWidth(self.mediaViewerVW.sizePolicy().hasHeightForWidth())
        self.mediaViewerVW.setSizePolicy(sizePolicy11)
        self.mediaViewerVW.setMinimumSize(QSize(430, 290))
        self.ui.videoPreviewVL.addWidget(self.mediaViewerVW)

        self.ui.videoPlayPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaPlay))
        self.ui.videoPlayPB.clicked.connect(self.videoPlay)

        self.ui.videoPausePB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaPause))
        self.ui.videoPausePB.clicked.connect(self.videoPause)

        self.ui.videoStopPB.setIcon(QApplication.style().standardIcon(QStyle.SP_MediaStop))
        self.ui.videoStopPB.clicked.connect(self.videoStop)

        self.ui.loadVideoPB.clicked.connect(self.getVideoFile)

        # Anything that replaces a video on a screen also stops it, or its sound would carry on
        for display in (self.mainDisplay, self.auxiliaryDisplay):
            display.ui.stackedWidget.currentChanged.connect(lambda _, shown_on=display: self.stopHiddenVideo(shown_on))

        # OSC Support
        _osc_port = self._settings.get_osc_port()
        self.ui.oscPortSB.setValue(_osc_port)
        self._osc_buttons_down = set()
        self.oscServer = OSCServer(listen_port = _osc_port)
        logger.info(f"OSC Client/Server initialized on port {_osc_port}.")
        self.ui.oscPortSB.valueChanged.connect(self.oscPortChanged)

        # Connect the OSC Server custom signals to a slot
        self.oscServer.buttonAction.connect(self.onOSCServerButtonAction)
        self.oscServer.spinBoxAction.connect(self.onOSCServerSpinBoxAction)
        self.oscServer.mediaAction.connect(self.media_features.onOSCServerMediaAction)
        self.oscServer.movieAction.connect(self.onOSCServerMovieAction)
        self.oscServer.soundAction.connect(self.media_features.onOSCServerSoundAction)
        self.oscServer.playlistAction.connect(self.media_features.onOSCServerPlaylistAction)
        self.oscServer.stingerAction.connect(self.media_features.onOSCServerStingerAction)
        self.oscServer.sfxPlayAction.connect(self.media_features.onOSCServerSFXPlayAction)
        self.oscServer.stopAllSFXSignal.connect(self.media_features.onOSCServerSFXStopAllAction)
        self.oscServer.rapPlayAction.connect(self.practice_feature.onOSCServerRapPlayAction)
        self.oscServer.rapTempoAction.connect(self.practice_feature.set_tempo)
        self.oscServer.fadeAction.connect(self.media_features.onOSCServerFadeAction)
        self.oscServer.seekAction.connect(self.media_features.onOSCServerSeekAction)

        # Preferences
        self.ui.improtronUnlockPB.clicked.connect(self.improtronUnlock)
        self.ui.colorRightPB.clicked.connect(self.pick_right_team_color)
        self.ui.graphicRightPB.clicked.connect(self.pick_right_team_graphic)
        self.ui.colorLeftPB.clicked.connect(self.pick_left_team_color)
        self.ui.graphicLeftPB.clicked.connect(self.pick_left_team_graphic)
        self.ui.graphicDJPB.clicked.connect(self.pick_dj_graphic)
        self.ui.graphicOfficialPB.clicked.connect(self.pick_official_graphic)
        self.ui.graphicOfficialPB.setText(self._settings.get_official_team_name()+" Graphic")

        self.ui.startupImagePB.clicked.connect(self.startupImage)
        self.ui.promosDirPB.clicked.connect(self.selectPromosDirectory)
        self.ui.aboutPB.clicked.connect(self.about)

        # Display the default images if they exist
        self.showMediaOnMain(self._settings.get_startup_image())
        self.showMediaOnAux(self._settings.get_startup_image())
        # Force the default feature tab on start up to the Text Display
        self.ui.featureTabs.setCurrentWidget(self.ui.textDisplayTab)

        # Hot Buttons Wiring
        self.hot_buttons = [] #empty array

        for button in range(self.ui.hotButtonHL.count()):
            hotButton = HotButtonHandler(button+1, self.ui, self.media_features)
            self.hot_buttons.append(hotButton)

            # Custom Signals allows the HotButtonHandler to leave screen control encapulated in the control panel
            hotButton.mainMediaShow.connect(self.showMediaOnMain)
            hotButton.auxMediaShow.connect(self.showMediaOnAux)
        logger.info("Hot buttons initialized.")


        # Load the last saved hotbutton file
        lastHotButtons = self._settings.get_last_hot_button_file()
        if len(lastHotButtons) > 0:
            self.load_hot_button_file(lastHotButtons)

        # Set a slot for the clear, load and save buttons
        self.ui.hotButtonClearPB.clicked.connect(self.clearHotButtonsClicked)
        self.ui.hotButtonLoadPB.clicked.connect(self.loadHotButtonsClicked)
        self.ui.hotButtonSavePB.clicked.connect(self.saveHotButtonsClicked)

        # Set up an event filter to handle the orderly shutdown of the app.
        self.ui.installEventFilter(self)

        # Set up the chrome of the control board
        self.ui.setWindowFlags(
            Qt.Window |
            Qt.WindowMinMaxButtonsHint |
            Qt.WindowCloseButtonHint |
            Qt.WindowTitleHint
            )
        logger.info("ImproTronControlBoard initialization complete.")

        # Let the fun begin!
        self.ui.show()
# ################################################################################################
# ####################### Slots and more
    def eventFilter(self, obj, event):
        if obj is self.ui and event.type() == QEvent.Close:
            self.shutdown()
            event.ignore()
            return True
        return super(ImproTronControlBoard, self).eventFilter(obj, event)

    def shutdown(self):
        logging.info("ImproTron shutting down")
        self.mainDisplay.shutdown()
        self.auxiliaryDisplay.shutdown()
        self.oscServer.disconnectOSCServer()
        self.recent_images_feature.shutdown()
        self.practice_feature.shutdown()
        self.thread.quit()
        self.ui.removeEventFilter(self)
        self.deleteLater()
        QApplication.quit()

    # Note: This is both a local call but a slot for images emitted from the media features
    @Slot(str)
    def showMediaOnMain(self, file_name: str) -> None:
        if not file_name or not QFileInfo.exists(file_name):
            logger.warning(f"Missing Media File on Main: {file_name}")
            return

        self.mainDisplay.show_file(file_name)
        self.main_preview.set_background(file_name)

    # Note: This is both a local call but a slot for images emitted from the media features
    @Slot(str)
    def showMediaOnAux(self, file_name):
        if not file_name or not QFileInfo.exists(file_name):
            return

        self.auxiliaryDisplay.show_file(file_name)
        self.aux_preview.set_background(file_name)

    def set_left_team_colors(self, color_selected):
        # Color the things and scoreboard colors
        style = utilities.style_sheet(color_selected)
        self.ui.teamNameLeft.setStyleSheet(style)
        self.ui.leftThingTeamRB.setStyleSheet(style)
        self.ui.rosterLeftPB.setStyleSheet(style)
        self.ui.applauseLeftPB.setStyleSheet(style)

        # Pass the COLOR object (not the style string) to the modern scoreboard
        self.mainDisplay.colorizeLeftScore(color_selected)
        self.auxiliaryDisplay.colorizeLeftScore(color_selected)

    def set_right_team_colors(self, color_selected):
        # Color the things and scoreboard colors
        style = utilities.style_sheet(color_selected)
        self.ui.teamNameRight.setStyleSheet(style)
        self.ui.rightThingTeamRB.setStyleSheet(style)
        self.ui.rosterRightPB.setStyleSheet(style)
        self.ui.applauseRightPB.setStyleSheet(style)

        # Pass the COLOR object (not the style string) to the modern scoreboard
        self.mainDisplay.colorizeRightScore(color_selected)
        self.auxiliaryDisplay.colorizeRightScore(color_selected)

    @Slot()
    def pick_left_team_color(self):
        color_selected = self._settings.pick_left_team_color(self.ui)
        if color_selected.isValid():
            self.set_left_team_colors(color_selected)

    @Slot()
    def pick_right_team_color(self):
        color_selected = self._settings.pick_right_team_color(self.ui)
        if color_selected.isValid():
            self.set_right_team_colors(color_selected)

    @Slot()
    def blackout_both(self):
        self.main_preview.blackout()
        self.aux_preview.blackout()

    @Slot()
    def getImageFileMain(self):
        file_name = self.media_features.select_image_file()
        self.showMediaOnMain(file_name)
        self.recent_images_feature.add_file(file_name)

    @Slot()
    def getImageFileAuxiliary(self):
        file_name = self.media_features.select_image_file()
        self.showMediaOnAux(file_name)
        self.recent_images_feature.add_file(file_name)

    @Slot()
    def getVideoFile(self):
        file_name = QFileDialog.getOpenFileName(self.ui, "Select Video", self._settings.get_video_directory() , "Video Files (*.mp4 *.m4v *.mp4v *.wmv)")

        # If no file was seelcted then ignore the choice
        if len(file_name[0]) > 0:
            if self.media_features.isVideo(file_name[0]):
                self.videoPlayer.setSource(QUrl(file_name[0]))
            else:
                logging.warning(f"Unsupported Video File selected: {file_name[0]}")

    @Slot()
    def show_scores_main(self):
        self.mainDisplay.updateScores(self.ui.teamScoreLeft.value(),self.ui.teamScoreRight.value())
        self.main_preview.capture_window()

    @Slot()
    def show_scores_auxiliary(self):
        self.auxiliaryDisplay.updateScores(self.ui.teamScoreLeft.value(),self.ui.teamScoreRight.value())
        self.aux_preview.capture_window()

    @Slot()
    def show_scores_both(self):
        self.show_scores_main()
        self.show_scores_auxiliary()

    # Quick add buttons to update the score and immediate show on the Main Moitor
    @Slot()
    def quickAdd50(self):
        self.ui.teamScoreLeft.setValue(self.ui.teamScoreLeft.value()+5)
        self.show_scores_both()

    @Slot()
    def quickAdd05(self):
        self.ui.teamScoreRight.setValue(self.ui.teamScoreRight.value()+5)
        self.show_scores_both()

    @Slot()
    def quickAdd32(self):
        self.ui.teamScoreLeft.setValue(self.ui.teamScoreLeft.value()+3)
        self.ui.teamScoreRight.setValue(self.ui.teamScoreRight.value()+2)
        self.show_scores_both()

    @Slot()
    def quickAdd23(self):
        self.ui.teamScoreLeft.setValue(self.ui.teamScoreLeft.value()+2)
        self.ui.teamScoreRight.setValue(self.ui.teamScoreRight.value()+3)
        self.show_scores_both()

    @Slot(str)
    def show_left_team(self, teamName):
        self.mainDisplay.showLeftTeam(teamName)
        self.auxiliaryDisplay.showLeftTeam(teamName)
        self.ui.leftThingTeamRB.setText(teamName)
        self.ui.rosterLeftPB.setText(teamName)
        self.ui.applauseLeftPB.setText(teamName)
        self._settings.set_left_team_name(teamName)

    @Slot(str)
    def show_right_team(self, teamName):
        self.mainDisplay.showRightTeam(teamName)
        self.auxiliaryDisplay.showRightTeam(teamName)
        self.ui.rightThingTeamRB.setText(teamName)
        self.ui.rosterRightPB.setText(teamName)
        self.ui.applauseRightPB.setText(teamName)
        self._settings.set_right_team_name(teamName)

    # Unlock the Improtron Displays so they can be moved. Lock them to maximize
    # on th screen they subsequently reside on.
    def improtronUnlock(self):
        if self.ui.improtronUnlockPB.isChecked():
            self.auxiliaryDisplay.restore()
            self.mainDisplay.restore()
        else:
            self._settings.set_aux_location(self.auxiliaryDisplay.get_location())
            self._settings.set_main_location(self.mainDisplay.get_location())

            # Order matters so the main displays on top
            self.auxiliaryDisplay.maximize()
            self.mainDisplay.maximize()

    @Slot(int)
    def oscPortChanged(self, value):
        self._settings.set_osc_port(value)

    # Slideshow Management
    @Slot(int)
    def slideShowSecondChanged(self, value):
        self._settings.set_slideshow_delay(value)

    @Slot(QItemSelection, QItemSelection)
    def imageSelectedfromDir(self, new_selection, old_selection):
        # get the text of the selected item
        index = self.ui.slideShowFilesTreeView.selectionModel().currentIndex()

        if not self.mediaModel.isDir(index):
            imageFileInfo = self.mediaModel.fileInfo(index)

            if self.media_features.isVideo(imageFileInfo.absoluteFilePath()):
                self.ui.slidePreviewLBL.blackout()
                return

            self.ui.slidePreviewLBL.set_background(imageFileInfo.absoluteFilePath())

    #Previews an image slide from a list widget.
    @Slot(QListWidgetItem)
    def previewSelectedSlide(self, item):

        # 1. Retrieve the QFileInfo object from UserRole
        file_info = item.data(Qt.UserRole)
        if not file_info:
            return

        path = file_info.absoluteFilePath()
        self.ui.slidePreviewLBL.set_background(path)

    @Slot()
    def addSlidetoList(self):
        # 1. Get the index from the TreeView selection
        index = self.ui.slideShowFilesTreeView.selectionModel().currentIndex()

        # 2. Only add if the selection is a file, not a directory
        if not self.mediaModel.isDir(index):
            # Retrieve QFileInfo directly from the QFileSystemModel
            file_info = self.mediaModel.fileInfo(index)

            # 3. Create a standard QListWidgetItem
            item = QListWidgetItem(file_info.fileName(), self.ui.slideListLW)

            # 4. Store the QFileInfo in UserRole
            item.setData(Qt.UserRole, file_info)

            # 5. Maintain your standard UI styling
            font = item.font()
            font.setPointSize(12)
            item.setFont(font)

    @Slot()
    def slideMoveUp(self):
        utilities.move_current_item(self.ui.slideListLW, -1)

    @Slot()
    def slideMoveDown(self):
        utilities.move_current_item(self.ui.slideListLW, 1)

    @Slot()
    def removeSlidefromList(self):
        self.ui.slidePreviewLBL.blackout()
        self.ui.slideListLW.takeItem(self.ui.slideListLW.row(self.ui.slideListLW.currentItem()))

    # Loads a slideshow sequence from a JSON file and populates the list widget.
    def loadSlides(self, file_name):
        if not file_name:
            return

        # 1. Open the file using Qt's QFile
        file = QFile(file_name)
        if not file.open(QIODevice.ReadOnly):
            # Optional: Add logging here if the file fails to open
            return

        # 2. Parse the JSON data into a native Python dictionary
        raw_data = file.readAll()
        file.close()

        doc = QJsonDocument.fromJson(raw_data)
        slideshow_data = doc.toVariant()  # Converts JSON object to Python dict

        if isinstance(slideshow_data, dict):
            # Clear existing slides before loading new ones
            self.ui.slideListLW.clear()

            # 3. Iterate through the dictionary items
            # Sort by number so that slide10 comes after slide9, not after slide1
            for key in sorted(slideshow_data.keys(), key=lambda x: int(''.join(filter(str.isdigit, x)) or 0)):
                path = slideshow_data[key]
                if path:
                    file_info = QFileInfo(path)

                    # 4. Create standard QListWidgetItem
                    item = QListWidgetItem(file_info.fileName(), self.ui.slideListLW)

                    # 5. Store the QFileInfo in UserRole
                    item.setData(Qt.UserRole, file_info)

                    # 6. Apply standard styling
                    font = item.font()
                    font.setPointSize(12)
                    item.setFont(font)

    @Slot()
    def loadSlideShow(self):
        if self.ui.slideListLW.count() > 0:
            reply = QMessageBox.question(self.ui, 'Replace Slides', 'Are you sure you want replace the current slides?',
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply == QMessageBox.No:
                return

        # The current slides are replaced once a file has been read
        file_name = QFileDialog.getOpenFileName(self.ui, "Load Slideshow",
                                    self._settings.get_config_dir(),
                                    "Slide Shows (*.ssh)")

        self.loadSlides(file_name[0])

    @Slot()
    def saveSlideShow(self):
        file_name = QFileDialog.getSaveFileName(self.ui, "Save Slide Show",
                                   self._settings.get_config_dir(),
                                   "Slide Shows (*.ssh)")
        if len(file_name[0]) > 0:
            slide_data = {}
            for slide in range(self.ui.slideListLW.count()):
                slideName = "slide"+str(slide)
                # Extract the QFileInfo from the item's UserRole
                file_info = self.ui.slideListLW.item(slide).data(Qt.UserRole)

                # Assign the absolute path string to your dictionary
                slide_data[slideName] = file_info.absoluteFilePath()

            # Write the JSON string to a file
            with open(file_name[0], 'w', encoding='utf8') as json_file:
                json.dump(slide_data, json_file, indent=2)
                json_file.close()

    @Slot()
    def clearSlideShow(self):
        reply = QMessageBox.question(self.ui, 'Clear Slides', 'Are you sure you want clear all slides?',
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply == QMessageBox.Yes:
            self.ui.slideListLW.clear()

    # Promos specific behaviour
    # Scans the promos directory and populates the list widget with all
    # supported image and animation formats.
    # keep_if_none leaves the list alone if the directory is empty or can't be reached, such as during a cloud sync.
    def loadPromosSlides(self, keep_if_none=False):
        _promosDirectory = self._settings.get_promos_directory()
        if not _promosDirectory:
            return

        all_supported = self.media_features.get_all_supported_slide_types()

        # Scan the directory
        promo_files = QDir(_promosDirectory).entryInfoList(
            list(all_supported),
            QDir.Files,
            QDir.Name | QDir.IgnoreCase
        )

        if keep_if_none and not promo_files:
            return

        # Populate the list
        self.ui.slideListLW.clear()
        for file_info in promo_files:
            item = QListWidgetItem(file_info.fileName(), self.ui.slideListLW)
            item.setData(Qt.UserRole, file_info)

            font = item.font()
            font.setPointSize(12)
            item.setFont(font)

    @Slot()
    def startPromosSlideShow(self):
        self.promosMode = True
        self.loadPromosSlides()
        self.slideShowPlay()

    @Slot()
    def showSlideMain(self):
        if self.ui.copytoAuxCB.isChecked(): # Duplicate to Aux if Duplicate preference set
            self.showSlideBoth()
        else:
            if self.ui.slideListLW.currentItem() != None:
                current = self.ui.slideListLW.currentItem()
                if current:
                    file_info = current.data(Qt.UserRole)
                    self.showMediaOnMain(file_info.absoluteFilePath())
    @Slot()
    def showSlideAuxiliary(self):
        if self.ui.slideListLW.currentItem() != None:
            current = self.ui.slideListLW.currentItem()
            if current:
                file_info = current.data(Qt.UserRole)
                self.showMediaOnAux(file_info.absoluteFilePath())
    @Slot()
    def showSlideBoth(self):
        current = self.ui.slideListLW.currentItem()
        if current is not None:
            # 1. Retrieve the QFileInfo from the UserRole
            file_info = current.data(Qt.UserRole)

            if file_info:
                # 2. Extract the path string once
                path = file_info.absoluteFilePath()

                # 3. Pass the path to both displays
                self.showMediaOnMain(path)
                self.showMediaOnAux(path)

    # Slots for handling the Slide Show Player
    @Slot()
    def nextSlide(self):
        # Start the next cycle, picking up any changes to the promos directory
        if self.currentSlide >= self.ui.slideListLW.count():
            self.currentSlide = 0
        if self.promosMode and self.currentSlide == 0:
            self.loadPromosSlides(keep_if_none=True)

        if self.ui.slideListLW.count() > 0:
            self.showSlideAt(self.currentSlide)
        else:
            self.stopSlideVideo()
            self.slideShowTimer.setInterval(self._settings.get_slideshow_delay()*1000)
            logging.warning("Missing Slides")

    # Force the media player to stop just in case there is video play back occuring
    def stopSlideVideo(self):
        self.videoPlayer.stop()
        self.videoPlayer.setSource(QUrl())  # Crucial: Unloads buffers & releases file locks

    # Show a slide for its full time, then carry on from there if the slide show is playing
    def showSlideAt(self, row):
        self.stopSlideVideo()

        # Have a default timeout. This will get overridden for videos.
        self.slideShowTimer.setInterval(self._settings.get_slideshow_delay()*1000)

        self.ui.slideListLW.setCurrentRow(row)
        self.currentSlide = row + 1 # The slide to show next

        # Determine the file type so as to correcty set the timeout to the default or video length
        file_name = self.ui.slideListLW.item(row).data(Qt.UserRole).absoluteFilePath()

        if self.media_features.isAnimatedGIF(file_name) or self.media_features.isImage(file_name):
            self.showSlideMain()
        elif self.media_features.isVideo(file_name):
            self.videoPlayer.setSource(QUrl(file_name))
            self.videoPlayer.setVideoOutput(self.mainDisplay.showVideo())
            self.videoPlayer.setPosition(0)

            # This is an attempt to handle a situation where a slide show has one video
            # The media player loads the same video with the same length and so never triggers
            # an event to change the duration for the slide show.
            if self.last_media_duration > 0:
                self.slideShowTimer.setInterval(self.last_media_duration)

            self.videoPlayer.play()
        else:
            logging.warning(f"Unsupported Media Type: {file_name}")

    @Slot()
    def slideShowRestart(self):
        if self.ui.slideListLW.count() > 0:
            self.showSlideAt(0)

    # Goes back from the first slide to the last, as playing goes on from the last to the first
    @Slot()
    def slideShowBack(self):
        slideCount = self.ui.slideListLW.count()
        if slideCount > 0:
            showing = max(0, self.currentSlide - 1)
            self.showSlideAt((showing - 1) % slideCount)

    @Slot()
    def slideShowPlay(self):
        if not self.paused:
            self.currentSlide = 0
        self.paused = False

        self.ui.slideListLW.setCurrentRow(self.currentSlide)
        self.main_preview.blackout() # Blanks the screen and its preview

        # A short delay to allow the timer to tigger and the the length to be determined by the media type to be shown
        self.slideShowTimer.setInterval(1000)
        self.slideShowTimer.start()

    @Slot()
    def slideShowPause(self):
        self.slideShowTimer.stop()
        if self.videoPlayer.isPlaying():
            self.videoPlayer.pause()
        self.paused = True

    @Slot()
    def slideShowStop(self):
        self.slideShowTimer.stop()

        if self.videoPlayer.isPlaying():
            self.videoPlayer.stop()
            self.videoPlayer.setSource(QUrl())  # Crucial: Unloads buffers & releases file locks

        self.paused = False
        self.promosMode = False # Cancel the promo behavior on a stop
        self.currentSlide = 0

    @Slot()
    def slideShowForward(self):
        self.nextSlide()

    @Slot()
    def slideShowSkip(self):
        slideCount = self.ui.slideListLW.count()
        if slideCount > 0:
            self.showSlideAt(slideCount-1)

    # Countdown timer controls
    @Slot()
    def startTimer(self):
        self.mainDisplay.timerStart(self.ui.countDownTimer.time(), self.ui.timeRedTimer.time())

    @Slot()
    def resetTimer(self):
        self.mainDisplay.timerReset(self.ui.countDownTimer.time(), self.ui.timeRedTimer.time())

    @Slot()
    def pauseTimerPB(self):
        self.mainDisplay.timerPause()

    @Slot()
    def timerVisibleMain(self):
        self.mainDisplay.timerVisible(self.ui.timerVisibleMainCB.isChecked())

    # Whammy Controlers
    @Slot()
    def startWhamming(self):
        slideCount = self.ui.slideListLW.count()

        if slideCount == 0:
            return

        whammyDelay = int(float(self.ui.secsPerWhamCB.currentText())*1000)
        self.whammyTimer.setInterval(whammyDelay)
        self.whams = self.ui.whammysSB.value()

        self.ui.slideListLW.setCurrentRow(self.whammyRandomizer.bounded(0, slideCount))
        current_item = self.ui.slideListLW.currentItem()
        if current_item:
            file_info = current_item.data(Qt.UserRole)
            self.slideLoadSignal.emit(file_info.absoluteFilePath())
        self.whammyTimer.start()

    @Slot()
    def nextWham(self):
        image = self.slideLoaderThread.getSlide()
        if image:
            self.main_preview.set_background_image(image)
            self.mainDisplay.show_image(image)

        self.whams -= 1
        if self.whams <= 0:
            self.whammyTimer.stop()
            return

        randomSlide = self.whammyRandomizer.bounded(0, self.ui.slideListLW.count())
        self.ui.slideListLW.setCurrentRow(randomSlide)
        current = self.ui.slideListLW.currentItem()
        if current:
            file_info = current.data(Qt.UserRole)
            if file_info:
                self.slideLoadSignal.emit(file_info.absoluteFilePath())

    # Copies the selected item from Media Search Results to the Slide Show list.
    @Slot()
    def searchtoSlideShow(self):
        # 1. Get the current QModelIndex from the QListView
        current_index = self.ui.mediaSearchResultsLV.currentIndex()

        if current_index.isValid():
            # 2. Retrieve data using the model and current_index
            file_path = current_index.data(Qt.ItemDataRole.UserRole)
            if file_path:
                file_info = QFileInfo(file_path)

                # 3. Create a standard QListWidgetItem
                item = QListWidgetItem(file_info.fileName(), self.ui.slideListLW)

                # 4. Store the QFileInfo in UserRole
                item.setData(Qt.UserRole, file_info)

                # 5. Apply styling
                font = item.font()
                font.setPointSize(12)
                item.setFont(font)

    @Slot()
    def soundMoveUp(self):
        soundRow = self.ui.soundQueueLW.currentRow()
        if soundRow < 0:
            return
        sound = self.ui.soundQueueLW.takeItem(soundRow)
        self.ui.soundQueueLW.insertItem(soundRow-1,sound)
        self.ui.soundQueueLW.setCurrentRow(soundRow-1)

    # Video Player: determines which monitor to show the movie on
    def videoPlay(self):
        if self.videoPlayer.playbackState() == QMediaPlayer.PausedState:
            self.videoPlayer.play()
            return

        self.m_captureSession.setVideoOutput(None) #Disable the camera

        if self.ui.videoOnMainRB.isChecked():
            self.videoPlayer.setVideoOutput(self.mainDisplay.showVideo())
        elif self.ui.videoOnAuxRB.isChecked():
            self.videoPlayer.setVideoOutput(self.auxiliaryDisplay.showVideo())
        else:
            self.videoPlayer.setVideoOutput(self.mediaViewerVW)

        self.videoPlayer.setPosition(0)
        self.videoPlayer.play()

    # OSC triggered Video Playback: determines which monitor to show the movie on
    @Slot(str, str, bool)
    def onOSCServerMovieAction(self, monitor, file_path, loop):
        """
        Slot target that safely validates the file path, sets up the UI routing,
        configures loops, and triggers videoPlay().
        """
        # 1. Error Handling: Verify file string isn't empty
        if not file_path or len(file_path.strip()) == 0:
            logging.warning("OSC Movie Playback: Received an empty or invalid file path string.")
            return

        # Clean up accidental delimiter quotes (' or ") from the external OSC controller
        cleaned_path = file_path.strip().strip("'").strip('"').strip()

        # 2. Error Handling: Physical file validation using QFileInfo (using cleaned_path now)
        file_info = QFileInfo(cleaned_path)

        if not file_info.exists():
            logging.warning(f"OSC Movie Playback: File does not exist at path: '{cleaned_path}'")
            return

        if not file_info.isFile():
            logging.warning(f"OSC Movie Playback: Target path is not a file: '{cleaned_path}'")
            return

        # 3. Error Handling: Format Validation using your custom helper
        absolute_clean_path = file_info.absoluteFilePath()
        if not self.media_features.isVideo(absolute_clean_path):
            logging.warning(f"OSC Movie Playback: Unsupported video format for file: '{absolute_clean_path}'")
            return

        # --- Beyond this point, the file is 100% verified and safe to load ---

        # 4. Synchronize the UI and routing based on the OSC monitor target
        if monitor == "main":
            self.ui.videoOnMainRB.setChecked(True)
        elif monitor == "aux":
            self.ui.videoOnAuxRB.setChecked(True)
        elif monitor == "both":
            self.ui.videoOnMainRB.setChecked(True)

        # 6. Configure Looping (Qt6 QMediaPlayer style)
        if loop:
            self.videoPlayer.setLoops(QMediaPlayer.Infinite)
        else:
            self.videoPlayer.setLoops(QMediaPlayer.Once)

        # 7. Safely convert string path to QUrl and load it into the media player
        video_url = QUrl.fromLocalFile(absolute_clean_path)
        self.videoPlayer.setSource(video_url)

        # 8. Kick off the playback!
        self.videoPlay()

    @Slot()
    def videoPause(self):
        if self.videoPlayer.playbackState() == QMediaPlayer.PausedState:
            self.videoPlayer.play()
            return

        if self.videoPlayer.isPlaying():
            self.videoPlayer.pause()

    @Slot()
    def videoStop(self):
        self.videoPlayer.stop()
        self.videoPlayer.setSource(QUrl())  # Crucial: Unloads buffers & releases file locks

    # The video stays loaded so that Play can start it again
    def stopHiddenVideo(self, display):
        if (display.ui.stackedWidget.currentWidget() is not display.ui.displayVideo
                and self.videoPlayer.videoOutput() is display.ui.videoPlayer):
            self.videoPlayer.stop()

    def videoPlayer_handle_error(self, error, error_string):
        # Log the error
        logger.error(f"Media Player Error: {error} - {error_string}")

    # Slide Timer interval setting for videos: QMediaPlayer does not have the duration available on load
    # but does so when playing commences. If the slide timer is active this slot changes the interval to match
    @Slot(int)
    def updateDuration(self, duration):
        # Unloading a video reports no duration, which would cut short the next one if it is slow to open
        if duration <= 0:
            return

        self.last_media_duration = duration + 100 # Add a little buffer
        if self.slideShowTimer.isActive():
            logger.debug(f"Changing Video Length {duration}")
            self.slideShowTimer.setInterval(self.last_media_duration) # Add a little buffer


    # Preferences and Hot Buttons configuration settings
    @Slot()
    def clearHotButtonsClicked(self):
        for button in range(self.ui.hotButtonHL.count()):
            self.hot_buttons[button].clear()

    # A damaged file leaves the buttons as they are so that it can't stop the app from starting
    def load_hot_button_file(self, file_name) -> bool:
        try:
            with open(file_name, 'r', encoding='utf-8-sig') as json_file:
                button_data = json.load(json_file)
            if not isinstance(button_data, dict) or "titleHotButton1" not in button_data:
                raise ValueError("not a hot button file")
        except (OSError, ValueError, RecursionError) as e:
            logger.error(f"Hot buttons could not be loaded from {file_name}: {e}")
            return False

        for hot_button in self.hot_buttons:
            hot_button.load(button_data)
        return True

    @Slot()
    def loadHotButtonsClicked(self):
        file_name = QFileDialog.getOpenFileName(self.ui, "Load Hot Buttons",
                    self._settings.get_config_dir(),
                    "Hot Buttons (*.hbt)")

        # Read the JSON data from the file
        if len(file_name[0]) > 0:
            if self.load_hot_button_file(file_name[0]):
                # Remember the last loaded hotbutton file for when the app is started
                self._settings.set_last_hot_button_file(file_name[0])
            else:
                QMessageBox.warning(self.ui, "Load Hot Buttons",
                    f"{file_name[0]} is damaged or is not a hot button file. The buttons were not changed.")

    @Slot()
    def saveHotButtonsClicked(self):
        file_name = QFileDialog.getSaveFileName(self.ui, "Save Hot Buttons",
                    self._settings.get_config_dir(),
                    "Hot Buttons (*.hbt)")

        if len(file_name[0]) > 0:
            button_data = {}
            for button in range(self.ui.hotButtonHL.count()):
                self.hot_buttons[button].save(button_data)

            # Write the JSON string to a file. Since Button names could have special characters, encode
            with open(file_name[0], 'w', encoding='utf8') as json_file:
                json.dump(button_data, json_file, indent=2)
                json_file.close()

    @Slot()
    def pick_right_team_graphic(self):
        selected_file = self.roster_feature.get_player_background()

        # Save the file string (or empty string/null proxy if canceled)
        self._settings.set_right_graphic(selected_file)

    @Slot()
    def pick_left_team_graphic(self):
        selected_file = self.roster_feature.get_player_background()

        # Save the file string (or empty string/null proxy if canceled)
        self._settings.set_left_graphic(selected_file)

    @Slot()
    def pick_dj_graphic(self):
        selected_file = self.roster_feature.get_player_background()

        # Save the file string (or empty string/null proxy if canceled)
        self._settings.set_dj_graphic(selected_file)

    @Slot()
    def pick_official_graphic(self):
        selected_file = self.roster_feature.get_player_background()

        # Save the file string (or empty string/null proxy if canceled)
        self._settings.set_official_graphic(selected_file)

    @Slot()
    def selectPromosDirectory(self):
        setDir = QFileDialog.getExistingDirectory(self.ui,
                "Select the Promos Directory",
                self._settings.get_promos_directory(), QFileDialog.ShowDirsOnly)

        # If the user cancels then the filename will be blank and that is what will be stored as a flag to
        # not play any startup slides
        self._settings.set_promos_directory(setDir)

    @Slot()
    def startupImage(self):
        self._settings.set_startup_image(self.media_features.select_image_file())

    # The About box doubles as a key setting dump and a way to clear them
    @Slot()
    def about(self):
        file = QFile(":/icons/about")
        if not file.exists() or not file.open(QIODevice.ReadOnly | QIODevice.Text):
            return

        text = QTextStream(file).readAll()
        file.close()
        text += "\n\n=== SYSTEM SETTINGS CONFIG DUMP ===\n" + self._settings.get_settings_text()

        # Build custom dialog on the fly to guarantee scannability
        dialog = QDialog(self.ui)
        dialog.setWindowTitle("About ImproTron")
        dialog.setMinimumSize(500, 450)

        # Use a strict vertical layout stack
        layout = QVBoxLayout(dialog)

        # Use a read-only QTextEdit to get native scrollbars and text preservation
        text_edit = QTextEdit(dialog)
        text_edit.setPlainText(text)
        text_edit.setReadOnly(True)
        layout.addWidget(text_edit)

        # Standard action buttons layout
        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.RestoreDefaults,
            dialog
        )
        button_box.accepted.connect(dialog.accept)
        button_box.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(
            lambda: dialog.done(QDialogButtonBox.StandardButton.RestoreDefaults.value)
        )
        layout.addWidget(button_box)

        # Handle modal return states smoothly
        result = dialog.exec()
        if result == QDialogButtonBox.StandardButton.RestoreDefaults.value:
            reply = QMessageBox.question(self.ui, 'Restore Defaults',
                        'Are you sure you want to clear all saved settings? The defaults show the next time ImproTron starts.',
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply == QMessageBox.Yes:
                self._settings.restore_defaults()

    # Camera Slots
    @Slot(QCameraDevice)
    def setCamera(self, cameraDevice):

        self.m_camera = QCamera(cameraDevice)
        self.m_captureSession.setCamera(self.m_camera)

        self.m_camera.activeChanged.connect(self.updateCameraActive)
        self.m_camera.errorOccurred.connect(self.displayCameraError)

        self.m_camera.stop()
        self.updateCameraActive(self.m_camera.isActive())

    @Slot()
    def startCamera(self):

        self.videoPlayer.setVideoOutput(None)

        if self.ui.videoOnMainRB.isChecked():
            self.m_captureSession.setVideoOutput(self.mainDisplay.showVideo())
        elif self.ui.videoOnAuxRB.isChecked():
            self.m_captureSession.setVideoOutput(self.auxiliaryDisplay.showVideo())
        else:
            self.m_captureSession.setVideoOutput(self.mediaViewerVW)

        self.m_camera.start()

    @Slot()
    def stopCamera(self):
        self.m_camera.stop()
        if self.ui.videoOnMainRB.isChecked():
            self.mainDisplay.blackout()
        elif self.ui.videoOnAuxRB.isChecked():
            self.auxiliaryDisplay.blackout()

    @Slot(bool)
    def updateCameraActive(self, active):
        if active:
            self.ui.cameraStartPB.setEnabled(False)
            self.ui.cameraStopPB.setEnabled(True)
        else:
            self.ui.cameraStartPB.setEnabled(True)
            self.ui.cameraStopPB.setEnabled(False)

    @Slot(bool)
    def disableCameraControls(self):
        self.ui.cameraStartPB.setEnabled(False)
        self.ui.cameraStopPB.setEnabled(False)

    @Slot()
    def displayCameraError(self):
        if self.m_camera.error() != QCamera.NoError:
            QMessageBox.warning(self, "Camera Error",
                                self.m_camera.errorString())
            logger.warn(f"Camera Error {self.m_camera.errorString()}")

    @Slot(QListWidgetItem)
    def updateCameraDevice(self, camera):
        self.setCamera(camera.data(Qt.UserRole))

    @Slot()
    def updateCameras(self):
        self.ui.camerasLW.clear()

        available_cameras = self.m_devices.videoInputs()

        for cameraDevice in available_cameras:
            videoDeviceItem = QListWidgetItem(cameraDevice.description(),
                                          self.ui.camerasLW)
            videoDeviceItem.setData(Qt.UserRole, cameraDevice)
            if cameraDevice == self.m_devices.defaultVideoInput():
                videoDeviceItem.setSelected(True)

    # Respond to the request to change volume
    @Slot(int)
    def set_sound_volume(self, value):
        self.videoAudioOutput.setVolume(value/self.ui.soundVolumeSL.maximum())

    # OSC Server message handlers
    @Slot()
    def connectOSCServer(self):
        self.oscServer.connectOSCServer()

    # Handle a request to click a button
    @Slot(str)
    def onOSCServerButtonAction(self, buttonID):
        button = utilities.findWidget(self.ui, QPushButton, buttonID)
        if buttonID in self._osc_buttons_down:
            logging.info(f"OSC QPushButton: {buttonID} ignored because its dialog is still open")
        elif button != None:
            # A button that opens a dialog doesn't return until the dialog is closed
            self._osc_buttons_down.add(buttonID)
            try:
                button.click()
            finally:
                self._osc_buttons_down.discard(buttonID)
        else:
            logging.warning(f"OSC QPushButton: {buttonID} not found")

    # Handle a request to increment or reset a QSpinbox like that used for scoring
    @Slot(str, int)
    def onOSCServerSpinBoxAction(self, buttonID, changeValue):
        spinBox = utilities.findWidget(self.ui, QDoubleSpinBox, buttonID)
        if spinBox != None:
            if changeValue == 0:
                spinBox.setValue(0.0)
            else:
                spinBox.setValue(spinBox.value() + changeValue) # change can be positive or negative
        else:
            logging.warning(f"QDoubleSpinBox: {buttonID} not found")

